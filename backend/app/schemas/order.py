"""Pydantic schemas for order preview and confirmation safety."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class OrderPreviewItem(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: Decimal
    line_total: Decimal


class OrderPreviewResponse(BaseModel):
    confirmation_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    items: list[OrderPreviewItem]
    subtotal: Decimal
    total_amount: Decimal
    estimated_eta_minutes: int
    eta_is_approximate: bool
    requires_extra_confirmation: bool
    expires_at: datetime


class PlaceOrderRequest(BaseModel):
    confirmation_id: uuid.UUID
    extra_confirmed: bool = False


class OrderItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: Decimal


class OrderResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    confirmation_id: uuid.UUID
    status: str
    total_amount: Decimal
    eta_minutes: int
    items: list[OrderItemResponse]
    created_at: datetime
    updated_at: datetime
