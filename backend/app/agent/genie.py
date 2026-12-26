"""Genie runtime: one user turn = an agent loop of LLM calls and MCP tool calls, streamed as events.

Events yielded (also the SSE event names sent to the browser):
  text        {"delta"}
  tool_call   {"id", "name", "args"}
  tool_result {"id", "name", "ok", "result" | "error", "blocked"}
  cart        CartOut           (after cart-changing tools)
  preview     PreviewOut        (after preview_order)
  order       OrderOut          (after place_order / track / cancel)
  done        {"tool_calls", "input_tokens", "output_tokens", "latency_ms", "cost_usd", "steps"}
  error       {"message"}
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any

from app.agent import mcp_client
from app.agent.gate import CART_MUTATING, ConfirmationGate
from app.agent.llm import get_provider
from app.agent.llm.base import TextDelta, ToolCallEvent, TurnEnd
from app.agent.prompts import build_system_prompt, detect_hinglish
from app.core.config import get_settings

log = logging.getLogger("twiggy.genie")

MAX_HISTORY_MESSAGES = 40
OLD_RESULT_CHARS = 1800


def _compact_history(history: list[dict]) -> list[dict]:
    """Keep the conversation small: last N messages, and shorten big tool results from earlier turns.
    Never start on a 'tool' message (it must follow its assistant call)."""
    h = history[-MAX_HISTORY_MESSAGES:]
    while h and h[0]["role"] != "user":
        h = h[1:]
    last_user = max((i for i, m in enumerate(h) if m["role"] == "user"), default=0)
    out = []
    for i, m in enumerate(h):
        if m["role"] == "tool" and i < last_user:
            results = []
            for r in m["results"]:
                s = json.dumps(r["result"], ensure_ascii=False)
                results.append({**r, "result": r["result"] if len(s) <= OLD_RESULT_CHARS else {"truncated": s[:OLD_RESULT_CHARS]}})
            m = {**m, "results": results}
        out.append(m)
    return out


class Genie:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.llm = get_provider()

    def cost_usd(self, tin: int, tout: int) -> float:
        s = self.settings
        return round(tin / 1e6 * s.llm_input_cost_per_m + tout / 1e6 * s.llm_output_cost_per_m, 6)

    async def run_turn(self, *, token: str, history: list[dict], gate_state: dict, message: str) -> AsyncIterator[dict]:
        """Mutates `history` and `gate_state` in place (the caller persists them)."""
        t0 = time.perf_counter()
        gate = ConfirmationGate(gate_state, self.settings.high_value_threshold)
        gate.on_user_message(message)
        # Keep the language of the last real message; a bare "yes"/"ok" doesn't change it.
        if len(message.split()) > 2:
            gate.state["language"] = "hinglish" if detect_hinglish(message) else "english"
        history.append({"role": "user", "text": message})
        tool_calls = tin = tout = steps = queue_ms = 0

        async with mcp_client.connect(token) as mcp:
            ok, profile = await mcp.call("get_my_profile", {})
            if not ok:
                yield {"event": "error", "data": {"message": "Could not load your profile."}}
                return
            system = build_system_prompt(profile, gate.state, self.settings.high_value_threshold)
            tools = [t for t in mcp.tools if t.name != "get_my_profile"]

            for steps in range(1, self.settings.agent_max_steps + 1):
                end: TurnEnd | None = None
                try:
                    async for ev in self.llm.stream(system, _compact_history(history), tools):
                        if isinstance(ev, TextDelta):
                            yield {"event": "text", "data": {"delta": ev.text}}
                        elif isinstance(ev, TurnEnd):
                            end = ev
                except Exception as e:  # provider/network failure
                    log.exception("LLM call failed")
                    yield {"event": "error", "data": {"message": f"The AI model is unavailable right now ({type(e).__name__}). Please try again."}}
                    break
                assert end is not None
                tin += end.input_tokens
                tout += end.output_tokens
                queue_ms += int(end.extra.get("queue_ms", 0))
                history.append({"role": "assistant", "text": end.text,
                                "tool_calls": [{"id": c.id, "name": c.name, "args": c.args} for c in end.tool_calls],
                                "raw": end.raw})
                if not end.tool_calls:
                    if not end.text.strip():
                        fallback = "Sorry, I didn't get that. What would you like to eat?"
                        history[-1]["text"] = fallback
                        history[-1]["raw"] = None
                        yield {"event": "text", "data": {"delta": fallback}}
                    break

                results = []
                for call in end.tool_calls:
                    tool_calls += 1
                    async for e in self._exec_tool(mcp, gate, call, results):
                        yield e
                history.append({"role": "tool", "results": results})
            else:
                yield {"event": "text", "data": {"delta": "\n\n(I stopped to avoid looping. Could you rephrase?)"}}

        gate_state.clear()
        gate_state.update(gate.state)
        yield {"event": "done", "data": {
            "tool_calls": tool_calls, "steps": steps, "input_tokens": tin, "output_tokens": tout,
            "latency_ms": int((time.perf_counter() - t0) * 1000), "queue_ms": queue_ms,
            "cost_usd": self.cost_usd(tin, tout),
            "model": f"{self.llm.name}:{self.llm.model}",
        }}

    async def _exec_tool(self, mcp, gate: ConfirmationGate, call: ToolCallEvent, results: list) -> AsyncIterator[dict]:
        args, blocked = gate.before_tool(call.name, call.args)
        yield {"event": "tool_call", "data": {"id": call.id, "name": call.name, "args": args}}
        if blocked:
            ok, payload = False, {"error": blocked}
        elif call.name not in {t.name for t in mcp.tools}:
            ok, payload = False, {"error": f"UNKNOWN_TOOL: {call.name}"}
        else:
            try:
                ok, payload = await mcp.call(call.name, args)
            except Exception as e:
                log.exception("MCP tool %s failed", call.name)
                ok, payload = False, {"error": f"TOOL_FAILED: {type(e).__name__}"}
        gate.after_tool(call.name, ok, payload)
        results.append({"id": call.id, "name": call.name, "result": payload})
        yield {"event": "tool_result", "data": {"id": call.id, "name": call.name, "ok": ok, "blocked": bool(blocked),
                                                **({"result": payload} if ok else payload)}}
        if ok:
            if call.name in CART_MUTATING or call.name == "view_cart":
                yield {"event": "cart", "data": payload}
            elif call.name == "preview_order":
                yield {"event": "preview", "data": payload}
            elif call.name in ("place_order", "track_order", "cancel_order"):
                yield {"event": "order", "data": payload}


_genie: Genie | None = None


def get_genie() -> Genie:
    global _genie
    if _genie is None:
        _genie = Genie()
    return _genie


def new_session_id() -> str:
    return "chat_" + uuid.uuid4().hex[:16]


def history_for_ui(history: list[dict[str, Any]]) -> list[dict]:
    """Flatten stored history into UI messages: user/assistant text with the tool trace attached."""
    out: list[dict] = []
    trace: list[dict] = []
    text = ""
    for m in history:
        if m["role"] == "user":
            if text or trace:
                out.append({"role": "assistant", "text": text, "tools": trace})
                text, trace = "", []
            out.append({"role": "user", "text": m["text"]})
        elif m["role"] == "assistant":
            text += m.get("text") or ""
            for tc in m.get("tool_calls", []):
                trace.append({"id": tc["id"], "name": tc["name"], "args": tc["args"]})
        elif m["role"] == "tool":
            for r in m["results"]:
                for t in trace:
                    if t["id"] == r["id"]:
                        res = r["result"]
                        t["ok"] = not (isinstance(res, dict) and "error" in res and len(res) == 1)
                        t["result"] = res
    if text or trace:
        out.append({"role": "assistant", "text": text, "tools": trace})
    return out
