"""Twiggy backend: Commerce REST API (/api), MCP server (/mcp) and the Genie agent (/api/chat).

Run locally:  uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import routes_auth, routes_chat, routes_commerce
from app.core.config import get_settings
from app.mcp_server.server import build_mcp_app, mcp
from app.services.errors import DomainError
from app.services.events import bus
from app.services.seed import init_db
from app.services.simulator import run_simulator

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()

mcp_app = build_mcp_app()  # must be built before session_manager is used


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    bus.bind_loop(asyncio.get_running_loop())
    sim = asyncio.create_task(run_simulator()) if settings.simulator_enabled else None
    async with mcp.session_manager.run():
        yield
    if sim:
        sim.cancel()


app = FastAPI(
    title="Twiggy Commerce API + Genie",
    version="1.0.0",
    description="Commerce REST API, Genie chat agent, and the Twiggy MCP server at /mcp.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Mcp-Session-Id"],
)


@app.exception_handler(DomainError)
async def domain_error_handler(_: Request, exc: DomainError):
    return JSONResponse(status_code=exc.http_status, content={"error": exc.to_dict()})


@app.exception_handler(HTTPException)
async def http_error_handler(_: Request, exc: HTTPException):
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": detail}, headers=exc.headers)


@app.get("/health", tags=["ops"])
def health():
    return {"status": "ok", "llm_provider": settings.llm_provider,
            "model": settings.gemini_model if settings.llm_provider == "gemini" else settings.azure_openai_deployment}


app.include_router(routes_auth.router)
app.include_router(routes_commerce.router)
app.include_router(routes_chat.router)

# The MCP Starlette app owns /mcp (with its own bearer-auth middleware). Mounted last, so FastAPI routes win.
app.mount("/", mcp_app)
