"""LLM provider abstraction supporting local Ollama, Gemini, Groq, OpenRouter, and deterministic fallback."""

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
  "intent": "greeting|off_topic|missing_field_question|allergen_question|price_question|rating_question|compare|follow_up_filter|select_option|swap_dish|view_menu|add_to_cart|view_cart|preview_order|track_order|cancel_order|search|clarify",
  "dish_query": string or null,
  "restaurant_query": string or null,
  "cuisine": "Biryani|North Indian|South Indian|Chinese|Desserts|Healthy|Seafood|Street Food" or null,
  "diet": "veg|jain|eggetarian|nonveg" or null,
  "max_price": number or null,
  "affordable": boolean,
  "min_spice": integer 1-5 or null,
  "max_spice": integer 1-5 or null,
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
    """Multi-provider LLM abstraction (Ollama, Gemini, Groq, OpenRouter) with honest deterministic fallback."""

    def __init__(self) -> None:
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        self.model = os.getenv("OLLAMA_MODEL", "").strip()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()
        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip()
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        self.openrouter_model = os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.1-8b-instruct:free").strip()

    async def status(self) -> dict[str, Any]:
        """Inspect whether a cloud API key or local Ollama model is available."""
        if self.gemini_api_key:
            return {
                "available": True,
                "provider": "gemini",
                "model": self.gemini_model,
                "installed_models": [],
                "mode": "gemini",
            }
        if self.groq_api_key:
            return {
                "available": True,
                "provider": "groq",
                "model": self.groq_model,
                "installed_models": [],
                "mode": "groq",
            }
        if self.openrouter_api_key:
            return {
                "available": True,
                "provider": "openrouter",
                "model": self.openrouter_model,
                "installed_models": [],
                "mode": "openrouter",
            }

        configured = self.model if (self.model and self.model != "your-local-ollama-model") else None
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                r = await client.get(f"{self.base_url}/api/tags")
                if r.status_code != 200:
                    return {
                        "available": False,
                        "provider": "none",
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
                    "provider": "ollama" if chosen else "none",
                    "model": chosen,
                    "installed_models": installed,
                    "mode": "ollama" if chosen else "deterministic_fallback",
                }
        except Exception:
            return {
                "available": False,
                "provider": "none",
                "model": configured,
                "installed_models": [],
                "mode": "deterministic_fallback",
            }

    async def is_available(self) -> bool:
        st = await self.status()
        return bool(st["available"])

    async def _chat_completion(
        self,
        system_prompt: str,
        user_content: str,
        history: Optional[list[dict[str, str]]] = None,
        json_mode: bool = False,
        temperature: float = 0.1,
    ) -> Optional[str]:
        st = await self.status()
        if not st["available"] or not st["model"]:
            return None

        provider = st["provider"]
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                if provider == "gemini":
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{st['model']}:generateContent?key={self.gemini_api_key}"
                    payload: dict[str, Any] = {
                        "systemInstruction": {"parts": [{"text": system_prompt}]},
                        "contents": [{"role": "user", "parts": [{"text": user_content}]}],
                        "generationConfig": {"temperature": temperature},
                    }
                    if json_mode:
                        payload["generationConfig"]["responseMimeType"] = "application/json"
                    resp = await client.post(url, json=payload)
                    if resp.status_code != 200:
                        return None
                    cands = resp.json().get("candidates", [])
                    if not cands:
                        return None
                    return str(cands[0]["content"]["parts"][0]["text"]).strip()

                if provider in ("groq", "openrouter"):
                    url = (
                        "https://api.groq.com/openai/v1/chat/completions"
                        if provider == "groq"
                        else "https://openrouter.ai/api/v1/chat/completions"
                    )
                    key = self.groq_api_key if provider == "groq" else self.openrouter_api_key
                    msgs = [{"role": "system", "content": system_prompt}]
                    if history:
                        msgs.extend(history[-4:])
                    msgs.append({"role": "user", "content": user_content})
                    body: dict[str, Any] = {
                        "model": st["model"],
                        "messages": msgs,
                        "temperature": temperature,
                    }
                    if json_mode:
                        body["response_format"] = {"type": "json_object"}
                    resp = await client.post(
                        url,
                        headers={"Authorization": f"Bearer {key}"},
                        json=body,
                    )
                    if resp.status_code != 200:
                        return None
                    return str(resp.json()["choices"][0]["message"]["content"]).strip()

                # Local Ollama
                msgs = [{"role": "system", "content": system_prompt}]
                if history:
                    msgs.extend(history[-4:])
                msgs.append({"role": "user", "content": user_content})
                body = {
                    "model": st["model"],
                    "messages": msgs,
                    "stream": False,
                    "options": {"temperature": temperature},
                }
                if json_mode:
                    body["format"] = "json"
                resp = await client.post(f"{self.base_url}/api/chat", json=body)
                if resp.status_code != 200:
                    return None
                return str(resp.json().get("message", {}).get("content", "")).strip()
        except Exception:
            return None

    async def parse_intent_json(
        self,
        message: str,
        history: list[dict[str, str]],
        context_summary: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """Use the active LLM provider to extract structured intent & constraints."""
        user_payload = {
            "message": message,
            "recent_turns": history[-6:] if history else [],
            "context": context_summary,
        }
        content = await self._chat_completion(
            _INTENT_SYSTEM_PROMPT,
            json.dumps(user_payload, ensure_ascii=False),
            json_mode=True,
            temperature=0.1,
        )
        if not content:
            return None
        try:
            parsed = json.loads(content)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    async def answer_general_question(
        self, message: str, history: list[dict[str, str]]
    ) -> Optional[str]:
        """Answer general non-ordering questions naturally using the active LLM when available."""
        system_msg = (
            "You are Twiggy Genie, a helpful AI food-ordering assistant. "
            "The user asked a general question unrelated to ordering food. "
            "Answer concisely, accurately, and naturally in the user's language (English/Hindi/Hinglish). "
            "Do NOT invent any restaurants, menus, prices, ingredients, nutrition, or availability. "
            "End with a short, friendly note that you can also help with food recommendations."
        )
        return await self._chat_completion(
            system_msg,
            message,
            history=history,
            json_mode=False,
            temperature=0.3,
        )
