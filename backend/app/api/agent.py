"""GenieAgent chat and real-time SSE streaming API routes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials

from app.agent.genie import GenieAgent
from app.agent.mcp_client import MCPClientWrapper
from app.agent.state import conversation_store
from app.api.deps import bearer_scheme, get_current_user
from app.db.session import SessionLocal
from app.models.user import User
from app.schemas.agent import AgentChatRequest, AgentChatResponse
from app.services.order_service import get_order

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.post("/chat", response_model=AgentChatResponse)
async def agent_chat(
    payload: AgentChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> AgentChatResponse:
    """Send a message to GenieAgent, which invokes MCP tools over /mcp."""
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
        reasoning_mode=result.get("reasoning_mode", agent.last_reasoning_mode),
        model=result.get("model", agent.last_model),
    )


@router.post("/chat/stream")
async def agent_chat_stream(
    payload: AgentChatRequest,
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Stream GenieAgent tool calls, tool results, and reply text in real time as SSE."""
    mcp_url = str(request.base_url).rstrip("/") + "/mcp/"
    client = MCPClientWrapper(mcp_url=mcp_url, bearer_token=credentials.credentials)
    agent = GenieAgent(mcp_client=client)
    state = conversation_store.get_or_create(current_user.id, payload.session_id)

    async def event_stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

        async def emit(ev: dict[str, Any]) -> None:
            await queue.put(ev)

        async def runner() -> None:
            try:
                result = await agent.handle_message(state, payload.message, on_event=emit)
                await queue.put(
                    {
                        "type": "assistant_message",
                        "reply": result["reply"],
                        "needs_clarification": result["needs_clarification"],
                        "reasoning_mode": result.get("reasoning_mode", agent.last_reasoning_mode),
                        "model": result.get("model", agent.last_model),
                    }
                )
            except Exception as exc:
                await queue.put(
                    {
                        "type": "error",
                        "error": f"Agent error: {type(exc).__name__}",
                    }
                )
            finally:
                await queue.put(None)

        task = asyncio.create_task(runner())
        try:
            while True:
                ev = await queue.get()
                if ev is None:
                    break
                yield f"data: {json.dumps(ev)}\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/orders/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    """Push live order status updates into chat via Server-Sent Events."""
    import uuid as _uuid

    oid = _uuid.UUID(order_id)

    async def status_stream() -> AsyncIterator[str]:
        last_status: str | None = None
        for _ in range(120):
            db = SessionLocal()
            try:
                order = get_order(db, current_user, oid)
                status_val = order.status
                eta = order.eta_minutes
            except Exception:
                yield f"data: {json.dumps({'type': 'error', 'error': 'Order not found.'})}\n\n"
                return
            finally:
                db.close()

            if status_val != last_status:
                last_status = status_val
                yield f"data: {json.dumps({'type': 'order_status', 'order_id': order_id, 'status': status_val, 'eta_minutes': eta})}\n\n"
                if status_val in ("DELIVERED", "CANCELLED"):
                    return
            await asyncio.sleep(2.0)

    return StreamingResponse(status_stream(), media_type="text/event-stream")
