"""Service for user-scoped favorite restaurants and dishes."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.dish import Dish
from app.models.favorite import Favorite
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.favorite import FavoriteItemType, FavoriteResponse


def _resolve_name(db: Session, item_type: str, item_id: str) -> str | None:
    if item_type == "restaurant":
        rest = db.get(Restaurant, item_id)
        return rest.name if rest is not None else None
    dish = db.get(Dish, item_id)
    return dish.name if dish is not None else None


def list_favorites(
    db: Session, user: User, item_type: FavoriteItemType | None = None
) -> list[FavoriteResponse]:
    stmt = select(Favorite).where(Favorite.user_id == user.id)
    if item_type:
        stmt = stmt.where(Favorite.item_type == item_type)
    favs = db.scalars(stmt.order_by(Favorite.created_at.desc())).all()
    return [
        FavoriteResponse(
            id=f.id,
            item_type=f.item_type,  # type: ignore[arg-type]
            item_id=f.item_id,
            name=_resolve_name(db, f.item_type, f.item_id),
            created_at=f.created_at,
        )
        for f in favs
    ]


def add_favorite(
    db: Session, user: User, item_type: FavoriteItemType, item_id: str
) -> FavoriteResponse:
    item_id = item_id.strip()
    name = _resolve_name(db, item_type, item_id)
    if name is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"{item_type.capitalize()} '{item_id}' not found.",
        )

    existing = db.scalar(
        select(Favorite).where(
            Favorite.user_id == user.id,
            Favorite.item_type == item_type,
            Favorite.item_id == item_id,
        )
    )
    if existing is not None:
        return FavoriteResponse(
            id=existing.id,
            item_type=existing.item_type,  # type: ignore[arg-type]
            item_id=existing.item_id,
            name=name,
            created_at=existing.created_at,
        )

    fav = Favorite(user_id=user.id, item_type=item_type, item_id=item_id)
    db.add(fav)
    db.commit()
    db.refresh(fav)
    return FavoriteResponse(
        id=fav.id,
        item_type=fav.item_type,  # type: ignore[arg-type]
        item_id=fav.item_id,
        name=name,
        created_at=fav.created_at,
    )


def remove_favorite(
    db: Session, user: User, item_type: FavoriteItemType, item_id: str
) -> None:
    fav = db.scalar(
        select(Favorite).where(
            Favorite.user_id == user.id,
            Favorite.item_type == item_type,
            Favorite.item_id == item_id.strip(),
        )
    )
    if fav is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Favorite not found.")
    db.delete(fav)
    db.commit()
