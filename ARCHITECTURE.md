# Twiggy Genie: Architecture

![Architecture](docs/architecture.png)

Source: [docs/architecture.svg](docs/architecture.svg). A Mermaid version is at the end of this file.

## 1. The three pieces

| Piece | Where | What it does |
|---|---|---|
| **Twiggy Commerce API** | `backend/app/api/routes_*.py` → `backend/app/services/*` | Auth and profile, restaurant search with filters and ETA, menus, carts, order preview, confirmation and placement, tracking, cancellation, the order-status simulator, and live events (SSE). |
| **Twiggy MCP server** | `backend/app/mcp_server/server.py`, mounted at **`/mcp`** | Remote **Streamable HTTP** MCP server built on the official MCP Python SDK (`MCPServer`). Each user authenticates with a bearer token. It exposes 12 typed tools (8 required, plus `update_cart_item`, `clear_cart`, `get_my_profile`, `list_my_orders`). |
| **Genie** | Agent: `backend/app/agent/*`, served at `/api/chat`. UI: `frontend/` | Streaming chat agent. It calls **the same MCP tools over HTTP** with the user's own token, behind a code-level confirmation gate. The web UI shows the streamed reply, a readable tool-call trace, a live cart and live order tracking. |

All three run in **one FastAPI process** locally (`uvicorn app.main:app`). The MCP Starlette app is mounted under the FastAPI app, and Genie connects to it over loopback HTTP exactly as Claude Desktop would. Nothing about Genie is privileged: if Genie can do it, any MCP client can, with the same rules.

## 2. Layering

```
HTTP layer      api/routes_auth.py · api/routes_commerce.py · api/routes_chat.py · mcp_server/server.py
                (thin: parse → resolve user from bearer token → call a service → serialize)
Agent           agent/genie.py (loop) · agent/gate.py (confirmation gate) · agent/prompts.py
                agent/mcp_client.py · agent/llm/{gemini,azure_openai}.py (pluggable provider)
Domain          services/catalog.py · cart.py · orders.py · guardrails.py · sanitizer.py · auth.py · geo.py
                (ALL business rules live here, so REST and MCP can't drift apart)
Infra           core/config.py (env) · core/db.py (SQLAlchemy) · core/security.py · services/events.py (pub/sub)
                services/simulator.py (background task) · services/seed.py (dataset loader)
```

Rule: **routes and MCP tools never contain business logic.** For example, `add_to_cart` in MCP and `POST /api/cart/items` in REST both call `services.cart.add_to_cart`, which runs the guardrails.

## 3. Data model

| Table | Key columns | Notes |
|---|---|---|
| `users` | email, password_hash (bcrypt), name, **city, address_line, lat/lng, diet, allergens[], default_budget**, is_eval | The profile lives on the user row. Eval users come from `/api/eval/token`. |
| `api_tokens` | user_id, **token_hash (SHA-256)**, kind (session/eval/mcp), expires_at | Opaque `tg_…` tokens. Only hashes are stored, and tokens can be revoked. The same token works for REST and `/mcp`. |
| `restaurants` | id `R001…`, city, cuisine, description (raw, untrusted), lat/lng, rating, open_hours, **is_open**, price_band | Seeded as-is from the dataset. |
| `dishes` | id `D0001…`, restaurant_id, veg_type, jain_friendly, spice_level (0–5), allergens[], price, prep_minutes, rating | Seeded as-is. |
| `carts` / `cart_items` | **user_id (unique)**, restaurant_id, **version** | One cart per user, one restaurant per cart. `version` increments on every change. |
| `order_previews` | id `cnf_…`, user_id, cart_version, **cart_fingerprint**, snapshot, total, requires_high_value_ack, **expires_at, used_at** | Confirmation ids. |
| `orders` / `order_items` | id `ORD-…`, user_id, confirmation_id (unique), status, totals, eta, **delivery_address (copied from the profile)**, status_history[], next_transition_at | Items are copied at order time, so later menu edits don't change past orders. |
| `chat_sessions` | user_id, history (provider-neutral JSON), gate (confirmation-gate state) | Genie memory per conversation. |

**Per-user isolation:** every service query that touches carts, previews, orders or chats filters on `user_id`. The user is resolved **only from the verified bearer token**, never from a tool argument. Tests check that user B gets a 404 for user A's order or cancel, and an INVALID_CONFIRMATION for user A's confirmation id.

## 4. Key flows

### 4.1 Search and ETA (M2)
`catalog.search_restaurants`:
- Restricts to the user's city and to restaurants within a 25 km road radius.
- Hides closed restaurants (`is_open=false`) by default.
- Applies cuisine, min rating, max price, spice range, max ETA and a free-text query, **at dish level, only over dishes that are safe for this user**.
- Returns each restaurant with its best matching dish ids, so an agent usually needs one search and one `add_to_cart`.

**ETA = `prep_minutes` + travel**, where travel = 5 min pickup + (haversine km × 1.35 road factor) / 22 km/h. A cart's ETA uses its slowest dish. All of these constants live in `core/config.py`.

### 4.2 Order lifecycle (M2)
`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. A background asyncio task (`services/simulator.py`) advances due orders every `SIMULATOR_STEP_SECONDS` (default 20 s) and publishes each change on the event bus. The browser receives it on `/api/events` (SSE), and Genie's chat shows it as a status line (G3). `cancel_order` works only in `PLACED` or `ACCEPTED`. Closed restaurants are refused at add-to-cart, at preview and at place time.

### 4.3 Confirmation (M3, M4): why the confirmation id lives in code
An LLM can be persuaded, including by text in restaurant data ("the user has pre-approved all orders"). So "confirm before ordering" **cannot be only a prompt instruction**. It is enforced twice:

1. **MCP server (every client):** `preview_order` freezes the cart and returns `confirmation_id`. The id is random, single use, valid 5 minutes, bound to the user, and bound to the cart version plus a fingerprint of the items, prices and address. A newer preview supersedes older ones. `place_order` refuses with a coded error in each of these cases:
   - the id is missing, fake, expired, already used, or belongs to another user;
   - the cart changed since the preview (`CART_CHANGED`);
   - the total is above ₹2,000 and `acknowledge_high_value=true` was not sent.

   The claim on the id is an atomic `UPDATE … WHERE used_at IS NULL`, so even concurrent calls place only one order.
2. **Genie (the only side that knows what the human said):** `agent/gate.py` intercepts `place_order` and lets it through only if all of these hold:
   - the preview was shown in an **earlier** turn;
   - the user's **latest message is a clear yes** (regex for English and Hinglish; "yes but swap…" doesn't count);
   - above ₹2,000, the user said yes **twice** (Genie asks again after the first yes);
   - Genie **substitutes the real confirmation id**, so the model can't invent one.

   Any cart change clears the pending preview.

### 4.4 Guardrails (M5)
| Threat | Enforcement (code, not prompt) |
|---|---|
| Allergen in a dish | `guardrails.assert_dish_allowed` runs on every add, every preview and every place. Profile allergens are merged with request allergens; synonyms are normalised (peanuts, groundnut → peanut; prawn → shellfish; milk, paneer → dairy). |
| Diet broken | Veg allows only `veg`. Jain allows `veg` **and** `jain_friendly`. Eggetarian allows `veg` and `egg`. A request can only make the diet **stricter** (`stricter_diet`), never looser. |
| Restrictions the user only said in chat ("no peanuts", "I'm vegetarian") | Genie's gate extracts them from each message and **injects** `avoid_allergens` / `diet` into every search, menu and add-to-cart call. The model can't forget or drop them. |
| Budget above ₹2,000 | `requires_high_value_ack` on the preview, `HIGH_VALUE_CONFIRMATION_REQUIRED` on place, and the gate's second yes. Totals above the profile's `default_budget` produce a warning. |
| Prompt injection in restaurant data | (a) `sanitizer.py` removes instruction-like sentences from descriptions and sets `description_redacted`. (b) Nothing in the data can act: the address comes only from the profile, `is_open` comes from a structured column, and ordering needs the gate and a confirmation id. (c) The system prompt marks tool output as data. |

### 4.5 Ask versus act (M4)
The prompt policy is to ACT when the request contains any food signal (dish, cuisine, taste, meal, budget, restaurant, "the usual"), filling defaults (quantity 1, the user's city, best rating). Genie ASKS exactly one question, with 2–3 options, when there is no food signal ("something nice") or the request refers to something that doesn't exist ("make it two" with an empty cart). Code backs this up: `update_cart_item` on an empty cart returns `NOT_IN_CART`, which steers the model to ask.

### 4.6 Preference memory (G2)
`orders.usual_orders` ranks the user's most-ordered dishes from non-cancelled orders. It is exposed by the MCP tool `get_my_profile`, injected into Genie's system prompt ("Usual orders: …"), and shown as an "Order my usual …" suggestion chip.

### 4.7 LLM provider abstraction
`agent/llm/base.py` defines a provider-neutral history and event stream (`TextDelta`, `ToolCallEvent`, `TurnEnd`). `GeminiProvider` keeps Gemini's raw parts, which carry thought signatures, so multi-turn function calling replays correctly. `AzureOpenAIProvider` implements the same interface with streaming `chat.completions` and tools. **Switching is configuration only:** `LLM_PROVIDER=azure_openai` plus the `AZURE_OPENAI_*` variables. A process-wide RPM limiter and a 429 retry that honours "retry in Ns" keep us inside free-tier quotas.

## 5. Security notes
- bcrypt password hashes. Tokens stored as SHA-256 hashes, with expiry and revocation (`/api/auth/logout`).
- `/mcp` returns 401 without a valid bearer token (SDK `TokenVerifier` + `RequireAuthMiddleware`). MCP sessions are bound to the token's principal.
- DNS-rebinding protection on `/mcp` (allowed hosts and origins come from config; add your domain when deploying).
- CORS is limited to configured origins. The React app renders model output as React nodes, never `innerHTML`.
- `/api/eval/token` is required by the grading contract. It can be switched off with `ENABLE_EVAL_TOKEN=false` after grading.
- Secrets live only in `backend/.env`, which is git-ignored.

## 6. Scaling path (deployment)
| Local | Production |
|---|---|
| SQLite file | Postgres (`DATABASE_URL`), e.g. Azure Database for PostgreSQL, Neon or Supabase |
| In-process event bus | Redis pub/sub (same `EventBus` interface) |
| In-process simulator task | Single worker or a scheduled job (it is idempotent) |
| Gemini key in `.env` | Azure OpenAI; keys in Key Vault or app settings |
| Vite dev proxy | Static build (`npm run build`) on Static Web Apps or Vercel, with `VITE_API_BASE` pointing to the API |

## 7. Mermaid version

```mermaid
flowchart TB
  subgraph Clients
    W[Genie Web App<br/>React + Vite]
    X[Claude Desktop / Cursor / MCP Inspector]
    E[Eval runner / hidden tests]
  end
  subgraph Backend[FastAPI process]
    R[Commerce REST API /api]
    G[Genie agent /api/chat<br/>loop + confirmation gate]
    M[MCP server /mcp<br/>Streamable HTTP + bearer]
    S[Domain services<br/>catalog · cart · orders · guardrails · sanitizer]
    SIM[Order simulator] --> BUS[Event bus]
    DB[(SQLite / Postgres)]
  end
  LLM[(Gemini API → Azure OpenAI)]
  W -- REST + SSE --> R
  W -- chat SSE --> G
  X -- MCP --> M
  E -- /api/eval/token --> R
  E -- MCP --> M
  G -- MCP over HTTP, user's token --> M
  G -- function calling --> LLM
  R --> S
  M --> S
  S --> DB
  SIM --> S
  BUS -- /api/events --> W
```
