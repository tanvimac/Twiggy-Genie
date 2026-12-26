# Twiggy Genie — Architecture

## System Overview

Twiggy Genie consists of three main components backed by Neon PostgreSQL:
1. **Twiggy Commerce API (FastAPI + SQLAlchemy + Alembic)** — Authentication (7-day eval tokens), canonical allergen normalization (`app/core/allergens.py`), user profiles, saved addresses & favorites, restaurant/dish search with Haversine ETA, user-scoped carts, order preview/two-step confirmation, elapsed-time auto-advancing order simulator, usual-order suggestions, tracking, and cancellation.
2. **Twiggy MCP Server (`/mcp` and `/mcp/`, Official Python MCP SDK)** — Stateless Streamable HTTP endpoint with no 307 redirect, authenticated per user via Bearer JWT. Exposes the 8 required tools plus `remove_from_cart` and `clear_cart`, all returning typed Pydantic `outputSchema` models with untrusted restaurant `description` fields removed and proper MCP `isError=True` error reporting.
3. **Genie Web Agent (React + TypeScript + Vite)** — Live LLM tool-calling agent over MCP (`gemini-3.5-flash-lite` default, with Groq/OpenRouter/Ollama/deterministic fallback support), real-time SSE streaming (`/api/agent/chat/stream`), live order status SSE (`/api/agent/orders/{id}/stream`), visible collapsible MCP tool trace, fallback/AI mode badge, live cart, and order tracking.

## Request & Safety Architecture

```text
Browser (React + Vite) ──POST /api/agent/chat/stream──▶ GenieAgent
                                                             │
                                                             ├── Code-enforced state machines:
                                                             │     • pending_confirmation (2-step > ₹2,000)
                                                             │     • pending_swap / pending_budget_confirm
                                                             │     • session_allergens / session_diet
                                                             │
                                                             └── Native LLM tool-calling loop
                                                                   (place_order EXCLUDED from LLM tools)
                                                                         │
                                                                         ▼ Streamable HTTP (Bearer JWT)
MCP Client (Claude / Cursor / Inspector) ──POST /mcp──▶ NoRedirectMCPPathMiddleware
                                                             │
                                                             ▼
                                                        MCPAuthMiddleware
                                                             │ (ContextVar user_id)
                                                             ▼
                                                        MCP Tools (typed Pydantic outputs,
                                                                   NO description field,
                                                                   isError=True on failure)
                                                             │
                                                             ▼
                                                        Commerce Services (Neon PostgreSQL)
```

## Design & Walkthrough Q&A

### 1. Why `confirmation_id` Lives in Code (Not Only in Prompts)
An LLM prompt cannot enforce transactional or financial safety—an injected restaurant name or ambiguous user reply could trick a model into calling `place_order` prematurely. `place_order` is intentionally **excluded** from the tools exposed to the LLM. Instead, `order_service.preview_order()` creates a cryptographically random, user-bound, cart-snapshot-bound, 5-minute-expiring `confirmation_id` stored in `order_confirmations`.
- Code invokes `place_order` **only** after an explicit human `"yes"` on a later turn.
- For orders above ₹2,000, the **first** `place_order` call is **always rejected** (even if `extra_confirmed=True` is supplied), invalidates the step-1 confirmation, and persists a brand-new `second_confirmation_id`. Only a subsequent call with that step-2 ID and `extra_confirmed=True` atomically consumes it and creates the order.

### 2. How the Agent Decides to Ask vs. Act
- **Ask (`needs_clarification=True`):** Ambiguous requests (e.g., `"I'm hungry"`), unavailable dataset fields (`ingredients`, `calories`, `nutrition`, `halal`, `phone`), unsafe requests (offering a safe alternative), budget-exceeding quantity edits (warning before changing), swap proposals, and checkout previews awaiting explicit `"yes"` confirmation.
- **Act (MCP Tool Call):** Actionable search, menu, cart, preview, track, and cancel requests invoke the authenticated MCP tools directly via Streamable HTTP and ground every fact in the returned JSON.

### 3. One Real Eval Failure & What Was Changed
During our first live Gemini evaluation run (`gemini-3-flash-preview`), turn 2 after a `functionCall` returned **HTTP 400 Bad Request**, causing the agent to fall back to deterministic mode. Inspecting the API response revealed that Gemini 3 includes a `thoughtSignature` inside `functionCall` parts that must be replayed verbatim on subsequent turns, and expects parallel `functionResponse` parts grouped into one `user` message. We fixed `_gemini_chat_with_tools` in `backend/app/agent/llm_provider.py` to replay `raw_parts` verbatim and group consecutive `functionResponse` parts, and moved the Gemini API key out of the query string into the `x-goog-api-key` header.
