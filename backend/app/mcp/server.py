"""Authenticated Streamable HTTP MCP server exposing Twiggy Genie's 8 commerce tools."""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar
from typing import Any, Callable, Optional

import jwt
from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.user import User
from app.services.cart_service import add_item_to_cart, get_cart
from app.services.catalogue_service import (
    get_restaurant_menu as svc_get_restaurant_menu,
    search_restaurants as svc_search_restaurants,
)
from app.services.order_service import cancel_order as svc_cancel_order
from app.services.order_service import get_order as svc_get_order
from app.services.order_service import place_order as svc_place_order
from app.services.order_service import preview_order as svc_preview_order

logger = logging.getLogger(__name__)
current_mcp_user_id: ContextVar[Optional[uuid.UUID]] = ContextVar("current_mcp_user_id", default=None)

# Overridable session factory for isolated tests
session_factory: Callable[[], Any] = SessionLocal

mcp_server = MCPServer("twiggy-genie")


def _get_authenticated_user(db: Any) -> User:
    user_id = current_mcp_user_id.get()
    if user_id is None:
        raise ValueError("Unauthenticated MCP context.")
    user = db.get(User, user_id)
    if user is None:
        raise ValueError("Authenticated user not found.")
    return user


def _safe_error(exc: Exception) -> dict[str, Any]:
    if isinstance(exc, HTTPException):
        return {"error": str(exc.detail), "status_code": exc.status_code}
    if isinstance(exc, ValueError):
        return {"error": str(exc), "status_code": 400}
    logger.exception("Unhandled error in MCP tool")
    if settings.APP_ENV == "development":
        return {"error": f"Internal error ({type(exc).__name__}): {exc}", "status_code": 500}
    return {"error": "An internal error occurred while processing the request.", "status_code": 500}


@mcp_server.tool()
def search_restaurants(
    city: Optional[str] = None,
    q: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = False,
) -> dict[str, Any]:
    """Search restaurants matching the authenticated user's profile and filters."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        results = svc_search_restaurants(
            db=db,
            user=user,
            city=city,
            q=q,
            cuisine=cuisine,
            diet=diet,
            max_price=max_price,
            min_rating=min_rating,
            max_eta_minutes=max_eta_minutes,
            open_only=open_only,
        )
        return {"restaurants": [r.model_dump(mode="json") for r in results]}
    except Exception as exc:
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def get_menu(
    restaurant_id: str,
    diet: Optional[str] = None,
    max_spice: Optional[int] = None,
    max_price: Optional[float] = None,
) -> dict[str, Any]:
    """Get a restaurant's menu filtered by the authenticated user's diet and allergens."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        menu = svc_get_restaurant_menu(
            db=db,
            user=user,
            restaurant_id=restaurant_id,
            diet=diet,
            max_spice=max_spice,
            max_price=max_price,
        )
        return menu.model_dump(mode="json")
    except Exception as exc:
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict[str, Any]:
    """Add a dish to the authenticated user's cart."""
    if quantity < 1 or quantity > 50:
        return {"error": "Quantity must be between 1 and 50.", "status_code": 422}
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cart = add_item_to_cart(db, user, dish_id, quantity)
        return cart.model_dump(mode="json")
    except Exception as exc:
        db.rollback()
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def view_cart() -> dict[str, Any]:
    """View the authenticated user's current cart."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cart = get_cart(db, user)
        return cart.model_dump(mode="json")
    except Exception as exc:
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def preview_order() -> dict[str, Any]:
    """Preview the current cart and generate an expiring, single-use confirmation_id."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        preview = svc_preview_order(db, user)
        return preview.model_dump(mode="json")
    except Exception as exc:
        db.rollback()
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def place_order(confirmation_id: str, extra_confirmed: bool = False) -> dict[str, Any]:
    """Place an order using a valid confirmation_id (and extra_confirmed=True if > ₹2,000)."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cid = uuid.UUID(confirmation_id)
        order = svc_place_order(db, user, cid, extra_confirmed)
        return order.model_dump(mode="json")
    except Exception as exc:
        db.rollback()
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def track_order(order_id: str) -> dict[str, Any]:
    """Track an order belonging to the authenticated user."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        oid = uuid.UUID(order_id)
        order = svc_get_order(db, user, oid)
        return order.model_dump(mode="json")
    except Exception as exc:
        return _safe_error(exc)
    finally:
        db.close()


@mcp_server.tool()
def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel an order belonging to the authenticated user if still PLACED or ACCEPTED."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        oid = uuid.UUID(order_id)
        order = svc_cancel_order(db, user, oid)
        return order.model_dump(mode="json")
    except Exception as exc:
        return _safe_error(exc)
    finally:
        db.close()


class MCPAuthMiddleware:
    """ASGI middleware validating Bearer JWT on every /mcp request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_header = headers.get(b"authorization", b"").decode("latin-1")
        if not auth_header.lower().startswith("bearer "):
            resp = JSONResponse({"detail": "Missing or invalid bearer token."}, status_code=401)
            await resp(scope, receive, send)
            return

        token_str = auth_header[7:].strip()
        try:
            user_id = decode_access_token(token_str)
        except (jwt.PyJWTError, ValueError):
            resp = JSONResponse({"detail": "Invalid or expired bearer token."}, status_code=401)
            await resp(scope, receive, send)
            return

        db = session_factory()
        try:
            user = db.get(User, user_id)
        finally:
            db.close()

        if user is None:
            resp = JSONResponse({"detail": "Authenticated user not found."}, status_code=401)
            await resp(scope, receive, send)
            return

        ctx_token = current_mcp_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            current_mcp_user_id.reset(ctx_token)


def get_mcp_asgi_app() -> ASGIApp:
    """Return the authenticated Streamable HTTP MCP ASGI application."""
    return MCPAuthMiddleware(mcp_server.streamable_http_app(
        stateless_http=True,
        streamable_http_path="/",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    ))


def reset_mcp_session_manager() -> None:
    """Reset the session manager so multiple TestClient lifespans can run cleanly."""
    mcp_server.session_manager._has_started = False  # type: ignore[attr-defined]
