"""Idempotent dataset seeder for Twiggy Genie (restaurants.json & dishes.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.session import SessionLocal
from app.models.dish import Dish
from app.models.restaurant import Restaurant

DEFAULT_DATASET_DIR = Path(__file__).resolve().parents[3] / "dataset"


def _load_and_validate(dataset_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Load restaurants.json and dishes.json and validate counts and fields."""
    restaurants_path = dataset_dir / "restaurants.json"
    dishes_path = dataset_dir / "dishes.json"

    with restaurants_path.open("r", encoding="utf-8") as f:
        restaurants: list[dict[str, Any]] = json.load(f)
    with dishes_path.open("r", encoding="utf-8") as f:
        dishes: list[dict[str, Any]] = json.load(f)

    if len(restaurants) != 120:
        raise ValueError(f"Expected 120 restaurants, found {len(restaurants)}")
    if len(dishes) != 3000:
        raise ValueError(f"Expected 3000 dishes, found {len(dishes)}")

    restaurant_ids = {r["id"] for r in restaurants}
    if len(restaurant_ids) != 120:
        raise ValueError("Duplicate restaurant IDs detected")

    for d in dishes:
        if d["restaurant_id"] not in restaurant_ids:
            raise ValueError(f"Orphan dish {d['id']} -> {d['restaurant_id']}")
        if not (0 <= int(d["spice_level"]) <= 5):
            raise ValueError(f"Invalid spice_level on dish {d['id']}: {d['spice_level']}")

    return restaurants, dishes


def seed_database(dataset_dir: Path = DEFAULT_DATASET_DIR) -> tuple[int, int]:
    """Upsert all restaurants and dishes in a single transaction."""
    restaurants, dishes = _load_and_validate(dataset_dir)

    with SessionLocal() as db:
        with db.begin():
            # 1. Upsert restaurants first (parent table)
            r_stmt = insert(Restaurant).values(restaurants)
            r_upsert = r_stmt.on_conflict_do_update(
                index_elements=["id"],
                set_={
                    "name": r_stmt.excluded.name,
                    "city": r_stmt.excluded.city,
                    "cuisine": r_stmt.excluded.cuisine,
                    "description": r_stmt.excluded.description,
                    "lat": r_stmt.excluded.lat,
                    "lng": r_stmt.excluded.lng,
                    "rating": r_stmt.excluded.rating,
                    "open_hours": r_stmt.excluded.open_hours,
                    "is_open": r_stmt.excluded.is_open,
                    "price_band": r_stmt.excluded.price_band,
                },
            )
            db.execute(r_upsert)

            # 2. Upsert dishes in chunks (child table)
            chunk_size = 500
            for i in range(0, len(dishes), chunk_size):
                chunk = dishes[i : i + chunk_size]
                d_stmt = insert(Dish).values(chunk)
                d_upsert = d_stmt.on_conflict_do_update(
                    index_elements=["id"],
                    set_={
                        "restaurant_id": d_stmt.excluded.restaurant_id,
                        "name": d_stmt.excluded.name,
                        "veg_type": d_stmt.excluded.veg_type,
                        "jain_friendly": d_stmt.excluded.jain_friendly,
                        "spice_level": d_stmt.excluded.spice_level,
                        "allergens": d_stmt.excluded.allergens,
                        "price": d_stmt.excluded.price,
                        "prep_minutes": d_stmt.excluded.prep_minutes,
                        "rating": d_stmt.excluded.rating,
                    },
                )
                db.execute(d_upsert)

        r_count = db.scalar(select(func.count()).select_from(Restaurant)) or 0
        d_count = db.scalar(select(func.count()).select_from(Dish)) or 0
        return int(r_count), int(d_count)


if __name__ == "__main__":
    r_total, d_total = seed_database()
    print(f"Seed complete: {r_total} restaurants, {d_total} dishes.")
