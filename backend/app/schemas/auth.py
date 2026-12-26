"""Pydantic schemas for authentication and evaluation token endpoints."""

from __future__ import annotations

import uuid
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from app.core.allergens import normalize_allergens_strict

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    city: str = Field(..., min_length=2, max_length=50)
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: Optional[float] = Field(default=None, gt=0)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens_strict(value)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class UserPublic(BaseModel):
    id: uuid.UUID
    email: Optional[str] = None
    is_eval: bool
    diet: str
    allergens: list[str]
    city: str
    default_budget: Optional[float] = None

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=2, max_length=50)
    budget: float = Field(..., gt=0)

    @field_validator("allergens")
    @classmethod
    def validate_allergens(cls, value: list[str]) -> list[str]:
        return normalize_allergens_strict(value)


class EvalTokenResponse(BaseModel):
    token: str
