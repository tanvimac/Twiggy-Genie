"""Typed Pydantic output models for Twiggy Genie MCP tools.

Restaurant `description` fields are intentionally excluded from all MCP models
to prevent prompt injections from reaching MCP clients or LLMs.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class MCPDishItem(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: float
    prep_minutes: int
    rating: float
    estimated_eta_minutes: int
    eta_is_approximate: bool


class MCPRestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: Optional[int] = None
    eta_is_approximate: bool
    matching_dishes: list[MCPDishItem] = Field(default_factory=list)


class SearchRestaurantsOutput(BaseModel):
    restaurants: list[MCPRestaurantSummary]


class MCPMenuOutput(BaseModel):
    restaurant: MCPRestaurantSummary
    dishes: list[MCPDishItem]


class MCPCartItem(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class MCPCartOutput(BaseModel):
    id: uuid.UUID
    restaurant_id: Optional[str] = None
    version: int
    items: list[MCPCartItem]
    subtotal: float


class MCPOrderPreviewItem(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float
    line_total: float


class MCPOrderPreviewOutput(BaseModel):
    confirmation_id: uuid.UUID
    restaurant_id: str
    restaurant_name: str
    items: list[MCPOrderPreviewItem]
    subtotal: float
    total_amount: float
    estimated_eta_minutes: int
    eta_is_approximate: bool
    requires_extra_confirmation: bool
    expires_at: datetime


class MCPOrderItem(BaseModel):
    id: uuid.UUID
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: float


class MCPOrderOutput(BaseModel):
    id: uuid.UUID
    restaurant_id: str
    confirmation_id: uuid.UUID
    status: str
    total_amount: float
    eta_minutes: int
    items: list[MCPOrderItem]
    created_at: datetime
    updated_at: datetime
