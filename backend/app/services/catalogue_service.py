"""Restaurant search, menu filtering, ETA calculation, and dietary guardrails."""

from __future__ import annotations

import math
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.allergens import expand_allergens_for_check
from app.models.dish import Dish
from app.models.restaurant import Restaurant
from app.models.user import User
from app.schemas.catalogue import DishItem, RestaurantMenuResponse, RestaurantSummary

TRAVEL_SPEED_KMH = 20.0
MIN_TRAVEL_MINUTES = 5
FALLBACK_TRAVEL_MINUTES = 15

# Higher number = stricter dietary restriction
DIET_STRICTNESS: dict[str, int] = {
    "nonveg": 0,
    "eggetarian": 1,
    "veg": 2,
    "jain": 3,
}


def resolve_effective_diet(user_diet: str, requested_diet: Optional[str]) -> str:
    """Enforce user's saved diet as the minimum safety floor; allow stricter only."""
    if not requested_diet or requested_diet not in DIET_STRICTNESS:
        return user_diet
    if DIET_STRICTNESS[requested_diet] >= DIET_STRICTNESS.get(user_diet, 2):
        return requested_diet
    return user_diet


VALID_VEG_TYPES = {"veg", "egg", "nonveg"}


def dish_matches_diet(dish: Dish, effective_diet: str) -> bool:
    """Return True if the dish satisfies the effective dietary restriction (fail closed)."""
    if dish.veg_type not in VALID_VEG_TYPES:
        return False
    if effective_diet == "jain":
        return dish.veg_type == "veg" and bool(dish.jain_friendly)
    if effective_diet == "veg":
        return dish.veg_type == "veg"
    if effective_diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return True


def dish_has_user_allergen(dish: Dish, user_allergens: list[str] | None) -> bool:
    """Return True if the dish contains any declared allergen (fail closed on missing/unknown data)."""
    if not user_allergens:
        return False
    user_set, has_unknown = expand_allergens_for_check(user_allergens)
    if has_unknown:
        # Fail closed if an unrecognized legacy allergen exists in the user profile
        return True
    if not user_set:
        return False
    if not isinstance(dish.allergens, list):
        return True
    dish_set, dish_has_unknown = expand_allergens_for_check(
        [str(a) for a in dish.allergens]
    )
    if dish_has_unknown:
        return True
    return bool(user_set & dish_set)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two coordinates."""
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_travel_minutes(restaurant: Restaurant, user: User) -> tuple[int, bool]:
    """Return (travel_minutes, eta_is_approximate) using 20 km/h or 15-min fallback."""
    if user.lat is None or user.lng is None:
        return FALLBACK_TRAVEL_MINUTES, True
    dist_km = haversine_km(restaurant.lat, restaurant.lng, user.lat, user.lng)
    minutes = max(MIN_TRAVEL_MINUTES, round((dist_km / TRAVEL_SPEED_KMH) * 60))
    return minutes, False


def search_restaurants(
    db: Session,
    user: User,
    city: Optional[str] = None,
    q: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = False,
    sort: Optional[str] = None,
    dish_query: Optional[str] = None,
    max_spice: Optional[int] = None,
    min_spice: Optional[int] = None,
    extra_allergens: Optional[list[str]] = None,
) -> list[RestaurantSummary]:
    """Search restaurants and filter by diet, allergens, dish name, spice, price, rating, and ETA."""
    effective_diet = resolve_effective_diet(user.diet, diet)
    target_city = user.city if city is None else city
    all_allergens = list(user.allergens or []) + list(extra_allergens or [])

    stmt = select(Restaurant)
    if target_city and target_city.lower() != "all":
        stmt = stmt.where(Restaurant.city.ilike(target_city.strip()))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if q:
        pattern = f"%{q.strip()}%"
        # Intentionally do NOT search Restaurant.description (untrusted text / prompt injections)
        stmt = stmt.where(
            Restaurant.name.ilike(pattern) | Restaurant.cuisine.ilike(pattern)
        )

    restaurants = db.scalars(stmt.order_by(Restaurant.rating.desc())).all()
    results: list[RestaurantSummary] = []
    dish_q_lower = dish_query.strip().lower() if dish_query and dish_query.strip() else None

    for rest in restaurants:
        travel_min, is_approx = estimate_travel_minutes(rest, user)
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id)).all()

        matching_etas: list[int] = []
        matching_dishes: list[DishItem] = []
        for d in dishes:
            if not dish_matches_diet(d, effective_diet):
                continue
            if dish_has_user_allergen(d, all_allergens):
                continue
            if max_price is not None and float(d.price) > max_price:
                continue
            if max_spice is not None and int(d.spice_level) > max_spice:
                continue
            if min_spice is not None and int(d.spice_level) < min_spice:
                continue
            if dish_q_lower and dish_q_lower not in str(d.name).lower():
                continue
            eta = int(d.prep_minutes) + travel_min
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            matching_etas.append(eta)
            if dish_q_lower:
                matching_dishes.append(
                    DishItem(
                        id=d.id,
                        restaurant_id=d.restaurant_id,
                        name=d.name,
                        veg_type=d.veg_type,
                        jain_friendly=bool(d.jain_friendly),
                        spice_level=int(d.spice_level),
                        allergens=list(d.allergens or []),
                        price=float(d.price),
                        prep_minutes=int(d.prep_minutes),
                        rating=float(d.rating),
                        estimated_eta_minutes=eta,
                        eta_is_approximate=is_approx,
                    )
                )

        if not matching_etas:
            continue

        results.append(
            RestaurantSummary(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                description=rest.description,
                rating=float(rest.rating),
                open_hours=rest.open_hours,
                is_open=rest.is_open,
                price_band=rest.price_band,
                estimated_eta_minutes=min(matching_etas),
                eta_is_approximate=is_approx,
            )
        )

    if sort == "eta":
        results.sort(key=lambda r: (r.estimated_eta_minutes is None, r.estimated_eta_minutes or 9999))
    elif sort == "price_band":
        results.sort(key=lambda r: (r.price_band, -r.rating))
    elif sort == "rating":
        results.sort(key=lambda r: -r.rating)

    return results


def search_restaurants_for_mcp(
    db: Session,
    user: User,
    city: Optional[str] = None,
    q: Optional[str] = None,
    cuisine: Optional[str] = None,
    diet: Optional[str] = None,
    max_price: Optional[float] = None,
    min_rating: Optional[float] = None,
    max_eta_minutes: Optional[int] = None,
    open_only: bool = True,
    dish_query: Optional[str] = None,
    max_spice: Optional[int] = None,
    min_spice: Optional[int] = None,
    extra_allergens: Optional[list[str]] = None,
) -> list[dict[str, object]]:
    """Search restaurants WITHOUT description (prompt-injection safe) and include matching dishes."""
    effective_diet = resolve_effective_diet(user.diet, diet)
    target_city = user.city if city is None else city
    all_allergens = list(user.allergens or []) + list(extra_allergens or [])

    stmt = select(Restaurant)
    if target_city and target_city.lower() != "all":
        stmt = stmt.where(Restaurant.city.ilike(target_city.strip()))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if open_only:
        stmt = stmt.where(Restaurant.is_open.is_(True))
    if q:
        pattern = f"%{q.strip()}%"
        # Intentionally exclude Restaurant.description (untrusted text / prompt injections)
        stmt = stmt.where(Restaurant.name.ilike(pattern) | Restaurant.cuisine.ilike(pattern))

    restaurants = db.scalars(stmt.order_by(Restaurant.rating.desc())).all()
    dish_q_lower = dish_query.strip().lower() if dish_query and dish_query.strip() else None
    results: list[dict[str, object]] = []

    for rest in restaurants:
        travel_min, is_approx = estimate_travel_minutes(rest, user)
        dishes = db.scalars(select(Dish).where(Dish.restaurant_id == rest.id)).all()

        matching_etas: list[int] = []
        matching_dishes: list[dict[str, object]] = []
        for d in dishes:
            if not dish_matches_diet(d, effective_diet):
                continue
            if dish_has_user_allergen(d, all_allergens):
                continue
            if max_price is not None and float(d.price) > max_price:
                continue
            if max_spice is not None and int(d.spice_level) > max_spice:
                continue
            if min_spice is not None and int(d.spice_level) < min_spice:
                continue
            if dish_q_lower and dish_q_lower not in str(d.name).lower():
                continue
            eta = int(d.prep_minutes) + travel_min
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue
            matching_etas.append(eta)
            matching_dishes.append(
                {
                    "id": d.id,
                    "restaurant_id": d.restaurant_id,
                    "name": d.name,
                    "veg_type": d.veg_type,
                    "jain_friendly": bool(d.jain_friendly),
                    "spice_level": int(d.spice_level),
                    "allergens": list(d.allergens or []),
                    "price": float(d.price),
                    "prep_minutes": int(d.prep_minutes),
                    "rating": float(d.rating),
                    "estimated_eta_minutes": eta,
                    "eta_is_approximate": is_approx,
                }
            )

        if not matching_etas:
            continue

        # Sort matching dishes by rating desc, then price asc; cap at 5 when no specific dish query
        matching_dishes.sort(key=lambda x: (-float(x["rating"]), float(x["price"])))
        top_dishes = matching_dishes[: (10 if dish_q_lower else 5)]

        results.append(
            {
                "id": rest.id,
                "name": rest.name,
                "city": rest.city,
                "cuisine": rest.cuisine,
                "rating": float(rest.rating),
                "open_hours": rest.open_hours,
                "is_open": bool(rest.is_open),
                "price_band": int(rest.price_band),
                "estimated_eta_minutes": min(matching_etas),
                "eta_is_approximate": is_approx,
                "matching_dishes": top_dishes,
            }
        )

    return results


def get_restaurant_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    diet: Optional[str] = None,
    max_spice: Optional[int] = None,
    max_price: Optional[float] = None,
) -> RestaurantMenuResponse:
    """Return restaurant details and dishes filtered by user's diet and allergens."""
    rest = db.get(Restaurant, restaurant_id)
    if rest is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Restaurant '{restaurant_id}' not found.",
        )

    effective_diet = resolve_effective_diet(user.diet, diet)
    travel_min, is_approx = estimate_travel_minutes(rest, user)

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == rest.id).order_by(Dish.id)
    ).all()

    filtered_dishes: list[DishItem] = []
    for d in dishes:
        if not dish_matches_diet(d, effective_diet):
            continue
        if dish_has_user_allergen(d, user.allergens):
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        if max_price is not None and float(d.price) > max_price:
            continue

        filtered_dishes.append(
            DishItem(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=float(d.price),
                prep_minutes=d.prep_minutes,
                rating=float(d.rating),
                estimated_eta_minutes=int(d.prep_minutes) + travel_min,
                eta_is_approximate=is_approx,
            )
        )

    min_eta = min((d.estimated_eta_minutes for d in filtered_dishes), default=None)
    summary = RestaurantSummary(
        id=rest.id,
        name=rest.name,
        city=rest.city,
        cuisine=rest.cuisine,
        description=rest.description,
        rating=float(rest.rating),
        open_hours=rest.open_hours,
        is_open=rest.is_open,
        price_band=rest.price_band,
        estimated_eta_minutes=min_eta,
        eta_is_approximate=is_approx,
    )
    return RestaurantMenuResponse(restaurant=summary, dishes=filtered_dishes)
