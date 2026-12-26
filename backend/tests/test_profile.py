"""Isolated tests for user profile retrieval and partial updates."""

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


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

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


def _register(client: TestClient, email: str, city: str = "Bengaluru") -> str:
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "city": city,
            "diet": "veg",
            "allergens": ["peanut"],
            "default_budget": 300,
        },
    )
    assert res.status_code == 201
    return res.json()["access_token"]


def test_profile_requires_auth(client: TestClient) -> None:
    assert client.get("/api/profile").status_code == 401
    assert client.patch("/api/profile", json={"city": "Pune"}).status_code == 401


def test_read_and_update_own_profile(client: TestClient) -> None:
    token = _register(client, "user1@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    res = client.get("/api/profile", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["email"] == "user1@example.com"
    assert "password_hash" not in body
    assert body["diet"] == "veg"

    patch = client.patch(
        "/api/profile",
        headers=headers,
        json={
            "diet": "jain",
            "allergens": ["Dairy", "Soy"],
            "city": "Mumbai",
            "default_budget": 450,
            "delivery_address": "123 Marine Drive",
            "lat": 18.943,
            "lng": 72.823,
        },
    )
    assert patch.status_code == 200
    updated = patch.json()
    assert updated["diet"] == "jain"
    assert updated["allergens"] == ["dairy", "soy"]
    assert updated["city"] == "Mumbai"
    assert updated["default_budget"] == 450.0
    assert updated["delivery_address"] == "123 Marine Drive"
    assert updated["lat"] == 18.943
    assert updated["lng"] == 72.823


def test_partial_update_preserves_omitted_fields(client: TestClient) -> None:
    token = _register(client, "partial@example.com", city="Delhi")
    headers = {"Authorization": f"Bearer {token}"}

    res = client.patch("/api/profile", headers=headers, json={"default_budget": 500})
    assert res.status_code == 200
    data = res.json()
    assert data["default_budget"] == 500.0
    assert data["city"] == "Delhi"
    assert data["diet"] == "veg"
    assert data["allergens"] == ["peanut"]


def test_invalid_diet_budget_and_coordinates(client: TestClient) -> None:
    token = _register(client, "invalid@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    assert client.patch("/api/profile", headers=headers, json={"diet": "keto"}).status_code == 422
    assert client.patch("/api/profile", headers=headers, json={"default_budget": 0}).status_code == 422
    assert client.patch("/api/profile", headers=headers, json={"default_budget": -50}).status_code == 422
    assert client.patch("/api/profile", headers=headers, json={"lat": 95}).status_code == 422
    assert client.patch("/api/profile", headers=headers, json={"lng": -200}).status_code == 422


def test_cross_user_isolation(client: TestClient) -> None:
    token_a = _register(client, "a@example.com", city="Bengaluru")
    token_b = _register(client, "b@example.com", city="Chennai")

    client.patch(
        "/api/profile",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"city": "Hyderabad", "default_budget": 999},
    )

    res_b = client.get("/api/profile", headers={"Authorization": f"Bearer {token_b}"})
    assert res_b.status_code == 200
    assert res_b.json()["email"] == "b@example.com"
    assert res_b.json()["city"] == "Chennai"
    assert res_b.json()["default_budget"] == 300.0
