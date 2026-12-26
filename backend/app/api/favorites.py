"""API routes for user favorites."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.favorite import FavoriteItemType, FavoriteRequest, FavoriteResponse
from app.services.favorite_service import add_favorite, list_favorites, remove_favorite

router = APIRouter(prefix="/api/favorites", tags=["favorites"])


@router.get("", response_model=list[FavoriteResponse])
def get_favorites(
    item_type: Optional[FavoriteItemType] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FavoriteResponse]:
    return list_favorites(db, current_user, item_type)


@router.post("", response_model=FavoriteResponse, status_code=status.HTTP_201_CREATED)
def create_favorite(
    payload: FavoriteRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FavoriteResponse:
    return add_favorite(db, current_user, payload.item_type, payload.item_id)


@router.delete("/{item_type}/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_favorite(
    item_type: FavoriteItemType,
    item_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    remove_favorite(db, current_user, item_type, item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
