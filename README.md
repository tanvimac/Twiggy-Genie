# Twiggy Genie

AI-powered food-commerce backend, authenticated remote MCP server, and Genie web agent built on the official `twiggy_genie_v1` dataset (120 restaurants, 3,000 dishes, 40 intents).

## Live Deployment URLs

| Service | URL |
| --- | --- |
| **Frontend (React + Vite)** | https://twiggy-genie-two-pi.vercel.app |
| **Backend API (FastAPI)** | https://twiggy-genie-jgee.onrender.com |
| **MCP Endpoint (Streamable HTTP)** | https://twiggy-genie-jgee.onrender.com/mcp |

## Setup (Backend)

1. Create and activate the Python 3.13 virtual environment:
   ```bash
   cd backend
   python3.13 -m venv .venv
   .venv/bin/pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` in the project root and set `DATABASE_URL` (Neon free-tier PostgreSQL) and `JWT_SECRET_KEY`. Optionally set `OLLAMA_MODEL` (for free local Ollama) or `GEMINI_API_KEY` / `GROQ_API_KEY` / `OPENROUTER_API_KEY` (for live cloud LLM reasoning).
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
- **Tools exposed (8):** `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "http://localhost:8000/mcp",
        "--header",
        "Authorization: Bearer <YOUR_EVAL_OR_USER_JWT>"
      ]
    }
  }
}
```

### Cursor (`.cursor/mcp.json`)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "http://localhost:8000/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_EVAL_OR_USER_JWT>"
      }
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```
In the Inspector UI, select **Transport Type:** `Streamable HTTP`, **URL:** `http://localhost:8000/mcp`, and add header `Authorization: Bearer <YOUR_EVAL_OR_USER_JWT>`.

## Order Lifecycle Simulator (M2)

Orders progress along `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (or `CANCELLED` from `PLACED`/`ACCEPTED`). Evaluators can advance an active order step-by-step using:

```bash
curl -X POST "http://localhost:8000/api/orders/<ORDER_ID>/advance" \
  -H "Authorization: Bearer <YOUR_EVAL_OR_USER_JWT>"
```

## Running Tests

```bash
cd backend
PYTHONPATH=. .venv/bin/pytest -v
```

## Eval Results (Official 40 Intents + Generalization — M6)

Runs against an isolated in-memory SQLite DB seeded with the real `dataset/restaurants.json` (120) and `dataset/dishes.json` (3,000) over the real Streamable HTTP `/mcp/` server and client (never touches Neon):

```bash
cd backend
# Deterministic / Dataset-grounded NLU mode (default)
PYTHONPATH=. .venv/bin/python -m eval.run_eval --mode deterministic

# Live LLM mode (uses configured GEMINI_API_KEY / GROQ_API_KEY / OPENROUTER_API_KEY / Ollama if available; falls back honestly if not)
PYTHONPATH=. .venv/bin/python -m eval.run_eval --mode llm
```

| Mode | Suite | Passed | Constraint Violations | Avg Tool Calls | Avg / p95 Latency | Estimated Cost |
| --- | --- | --- | --- | --- | --- | --- |
| `deterministic_mcp_e2e` | Official 40 Intents (`eval/run_eval.py`) | `40 / 40 (100.0%)` | `0` | `4.47` | `222.08 ms` / `488.64 ms` | `₹0.00` |
| `deterministic_fallback` | 23 Unseen Generalization (`eval/run_generalization_eval.py`) | `23 / 23 (100.0%)` | `0` | `3.26` | `120.77 ms` / `349.68 ms` | `₹0.00` |
| `deterministic_fallback` | 55 Varied Questions (`eval/run_50_plus_eval.py`) | `55 / 55 (100.0%)` | `0` | `2.16` | `178.82 ms` / `646.86 ms` | `₹0.00` |
| `live_llm` (Ollama / Gemini / Groq / OpenRouter) | Official 40 Intents (`--mode llm`) | *Not run locally (no API key or Ollama model configured)* | — | — | — | — |

### Real Eval Failure Diagnosed & Fixed
During unseen-question evaluation, `"The second option"` after a dish search accidentally triggered a restaurant menu lookup (`Spice Kitchen 15`), and `"Make it cheaper"` triggered the `"make it"` quantity follow-up (`add_to_cart`) instead of sorting for cheaper dishes. We fixed both in `backend/app/agent/genie.py` by tracking `state.last_mode` (`"dishes"` vs `"restaurants"`) for ordinal resolution and requiring an explicit numeric/word quantity for `"make it <N>"` follow-ups.

## Database Migrations (Applied to Neon)

Both Alembic migrations (`a9b542a5554e_initial_schema` and `b7d1e4f2c901_favorites_and_addresses`) are included and applied. To verify or apply on a fresh database:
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

Open `http://localhost:5173`. In local development, Vite proxies `/api/*` requests to `http://localhost:8000`; in production (e.g., Vercel via `frontend/vercel.json`), set `VITE_API_BASE_URL` to your deployed FastAPI backend URL.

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
