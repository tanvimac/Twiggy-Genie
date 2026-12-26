"""Official MCP Python SDK Streamable HTTP client wrapper."""

from __future__ import annotations

import json
from typing import Any, Optional

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ALLOWED_TOOLS = frozenset(
    {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)


class MCPClientWrapper:
    """Connects to /mcp over Streamable HTTP with the user's Bearer JWT."""

    def __init__(
        self,
        mcp_url: str,
        bearer_token: str,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.mcp_url = mcp_url
        self.bearer_token = bearer_token
        self.http_client = http_client

    def _build_client(self) -> httpx.AsyncClient:
        if self.http_client is not None:
            return self.http_client
        return httpx.AsyncClient(
            headers={"Authorization": f"Bearer {self.bearer_token}"},
            timeout=30.0,
        )

    async def list_tools(self) -> list[str]:
        """Discover available MCP tools from the server."""
        client = self._build_client()
        owns_client = self.http_client is None
        try:
            async with streamable_http_client(self.mcp_url, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    res = await session.list_tools()
                    return [t.name for t in res.tools if t.name in ALLOWED_TOOLS]
        finally:
            if owns_client:
                await client.aclose()

    async def call_tool(self, name: str, arguments: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """Invoke a discovered MCP tool and return its structured JSON result."""
        if name not in ALLOWED_TOOLS:
            return {"error": f"Tool '{name}' is not permitted.", "status_code": 403}

        client = self._build_client()
        owns_client = self.http_client is None
        try:
            async with streamable_http_client(self.mcp_url, http_client=client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(name, arguments or {})
                    if result.structured_content is not None:
                        return dict(result.structured_content)
                    if result.content and hasattr(result.content[0], "text"):
                        return json.loads(result.content[0].text)
                    return {}
        except Exception as exc:
            return {"error": f"MCP tool call failed: {type(exc).__name__}", "status_code": 502}
        finally:
            if owns_client:
                await client.aclose()
