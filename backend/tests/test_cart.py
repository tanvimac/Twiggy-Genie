"""Isolated tests for user-scoped cart operations, guardrails, and versioning."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.dish import Dish
from app.models.restaurant import Restaurant


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        db.add_all(
            [
                Restaurant(
                    id="R001",
                    name="Open Kitchen",
                    city="Bengaluru",
                    cuisine="South Indian",
                    description="Fresh food.",
                    lat=12.9716,
                    lng=77.5946,
                    rating=4.5,
                    open_hours="10:00-23:00",
                    is_open=True,
                    price_band=2,
                ),
                Restaurant(
                    id="R002",
                    name="Another Open Kitchen",
                    city="Bengaluru",
                    cuisine="North Indian",
                    description="North Indian.",
                    lat=12.9716,
                    lng=77.5946,
                    rating=4.4,
                    open_hours="10:00-23:00",
                    is_open=True,
                    price_band=2,
                ),
                Restaurant(
                    id="R003",
                    name="Closed Kitchen",
                    city="Bengaluru",
                    cuisine="Cafe",
                    description="Closed.",
                    lat=12.9716,
                    lng=77.5946,
                    rating=4.0,
                    open_hours="10:00-22:00",
                    is_open=False,
                    price_band=1,
                ),
            ]
        )
        db.add_all(
            [
                Dish(
                    id="D0001",
                    restaurant_id="R001",
                    name="Jain Dosa",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=2,
                    allergens=[],
                    price=180,
                    prep_minutes=10,
                    rating=4.5,
                ),
                Dish(
                    id="D0002",
                    restaurant_id="R001",
                    name="Peanut Idli",
                    veg_type="veg",
                    jain_friendly=False,
                    spice_level=1,
                    allergens=["peanut"],
                    price=120,
                    prep_minutes=8,
                    rating=4.2,
                ),
                Dish(
                    id="D0003",
                    restaurant_id="R001",
                    name="Chicken Curry",
                    veg_type="nonveg",
                    jain_friendly=False,
                    spice_level=4,
                    allergens=[],
                    price=300,
                    prep_minutes=20,
                    rating=4.6,
                ),
                Dish(
                    id="D0004",
                    restaurant_id="R002",
                    name="Paneer Butter Masala",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=2,
                    allergens=[],
                    price=240,
                    prep_minutes=15,
                    rating=4.4,
                ),
                Dish(
                    id="D0005",
                    restaurant_id="R003",
                    name="Closed Sandwich",
                    veg_type="veg",
                    jain_friendly=True,
                    spice_level=1,
                    allergens=[],
                    price=150,
                    prep_minutes=10,
                    rating=4.1,
                ),
            ]
        )
        db.commit()

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _eval_token(client: TestClient, diet: str = "veg", allergens: list[str] | None = None) -> str:
    res = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": "Bengaluru",
            "budget": 500,
        },
    )
    assert res.status_code == 200
    return res.json()["token"]


def test_cart_requires_auth(client: TestClient) -> None:
    assert client.get("/api/cart").status_code == 401
    assert client.post("/api/cart/items", json={"dish_id": "D0001", "quantity": 1}).status_code == 401


def test_add_update_remove_clear_and_version(client: TestClient) -> None:
    token = _eval_token(client, "veg")
    headers = {"Authorization": f"Bearer {token}"}

    # Initial empty cart (version 1)
    c0 = client.get("/api/cart", headers=headers)
    assert c0.status_code == 200
    assert c0.json()["version"] == 1
    assert c0.json()["items"] == []

    # Clearing already-empty cart must NOT increment version
    c_empty = client.delete("/api/cart", headers=headers)
    assert c_empty.status_code == 200
    assert c_empty.json()["version"] == 1

    # Add D0001 x2 -> version 2
    c1 = client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})
    assert c1.status_code == 200
    assert c1.json()["version"] == 2
    assert c1.json()["restaurant_id"] == "R001"
    assert c1.json()["subtotal"] == 360.0
    item_id = c1.json()["items"][0]["id"]

    # Update quantity to 3 -> version 3
    c2 = client.patch(f"/api/cart/items/{item_id}", headers=headers, json={"quantity": 3})
    assert c2.status_code == 200
    assert c2.json()["version"] == 3
    assert c2.json()["subtotal"] == 540.0

    # Remove item -> version 4, restaurant_id reset to None
    c3 = client.delete(f"/api/cart/items/{item_id}", headers=headers)
    assert c3.status_code == 200
    assert c3.json()["version"] == 4
    assert c3.json()["restaurant_id"] is None
    assert c3.json()["items"] == []


def test_cart_guardrails_and_cross_user_isolation(client: TestClient) -> None:
    token_a = _eval_token(client, "jain", allergens=["peanut"])
    token_b = _eval_token(client, "veg")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Allergen & diet rejections
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0002", "quantity": 1}).status_code == 400
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0003", "quantity": 1}).status_code == 400

    # Closed restaurant rejection
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0005", "quantity": 1}).status_code == 400

    # Invalid quantity & nonexistent dish
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0001", "quantity": 0}).status_code == 422
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D9999", "quantity": 1}).status_code == 404

    # Add D0001 to User A's cart, then reject D0004 from R002 (409)
    res_a = client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0001", "quantity": 1})
    assert res_a.status_code == 200
    item_id_a = res_a.json()["items"][0]["id"]
    assert client.post("/api/cart/items", headers=headers_a, json={"dish_id": "D0004", "quantity": 1}).status_code == 409

    # User B cannot update or delete User A's cart item
    assert client.patch(f"/api/cart/items/{item_id_a}", headers=headers_b, json={"quantity": 2}).status_code == 404
    assert client.delete(f"/api/cart/items/{item_id_a}", headers=headers_b).status_code == 404
