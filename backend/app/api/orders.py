"""Order preview, placement, tracking, cancellation, and simulator routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.order import OrderPreviewResponse, OrderResponse, PlaceOrderRequest
from app.services.order_service import (
    advance_order_status,
    cancel_order,
    get_order,
    list_orders,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/api/orders", tags=["orders"])


@router.post("/preview", response_model=OrderPreviewResponse)
def create_order_preview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderPreviewResponse:
    """Validate the user's cart and return an expiring, single-use confirmation ID."""
    return preview_order(db, current_user)


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
def create_order(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Atomically consume a valid confirmation ID and place an order."""
    return place_order(db, current_user, payload.confirmation_id, payload.extra_confirmed)


@router.get("", response_model=list[OrderResponse])
def read_order_history(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[OrderResponse]:
    """List active and past orders belonging to the authenticated user."""
    return list_orders(db, current_user)


@router.get("/{order_id}", response_model=OrderResponse)
def read_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Track an order belonging to the authenticated user."""
    return get_order(db, current_user, order_id)


@router.post("/{order_id}/cancel", response_model=OrderResponse)
def cancel_user_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Cancel an order if it is still in PLACED or ACCEPTED status."""
    return cancel_order(db, current_user, order_id)


@router.post("/{order_id}/advance", response_model=OrderResponse)
def simulate_advance_order(
    order_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> OrderResponse:
    """Evaluation/dev simulator: advance order status along the delivery lifecycle."""
    return advance_order_status(db, current_user, order_id)
