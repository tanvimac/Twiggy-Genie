from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.addresses import router as addresses_router
from app.api.agent import router as agent_router
from app.api.auth import router as auth_router
from app.api.cart import router as cart_router
from app.api.favorites import router as favorites_router
from app.api.orders import router as orders_router
from app.api.profile import router as profile_router
from app.api.restaurants import router as restaurants_router
from app.core.config import settings
from app.mcp.server import get_mcp_asgi_app, mcp_server, reset_mcp_session_manager


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Manage FastMCP Streamable HTTP session manager lifecycle."""
    reset_mcp_session_manager()
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API",
    version="0.1.0",
    description="Food-commerce backend and MCP server for Twiggy Genie.",
    lifespan=lifespan,
)

_cors_origins = [
    origin.strip().rstrip("/")
    for origin in settings.FRONTEND_ORIGIN.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins or ["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class NoRedirectMCPPathMiddleware:
    """Rewrite exact /mcp requests to /mcp/ so clients get no 307 redirect."""

    def __init__(self, asgi_app: object) -> None:
        self.asgi_app = asgi_app

    async def __call__(self, scope: dict, receive: object, send: object) -> None:  # type: ignore[type-arg]
        if scope.get("type") == "http" and scope.get("path") == "/mcp":
            scope = dict(scope)
            scope["path"] = "/mcp/"
            scope["raw_path"] = b"/mcp/"
        await self.asgi_app(scope, receive, send)  # type: ignore[operator]


app.add_middleware(NoRedirectMCPPathMiddleware)

app.include_router(addresses_router)
app.include_router(agent_router)
app.include_router(auth_router)
app.include_router(favorites_router)
app.include_router(profile_router)
app.include_router(restaurants_router)
app.include_router(cart_router)
app.include_router(orders_router)

app.mount("/mcp", get_mcp_asgi_app())


@app.get("/health", tags=["system"])
def health_check() -> dict[str, str]:
    """Return service health status without requiring a database connection."""
    return {"status": "ok", "env": settings.APP_ENV}
