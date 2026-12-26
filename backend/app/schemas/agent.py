"""Pydantic schemas for GenieAgent chat endpoints."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class AgentChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: str = Field(default="default", min_length=1, max_length=64)


class AgentChatResponse(BaseModel):
    session_id: str
    reply: str
    trace: list[dict[str, Any]]
    needs_clarification: bool
