"""Isolated tests for order placement, replay/expiry, high-value, lifecycle, and cancellation."""

from __future__ import annotations

import uuid
from collections.abc import Generator
from datetime import datetime, timedelta, timezone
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
                price=Decimal("250.00"),
                prep_minutes=10,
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


def _eval_token(client: TestClient, budget: float = 10000) -> str:
    res = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": budget},
    )
    assert res.status_code == 200
    return res.json()["token"]


def test_place_order_replay_and_cross_user_isolation(env: tuple[TestClient, sessionmaker]) -> None:
    client, _ = env
    token_a = _eval_token(client)
    token_b = _eval_token(client)
    ha = {"Authorization": f"Bearer {token_a}"}
    hb = {"Authorization": f"Bearer {token_b}"}

    client.post("/api/cart/items", headers=ha, json={"dish_id": "D0001", "quantity": 2})
    cid = client.post("/api/orders/preview", headers=ha).json()["confirmation_id"]

    # User B cannot use User A's confirmation_id
    assert client.post("/api/orders", headers=hb, json={"confirmation_id": cid}).status_code in (400, 404)

    # User A places order -> 201, cart cleared
    placed = client.post("/api/orders", headers=ha, json={"confirmation_id": cid})
    assert placed.status_code == 201
    order_data = placed.json()
    assert order_data["status"] == "PLACED"
    assert Decimal(str(order_data["total_amount"])) == Decimal("500.00")
    assert client.get("/api/cart", headers=ha).json()["items"] == []

    # Replay same confirmation_id -> rejected (400 or 409)
    assert client.post("/api/orders", headers=ha, json={"confirmation_id": cid}).status_code in (400, 409)

    # User B cannot track, cancel, or advance User A's order
    oid = order_data["id"]
    assert client.get(f"/api/orders/{oid}", headers=hb).status_code == 404
    assert client.post(f"/api/orders/{oid}/cancel", headers=hb).status_code == 404
    assert client.post(f"/api/orders/{oid}/advance", headers=hb).status_code == 404


def test_high_value_extra_confirmation_and_failure_preserves_cart(env: tuple[TestClient, sessionmaker]) -> None:
    client, SessionLocal = env
    token = _eval_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    # 9 * 250 = 2250 (> 2000)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 9})
    cid = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

    # Without extra_confirmed=true on step 1 -> 400, returns NEW second_confirmation_id & cart intact
    fail = client.post("/api/orders", headers=headers, json={"confirmation_id": cid, "extra_confirmed": False})
    assert fail.status_code == 400
    fail_body = fail.json()
    assert fail_body["requires_extra_confirmation"] is True
    step2_id = fail_body["second_confirmation_id"]
    assert step2_id != cid
    assert len(client.get("/api/cart", headers=headers).json()["items"]) == 1

    # Passing extra_confirmed=true with the FIRST confirmation_id MUST fail (invalidated)
    bypass = client.post("/api/orders", headers=headers, json={"confirmation_id": cid, "extra_confirmed": True})
    assert bypass.status_code in (400, 409)

    # Step 2 without extra_confirmed=true -> 400
    no_flag = client.post("/api/orders", headers=headers, json={"confirmation_id": step2_id, "extra_confirmed": False})
    assert no_flag.status_code == 400

    # Step 2 WITH extra_confirmed=true -> 201
    ok = client.post("/api/orders", headers=headers, json={"confirmation_id": step2_id, "extra_confirmed": True})
    assert ok.status_code == 201


def test_expired_confirmation_rejected(env: tuple[TestClient, sessionmaker]) -> None:
    client, SessionLocal = env
    token = _eval_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    cid = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]

    with SessionLocal() as db:
        conf = db.get(OrderConfirmation, uuid.UUID(cid))
        assert conf is not None
        conf.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()

    assert client.post("/api/orders", headers=headers, json={"confirmation_id": cid}).status_code == 400


def test_lifecycle_and_cancellation_rules(env: tuple[TestClient, sessionmaker]) -> None:
    client, _ = env
    token = _eval_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Order 1: advance PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    cid1 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    oid1 = client.post("/api/orders", headers=headers, json={"confirmation_id": cid1}).json()["id"]

    for expected in ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]:
        res = client.post(f"/api/orders/{oid1}/advance", headers=headers)
        assert res.status_code == 200
        assert res.json()["status"] == expected
        if expected == "PREPARING":
            # Cannot cancel once PREPARING
            assert client.post(f"/api/orders/{oid1}/cancel", headers=headers).status_code == 409

    # Cannot advance past DELIVERED
    assert client.post(f"/api/orders/{oid1}/advance", headers=headers).status_code == 409

    # Order 2: cancel in PLACED
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001", "quantity": 1})
    cid2 = client.post("/api/orders/preview", headers=headers).json()["confirmation_id"]
    oid2 = client.post("/api/orders", headers=headers, json={"confirmation_id": cid2}).json()["id"]
    cancel_res = client.post(f"/api/orders/{oid2}/cancel", headers=headers)
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"
    assert client.post(f"/api/orders/{oid2}/advance", headers=headers).status_code == 409
