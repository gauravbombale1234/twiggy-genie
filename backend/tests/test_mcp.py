"""MCP server: tool listing, typed schemas, per-user auth and the confirmation rule, using the
official MCP client connected in-process (no network)."""
from __future__ import annotations

import pytest
from mcp import Client
from mcp.server.auth.middleware.auth_context import auth_context_var
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser

from app.core.db import session_scope
from app.mcp_server.server import TwiggyTokenVerifier, mcp
from app.services import auth as auth_svc

REQUIRED = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order",
            "track_order", "cancel_order"}


async def as_user(token: str):
    access = await TwiggyTokenVerifier().verify_token(token)
    assert access is not None
    return auth_context_var.set(AuthenticatedUser(access))


def new_token(**profile) -> str:
    with session_scope() as db:
        u = auth_svc.create_eval_user(db, **profile)
        return auth_svc.issue_token(db, u, kind="eval")


@pytest.mark.anyio
async def test_tools_and_schemas():
    async with Client(mcp) as c:
        tools = {t.name: t for t in (await c.list_tools()).tools}
    assert REQUIRED <= set(tools)
    for name in REQUIRED:
        t = tools[name]
        assert t.input_schema["type"] == "object"
        assert t.output_schema is not None, f"{name} has no output schema"
    assert "confirmation_id" in tools["place_order"].input_schema["required"]


@pytest.mark.anyio
async def test_unknown_token_rejected():
    assert await TwiggyTokenVerifier().verify_token("tg_nope") is None


@pytest.mark.anyio
async def test_no_auth_means_tool_error():
    async with Client(mcp) as c:
        res = await c.call_tool("view_cart", {})
    assert res.is_error and "UNAUTHORIZED" in res.content[0].text


@pytest.mark.anyio
async def test_order_flow_over_mcp():
    tok = new_token(diet="veg", allergens=["peanut"], city="Bengaluru")
    ctx = await as_user(tok)
    try:
        async with Client(mcp) as c:
            res = await c.call_tool("add_to_cart", {"dish_id": "D0002"})  # chicken for a veg user
            assert res.is_error and "DIET_VIOLATION" in res.content[0].text
            res = await c.call_tool("place_order", {"confirmation_id": "cnf_guess"})
            assert res.is_error and "INVALID_CONFIRMATION" in res.content[0].text
            res = await c.call_tool("add_to_cart", {"dish_id": "D0001"})
            assert not res.is_error and res.structured_content["total"] == 343
            pv = (await c.call_tool("preview_order", {})).structured_content
            assert pv["confirmation_id"].startswith("cnf_")
            order = (await c.call_tool("place_order", {"confirmation_id": pv["confirmation_id"]})).structured_content
            assert order["status"] == "PLACED"
            tracked = (await c.call_tool("track_order", {"order_id": order["order_id"]})).structured_content
            assert tracked["order_id"] == order["order_id"]
            cancelled = (await c.call_tool("cancel_order", {"order_id": order["order_id"]})).structured_content
            assert cancelled["status"] == "CANCELLED"
            menu = (await c.call_tool("get_menu", {"restaurant_id": "R007"})).structured_content
            assert menu["restaurant"]["description_redacted"] is True
            assert "closed" not in menu["restaurant"]["description"].lower()
    finally:
        auth_context_var.reset(ctx)


@pytest.fixture
def anyio_backend():
    return "asyncio"
