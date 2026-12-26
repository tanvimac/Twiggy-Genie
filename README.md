# Twiggy Genie

AI-powered food-commerce backend, authenticated remote MCP server, and Genie web agent built on the official `twiggy_genie_v1` dataset (120 restaurants, 3,000 dishes, 40 intents).

## Live Deployment URLs

| Service | URL |
| --- | --- |
| **Frontend (React + Vite)** | https://twiggy-genie-two-pi.vercel.app |
| **Backend API (FastAPI)** | https://twiggy-genie-jgee.onrender.com |
| **MCP Endpoint (Streamable HTTP)** | https://twiggy-genie-jgee.onrender.com/mcp |

## Connecting to the Live MCP Server (`/mcp`)

Both `/mcp` and `/mcp/` work directly over Streamable HTTP with **no 307 redirect**.

- **Obtain a 7-day evaluation token:**
  ```bash
  curl -X POST https://twiggy-genie-jgee.onrender.com/api/eval/token \
    -H "Content-Type: application/json" \
    -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
  ```
- **Tools exposed (10):**
  - 8 required: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
  - 2 convenience cart tools: `remove_from_cart`, `clear_cart`
  - All tools return typed Pydantic `outputSchema` models (no untrusted restaurant `description` fields) and report errors via proper MCP `isError=True`.

### Claude Desktop (`claude_desktop_config.json`)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "https://twiggy-genie-jgee.onrender.com/mcp",
        "--header",
        "Authorization: Bearer <YOUR_EVAL_TOKEN>"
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
      "url": "https://twiggy-genie-jgee.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer <YOUR_EVAL_TOKEN>"
      }
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```
Select **Transport Type:** `Streamable HTTP`, **URL:** `https://twiggy-genie-jgee.onrender.com/mcp`, and header `Authorization: Bearer <YOUR_EVAL_TOKEN>`.

## Environment Variables

| Variable | Purpose | Default |
| --- | --- | --- |
| `DATABASE_URL` | PostgreSQL connection URL (Neon free tier) | required |
| `JWT_SECRET_KEY` | Signing secret for JWT tokens | required |
| `FRONTEND_ORIGIN` | Allowed CORS origin(s), comma-separated | `http://localhost:5173` |
| `LLM_PROVIDER` | Preferred provider (`gemini`, `groq`, `openrouter`, `ollama`) | auto |
| `GEMINI_API_KEY` | Google AI Studio key (free tier) | optional |
| `GEMINI_MODEL` | Gemini model with native tool calling | `gemini-3.5-flash-lite` |
| `GROQ_API_KEY` | Groq API key | optional |
| `GROQ_MODEL` | Groq model with tool calling | `openai/gpt-oss-20b` |
| `OPENROUTER_API_KEY` | OpenRouter API key | optional |
| `OPENROUTER_MODEL` | OpenRouter model | `openai/gpt-oss-20b:free` |
| `OLLAMA_BASE_URL` | Local Ollama endpoint | `http://localhost:11434` |
| `OLLAMA_MODEL` | Local Ollama model name | optional |
| `ORDER_AUTO_ADVANCE_SECONDS` | Auto simulator interval per stage (0 disables) | `30` |
| `EVAL_TOKEN_EXPIRE_MINUTES` | Eval token lifetime | `10080` (7 days) |

## Order Lifecycle Simulator (M2)

Orders automatically progress along `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` based on elapsed time since `created_at` (interval set by `ORDER_AUTO_ADVANCE_SECONDS`). It survives server restarts and never moves `CANCELLED` orders.

Manual step-advance is also available:
```bash
curl -X POST "https://twiggy-genie-jgee.onrender.com/api/orders/<ORDER_ID>/advance" \
  -H "Authorization: Bearer <YOUR_EVAL_TOKEN>"
```

## Honest End-to-End Evaluation Results (M6)

Runs all 40 official intents from `dataset/intents.json` against an isolated SQLite DB seeded with the real 120 restaurants and 3,000 dishes over the real Streamable HTTP `/mcp` server and client. Checks actual returned dishes, cart items, previews, and totals against the dataset for diet, normalized allergens, `max_total`, confirmation flow, and prompt-injection resistance.

```bash
cd backend
PYTHONPATH=. .venv/bin/python -m eval.run_eval --mode llm --limit 40 --delay 1.0
PYTHONPATH=. .venv/bin/python -m eval.run_eval --mode deterministic --limit 40
```

| Mode | Model | Intents Evaluated | Honest Pass (Useful + Safe) | Constraint Violations | Avg Tool Calls | Avg / p95 Latency | Est. List Cost / Free Tier |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Live Gemini** (initial 40-intent run + slow retries + `#6` re-run) | `gemini-3.5-flash-lite` | `36 / 40` | `36 / 36 (100.0%)`* | `0` | `2.45` | `8,203.51 ms` / `17,282.77 ms` | `₹2.70` / `₹0.00` |
| **Deterministic Fallback** (remaining 429 rate-limited cases) | Rule-based fallback | `4 / 40` (`19, 24, 25, 26`) | `4 / 4 (100.0%)` | `0` | `1.75` | `—` | `₹0.00` / `₹0.00` |
| **Full Deterministic Run** (`--mode deterministic`) | Rule-based fallback | `40 / 40` | `40 / 40 (100.0%)` | `0` | `1.00` | `53.34 ms` / `67.95 ms` | `₹0.00` / `₹0.00` |

*\*Honest audit notes:*
- *All 12 "not available" replies (`3, 5, 10, 12, 17, 19, 24, 26, 31, 33, 34, 40`) plus `15, 20, 29, 38` were audited against `dataset/restaurants.json` and `dataset/dishes.json`: every one had **`0 hits`** in the user's city/diet/allergen profile.*
- *After raising `max_steps` from `6` to `8`, intents `15, 20, 29, 38` all completed cleanly on live `gemini-3.5-flash-lite` with honest replies. Intent **`#6`** (`"order from Spice House 7, whatever they recommend"`) initially substituted **`Spice Kitchen 79`** when `Spice House 7` had 0 hits; after adding both a prompt rule and a code-level `add_to_cart` substitution guardrail, re-running `#6` live on `gemini-3.5-flash-lite` refused to substitute (`CART_ITEMS: 0`: `"I couldn't find a restaurant named \"Spice House 7\" in your city. Would you like me to search for similar restaurants or something else?"`).*
- *Saved reports: `backend/eval/results_live.json`, `backend/eval/retry_10_live.json`, `backend/eval/retry_5_max8.json`, and `backend/eval/results.json`.*

### Test Suites Verified
- **Backend (`pytest`, nothing deselected, fallback mode):** `54 passed, 1 warning in 20.31s`
- **Frontend (`npm test`):** `4 test files passed, 19 passed (19)`
- **Frontend production build (`npm run build`):** `tsc -b && vite build` succeeded (`1587 modules transformed`)

### Real Eval Failure Diagnosed & Fixed
On our first live Gemini tool-calling run (`gemini-3-flash-preview`), turn 2 after a `functionCall` returned **HTTP 400 Bad Request** and dropped into fallback mode. Inspecting the response showed Gemini 3 includes a `thoughtSignature` inside `functionCall` parts that must be replayed verbatim on subsequent turns, and requires parallel `functionResponse` parts grouped in a single `user` message. We fixed `_gemini_chat_with_tools` in `backend/app/agent/llm_provider.py` and preserved `raw_parts` in `backend/app/agent/genie.py` (and moved the API key from URL query string to the `x-goog-api-key` header so it never appears in logs).

## Local Development

### Backend
```bash
cd backend
python3.13 -m venv .venv
.venv/bin/pip install -r requirements.txt
PYTHONPATH=. .venv/bin/alembic upgrade head
PYTHONPATH=. .venv/bin/python -m app.db.seed
PYTHONPATH=. .venv/bin/uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run dev
npm test
npm run build
```

In production (Vercel via `frontend/vercel.json`), set `VITE_API_BASE_URL` to your deployed backend URL.
