"""Isolated tests for order preview, Decimal precision, and confirmation safety."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from decimal import Decimal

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
from app.models.order import OrderConfirmation
from app.models.restaurant import Restaurant


@pytest.fixture()
def env() -> Generator[tuple[TestClient, sessionmaker], None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        db.add(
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
            )
        )
        db.add(
            Dish(
                id="D0001",
                restaurant_id="R001",
                name="Jain Dosa",
                veg_type="veg",
                jain_friendly=True,
                spice_level=2,
                allergens=[],
                price=Decimal("180.50"),
                prep_minutes=12,
                rating=4.5,
            )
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
        yield test_client, TestingSessionLocal
    app.dependency_overrides.clear()


def _eval_token(client: TestClient, budget: float = 5000) -> str:
    res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": budget},
    )
    assert res.status_code == 200
    return res.json()["token"]


def test_preview_requires_auth_and_nonempty_cart(env: tuple[TestClient, sessionmaker]) -> None:
    client, _ = env
    assert client.post("/api/orders/preview").status_code == 401

    token = _eval_token(client)
    res = client.post("/api/orders/preview", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 400


def test_valid_preview_decimal_snapshot_and_invalidation(env: tuple[TestClient, sessionmaker]) -> None:
    client, SessionLocal = env
    token = _eval_token(client, budget=5000)
    headers = {"Authorization": f"Bearer {token}"}

    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2})
    p1 = client.post("/api/orders/preview", headers=headers)
    assert p1.status_code == 200
    d1 = p1.json()
    assert Decimal(str(d1["total_amount"])) == Decimal("361.00")
    assert d1["requires_extra_confirmation"] is False
    assert d1["estimated_eta_minutes"] == 12 + 15
    assert d1["eta_is_approximate"] is True
    cid1 = uuid.UUID(d1["confirmation_id"])

    # Second preview invalidates first confirmation
    p2 = client.post("/api/orders/preview", headers=headers)
    assert p2.status_code == 200
    cid2 = uuid.UUID(p2.json()["confirmation_id"])
    assert cid1 != cid2

    with SessionLocal() as db:
        c1 = db.get(OrderConfirmation, cid1)
        c2 = db.get(OrderConfirmation, cid2)
        assert c1 is not None and c1.invalidated_at is not None
        assert c2 is not None and c2.invalidated_at is None
        assert c2.cart_snapshot["total_amount"] == "361.00"

    # Cart mutation invalidates cid2
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 10})
    with SessionLocal() as db:
        c2_after = db.get(OrderConfirmation, cid2)
        assert c2_after is not None and c2_after.invalidated_at is not None

    # Total > 2000 triggers requires_extra_confirmation
    p3 = client.post("/api/orders/preview", headers=headers)
    assert p3.status_code == 200
    assert Decimal(str(p3.json()["total_amount"])) == Decimal("2166.00")
    assert p3.json()["requires_extra_confirmation"] is True


def test_stale_price_closed_restaurant_and_budget_rejection(env: tuple[TestClient, sessionmaker]) -> None:
    client, SessionLocal = env
    token = _eval_token(client, budget=300)
    headers = {"Authorization": f"Bearer {token}"}

    # Budget enforced at add-to-cart (361.00 > 300.00)
    assert (
        client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2}).status_code
        == 400
    )

    # Allow adding, then lower budget so preview also rejects (361.00 > 300.00)
    client.patch("/api/profile", headers=headers, json={"default_budget": 500})
    assert (
        client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 2}).status_code
        == 200
    )
    client.patch("/api/profile", headers=headers, json={"default_budget": 300})
    assert client.post("/api/orders/preview", headers=headers).status_code == 400

    # Raise budget, then change dish price -> 409 stale price
    client.patch("/api/profile", headers=headers, json={"default_budget": 1000})
    with SessionLocal() as db:
        dish = db.get(Dish, "D0001")
        assert dish is not None
        dish.price = Decimal("199.00")
        db.commit()
    assert client.post("/api/orders/preview", headers=headers).status_code == 409

    # Close restaurant -> 400
    with SessionLocal() as db:
        rest = db.get(Restaurant, "R001")
        assert rest is not None
        rest.is_open = False
        db.commit()
    assert client.post("/api/orders/preview", headers=headers).status_code == 400
