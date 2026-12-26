"""Pydantic schemas for user favorites (restaurants and dishes)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field

FavoriteItemType = Literal["restaurant", "dish"]


class FavoriteRequest(BaseModel):
    item_type: FavoriteItemType
    item_id: str = Field(..., min_length=1, max_length=20)


class FavoriteResponse(BaseModel):
    id: uuid.UUID
    item_type: FavoriteItemType
    item_id: str
    name: Optional[str] = None
    created_at: datetime
