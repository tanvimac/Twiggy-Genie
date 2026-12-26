"""Authenticated Streamable HTTP MCP server exposing Twiggy Genie's commerce tools.

All 8 required tools plus `remove_from_cart` and `clear_cart` return typed Pydantic
output models (no `additionalProperties: true`), exclude untrusted restaurant
`description` fields, and report failures as proper MCP errors (`isError=True`).
"""

from __future__ import annotations

import logging
import uuid
from contextvars import ContextVar
from typing import Any, Callable, Optional

import jwt
from fastapi import HTTPException
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.cart import Cart, CartItem
from app.models.user import User
from app.schemas.mcp import (
    MCPCartItem,
    MCPCartOutput,
    MCPDishItem,
    MCPMenuOutput,
    MCPOrderItem,
    MCPOrderOutput,
    MCPOrderPreviewItem,
    MCPOrderPreviewOutput,
    MCPRestaurantSummary,
    SearchRestaurantsOutput,
)
from app.services.cart_service import (
    add_item_to_cart,
    clear_cart as svc_clear_cart,
    get_cart,
    remove_cart_item,
)
from app.services.catalogue_service import (
    get_restaurant_menu as svc_get_restaurant_menu,
    search_restaurants_for_mcp,
)
from app.services.order_service import (
    ExtraConfirmationRequiredError,
    cancel_order as svc_cancel_order,
    get_order as svc_get_order,
    place_order as svc_place_order,
    preview_order as svc_preview_order,
)

logger = logging.getLogger(__name__)
current_mcp_user_id: ContextVar[Optional[uuid.UUID]] = ContextVar("current_mcp_user_id", default=None)

# Overridable session factory for isolated tests
session_factory: Callable[[], Any] = SessionLocal

mcp_server = MCPServer("twiggy-genie")


def _get_authenticated_user(db: Any) -> User:
    user_id = current_mcp_user_id.get()
    if user_id is None:
        raise ToolError("Unauthenticated MCP context.")
    user = db.get(User, user_id)
    if user is None:
        raise ToolError("Authenticated user not found.")
    return user


def _raise_tool_error(exc: Exception) -> None:
    if isinstance(exc, ToolError):
        raise exc
    if isinstance(exc, ExtraConfirmationRequiredError):
        raise ToolError(
            f"{exc.detail} [status_code={exc.status_code}] "
            f"[second_confirmation_id={exc.second_confirmation_id}]"
        )
    if isinstance(exc, HTTPException):
        raise ToolError(f"{exc.detail} [status_code={exc.status_code}]")
    if isinstance(exc, ValueError):
        raise ToolError(str(exc))
    logger.exception("Unhandled error in MCP tool")
    raise ToolError("An internal error occurred while processing the request.")


def _to_mcp_cart(cart: Any) -> MCPCartOutput:
    return MCPCartOutput(
        id=cart.id,
        restaurant_id=cart.restaurant_id,
        version=cart.version,
        items=[
            MCPCartItem(
                id=i.id,
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                quantity=i.quantity,
                unit_price=float(i.unit_price),
                line_total=float(i.line_total),
            )
            for i in cart.items
        ],
        subtotal=float(cart.subtotal),
    )


def _to_mcp_order(order: Any) -> MCPOrderOutput:
    return MCPOrderOutput(
        id=order.id,
        restaurant_id=order.restaurant_id,
        confirmation_id=order.confirmation_id,
        status=order.status,
        total_amount=float(order.total_amount),
        eta_minutes=int(order.eta_minutes),
        items=[
            MCPOrderItem(
                id=i.id,
                dish_id=i.dish_id,
                dish_name=i.dish_name,
                quantity=i.quantity,
                unit_price=float(i.unit_price),
            )
            for i in order.items
        ],
        created_at=order.created_at,
        updated_at=order.updated_at,
    )


@mcp_server.tool()
def search_restaurants(
    city: Optional[str] = None,
    q: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = True,
    dish_query: Optional[str] = None,
    max_spice: Optional[int] = None,
    min_spice: Optional[int] = None,
) -> SearchRestaurantsOutput:
    """Search open restaurants (and matching dishes by name/spice) filtered by user safety profile."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        rows = search_restaurants_for_mcp(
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
            dish_query=dish_query,
            max_spice=max_spice,
            min_spice=min_spice,
        )
        return SearchRestaurantsOutput(
            restaurants=[
                MCPRestaurantSummary(
                    id=str(r["id"]),
                    name=str(r["name"]),
                    city=str(r["city"]),
                    cuisine=str(r["cuisine"]),
                    rating=float(r["rating"]),  # type: ignore[arg-type]
                    open_hours=str(r["open_hours"]),
                    is_open=bool(r["is_open"]),
                    price_band=int(r["price_band"]),  # type: ignore[arg-type]
                    estimated_eta_minutes=r["estimated_eta_minutes"],  # type: ignore[arg-type]
                    eta_is_approximate=bool(r["eta_is_approximate"]),
                    matching_dishes=[
                        MCPDishItem(**d) for d in r.get("matching_dishes", [])  # type: ignore[union-attr]
                    ],
                )
                for r in rows
            ]
        )
    except Exception as exc:
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def get_menu(
    restaurant_id: str,
    diet: Optional[str] = None,
    max_spice: Optional[int] = None,
    max_price: Optional[float] = None,
) -> MCPMenuOutput:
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
        rest = menu.restaurant
        return MCPMenuOutput(
            restaurant=MCPRestaurantSummary(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                rating=float(rest.rating),
                open_hours=rest.open_hours,
                is_open=bool(rest.is_open),
                price_band=int(rest.price_band),
                estimated_eta_minutes=rest.estimated_eta_minutes,
                eta_is_approximate=bool(rest.eta_is_approximate),
            ),
            dishes=[MCPDishItem(**d.model_dump()) for d in menu.dishes],
        )
    except Exception as exc:
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> MCPCartOutput:
    """Add a dish to the authenticated user's cart."""
    if quantity < 1 or quantity > 50:
        raise ToolError("Quantity must be between 1 and 50.")
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cart = add_item_to_cart(db, user, dish_id, quantity)
        return _to_mcp_cart(cart)
    except Exception as exc:
        db.rollback()
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def remove_from_cart(item_id: Optional[str] = None, dish_id: Optional[str] = None) -> MCPCartOutput:
    """Remove an item from the authenticated user's cart by cart item_id or dish_id."""
    if not item_id and not dish_id:
        raise ToolError("Provide either item_id or dish_id to remove from cart.")
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        target_id: Optional[uuid.UUID] = None
        if item_id:
            target_id = uuid.UUID(item_id)
        else:
            cart_row = db.scalar(select(Cart).where(Cart.user_id == user.id))
            if cart_row is None:
                raise ToolError("Cart is empty.")
            ci = db.scalar(
                select(CartItem).where(CartItem.cart_id == cart_row.id, CartItem.dish_id == dish_id)
            )
            if ci is None:
                raise ToolError(f"Dish '{dish_id}' is not in your cart.")
            target_id = ci.id
        cart = remove_cart_item(db, user, target_id)
        return _to_mcp_cart(cart)
    except Exception as exc:
        db.rollback()
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def clear_cart() -> MCPCartOutput:
    """Remove all items from the authenticated user's cart so they can switch restaurants."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cart = svc_clear_cart(db, user)
        return _to_mcp_cart(cart)
    except Exception as exc:
        db.rollback()
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def view_cart() -> MCPCartOutput:
    """View the authenticated user's current cart."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cart = get_cart(db, user)
        return _to_mcp_cart(cart)
    except Exception as exc:
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def preview_order() -> MCPOrderPreviewOutput:
    """Preview the current cart and generate an expiring, single-use confirmation_id."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        preview = svc_preview_order(db, user)
        return MCPOrderPreviewOutput(
            confirmation_id=preview.confirmation_id,
            restaurant_id=preview.restaurant_id,
            restaurant_name=preview.restaurant_name,
            items=[
                MCPOrderPreviewItem(
                    dish_id=i.dish_id,
                    dish_name=i.dish_name,
                    quantity=i.quantity,
                    unit_price=float(i.unit_price),
                    line_total=float(i.line_total),
                )
                for i in preview.items
            ],
            subtotal=float(preview.subtotal),
            total_amount=float(preview.total_amount),
            estimated_eta_minutes=int(preview.estimated_eta_minutes),
            eta_is_approximate=bool(preview.eta_is_approximate),
            requires_extra_confirmation=bool(preview.requires_extra_confirmation),
            expires_at=preview.expires_at,
        )
    except Exception as exc:
        db.rollback()
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def place_order(confirmation_id: str, extra_confirmed: bool = False) -> MCPOrderOutput:
    """Place an order using a valid confirmation_id.

    Orders above ₹2,000 require TWO steps: the first call is rejected and returns
    a new second_confirmation_id; only that second ID with extra_confirmed=True succeeds.
    """
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        cid = uuid.UUID(confirmation_id)
        order = svc_place_order(db, user, cid, extra_confirmed)
        return _to_mcp_order(order)
    except ExtraConfirmationRequiredError as exc:
        # Step-2 confirmation was ALREADY committed in svc_place_order; do NOT rollback!
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    except Exception as exc:
        db.rollback()
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def track_order(order_id: str) -> MCPOrderOutput:
    """Track an order belonging to the authenticated user."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        oid = uuid.UUID(order_id)
        order = svc_get_order(db, user, oid)
        return _to_mcp_order(order)
    except Exception as exc:
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
    finally:
        db.close()


@mcp_server.tool()
def cancel_order(order_id: str) -> MCPOrderOutput:
    """Cancel an order belonging to the authenticated user if still PLACED or ACCEPTED."""
    db = session_factory()
    try:
        user = _get_authenticated_user(db)
        oid = uuid.UUID(order_id)
        order = svc_cancel_order(db, user, oid)
        return _to_mcp_order(order)
    except Exception as exc:
        _raise_tool_error(exc)
        raise AssertionError("unreachable")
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
    return MCPAuthMiddleware(
        mcp_server.streamable_http_app(
            stateless_http=True,
            streamable_http_path="/",
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
        )
    )


def reset_mcp_session_manager() -> None:
    """Reset the session manager so multiple TestClient lifespans can run cleanly."""
    mcp_server.session_manager._has_started = False  # type: ignore[attr-defined]
