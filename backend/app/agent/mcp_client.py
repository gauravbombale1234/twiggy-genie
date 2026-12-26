"""Genie's connection to the Twiggy MCP server. Genie uses exactly the tools an external
assistant (Claude Desktop, Cursor) gets, over the same transport, with the user's own token."""
from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent.llm.base import ToolSpec, simplify_schema
from app.core.config import get_settings


class TwiggyMCP:
    def __init__(self, client: Client):
        self._client = client
        self.tools: list[ToolSpec] = []

    async def load_tools(self) -> list[ToolSpec]:
        result = await self._client.list_tools()
        self.tools = [
            ToolSpec(name=t.name, description=(t.description or "").strip(), parameters=simplify_schema(t.input_schema or {}))
            for t in result.tools
        ]
        return self.tools

    async def call(self, name: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        """Returns (ok, payload). Tool errors come back as ok=False with {'error': '<CODE>: message'}."""
        res = await self._client.call_tool(name, args)
        text = "\n".join(getattr(c, "text", "") for c in (res.content or []) if getattr(c, "type", "") == "text")
        if res.is_error:
            msg = text.replace(f"Error executing tool {name}: ", "")
            return False, {"error": msg}
        if res.structured_content is not None:
            sc = res.structured_content
            return True, sc.get("result", sc) if isinstance(sc, dict) and set(sc.keys()) == {"result"} else sc
        try:
            return True, json.loads(text)
        except (TypeError, ValueError):
            return True, {"text": text}


@contextlib.asynccontextmanager
async def connect(token: str, url: str | None = None) -> AsyncIterator[TwiggyMCP]:
    url = url or get_settings().mcp_internal_url
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=httpx2.Timeout(60.0))
    async with http:
        async with Client(streamable_http_client(url, http_client=http)) as client:
            mcp = TwiggyMCP(client)
            await mcp.load_tools()
            yield mcp
