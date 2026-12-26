"""LLM provider abstraction with live Ollama /api/chat integration and honest fallback."""

from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

import httpx

AFFIRMATIVE_WORDS = {
    "yes",
    "y",
    "confirm",
    "confirmed",
    "proceed",
    "ok",
    "okay",
    "place order",
    "yes place order",
    "yes confirm",
    "confirm and place order",
    "haan",
    "ha",
    "han",
    "hanji",
    "kar do",
    "theek hai",
    "chalo",
}
NEGATIVE_WORDS = {
    "no",
    "n",
    "cancel",
    "stop",
    "nevermind",
    "never mind",
    "nahi",
    "na",
    "mat karo",
    "ruko",
}


def is_explicit_affirmative(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.strip().lower())
    return cleaned in AFFIRMATIVE_WORDS


def is_explicit_negative(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.strip().lower())
    return cleaned in NEGATIVE_WORDS


_INTENT_SYSTEM_PROMPT = """You are the intent-and-constraint parser for Twiggy Genie, a food ordering assistant.
Understand English, Hindi, and Hinglish user messages (including typos and informal phrasing) and output ONLY valid JSON with these keys:
{
  "intent": "greeting|off_topic|missing_field_question|allergen_question|price_question|rating_question|compare|follow_up_filter|select_option|view_menu|add_to_cart|view_cart|preview_order|track_order|cancel_order|search|clarify",
  "dish_query": string or null,
  "restaurant_query": string or null,
  "cuisine": "Biryani|North Indian|South Indian|Chinese|Desserts|Healthy|Seafood|Street Food" or null,
  "diet": "veg|jain|eggetarian|nonveg" or null,
  "max_price": number or null,
  "affordable": boolean,
  "min_spice": integer 1-5 or null,
  "max_eta": integer or null,
  "sort_by": "rating|price_asc|eta" or null,
  "allergens_mentioned": list of strings,
  "ordinal_indices": list of 0-based integers (e.g. [0, 2] for "first and third"),
  "quantity": integer or null
}
Rules:
- Never invent dishes, restaurants, prices, or IDs.
- If the user asks about ingredients, calories, nutrition, halal, or phone number, set intent="missing_field_question".
- Output JSON only."""


class OllamaProvider:
    """Optional local Ollama provider; falls back cleanly to deterministic NLU when unavailable."""

    def __init__(self) -> None:
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        self.model = os.getenv("OLLAMA_MODEL", "").strip()

    async def status(self) -> dict[str, Any]:
        """Inspect whether Ollama is reachable and which local models are installed."""
        configured = self.model if (self.model and self.model != "your-local-ollama-model") else None
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                if r.status_code != 200:
                    return {
                        "available": False,
                        "model": configured,
                        "installed_models": [],
                        "mode": "deterministic_fallback",
                    }
                data = r.json()
                installed = [
                    str(m.get("name", ""))
                    for m in data.get("models", [])
                    if m.get("name")
                ]
                chosen = configured if (configured and configured in installed) else (installed[0] if installed else None)
                return {
                    "available": bool(chosen),
                    "model": chosen,
                    "installed_models": installed,
                    "mode": "ollama" if chosen else "deterministic_fallback",
                }
        except Exception:
            return {
                "available": False,
                "model": configured,
                "installed_models": [],
                "mode": "deterministic_fallback",
            }

    async def is_available(self) -> bool:
        st = await self.status()
        return bool(st["available"])

    async def parse_intent_json(
        self,
        message: str,
        history: list[dict[str, str]],
        context_summary: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """Use a local Ollama model to extract structured intent & constraints when available."""
        st = await self.status()
        if not st["available"] or not st["model"]:
            return None

        recent_turns = history[-6:] if history else []
        user_payload = {
            "message": message,
            "recent_turns": recent_turns,
            "context": context_summary,
        }
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": st["model"],
                        "messages": [
                            {"role": "system", "content": _INTENT_SYSTEM_PROMPT},
                            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
                        ],
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0.1},
                    },
                )
                if resp.status_code != 200:
                    return None
                content = resp.json().get("message", {}).get("content", "")
                parsed = json.loads(content)
                return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    async def answer_general_question(
        self, message: str, history: list[dict[str, str]]
    ) -> Optional[str]:
        """Answer general non-ordering questions naturally using local Ollama when running."""
        st = await self.status()
        if not st["available"] or not st["model"]:
            return None
        system_msg = (
            "You are Twiggy Genie, a helpful AI food-ordering assistant. "
            "The user asked a general question unrelated to ordering food. "
            "Answer concisely, accurately, and naturally in the user's language (English/Hindi/Hinglish). "
            "Do NOT invent any restaurants, menus, prices, ingredients, nutrition, or availability. "
            "End with a short, friendly note that you can also help with food recommendations."
        )
        msgs = [{"role": "system", "content": system_msg}]
        if history:
            msgs.extend(history[-4:])
        msgs.append({"role": "user", "content": message})
        try:
            async with httpx.AsyncClient(timeout=12.0) as client:
                resp = await client.post(
                    f"{self.base_url}/api/chat",
                    json={
                        "model": st["model"],
                        "messages": msgs,
                        "stream": False,
                        "options": {"temperature": 0.3},
                    },
                )
                if resp.status_code != 200:
                    return None
                text = str(resp.json().get("message", {}).get("content", "")).strip()
                return text or None
        except Exception:
            return None

