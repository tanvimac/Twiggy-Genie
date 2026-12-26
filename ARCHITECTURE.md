# Twiggy Genie — Architecture

## System Overview

Twiggy Genie consists of three main components backed by Neon PostgreSQL:
1. **Twiggy Commerce API (FastAPI + SQLAlchemy + Alembic)** — Authentication, user profiles, restaurant/dish search with Haversine ETA, user-scoped carts, order preview/confirmation, order placement, tracking, cancellation, and eval/dev simulator.
2. **Twiggy MCP Server (`/mcp`, Official Python MCP SDK)** — Stateless Streamable HTTP endpoint authenticated per user via Bearer JWT.
3. **Genie Web Agent (React + TypeScript + Vite)** — Subphase 6A scaffolding, authentication, and profile management implemented; discovery, chat, cart, and order tracking planned in Subphases 6B–6C.

## Frontend Architecture & Authentication Flow (Subphase 6A)

```text
Browser (React + Vite :5173)
  │
  ├── AuthModal (Demo/Eval, Login, Register)
  │     └── POST /api/eval/token | /api/auth/login | /api/auth/register
  │           └── Stores JWT in sessionStorage (never logged or displayed)
  │
  ├── AuthContext
  │     ├── Restores session on load via GET /api/profile
  │     └── Clears sessionStorage on HTTP 401 or Logout
  │
  └── ProfileBar
        └── GET /api/profile & PATCH /api/profile
```

## Frontend Discovery, Menu & Cart Flow (Subphase 6B)

- `RestaurantList` queries `GET /api/restaurants` (re-fetching when filters or user profile change) and treats descriptions as plain text.
- `MenuView` queries `GET /api/restaurants/{id}/menu` and disables adding when `is_open` is `false`.
- `CartPanel` renders the authoritative backend `CartResponse`, prevents concurrent mutations, clears stale previews on any cart change, disables expired confirmations, and requires one click (≤ ₹2,000) or two separate clicks (> ₹2,000) before calling `POST /api/orders` once (no automatic retry on network errors).
- `POST /api/orders/{id}/advance` (simulator) is never exposed in the UI.

## Frontend Genie SSE Chat & Order Tracking (Subphase 6C)

- `GenieChat` consumes `POST /api/agent/chat/stream` using `fetch` + `ReadableStream` + `TextDecoder`, safely handling split chunks, malformed JSON blocks, abort cleanup, and connection errors.
- Each `tool_call` and `tool_result` renders in a collapsible activity trace inside the chat turn without exposing JWTs or authorization headers.
- Cart state automatically refreshes after `add_to_cart`, `view_cart`, or `place_order` tool results; successful `place_order` results populate `OrderTracker`.
- `OrderTracker` uses `GET /api/orders/{id}` and `POST /api/orders/{id}/cancel` (`PLACED`/`ACCEPTED` only) and renders the 5-step lifecycle timeline.
- Mobile tabs (`Genie` / `Explore` / `Menu` / `Cart` / `Orders`) toggle CSS visibility so state is preserved across tab switches.

In development, Vite proxies `/api/*` requests directly to FastAPI at `http://localhost:8000` so the browser avoids CORS issues while keeping all validation and authorization on the backend.

## MCP Request & Authentication Flow

```text
MCP Client ──(POST /mcp, Authorization: Bearer <JWT>)──▶ MCPAuthMiddleware
                                                              │
                                                              ▼
                                                 decode_access_token(JWT)
                                                 + verify User in DB
                                                              │
                                                              ▼
                                                 ContextVar(current_mcp_user_id)
                                                              │
                                                              ▼
                                                 FastMCP Tool (own SessionLocal)
                                                              │
                                                              ▼
                                                 Commerce Services (shared rules)
```

- Every `/mcp` HTTP request is authenticated before reaching `FastMCP`.
- `current_mcp_user_id` (`ContextVar`) is set for the request and reset in a `finally` block.
- All 8 MCP tools call the exact same `app/services/` functions used by the REST API.
- `advance_order_status` (simulator) is **never** exposed as an MCP tool.

## Design & Walkthrough Q&A

### 1. Why `confirmation_id` Lives in Code (Not Only in Prompts)
An LLM prompt cannot enforce financial or transactional integrity—an injected restaurant description or ambiguous user message could trick a model into calling `place_order` prematurely. By generating a cryptographically random, user-bound, cart-snapshot-bound, 5-minute-expiring `confirmation_id` inside `order_service.preview_order()` (stored in `order_confirmations`) and atomically consuming it inside `order_service.place_order()` with `SELECT FOR UPDATE`, the backend guarantees that:
- `place_order` fails without a valid, unexpired, unconsumed `confirmation_id`.
- Any cart mutation or dish price change invalidates active confirmations.
- Orders above ₹2,000 require an explicit second confirmation (`extra_confirmed=True`).

### 2. How the Agent Decides to Ask vs. Act
- **Ask (`needs_clarification=True`):** When a request is ambiguous (e.g., `"I am hungry"`), asks about unavailable dataset fields (`ingredients`, `calories`, `halal`, `phone`), returns 0 matching dishes, or presents an order preview awaiting explicit user confirmation (`"yes"` / `"Confirm & Place Order"`).
- **Act (MCP Tool Call):** When intent and constraints are actionable (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `track_order`, `cancel_order`), `GenieAgent` invokes the authenticated MCP tool over `/mcp/` and grounds its reply strictly in the returned JSON.

### 3. One Eval Failure & What Was Changed
During unseen-question evaluation, `"The second option"` after a dish search accidentally triggered a restaurant menu lookup, and `"Make it cheaper"` triggered the `"make it"` quantity follow-up (`add_to_cart`) instead of sorting for cheaper dishes. We fixed both in `backend/app/agent/genie.py` by tracking `state.last_mode` (`"dishes"` vs. `"restaurants"`) for ordinal resolution and requiring an explicit numeric or word quantity for `"make it <N>"` follow-ups.
