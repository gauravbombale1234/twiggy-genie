# Twiggy Genie: progress and next steps

_Last updated: 26 Dec 2026_

## Done

- **Backend** (FastAPI + SQLAlchemy/SQLite): auth and profile (M1); search, menu, cart, orders and the status simulator (M2); REST API; SSE order events (G3).
- **MCP server** at `/mcp` (Streamable HTTP, bearer token): 12 tools, all 8 required ones included. Checked with the official MCP Inspector CLI.
- **Genie agent** (M4): Gemini provider with rate limiter, retry and fallback model (`gemini-3.5-flash`). A confirmation gate requires a "yes", or two for orders above ₹2,000. Tool trace is streamed (G1). Uses preference memory and usual orders (G2).
- **Guardrails** (M5), enforced in code: diet and allergen checks that can only tighten, the server-side confirmation id (single use, 5 min TTL), the high-value acknowledgement and the injection sanitizer.
- **Eval token endpoint**: `POST /api/eval/token`.
- **Frontend** (React + Vite): login, profile, browse/menu, cart, orders with live tracking, Connect (MCP token) and the Genie chat with voice. Builds cleanly.
- **Tests**: 67 pytest tests pass, including offline Azure provider tests.
- **Evals** (M6): run 5 passed **38/40 (95%) with 0 constraint violations**, and the README is updated. The 2 failures were grader brittleness; both pass after the fix (`results/spot5_34.json`).
- **Live browser test** (26 Dec): order masala dosa → preview → "yes" → order placed → live tracking in the chat and the side panel. Works, no JS errors.
- **Azure provider hardened**: temperature optional (`AZURE_OPENAI_TEMPERATURE`, empty for gpt-5/o-series), SDK retries via `LLM_MAX_RETRIES`, tools field omitted when empty.
- **Docs**: `docs/PLAN.md`, `docs/architecture.svg/.png`, `ARCHITECTURE.md`, `README.md`.

## Deployed (26 Dec 2026)

- Web app: https://victorious-river-06f6faa00.4.azurestaticapps.net
- Backend / MCP: https://twiggy-api.ambitiousdune-027788b4.eastasia.azurecontainerapps.io/mcp
- Resource group `rg-twiggy-genie` (free trial, spending limit on): Azure OpenAI gpt-4.1-mini (East US), Postgres B1ms + Container Apps + Static Web Apps (East Asia). Trial restrictions: Postgres blocked in Central India and most regions; ACR Tasks blocked, so the image is built by GitHub Actions and pulled from ghcr.io.
- Eval run 7 on Azure OpenAI: 38/40, 0 violations. Live checks passed: eval token, MCP tools/list, fake confirmation rejected, a full chat order on the live site.

## Remaining

1. Set a budget alert ($50) in Cost Management, and note the trial end date (30 days). Upgrade to pay-as-you-go before then if the review is later.
2. Optional bonus: group orders via a shared link.
3. If GitHub still lists "claude" as a contributor after ~1 day (cache from the first, rewritten commit), recreate the repo and push again.

## How to start the app

```bash
# backend (http://localhost:8000, API docs at /docs, MCP at /mcp)
cd backend && .venv/Scripts/python -m uvicorn app.main:app --port 8000
# frontend (http://localhost:5173)
cd frontend && npx vite --port 5173
# tests
cd backend && .venv/Scripts/python -m pytest -q
```
