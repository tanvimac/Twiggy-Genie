"""GenieAgent chat and SSE streaming API routes."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.agent.genie import GenieAgent
from app.agent.mcp_client import MCPClientWrapper
from app.agent.state import conversation_store
from app.api.deps import bearer_scheme, get_current_user
from app.models.user import User
from app.schemas.agent import AgentChatRequest, AgentChatResponse

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    payload: AgentChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> AgentChatResponse:
    """Send a message to GenieAgent, which invokes the 8 MCP tools over /mcp."""
    mcp_url = str(request.base_url).rstrip("/") + "/mcp/"
    client = MCPClientWrapper(mcp_url=mcp_url, bearer_token=credentials.credentials)
    agent = GenieAgent(mcp_client=client)
    state = conversation_store.get_or_create(current_user.id, payload.session_id)
    result = await agent.handle_message(state, payload.message)
    return AgentChatResponse(
        session_id=payload.session_id,
        reply=result["reply"],
        trace=result["trace"],
        needs_clarification=result["needs_clarification"],
    )


@router.post("/chat/stream")
async def agent_chat_stream(
    payload: AgentChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream GenieAgent tool trace and assistant reply as Server-Sent Events."""
    mcp_url = str(request.base_url).rstrip("/") + "/mcp/"
    client = MCPClientWrapper(mcp_url=mcp_url, bearer_token=credentials.credentials)
    agent = GenieAgent(mcp_client=client)
    state = conversation_store.get_or_create(current_user.id, payload.session_id)

    async def event_stream() -> AsyncIterator[str]:
        result = await agent.handle_message(state, payload.message)
        for ev in result["trace"]:
            yield f"data: {json.dumps(ev)}\n\n"
        yield f"data: {json.dumps({'type': 'assistant_message', 'reply': result['reply'], 'needs_clarification': result['needs_clarification']})}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
