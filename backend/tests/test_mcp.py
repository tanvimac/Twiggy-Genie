"""Isolated tests for the authenticated Streamable HTTP MCP server at /mcp."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import app.mcp.server as mcp_mod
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

    orig_factory = mcp_mod.session_factory
    mcp_mod.session_factory = TestingSessionLocal
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    mcp_mod.session_factory = orig_factory


def _eval_token(client: TestClient, diet: str = "veg", budget: float = 10000) -> str:
    res = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": [], "city": "Bengaluru", "budget": budget},
    )
    assert res.status_code == 200
    return res.json()["token"]


def _mcp_call(client: TestClient, token: str, method: str, params: dict | None = None, req_id: int = 1) -> dict:
    res = client.post(
        "/mcp/",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "Host": "localhost:8000",
        },
        json={"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}},
    )
    assert res.status_code == 200, res.text
    if res.headers.get("content-type", "").startswith("text/event-stream"):
        import json as _json
        for line in res.text.splitlines():
            if line.startswith("data: "):
                return _json.loads(line[6:])
    return res.json()


def test_mcp_rejects_missing_and_invalid_tokens(client: TestClient) -> None:
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    assert client.post("/mcp", json=payload).status_code == 401
    assert (
        client.post(
            "/mcp",
            headers={"Authorization": "Bearer invalid.jwt.token"},
            json=payload,
        ).status_code
        == 401
    )


def test_mcp_lists_exact_eight_tools(client: TestClient) -> None:
    token = _eval_token(client)
    data = _mcp_call(client, token, "tools/list")
    names = {t["name"] for t in data["result"]["tools"]}
    assert names == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }


def test_mcp_end_to_end_order_flow_and_isolation(client: TestClient) -> None:
    token_a = _eval_token(client)
    token_b = _eval_token(client)

    # 1. search_restaurants & get_menu
    sr = _mcp_call(client, token_a, "tools/call", {"name": "search_restaurants", "arguments": {"city": "Bengaluru"}})
    assert sr["result"]["structuredContent"]["restaurants"][0]["id"] == "R001"

    gm = _mcp_call(client, token_a, "tools/call", {"name": "get_menu", "arguments": {"restaurant_id": "R001"}})
    assert "dishes" in gm["result"]["structuredContent"], gm
    assert gm["result"]["structuredContent"]["dishes"][0]["id"] == "D0001"

    # 2. add_to_cart & view_cart
    ac = _mcp_call(client, token_a, "tools/call", {"name": "add_to_cart", "arguments": {"dish_id": "D0001", "quantity": 9}})
    assert ac["result"]["structuredContent"]["subtotal"] == 2250.0

    vc = _mcp_call(client, token_a, "tools/call", {"name": "view_cart", "arguments": {}})
    assert vc["result"]["structuredContent"]["items"][0]["quantity"] == 9

    # 3. preview_order -> high-value (>2000)
    po = _mcp_call(client, token_a, "tools/call", {"name": "preview_order", "arguments": {}})
    cid = po["result"]["structuredContent"]["confirmation_id"]
    assert po["result"]["structuredContent"]["requires_extra_confirmation"] is True

    # 4. place_order without extra_confirmed fails safely; with extra_confirmed=True succeeds
    fail_po = _mcp_call(client, token_a, "tools/call", {"name": "place_order", "arguments": {"confirmation_id": cid}})
    assert "error" in fail_po["result"]["structuredContent"]

    ok_po = _mcp_call(
        client,
        token_a,
        "tools/call",
        {"name": "place_order", "arguments": {"confirmation_id": cid, "extra_confirmed": True}},
    )
    oid = ok_po["result"]["structuredContent"]["id"]
    assert ok_po["result"]["structuredContent"]["status"] == "PLACED"

    # 5. Cross-user isolation: User B cannot track or cancel User A's order
    tr_b = _mcp_call(client, token_b, "tools/call", {"name": "track_order", "arguments": {"order_id": oid}})
    assert tr_b["result"]["structuredContent"]["status_code"] == 404

    # 6. User A tracks and cancels order
    tr_a = _mcp_call(client, token_a, "tools/call", {"name": "track_order", "arguments": {"order_id": oid}})
    assert tr_a["result"]["structuredContent"]["status"] == "PLACED"

    ca_a = _mcp_call(client, token_a, "tools/call", {"name": "cancel_order", "arguments": {"order_id": oid}})
    assert ca_a["result"]["structuredContent"]["status"] == "CANCELLED"
