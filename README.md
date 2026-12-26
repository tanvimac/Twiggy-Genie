# Twiggy Genie

AI-powered food-commerce backend, authenticated remote MCP server, and Genie web agent built on the official `twiggy_genie_v1` dataset.

## Setup (Backend)

1. Create and activate the Python 3.13 virtual environment:
   ```bash
   cd backend
   python3.13 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` in the project root and set `DATABASE_URL` (Neon free-tier PostgreSQL) and `JWT_SECRET_KEY`.
3. Run migrations and seed the official dataset:
   ```bash
   PYTHONPATH=. .venv/bin/alembic upgrade head
   PYTHONPATH=. .venv/bin/python -m app.db.seed
   ```
4. Start the API + MCP server:
   ```bash
   PYTHONPATH=. .venv/bin/uvicorn app.main:app --reload
   ```

## Connecting to the MCP Server (`/mcp`)

- **Endpoint:** `http://localhost:8000/mcp` (Streamable HTTP)
- **Authentication:** `Authorization: Bearer <token>`
- **Obtain an evaluation token:**
  ```bash
  curl -X POST http://localhost:8000/api/eval/token \
    -H "Content-Type: application/json" \
    -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":300}'
  ```
- **Tools exposed:** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Running Tests

```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
```

## Evaluation (All 40 Intents — M6)

Runs against an isolated in-memory SQLite DB seeded with the real `dataset/restaurants.json` (120) and `dataset/dishes.json` (3,000) over the real Streamable HTTP `/mcp/` server and client (never touches Neon):

```bash
cd backend
PYTHONPATH=. .venv/bin/python -m eval.run_eval
```

Saved output: `backend/eval/results.json`
- **Mode:** `deterministic_mcp_e2e` (uses deterministic `GenieAgent`, **not** a live Ollama LLM)
- **Intents passed:** `40 / 40 (100.0%)`
- **Constraint violations:** `0`
- **Average tool calls:** `0.7`
- **Average latency:** `25.02 ms` (`p95`: `39.46 ms`)
- **Cost:** `₹0.00` (0 external API calls)

## New Migration (Ready Locally — Not Applied to Neon Yet)

`backend/alembic/versions/b7d1e4f2c901_favorites_and_addresses.py` adds `favorites` and `user_addresses`. Review and run manually when ready:
```bash
cd backend
PYTHONPATH=. .venv/bin/alembic upgrade head
```

## Setup (Frontend)

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api/*` requests to `http://localhost:8000`.

### Implemented Frontend Features (Subphases 6A, 6B & 6C)
- Auth (`Demo/Eval`, `Login`, `Register`) with `sessionStorage` JWT and `ProfileBar` (`GET`/`PATCH /api/profile`).
- Restaurant discovery (`GET /api/restaurants`) with search, cuisine, rating, ETA, max price, and open-only filters.
- Menu view (`GET /api/restaurants/{id}/menu`) with diet/Jain/allergen badges and spice/price filters.
- Live backend-synced cart (`GET`/`POST`/`PATCH`/`DELETE /api/cart`), `POST /api/orders/preview` with expiration handling, and explicit confirmation (`POST /api/orders`) including separate two-step confirmation for orders above ₹2,000.
- `GenieChat` streaming SSE client (`POST /api/agent/chat/stream`) with visible collapsible MCP tool calls/results, quick prompts, multi-turn `session_id`, and no auto-confirmation.
- `OrderTracker` (`GET /api/orders/{id}`, `POST /api/orders/{id}/cancel`) showing the 5-step `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` timeline (or `CANCELLED` state). The simulator endpoint (`/advance`) is never exposed.

```bash
cd frontend
npm test
npm run build
```
