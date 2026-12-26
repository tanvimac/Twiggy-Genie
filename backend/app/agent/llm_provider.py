"""Multi-provider native tool-calling LLM client (Gemini, Groq, OpenRouter, Ollama) with honest fallback."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

logger = logging.getLogger(__name__)

# Current free-tier defaults (gemini-2.0-flash and Groq llama-3.1-8b-instant are shut down)
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_GROQ_MODEL = "openai/gpt-oss-20b"
DEFAULT_OPENROUTER_MODEL = "openai/gpt-oss-20b:free"

# Approximate list prices in USD/INR per 1M tokens for reporting (free tiers are ₹0.00 actual cost)
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gemini-3-flash-preview": (0.30, 2.50),
    "gemini-3.5-flash": (0.30, 2.50),
    "gemini-3.5-flash-lite": (0.10, 0.40),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
    "openai/gpt-oss-20b": (0.10, 0.50),
    "openai/gpt-oss-120b": (0.15, 0.60),
    "llama-3.3-70b-versatile": (0.59, 0.79),
}
USD_TO_INR = 85.0

AFFIRMATIVE_WORDS = {
    "yes",
    "y",
    "yep",
    "yeah",
    "yup",
    "sure",
    "confirm",
    "confirmed",
    "proceed",
    "ok",
    "okay",
    "place order",
    "yes place order",
    "yes confirm",
    "confirm and place order",
    "go ahead",
    "haan",
    "ha",
    "han",
    "hanji",
    "kar do",
    "kardo",
    "theek hai",
    "thik hai",
    "chalo",
    "done",
}
NEGATIVE_WORDS = {
    "no",
    "n",
    "nope",
    "cancel",
    "stop",
    "nevermind",
    "never mind",
    "nahi",
    "nahin",
    "na",
    "mat karo",
    "ruko",
    "dont",
    "don't",
}


def is_explicit_affirmative(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.strip().lower())
    return cleaned in AFFIRMATIVE_WORDS


def is_explicit_negative(text: str) -> bool:
    cleaned = re.sub(r"[^\w\s]", "", text.strip().lower())
    return cleaned in NEGATIVE_WORDS


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMToolResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: Optional[str] = None
    provider: str = "none"
    raw_content: Any = None


def estimate_cost_inr(model: str | None, prompt_tokens: int, completion_tokens: int) -> float:
    """Estimate commercial API cost in INR from real token usage (free tier actual cost is 0)."""
    if not model or (prompt_tokens == 0 and completion_tokens == 0):
        return 0.0
    in_price, out_price = MODEL_PRICING_USD_PER_1M.get(model, (0.30, 1.00))
    usd = (prompt_tokens / 1_000_000) * in_price + (completion_tokens / 1_000_000) * out_price
    return round(usd * USD_TO_INR, 6)


def _to_gemini_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Convert a JSON Schema dict into a Gemini-compatible parameter schema."""
    out: dict[str, Any] = {}
    t = schema.get("type", "object")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        t = non_null[0] if non_null else "string"
        out["nullable"] = True
    out["type"] = str(t).upper()
    if "description" in schema:
        out["description"] = str(schema["description"])
    if "enum" in schema:
        out["enum"] = list(schema["enum"])
    if "properties" in schema and isinstance(schema["properties"], dict):
        out["properties"] = {
            k: _to_gemini_schema(v) for k, v in schema["properties"].items()
        }
    if "required" in schema and isinstance(schema["required"], list):
        out["required"] = list(schema["required"])
    if "items" in schema and isinstance(schema["items"], dict):
        out["items"] = _to_gemini_schema(schema["items"])
    return out


class OllamaProvider:
    """Unified multi-provider LLM client (Gemini, Groq, OpenRouter, Ollama) with tool calling."""

    def __init__(self) -> None:
        self.preferred_provider = os.getenv("LLM_PROVIDER", "").strip().lower()
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
        self.ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.gemini_model = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.groq_model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
        self.openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
        self.openrouter_model = (
            os.getenv("OPENROUTER_MODEL", DEFAULT_OPENROUTER_MODEL).strip()
            or DEFAULT_OPENROUTER_MODEL
        )

    def _active_cloud_provider(self) -> Optional[tuple[str, str, str]]:
        """Return (provider, api_key, model) respecting LLM_PROVIDER env var."""
        candidates: list[tuple[str, str, str]] = []
        if self.gemini_api_key:
            candidates.append(("gemini", self.gemini_api_key, self.gemini_model))
        if self.groq_api_key:
            candidates.append(("groq", self.groq_api_key, self.groq_model))
        if self.openrouter_api_key:
            candidates.append(("openrouter", self.openrouter_api_key, self.openrouter_model))
        if not candidates:
            return None
        if self.preferred_provider:
            for c in candidates:
                if c[0] == self.preferred_provider:
                    return c
        return candidates[0]

    async def status(self) -> dict[str, Any]:
        """Inspect active LLM provider/model without exposing API keys."""
        cloud = self._active_cloud_provider()
        if cloud is not None:
            provider, _, model = cloud
            return {
                "available": True,
                "provider": provider,
                "model": model,
                "installed_models": [],
                "mode": provider,
            }

        configured = (
            self.ollama_model
            if (self.ollama_model and self.ollama_model != "your-local-ollama-model")
            else None
        )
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
                chosen = (
                    configured
                    if (configured and configured in installed)
                    else (installed[0] if installed else None)
                )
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

    async def _post_with_retry(
        self,
        url: str,
        json_body: dict[str, Any],
        headers: Optional[dict[str, str]] = None,
        max_retries: int = 3,
        timeout: float = 30.0,
    ) -> Optional[httpx.Response]:
        """POST JSON with exponential backoff for HTTP 429 / 503 rate limits."""
        delay = 1.5
        for attempt in range(max_retries):
            try:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.post(url, json=json_body, headers=headers)
                if resp.status_code in (429, 503) and attempt < max_retries - 1:
                    logger.warning(
                        "LLM rate limit/unavailable (%s), retrying in %.1fs (attempt %d/%d)",
                        resp.status_code,
                        delay,
                        attempt + 1,
                        max_retries,
                    )
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 10.0)
                    continue
                if resp.status_code != 200:
                    logger.warning("LLM request failed with status %s", resp.status_code)
                    return None
                return resp
            except Exception as exc:
                logger.warning("LLM request error (%s), attempt %d/%d", type(exc).__name__, attempt + 1, max_retries)
                if attempt < max_retries - 1:
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 10.0)
        return None

    async def chat_with_tools(
        self,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float = 0.2,
    ) -> Optional[LLMToolResponse]:
        """Send conversation + OpenAI-style tool specs to the active LLM and return text/tool_calls."""
        st = await self.status()
        if not st["available"] or not st["model"]:
            return None

        provider = st["provider"]
        model = st["model"]

        if provider == "gemini":
            return await self._gemini_chat_with_tools(model, system_prompt, messages, tools, temperature)

        return await self._openai_compat_chat_with_tools(
            provider, model, system_prompt, messages, tools, temperature
        )

    async def _gemini_chat_with_tools(
        self,
        model: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float,
    ) -> Optional[LLMToolResponse]:
        contents: list[dict[str, Any]] = []
        for m in messages:
            role = m.get("role")
            if role == "user":
                contents.append({"role": "user", "parts": [{"text": str(m.get("content", ""))}]})
            elif role == "assistant":
                if m.get("raw_parts"):
                    contents.append({"role": "model", "parts": list(m["raw_parts"])})
                else:
                    parts: list[dict[str, Any]] = []
                    if m.get("content"):
                        parts.append({"text": str(m["content"])})
                    for tc in m.get("tool_calls") or []:
                        parts.append(
                            {
                                "functionCall": {
                                    "name": tc["name"],
                                    "args": tc.get("arguments") or {},
                                }
                            }
                        )
                    if parts:
                        contents.append({"role": "model", "parts": parts})
            elif role == "tool":
                fr_part = {
                    "functionResponse": {
                        "name": str(m.get("name", "")),
                        "response": m.get("result") if isinstance(m.get("result"), dict) else {"result": m.get("result")},
                    }
                }
                if contents and contents[-1]["role"] == "user" and any("functionResponse" in p for p in contents[-1]["parts"]):
                    contents[-1]["parts"].append(fr_part)
                else:
                    contents.append({"role": "user", "parts": [fr_part]})

        declarations = []
        for t in tools:
            fn = t.get("function", {})
            declarations.append(
                {
                    "name": fn["name"],
                    "description": fn.get("description", ""),
                    "parameters": _to_gemini_schema(fn.get("parameters", {"type": "object", "properties": {}})),
                }
            )

        body: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "generationConfig": {"temperature": temperature},
        }
        if declarations:
            body["tools"] = [{"functionDeclarations": declarations}]

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        resp = await self._post_with_retry(
            url,
            body,
            headers={"x-goog-api-key": self.gemini_api_key},
        )
        if resp is None:
            return None

        data = resp.json()
        usage = data.get("usageMetadata") or {}
        prompt_toks = int(usage.get("promptTokenCount") or 0)
        comp_toks = int(usage.get("candidatesTokenCount") or 0)

        cands = data.get("candidates") or []
        if not cands:
            return None
        parts = (cands[0].get("content") or {}).get("parts") or []
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for idx, p in enumerate(parts):
            if "text" in p and p["text"]:
                text_parts.append(str(p["text"]))
            if "functionCall" in p:
                fc = p["functionCall"]
                tool_calls.append(
                    ToolCall(
                        id=f"call_{idx}_{fc.get('name', 'tool')}",
                        name=str(fc.get("name", "")),
                        arguments=dict(fc.get("args") or {}),
                    )
                )

        return LLMToolResponse(
            text="".join(text_parts).strip(),
            tool_calls=tool_calls,
            prompt_tokens=prompt_toks,
            completion_tokens=comp_toks,
            model=model,
            provider="gemini",
            raw_content=parts,
        )

    async def _openai_compat_chat_with_tools(
        self,
        provider: str,
        model: str,
        system_prompt: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        temperature: float,
    ) -> Optional[LLMToolResponse]:
        if provider == "groq":
            url = "https://api.groq.com/openai/v1/chat/completions"
            headers = {"Authorization": f"Bearer {self.groq_api_key}"}
        elif provider == "openrouter":
            url = "https://openrouter.ai/api/v1/chat/completions"
            headers = {"Authorization": f"Bearer {self.openrouter_api_key}"}
        else:
            url = f"{self.base_url}/v1/chat/completions"
            headers = {}

        oa_messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in messages:
            role = m.get("role")
            if role == "user":
                oa_messages.append({"role": "user", "content": str(m.get("content", ""))})
            elif role == "assistant":
                entry: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
                tcs = m.get("tool_calls") or []
                if tcs:
                    entry["tool_calls"] = [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {
                                "name": tc["name"],
                                "arguments": json.dumps(tc.get("arguments") or {}),
                            },
                        }
                        for tc in tcs
                    ]
                oa_messages.append(entry)
            elif role == "tool":
                oa_messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": str(m.get("id", "call_0")),
                        "content": json.dumps(m.get("result") or {}, ensure_ascii=False),
                    }
                )

        body: dict[str, Any] = {
            "model": model,
            "messages": oa_messages,
            "temperature": temperature,
        }
        if tools:
            body["tools"] = tools
            body["tool_choice"] = "auto"

        resp = await self._post_with_retry(url, body, headers=headers or None)
        if resp is None:
            return None

        data = resp.json()
        usage = data.get("usage") or {}
        prompt_toks = int(usage.get("prompt_tokens") or 0)
        comp_toks = int(usage.get("completion_tokens") or 0)

        choices = data.get("choices") or []
        if not choices:
            return None
        msg = choices[0].get("message") or {}
        text = str(msg.get("content") or "").strip()
        tool_calls: list[ToolCall] = []
        for idx, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            raw_args = fn.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            except Exception:
                args = {}
            tool_calls.append(
                ToolCall(
                    id=str(tc.get("id") or f"call_{idx}"),
                    name=str(fn.get("name", "")),
                    arguments=args if isinstance(args, dict) else {},
                )
            )

        return LLMToolResponse(
            text=text,
            tool_calls=tool_calls,
            prompt_tokens=prompt_toks,
            completion_tokens=comp_toks,
            model=model,
            provider=provider,
        )

    async def parse_intent_json(
        self,
        message: str,
        history: list[dict[str, str]],
        context_summary: dict[str, Any],
    ) -> Optional[dict[str, Any]]:
        """Legacy helper kept for unit tests and structured intent extraction."""
        resp = await self.chat_with_tools(
            "Output ONLY valid JSON describing the user's food intent and constraints.",
            [{"role": "user", "content": json.dumps({"message": message, "context": context_summary})}],
            tools=[],
            temperature=0.1,
        )
        if resp is None or not resp.text:
            return None
        try:
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", resp.text.strip())
            parsed = json.loads(cleaned)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            return None

    async def answer_general_question(
        self, message: str, history: list[dict[str, str]]
    ) -> Optional[str]:
        """Answer general non-ordering questions naturally using the active LLM."""
        system_msg = (
            "You are Twiggy Genie, a helpful AI food-ordering assistant. "
            "Answer concisely and naturally in the user's language (English/Hindi/Hinglish). "
            "Do NOT invent restaurants, menus, prices, ingredients, nutrition, or availability."
        )
        msgs = list(history[-4:]) + [{"role": "user", "content": message}]
        resp = await self.chat_with_tools(system_msg, msgs, tools=[], temperature=0.3)
        return resp.text if (resp and resp.text) else None
