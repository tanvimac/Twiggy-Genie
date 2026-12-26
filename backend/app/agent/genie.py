"""GenieAgent multi-turn orchestrator using DatasetIndex, Ollama/NLU, and MCPClientWrapper."""

from __future__ import annotations

import re
from typing import Any, Optional

from app.agent.dataset_retrieval import DatasetIndex, get_dataset_index
from app.agent.llm_provider import (
    OllamaProvider,
    is_explicit_affirmative,
    is_explicit_negative,
)
from app.agent.mcp_client import MCPClientWrapper
from app.agent.nlu import (
    FOOD_DISCOVERY_KEYWORDS,
    GREETING_WORDS,
    NUMBER_WORDS,
    OFF_TOPIC_PATTERNS,
    ParsedTurn,
    extract_quantity,
    parse_user_turn,
)
from app.agent.state import ConversationState, PendingConfirmation


def _dish_is_safe_for_allergens(dish: dict[str, Any], allergens: list[str]) -> bool:
    """Fail closed: return False if allergens data is missing/non-list or contains any restricted allergen."""
    if not allergens:
        return True
    dish_allergens = dish.get("allergens")
    if not isinstance(dish_allergens, list):
        return False
    dish_set = {str(a).strip().lower() for a in dish_allergens}
    req_set = {a.strip().lower() for a in allergens if a.strip()}
    return not bool(dish_set & req_set)


def _has_any_keyword(lower: str, keywords: tuple[str, ...]) -> bool:
    return any(re.search(rf"\b{re.escape(k)}\b", lower) for k in keywords)


def _base_dish_name(name: str) -> str:
    """Strip size/combo parenthetical suffixes so variants deduplicate cleanly."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", name).strip().lower()


def _round_robin_by_cuisine(
    restaurants: list[dict[str, Any]], limit: int = 12
) -> list[dict[str, Any]]:
    """Select restaurants across diverse cuisines so one cuisine doesn't crowd out others."""
    buckets: dict[str, list[dict[str, Any]]] = {}
    for r in restaurants:
        c = str(r.get("cuisine", "Other"))
        buckets.setdefault(c, []).append(r)
    selected: list[dict[str, Any]] = []
    idx = 0
    while len(selected) < limit:
        added = False
        for c_list in buckets.values():
            if idx < len(c_list):
                selected.append(c_list[idx])
                added = True
                if len(selected) >= limit:
                    break
        if not added:
            break
        idx += 1
    return selected


def _parse_direct_add_request(text: str, dataset: DatasetIndex) -> Optional[dict[str, Any]]:
    """Parse direct add-to-cart requests like 'Add X from Y to my cart' or 'wahi wala add kar do'."""
    lower = text.strip().lower()
    if any(
        k in lower
        for k in ("make it", "one more", "ek aur", "add two", "add 2", "add three", "add 3")
    ) and "from" not in lower and not dataset.extract_dish_query(lower):
        return None

    context_phrases = (
        "add this",
        "add it",
        "isko cart",
        "ye add",
        "yeh add",
        "ye order",
        "yeh order",
        "isko order",
        "order this",
        "wahi wala add",
        "wohi wala add",
        "wahi add",
        "add that one",
    )
    if any(p in lower for p in context_phrases):
        qty = extract_quantity(lower) or 1
        return {
            "is_context_ref": True,
            "dish_query": None,
            "restaurant_query": None,
            "quantity": qty,
        }

    is_add_intent = bool(
        re.search(r"\badd\b", lower)
        or "cart mein daal" in lower
        or "cart me daal" in lower
        or "add kar do" in lower
        or "add karo" in lower
        or "to cart" in lower
        or "to my cart" in lower
        or ("order" in lower and "from" in lower)
    )
    if not is_add_intent:
        return None

    rest_query: Optional[str] = None
    dish_part = text.strip()
    from_match = re.search(
        r"\bfrom\s+(.+?)(?=\s+(?:(?:to|in|into)\s+(?:(?:my|your|the)\s+)?cart|cart\s+(?:mein|me)(?:\s+daal[o]?)?|add\s+karo|please)\b|[.!?]*$)",
        text.strip(),
        re.IGNORECASE,
    )
    if from_match:
        rest_query = from_match.group(1).strip(" .!?")
        dish_part = text.strip()[: from_match.start()].strip()

    dish_part_l = dish_part.lower()
    qty = extract_quantity(dish_part_l) or 1

    cleaned = re.sub(
        r"\b(add|order|please|karo|kar|daalo|daal|do|to\s+my\s+cart|to\s+cart|in\s+my\s+cart|cart\s+mein|cart\s+me|mujhe|wala)\b",
        " ",
        dish_part,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\b\d+\b", " ", cleaned)
    for nw in NUMBER_WORDS:
        cleaned = re.sub(rf"\b{nw}\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" .,!?")

    if not cleaned and not rest_query:
        return None

    return {
        "is_context_ref": False,
        "dish_query": cleaned or None,
        "restaurant_query": rest_query,
        "quantity": qty,
    }


def _diet_label(dish: dict[str, Any]) -> str:
    if dish.get("jain_friendly"):
        return "Jain / Veg"
    vt = str(dish.get("veg_type", "")).lower()
    if vt == "veg":
        return "Veg"
    if vt == "egg":
        return "Egg"
    if vt == "nonveg":
        return "Non-Veg"
    return vt or "Dish"


def _format_cart_summary(cart: dict[str, Any]) -> str:
    items = cart.get("items") or []
    if not items:
        return "Your cart is currently empty."
    lines = [f"{i['quantity']}x {i['dish_name']} (₹{i['line_total']})" for i in items]
    return f"{', '.join(lines)} — Subtotal: ₹{cart.get('subtotal', 0)}"


def _strip_internal_ids(text: str) -> str:
    """Ensure internal restaurant/dish IDs (R001, D0001) never leak into user-facing replies."""
    cleaned = re.sub(r"\b[RD]\d{3,4}\b\s*", "", text)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _describe_missing_search(
    cuisine: Optional[str],
    q: Optional[str],
    diet: Optional[str],
    max_price: Optional[float],
) -> str:
    parts: list[str] = []
    if diet:
        parts.append("vegetarian" if diet == "veg" else diet)
    if q:
        parts.append(q)
    elif cuisine:
        parts.append(cuisine)
    else:
        parts.append("matching food")
    label = " ".join(parts)
    if max_price is not None:
        label += f" under ₹{int(max_price) if max_price.is_integer() else max_price}"
    return label


def _pick_by_ordinals(items: list[dict[str, Any]], ordinals: list[int]) -> list[dict[str, Any]]:
    picked: list[dict[str, Any]] = []
    for idx in ordinals:
        real_idx = len(items) - 1 if idx == -1 else idx
        if 0 <= real_idx < len(items) and items[real_idx] not in picked:
            picked.append(items[real_idx])
    return picked


class GenieAgent:
    """Multi-turn AI food-ordering agent communicating strictly via MCP."""

    def __init__(
        self,
        mcp_client: MCPClientWrapper,
        dataset: Optional[DatasetIndex] = None,
        llm_provider: Optional[OllamaProvider] = None,
    ) -> None:
        self.mcp = mcp_client
        self.dataset = dataset or get_dataset_index()
        self.llm = llm_provider or OllamaProvider()
        self.last_reasoning_mode: str = "deterministic_fallback"

    async def _enrich_with_llm(
        self, state: ConversationState, text: str, parsed: ParsedTurn
    ) -> tuple[ParsedTurn, Optional[str]]:
        """Optionally consult local Ollama LLM for unseen phrasing; never fabricate data."""
        context_summary = {
            "last_mode": state.last_mode,
            "last_restaurant_name": state.last_restaurant_name,
            "last_dish_name": state.last_dish_name,
            "last_dishes_count": len(state.last_dishes),
            "last_restaurants_count": len(state.last_restaurants),
            "active_filters": state.last_search_filters,
            "session_allergens": state.session_allergens,
        }
        llm_data = await self.llm.parse_intent_json(text, state.messages, context_summary)
        if not llm_data:
            self.last_reasoning_mode = "deterministic_fallback"
            return parsed, None

        self.last_reasoning_mode = "ollama"
        if not parsed.cuisine and llm_data.get("cuisine") in self.dataset.cuisines:
            parsed.cuisine = llm_data["cuisine"]
        if not parsed.dish_query and isinstance(llm_data.get("dish_query"), str):
            dq = llm_data["dish_query"].strip().lower()
            if dq:
                parsed.dish_query = dq
        if not parsed.diet and llm_data.get("diet") in ("veg", "jain", "eggetarian", "nonveg"):
            parsed.diet = llm_data["diet"]
        if parsed.max_price is None and isinstance(llm_data.get("max_price"), (int, float)):
            if float(llm_data["max_price"]) > 0:
                parsed.max_price = float(llm_data["max_price"])
        if llm_data.get("affordable") is True:
            parsed.affordable = True
        if parsed.min_spice is None and isinstance(llm_data.get("min_spice"), int):
            parsed.min_spice = max(1, min(5, llm_data["min_spice"]))
        if parsed.max_eta is None and isinstance(llm_data.get("max_eta"), int):
            parsed.max_eta = int(llm_data["max_eta"])
        if not parsed.ordinals and isinstance(llm_data.get("ordinal_indices"), list):
            parsed.ordinals = [
                int(i) for i in llm_data["ordinal_indices"] if isinstance(i, int)
            ]
        return parsed, str(llm_data.get("intent") or "")

    async def handle_message(self, state: ConversationState, message: str) -> dict[str, Any]:
        """Process one user message and return reply, trace events, and cart/order state."""
        text = message.strip()
        parsed = parse_user_turn(text, self.dataset)
        lower = parsed.lower
        trace: list[dict[str, Any]] = []
        state.messages.append({"role": "user", "content": text})

        async def run_tool(name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
            trace.append({"type": "tool_call", "tool": name, "arguments": args or {}})
            res = await self.mcp.call_tool(name, args or {})
            trace.append({"type": "tool_result", "tool": name, "result": res})
            return res

        def respond(reply: str, needs_clarification: bool = False) -> dict[str, Any]:
            safe_reply = _strip_internal_ids(reply)
            state.messages.append({"role": "assistant", "content": safe_reply})
            return {
                "reply": safe_reply,
                "trace": trace,
                "needs_clarification": needs_clarification,
            }

        # 1. Pending confirmation state machine (never bypass)
        if state.pending_confirmation is not None:
            pc = state.pending_confirmation
            if is_explicit_negative(text):
                state.clear_confirmation()
                return respond(
                    "No problem, I cancelled that order confirmation. Let me know if you'd like to change your cart or pick something else."
                )

            if is_explicit_affirmative(text):
                if not pc.normal_approved:
                    pc.normal_approved = True
                    if pc.requires_extra_confirmation:
                        return respond(
                            f"Since your order total is ₹{pc.total_amount:.2f} (above ₹2,000), please reply 'yes' once more to give your second explicit confirmation.",
                            needs_clarification=True,
                        )
                elif pc.requires_extra_confirmation and not pc.extra_approved:
                    pc.extra_approved = True

                order_res = await run_tool(
                    "place_order",
                    {
                        "confirmation_id": pc.confirmation_id,
                        "extra_confirmed": pc.extra_approved,
                    },
                )
                if "error" in order_res:
                    state.clear_confirmation()
                    err_msg = str(order_res.get("error", ""))
                    if order_res.get("status_code") == 409 or "expired" in err_msg.lower():
                        preview = await run_tool("preview_order", {})
                        if "confirmation_id" in preview:
                            state.pending_confirmation = PendingConfirmation(
                                confirmation_id=preview["confirmation_id"],
                                total_amount=float(preview["total_amount"]),
                                requires_extra_confirmation=bool(
                                    preview["requires_extra_confirmation"]
                                ),
                            )
                            return respond(
                                "Your previous confirmation expired or changed. Please review the updated preview below and reply 'yes' to confirm.",
                                needs_clarification=True,
                            )
                    return respond(f"I couldn't place your order: {err_msg}")

                state.clear_confirmation()
                return respond(
                    f"Order placed! Your order is currently {order_res['status']} with an estimated delivery time of ~{order_res['eta_minutes']} mins (Total: ₹{order_res['total_amount']}). You can track it anytime in the Orders tab."
                )

        # 2. Greeting
        cleaned_greeting = re.sub(r"[^\w\s]", "", lower).strip()
        if cleaned_greeting in GREETING_WORDS:
            return respond(
                "Namaste! I'm Genie, your food ordering assistant. Tell me what you're craving, your budget, or a restaurant you'd like to explore!",
                needs_clarification=True,
            )

        # 3. General non-ordering questions (use Ollama when available, honest natural fallback otherwise)
        is_off_topic = any(p in lower for p in OFF_TOPIC_PATTERNS) and not _has_any_keyword(
            lower, FOOD_DISCOVERY_KEYWORDS
        )
        is_smalltalk = any(
            k in lower
            for k in (
                "how are you",
                "kaise ho",
                "who are you",
                "what can you do",
                "kya kar sakte ho",
                "thank you",
                "thanks",
                "shukriya",
                "dhanyawad",
            )
        )
        math_match = re.search(r"^\s*(?:what\s+is\s+)?(\d+)\s*([+\-*/])\s*(\d+)\s*\??\s*$", lower)
        if is_off_topic or is_smalltalk or math_match:
            llm_general = await self.llm.answer_general_question(text, state.messages[:-1])
            if llm_general:
                self.last_reasoning_mode = "ollama"
                return respond(llm_general, needs_clarification=False)

            if math_match:
                a, op, b = int(math_match.group(1)), math_match.group(2), int(math_match.group(3))
                if op == "+":
                    ans = a + b
                elif op == "-":
                    ans = a - b
                elif op == "*":
                    ans = a * b
                else:
                    ans = round(a / b, 2) if b != 0 else "undefined"
                return respond(
                    f"The answer is {ans}. Let me know if you'd also like food recommendations or want to order something!",
                    needs_clarification=False,
                )
            if any(k in lower for k in ("thank you", "thanks", "shukriya", "dhanyawad")):
                return respond(
                    "You're welcome! Let me know whenever you'd like food recommendations or help with an order.",
                    needs_clarification=False,
                )
            if any(k in lower for k in ("how are you", "kaise ho")):
                return respond(
                    "I'm doing great, thank you for asking! Tell me what kind of food you're in the mood for and I'll be happy to help.",
                    needs_clarification=True,
                )
            if any(k in lower for k in ("who are you", "what can you do", "kya kar sakte ho")):
                return respond(
                    "I'm Twiggy Genie, your AI food-ordering assistant. I can search the 120 restaurants and 3,000 dishes in our catalogue, respect your diet and allergens, manage your cart, preview orders, and track deliveries!",
                    needs_clarification=True,
                )
            if "capital of france" in lower:
                return respond(
                    "The capital of France is Paris. Whenever you're ready for food recommendations on Twiggy Genie, just ask!",
                    needs_clarification=False,
                )
            if any(k in lower for k in ("weather", "news", "stock", "bitcoin", "cricket", "score")):
                return respond(
                    "I don't have access to live weather, news, or real-time external data, and I specialize in food discovery and ordering on Twiggy Genie. Would you like me to recommend restaurants or dishes near you?",
                    needs_clarification=True,
                )
            return respond(
                "I specialize in food discovery and ordering on Twiggy Genie, so I can't assist deeply with that topic without an active general LLM. Would you like me to recommend restaurants or dishes near you?",
                needs_clarification=True,
            )

        # Consult live local Ollama LLM if available (returns None in deterministic fallback)
        parsed, llm_intent = await self._enrich_with_llm(state, text, parsed)

        # 3b. Missing dataset fields honesty ("ingredients", "calories", "halal", "phone", etc.)
        if parsed.missing_field or llm_intent == "missing_field_question":
            return respond(
                "I couldn't verify that information from the available dataset.",
                needs_clarification=True,
            )

        # 3c. Allergen verification questions ("Is dish mein dairy hai kya?", "Isme gluten hai kya?")
        if parsed.is_allergen_question:
            target_dish = None
            if parsed.ordinals and state.last_dishes:
                picked = _pick_by_ordinals(state.last_dishes, parsed.ordinals)
                target_dish = picked[0] if picked else None
            if target_dish is None:
                target_dish = next(
                    (d for d in state.last_dishes if d.get("id") == state.last_dish_id),
                    state.last_dishes[0] if state.last_dishes else None,
                )
            if target_dish is None and parsed.dish_query:
                matches = self.dataset.search_dishes(query=parsed.dish_query, open_only=False, limit=1)
                target_dish = matches[0] if matches else None

            if target_dish is None:
                return respond(
                    "Which dish would you like me to check for allergens?",
                    needs_clarification=True,
                )
            dish_allergens = target_dish.get("allergens")
            if not isinstance(dish_allergens, list):
                return respond(
                    f"Allergen information for {target_dish['name']} is unavailable, so safety cannot be verified.",
                    needs_clarification=True,
                )
            dish_all_lower = [str(a).lower() for a in dish_allergens]
            if parsed.allergens:
                present = [a for a in parsed.allergens if a in dish_all_lower]
                if present:
                    return respond(
                        f"Yes, {target_dish['name']} lists {', '.join(present)} in its declared allergens."
                    )
                declared = ", ".join(dish_allergens) if dish_allergens else "none listed"
                return respond(
                    f"No, {target_dish['name']} does not list {', '.join(parsed.allergens)} in its declared allergens (declared: {declared})."
                )
            declared = ", ".join(dish_allergens) if dish_allergens else "none listed"
            return respond(f"Declared allergens for {target_dish['name']}: {declared}.")

        # Persist any allergy/exclusion mentioned in this turn for the conversation
        for a in parsed.allergens:
            if a not in state.session_allergens:
                state.session_allergens.append(a)

        # 3d. Price question on a contextual dish ("Iska price kya hai?", "How much is the second one?")
        if parsed.is_price_question:
            target_dish = None
            if parsed.ordinals and state.last_dishes:
                picked = _pick_by_ordinals(state.last_dishes, parsed.ordinals)
                target_dish = picked[0] if picked else None
            if target_dish is None:
                target_dish = next(
                    (d for d in state.last_dishes if d.get("id") == state.last_dish_id),
                    state.last_dishes[0] if state.last_dishes else None,
                )
            if target_dish is not None:
                rname = target_dish.get("restaurant_name") or state.last_restaurant_name
                loc = f" at {rname}" if rname else ""
                return respond(
                    f"{target_dish['name']}{loc} costs ₹{target_dish['price']} ({_diet_label(target_dish)}, Dish rating: {target_dish.get('rating', 'n/a')}★)."
                )
            return respond(
                "Which dish's price would you like me to check?",
                needs_clarification=True,
            )

        # 4. Preview / checkout intent
        if any(
            k in lower
            for k in (
                "preview",
                "checkout",
                "place order",
                "confirm order",
                "order place",
                "bill dikhao",
            )
        ):
            current_cart = await run_tool("view_cart", {})
            if "error" not in current_cart and not current_cart.get("items"):
                return respond(
                    "Your cart is currently empty. Add a dish before previewing your order."
                )

            preview = await run_tool("preview_order", {})
            if "error" in preview:
                err_msg = str(preview["error"])
                if "budget" in err_msg.lower():
                    return respond(
                        f"Order preview blocked: {err_msg} Please edit your cart or update your budget in Your Preferences."
                    )
                return respond(f"I couldn't create an order preview right now: {err_msg}")

            state.pending_confirmation = PendingConfirmation(
                confirmation_id=preview["confirmation_id"],
                total_amount=float(preview["total_amount"]),
                requires_extra_confirmation=bool(preview["requires_extra_confirmation"]),
            )
            return respond(
                "Please review your order preview below. Click Confirm & Place Order or reply 'yes' to place your order.",
                needs_clarification=True,
            )

        # 5. View cart & total
        is_add_to_cart_phrase = any(
            k in lower for k in ("add", "daal", "daalo", "from", "order")
        )
        if not is_add_to_cart_phrase and (
            any(
                k in lower
                for k in (
                    "view cart",
                    "show cart",
                    "show my cart",
                    "view my cart",
                    "cart dikhao",
                    "mera cart",
                    "in my cart",
                    "cart mein kya",
                    "cart me kya",
                    "check cart",
                    "total kitna",
                    "what's my total",
                    "whats my total",
                    "my total",
                )
            )
            or lower.strip(" .!?") in ("cart", "my cart")
        ):
            cart = await run_tool("view_cart", {})
            if not cart.get("items"):
                return respond(
                    "Your cart is currently empty. Tell me what kind of food you'd like and I can find options for you!"
                )
            return respond(
                f"Here is what's in your cart: {_format_cart_summary(cart)}. Say 'preview' whenever you're ready to review and confirm your order."
            )

        # 6. Track / Cancel order
        oid_match = re.search(
            r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b",
            lower,
        )
        if any(
            k in lower
            for k in (
                "cancel order",
                "order cancel",
                "cancel my order",
                "mera order cancel",
            )
        ):
            if not oid_match:
                return respond(
                    "Please share the order ID you want to cancel, or cancel it from the Orders tab.",
                    needs_clarification=True,
                )
            cancel_res = await run_tool("cancel_order", {"order_id": oid_match.group(1)})
            if "error" in cancel_res:
                return respond(f"I couldn't cancel that order: {cancel_res['error']}")
            return respond(f"Your order has been {cancel_res['status']}.")

        if any(
            k in lower
            for k in (
                "track order",
                "where is my order",
                "mera order kahan",
                "order status",
                "delivery status",
                "order track",
            )
        ):
            if not oid_match:
                return respond(
                    "You can view live updates on your active orders in the Orders tab, or share your order reference if you'd like me to check a specific one.",
                    needs_clarification=True,
                )
            order_res = await run_tool("track_order", {"order_id": oid_match.group(1)})
            if "error" in order_res:
                return respond(f"I couldn't find that order: {order_res['error']}")
            return respond(
                f"Your order is currently {order_res['status']} with an estimated delivery time of ~{order_res['eta_minutes']} mins."
            )

        # 7. Multi-turn quantity follow-up ("make it two", "add one more", "ek aur")
        is_qty_followup = (
            (
                ("make it" in lower and parsed.quantity is not None)
                or any(
                    k in lower
                    for k in (
                        "add one more",
                        "one more",
                        "ek aur",
                        "add two",
                        "add 2",
                        "add three",
                        "add 3",
                    )
                )
                or ("kar do" in lower and parsed.quantity is not None)
            )
            and not parsed.ordinals
            and not parsed.wants_cheaper
            and not parsed.wants_faster
            and "wahi" not in lower
            and "that one" not in lower
        )
        dish_id_match = re.search(r"\b(D\d{4})\b", text, re.IGNORECASE)
        matched_dish_from_context = self._match_dish_in_context(lower, state.last_dishes)

        if is_qty_followup and not dish_id_match and not matched_dish_from_context:
            if not state.last_dish_id:
                return respond(
                    "Which dish would you like to add to your cart?",
                    needs_clarification=True,
                )
            requested_qty = parsed.quantity
            if requested_qty is not None and ("make it" in lower or "kar do" in lower):
                current_cart = await run_tool("view_cart", {})
                existing_item = next(
                    (
                        it
                        for it in current_cart.get("items", [])
                        if it.get("dish_id") == state.last_dish_id
                    ),
                    None,
                )
                current_qty = int(existing_item["quantity"]) if existing_item else 0
                dish_label = state.last_dish_name or "that dish"

                if requested_qty == current_qty:
                    return respond(
                        f"You already have {current_qty}x {dish_label} in your cart. {_format_cart_summary(current_cart)}."
                    )
                if requested_qty < current_qty:
                    return respond(
                        f"Your cart currently has {current_qty}x {dish_label}. You can reduce or remove items directly in the Your Cart panel on the right."
                    )
                qty_to_add = requested_qty - current_qty
            else:
                qty_to_add = requested_qty if (requested_qty and "add" in lower) else 1

            state.clear_confirmation()
            cart = await run_tool(
                "add_to_cart", {"dish_id": state.last_dish_id, "quantity": qty_to_add}
            )
            if "error" in cart:
                return respond(f"I couldn't update your cart: {cart['error']}")
            return respond(
                f"Updated! Your cart now has {_format_cart_summary(cart)}. Say 'preview' when you're ready to checkout."
            )

        # 7b. Swap / replace dish ("swap the paneer for something less spicy", "replace with mild dish")
        if any(k in lower for k in ("swap", "replace", "badal do")) or llm_intent == "swap_dish":
            cart_now = await run_tool("view_cart", {})
            target_rid = cart_now.get("restaurant_id") or state.last_restaurant_id
            if not target_rid:
                return respond(
                    "Which restaurant's menu would you like me to find a replacement dish from?",
                    needs_clarification=True,
                )
            wants_mild = any(
                k in lower for k in ("less spicy", "mild", "kam teekha", "not spicy", "low spice")
            )
            menu_res = await run_tool(
                "get_menu",
                {
                    "restaurant_id": target_rid,
                    "max_spice": 2 if wants_mild else None,
                },
            )
            if "error" in menu_res:
                return respond(f"I couldn't load that menu: {menu_res['error']}")

            rest_name = menu_res.get("restaurant", {}).get("name", "the restaurant")
            exclude_term = parsed.dish_query or ""
            alts = [
                d
                for d in menu_res.get("dishes", [])
                if _dish_is_safe_for_allergens(d, state.session_allergens)
                and d.get("id") != state.last_dish_id
                and (not exclude_term or exclude_term not in str(d.get("name", "")).lower())
            ]
            if not alts:
                return respond(
                    f"I couldn't find a milder alternative on {rest_name}'s menu matching your dietary and allergen settings.",
                    needs_clarification=True,
                )
            alts.sort(key=lambda d: (int(d.get("spice_level", 3)), -float(d.get("rating", 0))))
            state.last_restaurant_id = target_rid
            state.last_restaurant_name = rest_name
            state.last_dishes = [{**d, "restaurant_name": rest_name} for d in alts[:6]]
            state.last_dish_id = alts[0]["id"]
            state.last_dish_name = alts[0]["name"]
            state.last_mode = "dishes"
            alt_summary = ", ".join(
                f"{d['name']} (Spice {d.get('spice_level', 'n/a')}/5, ₹{d['price']}, {_diet_label(d)})"
                for d in alts[:3]
            )
            return respond(
                f"Here are milder alternatives from {rest_name}: {alt_summary}. Would you like to add {alts[0]['name']} (you can remove the previous item in Your Cart)?",
                needs_clarification=True,
            )

        # 8. Add specific dish (by ID, ordinal, context match, or natural-language request)
        if dish_id_match and any(k in lower for k in ("add", "order", "le lo", "daal", "chahiye")):
            dish_id = dish_id_match.group(1).upper()
            qty = extract_quantity(lower.replace(dish_id.lower(), "")) or 1
            state.clear_confirmation()
            cart = await run_tool("add_to_cart", {"dish_id": dish_id, "quantity": qty})
            if "error" in cart:
                return respond(f"I couldn't add that dish: {cart['error']}")
            state.last_dish_id = dish_id
            added_item = next(
                (it for it in cart.get("items", []) if it.get("dish_id") == dish_id), None
            )
            dish_label = added_item["dish_name"] if added_item else "the dish"
            state.last_dish_name = dish_label
            return respond(
                f"Added {qty}x {dish_label} to your cart. {_format_cart_summary(cart)}. Say 'preview' when you're ready to review and confirm."
            )

        # Ordinal add-to-cart ("add the second option", "doosra wala add kar do")
        if (
            parsed.ordinals
            and state.last_dishes
            and any(k in lower for k in ("add", "order", "daal", "le lo", "chahiye"))
            and "from " not in lower
        ):
            picked = _pick_by_ordinals(state.last_dishes, parsed.ordinals)
            if picked:
                target_dish = picked[0]
                qty = parsed.quantity or 1
                state.clear_confirmation()
                cart = await run_tool(
                    "add_to_cart", {"dish_id": target_dish["id"], "quantity": qty}
                )
                if "error" in cart:
                    return respond(f"I couldn't add {target_dish['name']}: {cart['error']}")
                refreshed = await run_tool("view_cart", {})
                cart_view = refreshed if "error" not in refreshed else cart
                state.last_dish_id = target_dish["id"]
                state.last_dish_name = target_dish["name"]
                return respond(
                    f"Added {qty}x {target_dish['name']} to your cart. {_format_cart_summary(cart_view)}. Say 'preview' when you're ready to review and confirm."
                )

        if matched_dish_from_context and any(
            k in lower for k in ("add", "order", "want", "give", "chahiye", "le lo", "please")
        ) and "from " not in lower:
            qty = parsed.quantity or 1
            state.clear_confirmation()
            cart = await run_tool(
                "add_to_cart", {"dish_id": matched_dish_from_context["id"], "quantity": qty}
            )
            if "error" in cart:
                return respond(
                    f"I couldn't add {matched_dish_from_context['name']}: {cart['error']}"
                )
            refreshed = await run_tool("view_cart", {})
            cart_view = refreshed if "error" not in refreshed else cart
            state.last_dish_id = matched_dish_from_context["id"]
            state.last_dish_name = matched_dish_from_context["name"]
            return respond(
                f"Added {qty}x {matched_dish_from_context['name']} to your cart. {_format_cart_summary(cart_view)}. Say 'preview' when you're ready to order."
            )

        # 8b. Direct natural-language add-to-cart ("Add Paneer Biryani from Masala Point 100 to my cart", "wahi wala add kar do")
        direct_add = _parse_direct_add_request(text, self.dataset)
        if direct_add is not None:
            qty = int(direct_add["quantity"])
            if direct_add["is_context_ref"]:
                if not state.last_dish_id:
                    return respond(
                        "Which dish would you like to add to your cart?",
                        needs_clarification=True,
                    )
                state.clear_confirmation()
                add_res = await run_tool(
                    "add_to_cart", {"dish_id": state.last_dish_id, "quantity": qty}
                )
                if "error" in add_res:
                    return respond(f"I couldn't add that dish: {add_res['error']}")
                refreshed = await run_tool("view_cart", {})
                cart_view = refreshed if "error" not in refreshed else add_res
                dish_label = state.last_dish_name or "that dish"
                return respond(
                    f"Added {qty}x {dish_label} to your cart. {_format_cart_summary(cart_view)}. Say 'preview' when you're ready to review and confirm."
                )

            dish_query = direct_add["dish_query"]
            rest_query = direct_add["restaurant_query"]

            if rest_query:
                rest_search = await run_tool(
                    "search_restaurants", {"q": rest_query, "open_only": False}
                )
                rest_list = (
                    rest_search.get("restaurants", []) if "error" not in rest_search else []
                )
                exact_rest = next(
                    (r for r in rest_list if r["name"].lower() == rest_query.lower()),
                    rest_list[0] if rest_list else None,
                )
                if exact_rest is None:
                    return respond(
                        f"I couldn't find a restaurant named '{rest_query}'. Could you check the restaurant name or ask me to search for restaurants?",
                        needs_clarification=True,
                    )
                if not exact_rest.get("is_open", True):
                    return respond(
                        f"{exact_rest['name']} is currently closed, so I can't add items from it right now. Would you like me to find an open restaurant instead?",
                        needs_clarification=True,
                    )
                menu_res = await run_tool("get_menu", {"restaurant_id": exact_rest["id"]})
                if "error" in menu_res:
                    return respond(
                        f"I couldn't load the menu for {exact_rest['name']}: {menu_res['error']}"
                    )
                menu_dishes = menu_res.get("dishes", [])
                state.last_restaurant_id = exact_rest["id"]
                state.last_restaurant_name = exact_rest["name"]
                state.last_dishes = menu_dishes
                state.last_mode = "dishes"

                target_dish = self._match_dish_by_query(dish_query or "", menu_dishes)
                if target_dish is None:
                    return respond(
                        f"I couldn't find '{dish_query}' on {exact_rest['name']}'s menu matching your dietary and allergen settings. Would you like to see available dishes from {exact_rest['name']}?",
                        needs_clarification=True,
                    )

                state.clear_confirmation()
                add_res = await run_tool(
                    "add_to_cart", {"dish_id": target_dish["id"], "quantity": qty}
                )
                if "error" in add_res:
                    return respond(
                        f"I couldn't add {target_dish['name']} from {exact_rest['name']}: {add_res['error']}"
                    )
                refreshed = await run_tool("view_cart", {})
                cart_view = refreshed if "error" not in refreshed else add_res
                state.last_dish_id = target_dish["id"]
                state.last_dish_name = target_dish["name"]
                return respond(
                    f"Added {qty}x {target_dish['name']} from {exact_rest['name']} to your cart. {_format_cart_summary(cart_view)}. Say 'preview' when you're ready to review and confirm."
                )

            if dish_query:
                target_dish = self._match_dish_by_query(dish_query, state.last_dishes)
                target_rest_name = state.last_restaurant_name
                if target_dish is None:
                    rest_search = await run_tool("search_restaurants", {"open_only": True})
                    open_rests = (
                        rest_search.get("restaurants", []) if "error" not in rest_search else []
                    )
                    for rest in _round_robin_by_cuisine(open_rests, limit=12):
                        m_res = await run_tool("get_menu", {"restaurant_id": rest["id"]})
                        if "error" in m_res:
                            continue
                        found = self._match_dish_by_query(dish_query, m_res.get("dishes", []))
                        if found is not None:
                            target_dish = found
                            target_rest_name = rest["name"]
                            state.last_restaurant_id = rest["id"]
                            state.last_restaurant_name = rest["name"]
                            state.last_dishes = m_res.get("dishes", [])
                            state.last_mode = "dishes"
                            break

                if target_dish is None:
                    return respond(
                        f"I couldn't find '{dish_query}' matching your dietary and allergen settings. Could you tell me which restaurant you'd like to order from?",
                        needs_clarification=True,
                    )

                state.clear_confirmation()
                add_res = await run_tool(
                    "add_to_cart", {"dish_id": target_dish["id"], "quantity": qty}
                )
                if "error" in add_res:
                    return respond(f"I couldn't add {target_dish['name']}: {add_res['error']}")
                refreshed = await run_tool("view_cart", {})
                cart_view = refreshed if "error" not in refreshed else add_res
                state.last_dish_id = target_dish["id"]
                state.last_dish_name = target_dish["name"]
                loc = f" from {target_rest_name}" if target_rest_name else ""
                return respond(
                    f"Added {qty}x {target_dish['name']}{loc} to your cart. {_format_cart_summary(cart_view)}. Say 'preview' when you're ready to review and confirm."
                )

        # 9. Menu request (by ID, restaurant name, ordinal, or "open its menu")
        rest_match = re.search(r"\b(R\d{3})\b", text, re.IGNORECASE)
        matched_rest = self._match_restaurant_in_context(lower, state.last_restaurants)
        is_explicit_rest_or_menu = bool(
            re.search(r"\b(restaurant|restaurants|menu)\b", lower)
            or (matched_rest and str(matched_rest.get("name", "")).lower() in lower)
        )
        rid_to_open: Optional[str] = None
        if rest_match:
            rid_to_open = rest_match.group(1).upper()
        elif (
            matched_rest
            and not (parsed.wants_comparison or parsed.is_price_question)
            and (state.last_mode != "dishes" or is_explicit_rest_or_menu)
        ):
            rid_to_open = matched_rest["id"]
        elif "menu" in lower and state.last_restaurant_id:
            rid_to_open = state.last_restaurant_id
        elif "menu" in lower and state.last_restaurants:
            rid_to_open = state.last_restaurants[0]["id"]

        if rid_to_open:
            max_price = parsed.max_price or state.last_search_filters.get("max_price")
            menu_diet = parsed.diet or state.last_search_filters.get("diet")
            max_spice = (
                2 if any(k in lower for k in ("mild", "kam teekha", "not spicy")) else None
            )
            menu = await run_tool(
                "get_menu",
                {
                    "restaurant_id": rid_to_open,
                    "diet": menu_diet,
                    "max_spice": max_spice,
                    "max_price": max_price,
                },
            )
            if "error" in menu:
                return respond(f"I couldn't load that menu: {menu['error']}")

            rest_info = menu.get("restaurant", {})
            dishes = [
                d
                for d in menu.get("dishes", [])
                if _dish_is_safe_for_allergens(d, state.session_allergens)
            ]
            state.last_restaurant_id = rid_to_open
            state.last_restaurant_name = rest_info.get("name")
            state.last_dishes = dishes
            state.last_mode = "dishes"
            if dishes:
                state.last_dish_id = dishes[0]["id"]
                state.last_dish_name = dishes[0]["name"]

            if not dishes:
                return respond(
                    f"{rest_info.get('name', 'This restaurant')} has no dishes matching your current diet, allergen, or price filters. Would you like to check another restaurant?",
                    needs_clarification=True,
                )

            dish_list = ", ".join(
                f"{d['name']} ({_diet_label(d)}, ₹{d['price']})" for d in dishes[:5]
            )
            return respond(
                f"Here are dishes from {rest_info.get('name', 'the restaurant')}: {dish_list}. Which dish would you like to add to your cart?",
                needs_clarification=True,
            )

        # 9b. Context comparisons, ordinal selection, pagination & refinement
        if parsed.wants_more and (state.last_dishes or state.last_restaurants):
            if state.last_dishes:
                next_off = state.last_dish_offset + 4
                if next_off < len(state.last_dishes):
                    state.last_dish_offset = next_off
                    batch = state.last_dishes[next_off : next_off + 4]
                    summary = ", ".join(
                        f"{d['name']} at {d.get('restaurant_name', state.last_restaurant_name or 'the restaurant')} ({_diet_label(d)}, ₹{d['price']})"
                        for d in batch
                    )
                    return respond(
                        f"Here are more matching options: {summary}. Would you like to add one to your cart?",
                        needs_clarification=True,
                    )
            if state.last_restaurants and state.last_restaurant_index + 1 < len(
                state.last_restaurants
            ):
                state.last_restaurant_index += 1
                batch_r = state.last_restaurants[
                    state.last_restaurant_index : state.last_restaurant_index + 4
                ]
                summary_r = ", ".join(
                    f"{r['name']} ({r['cuisine']}, Restaurant rating: {r['rating']}★)"
                    for r in batch_r
                )
                return respond(
                    f"Here are more restaurant options: {summary_r}. Would you like to see a menu?",
                    needs_clarification=True,
                )
            return respond(
                "Those are all the matching options I found for your current filters.",
                needs_clarification=True,
            )

        if parsed.wants_comparison:
            if state.last_dishes and state.last_mode != "restaurants":
                pool = (
                    _pick_by_ordinals(state.last_dishes, parsed.ordinals)
                    if parsed.ordinals
                    else state.last_dishes[:4]
                )
                if not pool:
                    pool = state.last_dishes[:4]
                comp = "; ".join(
                    f"{d['name']} (₹{d['price']}, Dish rating: {d.get('rating', 'n/a')}★, {_diet_label(d)})"
                    for d in pool
                )
                return respond(f"Here is the dish comparison: {comp}.", needs_clarification=True)
            if state.last_restaurants:
                pool_r = (
                    _pick_by_ordinals(state.last_restaurants, parsed.ordinals)
                    if parsed.ordinals
                    else state.last_restaurants[:4]
                )
                if not pool_r:
                    pool_r = state.last_restaurants[:4]
                comp = "; ".join(
                    f"{r['name']} (Restaurant rating: {r['rating']}★, ~{r.get('estimated_eta_minutes', 'n/a')} min, {'₹' * max(1, int(r.get('price_band', 1)))})"
                    for r in pool_r
                )
                return respond(
                    f"Here is the restaurant comparison: {comp}.", needs_clarification=True
                )

        if parsed.is_rating_question:
            wants_restaurant_best = bool(
                re.search(r"\brestaurants?\b", lower)
            ) and not any(k in lower for k in ("dish", "dishes", "food"))
            if state.last_dishes and not wants_restaurant_best:
                safe_dishes = [
                    d
                    for d in state.last_dishes
                    if _dish_is_safe_for_allergens(d, state.session_allergens)
                ]
                if safe_dishes:
                    best = max(
                        safe_dishes,
                        key=lambda d: (float(d.get("rating", 0)), -float(d.get("price", 0))),
                    )
                    state.last_dish_id = best["id"]
                    state.last_dish_name = best["name"]
                    rname = (
                        best.get("restaurant_name")
                        or state.last_restaurant_name
                        or "the restaurant"
                    )
                    return respond(
                        f"The highest-rated dish is {best['name']} at {rname} (Dish rating: {best.get('rating', 'n/a')}★, ₹{best['price']}, {_diet_label(best)}). Would you like to add it?",
                        needs_clarification=True,
                    )
            if state.last_restaurants:
                best_r = max(
                    state.last_restaurants,
                    key=lambda r: (float(r.get("rating", 0)), -int(r.get("price_band", 4))),
                )
                state.last_restaurant_id = best_r["id"]
                state.last_restaurant_name = best_r["name"]
                return respond(
                    f"The highest-rated restaurant is {best_r['name']} (Restaurant rating: {best_r['rating']}★, {best_r['cuisine']}, ~{best_r.get('estimated_eta_minutes', 'n/a')} min). Would you like to see its menu?",
                    needs_clarification=True,
                )
            # No context yet: query open restaurants
            res = await run_tool("search_restaurants", {"open_only": True})
            rests = res.get("restaurants", []) if "error" not in res else []
            if rests:
                state.last_restaurants = rests
                state.last_mode = "restaurants"
                best_r = max(rests, key=lambda r: float(r.get("rating", 0)))
                state.last_restaurant_id = best_r["id"]
                state.last_restaurant_name = best_r["name"]
                return respond(
                    f"The highest-rated open restaurant is {best_r['name']} (Restaurant rating: {best_r['rating']}★, {best_r['cuisine']}, ~{best_r.get('estimated_eta_minutes', 'n/a')} min). Would you like to see its menu?",
                    needs_clarification=True,
                )

        if parsed.wants_faster and (state.last_restaurants or state.last_dishes):
            if state.last_restaurants:
                fastest_r = min(
                    state.last_restaurants,
                    key=lambda r: (
                        int(r.get("estimated_eta_minutes") or 999),
                        -float(r.get("rating", 0)),
                    ),
                )
                state.last_restaurant_id = fastest_r["id"]
                state.last_restaurant_name = fastest_r["name"]
                return respond(
                    f"The fastest-delivering restaurant is {fastest_r['name']} (~{fastest_r.get('estimated_eta_minutes', 'n/a')} min, Restaurant rating: {fastest_r['rating']}★). Would you like to see its menu?",
                    needs_clarification=True,
                )
            if state.last_dishes:
                fastest_d = min(
                    state.last_dishes,
                    key=lambda d: (
                        int(d.get("estimated_eta_minutes") or d.get("prep_minutes") or 999),
                        -float(d.get("rating", 0)),
                    ),
                )
                state.last_dish_id = fastest_d["id"]
                state.last_dish_name = fastest_d["name"]
                eta_val = fastest_d.get("estimated_eta_minutes") or fastest_d.get("prep_minutes")
                return respond(
                    f"The fastest option is {fastest_d['name']} (~{eta_val} min, ₹{fastest_d['price']}). Would you like to add it?",
                    needs_clarification=True,
                )

        if parsed.wants_alternate:
            if state.last_mode == "dishes" and state.last_dishes:
                next_idx = state.last_dish_offset + 1
                if next_idx < len(state.last_dishes):
                    state.last_dish_offset = next_idx
                    alt_d = state.last_dishes[next_idx]
                    state.last_dish_id = alt_d["id"]
                    state.last_dish_name = alt_d["name"]
                    rname = (
                        alt_d.get("restaurant_name")
                        or state.last_restaurant_name
                        or "the restaurant"
                    )
                    return respond(
                        f"Another dish option is {alt_d['name']} at {rname} (₹{alt_d['price']}, Dish rating: {alt_d.get('rating', 'n/a')}★, {_diet_label(alt_d)}). Would you like to add it?",
                        needs_clarification=True,
                    )
            if state.last_restaurants and state.last_restaurant_index + 1 < len(
                state.last_restaurants
            ):
                state.last_restaurant_index += 1
                alt = state.last_restaurants[state.last_restaurant_index]
                state.last_restaurant_id = alt["id"]
                state.last_restaurant_name = alt["name"]
                return respond(
                    f"Another option is {alt['name']} ({alt['cuisine']}, Restaurant rating: {alt['rating']}★, ~{alt['estimated_eta_minutes']} min). Would you like to see its menu?",
                    needs_clarification=True,
                )
            return respond(
                "What cuisine or budget would you like me to search instead?",
                needs_clarification=True,
            )

        if parsed.wants_cheaper:
            if state.last_dishes:
                safe_dishes = [
                    d
                    for d in state.last_dishes
                    if _dish_is_safe_for_allergens(d, state.session_allergens)
                ]
                if safe_dishes:
                    safe_dishes.sort(key=lambda d: float(d.get("price", 999999)))
                    cheapest = safe_dishes[0]
                    state.last_dish_id = cheapest["id"]
                    state.last_dish_name = cheapest["name"]
                    options_str = ", ".join(
                        f"{d['name']} (₹{d['price']}, {_diet_label(d)})" for d in safe_dishes[:3]
                    )
                    return respond(
                        f"Here are the cheaper options: {options_str}. Would you like to add {cheapest['name']} to your cart?",
                        needs_clarification=True,
                    )
            if state.last_restaurants:
                cheapest_rest = min(
                    state.last_restaurants,
                    key=lambda r: (int(r.get("price_band", 4)), -float(r.get("rating", 0))),
                )
                state.last_restaurant_id = cheapest_rest["id"]
                state.last_restaurant_name = cheapest_rest["name"]
                return respond(
                    f"The most budget-friendly restaurant in these results is {cheapest_rest['name']} ({cheapest_rest['cuisine']}, Restaurant rating: {cheapest_rest['rating']}★). Would you like to see its menu?",
                    needs_clarification=True,
                )

        # Standalone ordinal reference ("That one", "The second option")
        if parsed.ordinals and not parsed.dish_query and not parsed.cuisine:
            if state.last_dishes and state.last_mode != "restaurants":
                picked = _pick_by_ordinals(state.last_dishes, parsed.ordinals)
                if picked:
                    d = picked[0]
                    state.last_dish_id = d["id"]
                    state.last_dish_name = d["name"]
                    return respond(
                        f"You selected {d['name']} (₹{d['price']}, Dish rating: {d.get('rating', 'n/a')}★, {_diet_label(d)}). Would you like to add it to your cart?",
                        needs_clarification=True,
                    )

        # 10. Restaurant & Food Discovery + Follow-up Refinement (English, Hindi, Hinglish)
        is_refinement = (
            bool(state.last_search_filters)
            and parsed.cuisine is None
            and parsed.dish_query is None
            and any(
                x is not None
                for x in (parsed.max_price, parsed.max_eta, parsed.diet, parsed.min_spice)
            )
        )

        should_search = (
            _has_any_keyword(lower, FOOD_DISCOVERY_KEYWORDS)
            or parsed.cuisine is not None
            or parsed.dish_query is not None
            or parsed.external_food_term is not None
            or parsed.max_price is not None
            or parsed.affordable
            or parsed.min_spice is not None
            or parsed.max_eta is not None
            or parsed.diet is not None
            or is_refinement
            or llm_intent == "search"
        )

        if should_search:
            diet_rank = {"nonveg": 0, "eggetarian": 1, "veg": 2, "jain": 3}
            if is_refinement:
                prev = state.last_search_filters
                cuisine = prev.get("cuisine")
                q = prev.get("q")
                dish_kw = prev.get("dish_kw")
                prev_diet = prev.get("diet")
                if parsed.diet and prev_diet:
                    diet = (
                        parsed.diet
                        if diet_rank.get(parsed.diet, 0) >= diet_rank.get(prev_diet, 0)
                        else prev_diet
                    )
                else:
                    diet = parsed.diet if parsed.diet is not None else prev_diet
                prev_budget = prev.get("max_price")
                if parsed.max_price is not None and prev_budget is not None:
                    max_price = min(float(parsed.max_price), float(prev_budget))
                else:
                    max_price = parsed.max_price if parsed.max_price is not None else prev_budget
                max_eta = parsed.max_eta if parsed.max_eta is not None else prev.get("max_eta_minutes")
                min_spice = parsed.min_spice if parsed.min_spice is not None else prev.get("min_spice")
            else:
                cuisine = parsed.cuisine
                q = (
                    parsed.external_food_term
                    if (parsed.external_food_term and not self.dataset.dish_exists_in_dataset(parsed.external_food_term))
                    else None
                )
                diet = parsed.diet or state.session_diet
                dish_kw = parsed.dish_query
                max_price = parsed.max_price
                max_eta = parsed.max_eta
                min_spice = parsed.min_spice

            if parsed.diet:
                state.session_diet = parsed.diet

            effective_affordable = parsed.affordable and max_price is None
            search_max_price = 250.0 if effective_affordable else max_price

            state.last_search_filters = {
                "cuisine": cuisine,
                "q": q,
                "diet": diet,
                "dish_kw": dish_kw,
                "max_price": max_price,
                "max_eta_minutes": max_eta,
                "min_spice": min_spice,
            }

            res = await run_tool(
                "search_restaurants",
                {
                    "cuisine": cuisine,
                    "q": q,
                    "diet": diet,
                    "max_price": search_max_price,
                    "max_eta_minutes": max_eta,
                    "open_only": True,
                },
            )
            if "error" in res:
                return respond(f"I ran into an issue searching restaurants: {res['error']}")

            restaurants = res.get("restaurants", [])
            if (
                not restaurants
                and cuisine is not None
                and dish_kw is not None
                and self.dataset.dish_exists_in_dataset(dish_kw)
            ):
                # Dish exists in dataset under other cuisines (e.g. Biryani in North Indian)
                res = await run_tool(
                    "search_restaurants",
                    {
                        "diet": diet,
                        "max_price": search_max_price,
                        "max_eta_minutes": max_eta,
                        "open_only": True,
                    },
                )
                if "error" not in res:
                    restaurants = res.get("restaurants", [])

            if diet in ("veg", "jain") and cuisine != "Seafood":
                restaurants = [
                    r for r in restaurants if str(r.get("cuisine", "")).lower() != "seafood"
                ]

            state.last_restaurants = restaurants
            state.last_restaurant_index = 0
            state.last_mode = "restaurants"

            if not restaurants:
                missing_desc = _describe_missing_search(cuisine, q or dish_kw, diet, search_max_price)
                return respond(
                    f"Sorry, I couldn't find {missing_desc} right now. Would you like to see other options?",
                    needs_clarification=True,
                )

            if len(restaurants) == 1:
                r = restaurants[0]
                state.last_restaurant_id = r["id"]
                state.last_restaurant_name = r["name"]

            explicit_restaurants_query = bool(re.search(r"\brestaurants?\b", lower)) and not (
                (dish_kw is not None and cuisine is None)
                or bool(state.session_allergens)
                or min_spice is not None
            )

            # Inspect menus whenever dish/diet/spice/budget/affordable/allergen filters apply
            should_scan_menus = not explicit_restaurants_query and (
                diet is not None
                or dish_kw is not None
                or min_spice is not None
                or search_max_price is not None
                or bool(state.session_allergens)
            )

            if should_scan_menus:
                candidates_to_scan = (
                    _round_robin_by_cuisine(restaurants, limit=12)
                    if dish_kw is not None
                    else restaurants[:5]
                )
                raw_matches: list[tuple[str, dict[str, Any]]] = []
                for rest in candidates_to_scan:
                    menu_res = await run_tool(
                        "get_menu",
                        {
                            "restaurant_id": rest["id"],
                            "diet": diet,
                            "max_price": search_max_price,
                        },
                    )
                    if "error" in menu_res:
                        continue
                    for d in menu_res.get("dishes", []):
                        if not _dish_is_safe_for_allergens(d, state.session_allergens):
                            continue
                        if search_max_price is not None and float(d.get("price", 0)) > float(
                            search_max_price
                        ):
                            continue
                        if diet == "veg" and d.get("veg_type") != "veg":
                            continue
                        if diet == "jain" and (
                            d.get("veg_type") != "veg" or not d.get("jain_friendly")
                        ):
                            continue
                        if diet == "nonveg" and d.get("veg_type") != "nonveg":
                            continue
                        if dish_kw and dish_kw not in str(d.get("name", "")).lower():
                            if not (
                                cuisine
                                and cuisine.lower() == str(rest.get("cuisine", "")).lower()
                            ):
                                continue
                        if min_spice is not None and int(d.get("spice_level", 0)) < min_spice:
                            continue
                        raw_matches.append((rest["name"], d))

                if not raw_matches:
                    if diet == "nonveg":
                        return respond(
                            "Your saved profile is set to Vegetarian or Jain, so I can only show vegetarian/Jain dishes unless you update your profile.",
                            needs_clarification=True,
                        )
                    if state.session_allergens:
                        return respond(
                            f"Sorry, I couldn't find verified {', '.join(state.session_allergens)}-safe dishes matching your request.",
                            needs_clarification=True,
                        )
                    missing_desc = _describe_missing_search(
                        cuisine, q or dish_kw, diet, search_max_price
                    )
                    return respond(
                        f"I couldn't find an option matching all your requirements ({missing_desc}) in the available dataset.",
                        needs_clarification=True,
                    )

                def _rank_key(item: tuple[str, dict[str, Any]]) -> tuple[int, float, float]:
                    _, d = item
                    name_l = str(d.get("name", "")).lower()
                    is_salad = 1 if (dish_kw and "salad" in name_l and dish_kw != "salad") else 0
                    if effective_affordable:
                        return (is_salad, float(d.get("price", 0)), -float(d.get("rating", 0)))
                    return (is_salad, -float(d.get("rating", 0)), float(d.get("price", 0)))

                raw_matches.sort(key=_rank_key)

                matched_dishes: list[tuple[str, dict[str, Any]]] = []
                seen_rest_dish: set[tuple[str, str]] = set()
                seen_base_names: set[str] = set()
                for rname, d in raw_matches:
                    base = _base_dish_name(str(d.get("name", "")))
                    rd_key = (str(d.get("restaurant_id", "")), base)
                    if rd_key in seen_rest_dish:
                        continue
                    if base in seen_base_names and len(raw_matches) > 4:
                        continue
                    seen_rest_dish.add(rd_key)
                    seen_base_names.add(base)
                    matched_dishes.append((rname, {**d, "restaurant_name": rname}))
                    if len(matched_dishes) >= 12:
                        break

                if not matched_dishes:
                    matched_dishes = [
                        (rname, {**d, "restaurant_name": rname}) for rname, d in raw_matches[:4]
                    ]

                state.last_dishes = [d for _, d in matched_dishes]
                state.last_dish_offset = 0
                state.last_dish_id = matched_dishes[0][1]["id"]
                state.last_dish_name = matched_dishes[0][1]["name"]
                state.last_restaurant_id = matched_dishes[0][1]["restaurant_id"]
                state.last_restaurant_name = matched_dishes[0][0]
                state.last_mode = "dishes"

                dish_summary = ", ".join(
                    f"{d['name']} at {rname} ({_diet_label(d)}, ₹{d['price']})"
                    for rname, d in matched_dishes[:4]
                )
                allergen_note = (
                    f" ({', '.join(state.session_allergens)}-free per declared allergens)"
                    if state.session_allergens
                    else ""
                )
                return respond(
                    f"Here are matching options{allergen_note}: {dish_summary}. Would you like to add any of these or explore a restaurant's full menu?",
                    needs_clarification=True,
                )

            count = len(restaurants)
            noun = "restaurant" if count == 1 else "restaurants"
            return respond(
                f"I found {count} {noun} matching your request. Would you like to explore their menus?",
                needs_clarification=True,
            )

        # 11. Ambiguous fallback -> ask one short clarifying question
        return respond(
            "What kind of food or cuisine are you in the mood for today (and do you have a budget in mind)?",
            needs_clarification=True,
        )

    @staticmethod
    def _match_restaurant_in_context(
        lower: str, restaurants: list[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        if not restaurants:
            return None
        for r in restaurants:
            name = str(r.get("name", "")).lower()
            if name and name in lower:
                return r
        if any(k in lower for k in ("first", "1st", "pehle", "pehla")):
            return restaurants[0]
        if len(restaurants) > 1 and any(k in lower for k in ("second", "2nd", "doosra", "dusra")):
            return restaurants[1]
        if len(restaurants) > 2 and any(k in lower for k in ("third", "3rd", "teesra")):
            return restaurants[2]
        return None

    @staticmethod
    def _match_dish_in_context(
        lower: str, dishes: list[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        if not dishes:
            return None
        matches = [d for d in dishes if str(d.get("name", "")).lower() in lower]
        if len(matches) == 1:
            return matches[0]
        words = [
            w
            for w in re.findall(r"[a-z]+", lower)
            if w
            not in {"add", "order", "please", "want", "give", "me", "two", "one", "ek", "do"}
        ]
        if words:
            partial = [
                d
                for d in dishes
                if any(w in str(d.get("name", "")).lower() for w in words if len(w) >= 3)
            ]
            if len(partial) == 1:
                return partial[0]
        return None

    @staticmethod
    def _match_dish_by_query(
        query: str, dishes: list[dict[str, Any]]
    ) -> Optional[dict[str, Any]]:
        """Match a dish by exact name, substring, or all-words match without inventing."""
        q = query.strip().lower()
        if not q or not dishes:
            return None
        for d in dishes:
            if str(d.get("name", "")).lower() == q:
                return d
        sub = [d for d in dishes if q in str(d.get("name", "")).lower()]
        if sub:
            sub.sort(key=lambda d: len(str(d.get("name", ""))))
            return sub[0]
        q_words = [w for w in re.findall(r"[a-z]+", q) if len(w) >= 2]
        if q_words:
            word_matches = [
                d
                for d in dishes
                if all(w in str(d.get("name", "")).lower() for w in q_words)
            ]
            if word_matches:
                word_matches.sort(key=lambda d: len(str(d.get("name", ""))))
                return word_matches[0]
        return None
