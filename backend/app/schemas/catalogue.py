"""Pydantic schemas for restaurant search and menu retrieval."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    estimated_eta_minutes: Optional[int] = None
    eta_is_approximate: bool


class DishItem(BaseModel):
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


class RestaurantMenuResponse(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishItem]
