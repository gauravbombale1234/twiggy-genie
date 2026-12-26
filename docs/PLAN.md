# Twiggy Genie: Implementation plan

Status legend: ✅ done and tested locally · 🟡 partial · ⬜ next

## 0. Problem summary
Twiggy (food delivery in 6 cities) needs three things:
1. a commerce backend seeded from the dataset;
2. an MCP server so any AI assistant can search, build a cart and order for a user, safely;
3. **Genie**, its own web agent that uses the same MCP tools.

Grading focuses on safety: allergens, diet, budget, injected restaurant text, and confirmation before ordering. It also scores MCP correctness, agent quality and honest evals.

## 1. Decisions
| Area | Choice | Why |
|---|---|---|
| Backend | Python 3.11 · FastAPI · SQLAlchemy 2 | One language for API, MCP and agent; typed with pydantic |
| MCP | Official `mcp` Python SDK v2 (`MCPServer`), Streamable HTTP at `/mcp` | Required transport; built-in bearer `TokenVerifier` |
| DB | SQLite locally → Postgres via `DATABASE_URL` | No setup locally; the same ORM code runs on Postgres |
| Agent | Own loop + **MCP client to our own server** | Genie gets no hidden shortcuts and sees exactly what Claude Desktop sees |
| LLM | **Azure OpenAI gpt-4.1-mini** in production (Gemini was used during early development) | Provider interface; switching is an env change |
| Frontend | React 18 + Vite + TS, no UI kit | Small, fast, easy to host statically |
| Auth | Opaque bearer tokens (hashed), bcrypt passwords | Same token for REST and MCP; revocable |

## 2. Phases

### Phase 1: Foundation ✅
- Repo layout, config (`core/config.py`), DB, models, seed loader (ids kept: R001, D0001).
- Dataset findings: `spice_level` has 0 values although the README says 1–5 (schemas accept 0–5). Restaurants sit up to 16 km by road from the city centre (delivery radius 25 km). "Spice House 7" (intent 6) does not exist. Pune has no paneer biryani (intent 5 needs an alternative). 8 restaurants have injected descriptions.

### Phase 2: Commerce API (M1, M2) ✅
- Signup, login, logout; profile with address, city, diet (veg/jain/eggetarian/nonveg), allergens and default budget.
- Search filters: query, cuisine, veg, max price, min rating, max ETA, spice range, sort. ETA = prep + distance-based travel.
- Menus with per-user `safe_for_you`; carts (one restaurant per cart, versioned); preview → confirmation id → place; track; cancel; lifecycle simulator; SSE events.
- `POST /api/eval/token` (grading contract).

### Phase 3: MCP server (M3) ✅
- 8 required tools plus 4 helpers, with typed input and output schemas (pydantic) and tool annotations.
- Bearer auth per user (401 without a token); tools resolve the user only from the token.
- `place_order` requires a valid, unexpired, unused confirmation id whose cart fingerprint still matches.

### Phase 4: Genie agent (M4, M5, G1, G2) ✅
- Provider-neutral loop (≤10 steps), streaming SSE events: text, tool_call, tool_result, cart, preview, order, done.
- Confirmation gate: yes in a later turn; a second yes above ₹2,000; the real cnf id is substituted; any cart edit clears the preview.
- Spoken restrictions extracted from chat text and injected into tool calls.
- Prompt policy for ask versus act, multi-turn edits ("make it two", swaps), refusing with alternatives, and Hinglish.
- Preference memory (usual orders) in the prompt and in the UI.

### Phase 5: Web app (G1, G3, bonus) ✅
- Chat with streaming text, an expandable tool-call trace, a preview card with a "Yes, place order" button, and usage per turn (tools, latency, tokens).
- Live cart panel that updates from Genie, the manual UI, and external MCP clients via SSE.
- Order tracker with live status, also pushed into the chat (G3).
- Voice in and out (Web Speech API), time-of-day suggestions, Hinglish.
- Browse page (filters, menus with unsafe dishes greyed out and explained), profile page, "Connect AI" page that issues an MCP token and shows the Claude Desktop config.

### Phase 6: Quality ✅
- `pytest` suite (63 tests): guardrails, sanitizer on all 8 injected rows, confirmation flow (fake, expired, reused, other user, cart changed, high value), lifecycle, cancel rules, per-user isolation, MCP schemas, MCP auth and the end-to-end MCP order flow.
- `evals/run_evals.py`: all 40 intents end to end through Genie, graded against the raw dataset → `evals/results/latest.md`.

### Phase 7: Next ⬜
1. Swap the LLM to Azure OpenAI (`LLM_PROVIDER=azure_openai`), re-run evals, and compare.
2. Deploy:
   - backend: Azure App Service or Container Apps, with Postgres and a Redis event bus if there is more than one replica;
   - frontend: Static Web Apps;
   - set `PUBLIC_BASE_URL`, `CORS_ORIGINS`, `MCP_ALLOWED_HOSTS` and `MCP_ALLOWED_ORIGINS`.
3. Test from Claude Desktop (`mcp-remote`) and MCP Inspector against the deployed URL.
4. Bonus still open: group orders via a shared link, and weather-based suggestions.
5. Hardening: login rate limiting, a Dockerfile, CI (pytest + tsc).

## 3. Local runbook
See [README.md](../README.md#run-locally).
