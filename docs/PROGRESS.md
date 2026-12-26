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

## Remaining

1. **Switch to Azure OpenAI.** Needs the endpoint, key and deployment name. Set `LLM_PROVIDER=azure_openai` plus the `AZURE_*` values in `backend/.env`, update `LLM_INPUT/OUTPUT_COST_PER_M`, then run `python -m evals.run_evals --out run6` and `python -m evals.update_readme --run 6`.
2. **Deploy.** Use Postgres via `DATABASE_URL` and set `MCP_ALLOWED_HOSTS/ORIGINS` and `VITE_API_BASE`.
3. **GitHub repo**: pushed to https://github.com/gauravbombale1234/twiggy-genie (public, branch `main`). Commit and push future changes.

Note: the Gemini free tier allows 500 requests/day, and one full eval uses about 250–300.

## How to start the app

```bash
# backend (http://localhost:8000, API docs at /docs, MCP at /mcp)
cd backend && .venv/Scripts/python -m uvicorn app.main:app --port 8000
# frontend (http://localhost:5173)
cd frontend && npx vite --port 5173
# tests
cd backend && .venv/Scripts/python -m pytest -q
```
