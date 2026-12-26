"""Pydantic schemas for user-scoped shopping cart endpoints."""

from __future__ import annotations

import uuid
from typing import Optional

from pydantic import BaseModel, Field


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=10)
    quantity: int = Field(default=1, ge=1, le=50)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=1, le=50)


class CartItemResponse(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class CartResponse(BaseModel):
    id: uuid.UUID
    restaurant_id: Optional[str] = None
    version: int
    items: list[CartItemResponse]
    subtotal: float
