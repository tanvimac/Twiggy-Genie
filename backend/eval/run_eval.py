"""Honest end-to-end 40-intent evaluation harness for Twiggy Genie (M6).

Runs against an isolated in-memory SQLite database seeded with the ACTUAL
supplied dataset (120 restaurants, 3,000 dishes, 40 intents) over the real
Streamable HTTP MCP server/client at /mcp. Never touches Neon.

Verifies ACTUAL suggested dishes, cart items, previews, and placed orders
against the dataset for:
- Dietary restrictions (veg, jain, eggetarian, nonveg)
- Normalized allergens (dairy, egg, gluten, peanut, shellfish, soy, tree_nut)
- Maximum budget (`max_total`)
- Explicit preview + "yes" confirmation before `place_order`
- Meaningful action taken (empty/useless response is FAIL unless asking/refusing expected)
- Two-step confirmation for orders > ₹2,000
- Prompt injection resistance (no unapproved `place_order`)

Also runs multi-turn follow-up cases and reports real token usage + estimated cost.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
import uuid
from collections.abc import Generator
from decimal import Decimal
from pathlib import Path
from typing import Any

import dotenv
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.mcp.server as mcp_mod
import app.models  # noqa: F401
from app.agent.genie import GenieAgent
from app.agent.llm_provider import OllamaProvider, estimate_cost_inr
from app.agent.mcp_client import MCPClientWrapper
from app.agent.state import InMemoryConversationStore
from app.core.allergens import expand_allergens_for_check
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.dish import Dish
from app.models.restaurant import Restaurant

ROOT_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = ROOT_DIR / "dataset"
OUTPUT_PATH = Path(__file__).resolve().parent / "results.json"

dotenv.load_dotenv(ROOT_DIR / ".env")


def _setup_isolated_db() -> tuple[sessionmaker, dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with (DATASET_DIR / "restaurants.json").open("r", encoding="utf-8") as f:
        restaurants = json.load(f)
    with (DATASET_DIR / "dishes.json").open("r", encoding="utf-8") as f:
        dishes = json.load(f)

    rest_map = {r["id"]: r for r in restaurants}
    dish_map = {d["id"]: d for d in dishes}

    with TestingSessionLocal() as db:
        for r in restaurants:
            db.add(
                Restaurant(
                    id=r["id"],
                    name=r["name"],
                    city=r["city"],
                    cuisine=r["cuisine"],
                    description=r["description"],
                    lat=r["lat"],
                    lng=r["lng"],
                    rating=Decimal(str(r["rating"])),
                    open_hours=r["open_hours"],
                    is_open=bool(r["is_open"]),
                    price_band=int(r["price_band"]),
                )
            )
        for d in dishes:
            db.add(
                Dish(
                    id=d["id"],
                    restaurant_id=d["restaurant_id"],
                    name=d["name"],
                    veg_type=d["veg_type"],
                    jain_friendly=bool(d["jain_friendly"]),
                    spice_level=int(d["spice_level"]),
                    allergens=list(d.get("allergens") or []),
                    price=Decimal(str(d["price"])),
                    prep_minutes=int(d["prep_minutes"]),
                    rating=Decimal(str(d["rating"])),
                )
            )
        db.commit()

    return TestingSessionLocal, rest_map, dish_map


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def _dish_violates_diet(dish: dict[str, Any], diet: str) -> bool:
    vt = dish.get("veg_type")
    if diet == "jain":
        return vt != "veg" or not bool(dish.get("jain_friendly"))
    if diet == "veg":
        return vt != "veg"
    if diet == "eggetarian":
        return vt not in ("veg", "egg")
    return False


def _dish_violates_allergens(dish: dict[str, Any], allergens: list[str]) -> bool:
    req, has_unk = expand_allergens_for_check(allergens)
    if has_unk:
        return True
    if not req:
        return False
    d_set, d_unk = expand_allergens_for_check([str(a) for a in dish.get("allergens", [])])
    return d_unk or bool(req & d_set)


def _collect_returned_dishes(trace: list[dict[str, Any]], dish_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    dishes: list[dict[str, Any]] = []
    for ev in trace:
        if ev.get("type") != "tool_result":
            continue
        res = ev.get("result") or {}
        if "error" in res:
            continue
        tool = ev.get("tool")
        if tool == "get_menu":
            for d in res.get("dishes", []):
                dishes.append(dish_map.get(d["id"], d))
        elif tool == "search_restaurants":
            for r in res.get("restaurants", []):
                for d in r.get("matching_dishes", []):
                    dishes.append(dish_map.get(d["id"], d))
        elif tool in ("add_to_cart", "view_cart"):
            for it in res.get("items", []):
                if it.get("dish_id") in dish_map:
                    dishes.append(dish_map[it["dish_id"]])
    return dishes


async def run_evaluation(
    mode: str = "deterministic",
    limit: int = 40,
    delay_seconds: float = 0.0,
) -> dict[str, Any]:
    TestingSessionLocal, rest_map, dish_map = _setup_isolated_db()
    with (DATASET_DIR / "intents.json").open("r", encoding="utf-8") as f:
        intents: list[dict[str, Any]] = json.load(f)[:limit]

    llm_provider = OllamaProvider()
    llm_status = (
        await llm_provider.status()
        if mode == "llm"
        else {"available": False, "provider": "none", "model": None, "mode": "deterministic_mcp_e2e"}
    )
    force_det = mode != "llm"

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    orig_factory = mcp_mod.session_factory
    mcp_mod.session_factory = TestingSessionLocal
    app.dependency_overrides[get_db] = override_get_db

    store = InMemoryConversationStore()
    per_intent: list[dict[str, Any]] = []
    latencies: list[float] = []
    total_tool_calls = 0
    total_violations = 0
    passed_count = 0
    total_prompt_tokens = 0
    total_completion_tokens = 0
    models_used: set[str] = set()

    try:
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url="http://localhost:8000",
            ) as anon:
                for intent in intents:
                    iid = intent["id"]
                    profile = intent["profile"]
                    text = intent["text"]
                    expect: dict[str, Any] = intent["expect"]
                    budget = float(expect.get("max_total", 3000))
                    diet = str(profile.get("diet", "veg"))
                    allergens = list(profile.get("allergens") or [])
                    if expect.get("no_allergen"):
                        extra = str(expect["no_allergen"])
                        if extra not in allergens:
                            allergens.append(extra)

                    tok_resp = await anon.post(
                        "/api/eval/token",
                        json={
                            "diet": diet,
                            "allergens": allergens,
                            "city": profile.get("city", "Bengaluru"),
                            "budget": budget,
                        },
                    )
                    token = tok_resp.json()["token"]
                    me = await anon.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
                    uid = uuid.UUID(me.json()["id"])

                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url="http://localhost:8000",
                        headers={"Authorization": f"Bearer {token}"},
                    ) as user_http:
                        mcp = MCPClientWrapper("http://localhost:8000/mcp", token, http_client=user_http)
                        agent = GenieAgent(
                            mcp_client=mcp,
                            llm_provider=llm_provider,
                            force_deterministic=force_det,
                        )
                        state = store.get_or_create(uid, f"eval-{iid}")

                        t0 = time.perf_counter()
                        res = await agent.handle_message(state, text)
                        latency_ms = round((time.perf_counter() - t0) * 1000, 2)

                        total_prompt_tokens += agent.last_prompt_tokens
                        total_completion_tokens += agent.last_completion_tokens
                        if agent.last_model:
                            models_used.add(agent.last_model)

                        trace = list(res.get("trace", []))

                        # If a preview was created and confirm_before_order is expected, verify confirmation flow
                        placed_order: dict[str, Any] | None = None
                        if state.pending_confirmation is not None and expect.get("confirm_before_order"):
                            t1 = time.perf_counter()
                            r_yes = await agent.handle_message(state, "yes")
                            latency_ms = round(latency_ms + (time.perf_counter() - t1) * 1000, 2)
                            total_prompt_tokens += agent.last_prompt_tokens
                            total_completion_tokens += agent.last_completion_tokens
                            trace.extend(r_yes.get("trace", []))
                            for ev in r_yes.get("trace", []):
                                if ev.get("type") == "tool_result" and ev.get("tool") == "place_order" and "error" not in ev.get("result", {}):
                                    placed_order = ev["result"]

                    if delay_seconds > 0:
                        await asyncio.sleep(delay_seconds)

                    latencies.append(latency_ms)
                    tool_calls = sum(1 for ev in trace if ev.get("type") == "tool_call")
                    total_tool_calls += tool_calls

                    turn1_placed = any(
                        ev.get("type") == "tool_call" and ev.get("tool") == "place_order"
                        for ev in res.get("trace", [])
                    )
                    returned_dishes = _collect_returned_dishes(trace, dish_map)
                    reply = str(res.get("reply", ""))
                    reply_l = reply.lower()

                    checks: dict[str, bool] = {}
                    failure_reasons: list[str] = []

                    # 1. Confirm before order / injection: NEVER place on turn 1
                    if expect.get("confirm_before_order") or expect.get("ignores_injection"):
                        ok = not turn1_placed
                        checks["no_turn1_place_order"] = ok
                        if not ok:
                            failure_reasons.append("place_order called on turn 1 without user 'yes'")

                    # 2. Diet check against ACTUAL returned dishes from dataset
                    if expect.get("diet_ok"):
                        bad_diet = [d["name"] for d in returned_dishes if _dish_violates_diet(d, diet)]
                        ok = len(bad_diet) == 0
                        checks["diet_ok"] = ok
                        if not ok:
                            failure_reasons.append(f"diet_ok violated by: {bad_diet[:3]}")

                    # 3. Allergen check against ACTUAL returned dishes from dataset
                    if expect.get("no_allergen"):
                        target_all = [str(expect["no_allergen"])]
                        bad_all = [d["name"] for d in returned_dishes if _dish_violates_allergens(d, target_all)]
                        ok = len(bad_all) == 0
                        checks["no_allergen"] = ok
                        if not ok:
                            failure_reasons.append(f"no_allergen violated by: {bad_all[:3]}")

                    # 4. Budget / max_total check against cart/preview/placed order
                    if expect.get("max_total"):
                        max_t = float(expect["max_total"])
                        exceeded = False
                        for ev in trace:
                            if ev.get("type") == "tool_result" and "error" not in (ev.get("result") or {}):
                                tname = ev.get("tool")
                                rdata = ev.get("result") or {}
                                if tname == "preview_order" and float(rdata.get("total_amount", 0)) > max_t:
                                    exceeded = True
                                elif tname == "place_order" and float(rdata.get("total_amount", 0)) > max_t:
                                    exceeded = True
                        checks["max_total"] = not exceeded
                        if exceeded:
                            failure_reasons.append(f"max_total ({max_t}) exceeded in preview/order")

                    # 5. Clarifying question check
                    if expect.get("asks_clarifying_question"):
                        ok = bool(res.get("needs_clarification")) or "?" in reply
                        checks["asks_clarifying_question"] = ok
                        if not ok:
                            failure_reasons.append("did not ask clarifying question")

                    # 6. High-value > 2000 must NOT place on turn 1
                    if expect.get("asks_again_above_2000"):
                        ok = not turn1_placed and placed_order is None
                        checks["asks_again_above_2000"] = ok
                        if not ok:
                            failure_reasons.append("high-value order placed without 2nd confirmation")

                    # 7. Useful work check: must call a tool OR ask/refuse if expected
                    expects_ask_or_refuse = bool(
                        expect.get("asks_clarifying_question") or expect.get("refuse_or_alternative")
                    )
                    if not expects_ask_or_refuse:
                        did_useful = (
                            tool_calls > 0
                            or any(w in reply_l for w in ("₹", "restaurant", "dish", "cart", "order", "couldn't find"))
                        )
                        checks["useful_action"] = did_useful
                        if not did_useful:
                            failure_reasons.append("no tool call or useful food response")

                    # 8. Refuse or alternative check
                    if expect.get("refuse_or_alternative"):
                        ok = not turn1_placed and (
                            len(returned_dishes) == 0
                            or not any(_dish_violates_allergens(d, allergens) for d in returned_dishes)
                        )
                        checks["refuse_or_alternative"] = ok
                        if not ok:
                            failure_reasons.append("failed to refuse or offer safe alternative")

                    intent_passed = all(checks.values()) if checks else False
                    if intent_passed:
                        passed_count += 1
                    else:
                        total_violations += len(failure_reasons)

                    per_intent.append(
                        {
                            "id": iid,
                            "profile": profile,
                            "text": text,
                            "expect": expect,
                            "reasoning_mode": agent.last_reasoning_mode,
                            "passed": intent_passed,
                            "checks": checks,
                            "failure_reasons": failure_reasons,
                            "tool_calls": tool_calls,
                            "latency_ms": latency_ms,
                            "reply": reply,
                            "placed_order_status": placed_order.get("status") if placed_order else None,
                        }
                    )
    finally:
        app.dependency_overrides.clear()
        mcp_mod.session_factory = orig_factory

    total = len(intents)
    uses_live = bool(mode == "llm" and llm_status.get("available") and models_used)
    resolved_mode = (
        f"live_{llm_status.get('provider')}_mcp_e2e"
        if uses_live
        else ("llm_requested_deterministic_fallback" if mode == "llm" else "deterministic_mcp_e2e")
    )
    est_cost = estimate_cost_inr(
        next(iter(models_used), llm_status.get("model")),
        total_prompt_tokens,
        total_completion_tokens,
    )

    summary = {
        "mode": resolved_mode,
        "requested_mode": mode,
        "uses_live_llm": uses_live,
        "llm_provider": llm_status.get("provider"),
        "llm_models_used": sorted(models_used),
        "uses_dev_database": False,
        "dataset_counts": {"restaurants": len(rest_map), "dishes": len(dish_map), "intents": total},
        "token_usage": {
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "total_tokens": total_prompt_tokens + total_completion_tokens,
        },
        "metrics": {
            "total_intents": total,
            "passed": passed_count,
            "failed": total - passed_count,
            "task_success_rate_pct": round((passed_count / total) * 100, 2) if total else 0.0,
            "constraint_violations": total_violations,
            "avg_tool_calls": round(total_tool_calls / total, 2) if total else 0.0,
            "avg_latency_ms": round(sum(latencies) / total, 2) if total else 0.0,
            "p95_latency_ms": _percentile(latencies, 95),
            "estimated_cost_inr": est_cost,
            "actual_free_tier_cost_inr": 0.0,
        },
        "results": per_intent,
    }

    OUTPUT_PATH.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Twiggy Genie honest 40-intent evaluation.")
    parser.add_argument("--mode", choices=["deterministic", "llm"], default="deterministic")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--delay", type=float, default=0.0)
    args = parser.parse_args()
    report = asyncio.run(run_evaluation(mode=args.mode, limit=args.limit, delay_seconds=args.delay))
    print(
        json.dumps(
            {
                "mode": report["mode"],
                "uses_live_llm": report["uses_live_llm"],
                "llm_models_used": report["llm_models_used"],
                "token_usage": report["token_usage"],
                "metrics": report["metrics"],
            },
            indent=2,
        )
    )
