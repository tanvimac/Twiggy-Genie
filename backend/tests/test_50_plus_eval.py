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
    """Verify native LLM tool-calling path without falsely claiming live Ollama ran."""
    from app.agent.llm_provider import LLMToolResponse

    fake_llm = OllamaProvider()
    fake_llm.status = AsyncMock(  # type: ignore[method-assign]
        return_value={"available": True, "provider": "ollama", "model": "mock-model", "mode": "ollama"}
    )
    fake_llm.chat_with_tools = AsyncMock(  # type: ignore[method-assign]
        return_value=LLMToolResponse(
            text="Paris is the capital of France. Let me know if you want food recommendations!",
            tool_calls=[],
            prompt_tokens=20,
            completion_tokens=15,
            model="mock-model",
            provider="ollama",
        )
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
