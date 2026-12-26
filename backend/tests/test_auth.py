"""Isolated tests for authentication, JWT verification, and /api/eval/token."""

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


def test_register_and_duplicate_email(client: TestClient) -> None:
    payload = {
        "email": "Alice@Example.com",
        "password": "StrongPassword123!",
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": ["Peanut"],
        "default_budget": 350,
    }
    res = client.post("/api/auth/register", json=payload)
    assert res.status_code == 201
    data = res.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["user"]["email"] == "alice@example.com"
    assert data["user"]["allergens"] == ["peanut"]

    dup = client.post("/api/auth/register", json=payload)
    assert dup.status_code == 409


def test_login_valid_and_invalid_credentials(client: TestClient) -> None:
    client.post(
        "/api/auth/register",
        json={
            "email": "bob@example.com",
            "password": "SecretPassword123!",
            "city": "Mumbai",
        },
    )

    ok = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "SecretPassword123!"},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]

    bad = client.post(
        "/api/auth/login",
        json={"email": "bob@example.com", "password": "WrongPassword"},
    )
    assert bad.status_code == 401


def test_eval_token_creates_fresh_user_and_authenticates(client: TestClient) -> None:
    payload = {
        "diet": "jain",
        "allergens": ["peanut", "dairy"],
        "city": "Delhi",
        "budget": 400,
    }
    res1 = client.post("/api/eval/token", json=payload)
    res2 = client.post("/api/eval/token", json=payload)
    assert res1.status_code == 200
    assert res2.status_code == 200
    t1 = res1.json()["token"]
    t2 = res2.json()["token"]
    assert set(res1.json().keys()) == {"token"}
    assert t1 and t2

    me1 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t1}"})
    me2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"})
    assert me1.status_code == 200
    assert me2.status_code == 200
    assert me1.json()["id"] != me2.json()["id"]
    assert me1.json()["is_eval"] is True
    assert me1.json()["diet"] == "jain"


def test_protected_route_rejects_missing_or_invalid_token(client: TestClient) -> None:
    assert client.get("/api/auth/me").status_code == 401
    assert (
        client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code
        == 401
    )
