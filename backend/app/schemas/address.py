"""Pydantic schemas for multiple user delivery addresses."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class AddressCreateRequest(BaseModel):
    label: str = Field(default="Home", min_length=1, max_length=50)
    address_line: str = Field(..., min_length=3, max_length=500)
    city: str = Field(..., min_length=2, max_length=50)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
    is_default: bool = False


class AddressUpdateRequest(BaseModel):
    label: Optional[str] = Field(default=None, min_length=1, max_length=50)
    address_line: Optional[str] = Field(default=None, min_length=3, max_length=500)
    city: Optional[str] = Field(default=None, min_length=2, max_length=50)
    lat: Optional[float] = Field(default=None, ge=-90, le=90)
    lng: Optional[float] = Field(default=None, ge=-180, le=180)
    is_default: Optional[bool] = None


class AddressResponse(BaseModel):
    id: uuid.UUID
    label: str
    address_line: str
    city: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    is_default: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
