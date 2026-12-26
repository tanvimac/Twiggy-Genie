"""Restaurant search and menu retrieval API routes."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.catalogue import RestaurantMenuResponse, RestaurantSummary
from app.services.catalogue_service import get_restaurant_menu, search_restaurants

router = APIRouter(prefix="/api/restaurants", tags=["restaurants"])


@router.get("", response_model=list[RestaurantSummary])
def list_restaurants(
    city: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    cuisine: Optional[str] = Query(default=None),
    diet: Optional[str] = Query(default=None),
    max_price: Optional[float] = Query(default=None, gt=0),
    min_rating: Optional[float] = Query(default=None, ge=0, le=5),
    max_eta_minutes: Optional[int] = Query(default=None, gt=0),
    open_only: bool = Query(default=False),
    sort: Optional[str] = Query(default=None, pattern="^(rating|eta|price_band)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RestaurantSummary]:
    """Search restaurants with dietary, allergen, price, rating, and ETA filters."""
    return search_restaurants(
        db=db,
        user=current_user,
        city=city,
        q=q,
        cuisine=cuisine,
        diet=diet,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        open_only=open_only,
        sort=sort,
    )


@router.get("/{restaurant_id}/menu", response_model=RestaurantMenuResponse)
def read_restaurant_menu(
    restaurant_id: str,
    diet: Optional[str] = Query(default=None),
    max_spice: Optional[int] = Query(default=None, ge=0, le=5),
    max_price: Optional[float] = Query(default=None, gt=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RestaurantMenuResponse:
    """Return restaurant info and dishes filtered by the user's diet and allergens."""
    return get_restaurant_menu(
        db=db,
        user=current_user,
        restaurant_id=restaurant_id,
        diet=diet,
        max_spice=max_spice,
        max_price=max_price,
    )
