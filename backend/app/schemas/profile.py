"""Pydantic schemas for user profile retrieval and partial updates."""

from __future__ import annotations

import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class ProfileResponse(BaseModel):
    id: uuid.UUID
    email: Optional[str] = None
    is_eval: bool
    diet: str
    allergens: list[str]
    city: str
    default_budget: Optional[float] = None
    delivery_address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None

    model_config = {"from_attributes": True}


class ProfileUpdateRequest(BaseModel):
    diet: Optional[DietType] = None
    allergens: Optional[list[str]] = None
    city: Optional[str] = Field(default=None, min_length=2, max_length=50)
    default_budget: Optional[float] = Field(default=None, gt=0)
    delivery_address: Optional[str] = Field(default=None, max_length=500)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
