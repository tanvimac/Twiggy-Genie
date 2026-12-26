"""Pytest verification for the 55-question varied evaluation & Ollama integration."""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.agent.genie import GenieAgent
from app.agent.llm_provider import OllamaProvider
from app.agent.state import InMemoryConversationStore
from eval.run_50_plus_eval import run_50_plus_evaluation


@pytest.mark.anyio
async def test_ollama_provider_path_with_mocked_local_llm() -> None:
    """Verify OllamaProvider integration path without falsely claiming live Ollama ran."""
    fake_llm = OllamaProvider()
    fake_llm.parse_intent_json = AsyncMock(  # type: ignore[method-assign]
        return_value={"intent": "search", "cuisine": "Desserts", "max_price": 250}
    )
    fake_llm.answer_general_question = AsyncMock(  # type: ignore[method-assign]
        return_value="Paris is the capital of France. Let me know if you want food recommendations!"
    )
    fake_mcp = AsyncMock()
    fake_mcp.call_tool = AsyncMock(return_value={"restaurants": []})
    agent = GenieAgent(mcp_client=fake_mcp, llm_provider=fake_llm)
    st = InMemoryConversationStore().get_or_create(
        __import__("uuid").uuid4(), "mock-ollama-sess"
    )
    res = await agent.handle_message(st, "What is the capital of France?")
    assert "Paris" in res["reply"]
    assert agent.last_reasoning_mode == "ollama"
    assert res["trace"] == []


@pytest.mark.anyio
async def test_50_plus_varied_eval_suite_passes() -> None:
    report = await run_50_plus_evaluation()
    m = report["metrics"]
    assert m["total_cases"] >= 50
    assert m["failed"] == 0, f"Failed cases: {[c for c in report['cases'] if not c['passed']]}"
    assert m["constraint_violations"] == 0
    assert m["success_rate_pct"] == 100.0
