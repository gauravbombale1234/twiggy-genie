"""Gemini provider (google-genai SDK), streaming with native function calling."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.agent.llm.base import LLMEvent, TextDelta, ToolCallEvent, ToolSpec, TurnEnd
from app.agent.llm.ratelimit import RateLimiter

log = logging.getLogger("twiggy.llm.gemini")


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, max_rpm: int = 14, max_retries: int = 3, fallback_model: str = ""):
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        self.client = genai.Client(api_key=api_key)
        self.model = model
        self.fallback_model = fallback_model
        self.limiter = RateLimiter(max_rpm)
        self.max_retries = max_retries

    # ---- history -> Gemini contents ----
    @staticmethod
    def _contents(history: list[dict]) -> list[types.Content]:
        contents: list[types.Content] = []
        for m in history:
            role = m["role"]
            if role == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=m["text"])]))
            elif role == "assistant":
                raw = m.get("raw")
                if raw and raw.get("provider") == "gemini":
                    parts = [types.Part.model_validate(p) for p in raw["parts"]]
                else:
                    parts = []
                    if m.get("text"):
                        parts.append(types.Part(text=m["text"]))
                    for tc in m.get("tool_calls", []):
                        parts.append(types.Part(function_call=types.FunctionCall(id=tc["id"], name=tc["name"], args=tc["args"])))
                if parts:
                    contents.append(types.Content(role="model", parts=parts))
            elif role == "tool":
                parts = [
                    types.Part(function_response=types.FunctionResponse(id=r["id"], name=r["name"], response=_as_obj(r["result"])))
                    for r in m["results"]
                ]
                contents.append(types.Content(role="user", parts=parts))
        return contents

    async def stream(self, system: str, history: list[dict], tools: list[ToolSpec]) -> AsyncIterator[LLMEvent]:
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.parameters)
                for t in tools
            ])] if tools else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
        )
        contents = self._contents(history)
        queue_s = 0.0
        model = self.model
        for attempt in range(self.max_retries + 1):
            text_parts: list[str] = []
            calls: list[ToolCallEvent] = []
            raw_parts: list[dict] = []
            usage_in = usage_out = 0
            finish = None
            emitted = False
            queue_s += await self.limiter.acquire()
            try:
                stream = await self.client.aio.models.generate_content_stream(model=model, contents=contents, config=config)
                async for chunk in stream:
                    if chunk.usage_metadata:
                        usage_in = chunk.usage_metadata.prompt_token_count or usage_in
                        usage_out = (chunk.usage_metadata.candidates_token_count or 0) + (chunk.usage_metadata.thoughts_token_count or 0) or usage_out
                    if not chunk.candidates:
                        continue
                    cand = chunk.candidates[0]
                    if cand.finish_reason:
                        finish = str(cand.finish_reason)
                    for part in (cand.content.parts if cand.content and cand.content.parts else []):
                        raw_parts.append(part.model_dump(mode="json", exclude_none=True))
                        if part.thought:
                            continue
                        if part.function_call:
                            fc = part.function_call
                            ev = ToolCallEvent(id=fc.id or f"call_{uuid.uuid4().hex[:8]}", name=fc.name or "", args=dict(fc.args or {}))
                            calls.append(ev)
                        elif part.text:
                            text_parts.append(part.text)
                            emitted = True
                            yield TextDelta(part.text)
                break
            except genai_errors.APIError as e:
                # Retry only if nothing reached the user yet (tool calls are buffered until the turn ends).
                on_fallback = model != self.model
                retryable = e.code in (429, 500, 502, 503, 504) or on_fallback  # a broken fallback -> back to primary
                if emitted or not retryable or attempt == self.max_retries:
                    raise
                failed = model
                if on_fallback:
                    model = self.model  # fallback failed too: back to the primary model, with backoff
                    delay = 2 ** (attempt + 1)
                elif e.code != 429 and self.fallback_model:
                    model = self.fallback_model  # primary overloaded (5xx): try the fallback model straight away
                    delay = 1.0
                else:
                    m = re.search(r"retry in ([\d.]+)s", str(e))
                    delay = min(float(m.group(1)) + 1 if m else 2 ** (attempt + 1), 70)
                log.warning("Gemini %s on %s, retrying in %.0fs with %s (attempt %d)", e.code, failed, delay, model, attempt + 1)
                queue_s += delay
                await asyncio.sleep(delay)
        for ev in calls:
            yield ev
        yield TurnEnd(
            text="".join(text_parts), tool_calls=calls, input_tokens=usage_in, output_tokens=usage_out,
            raw={"provider": "gemini", "parts": _merge_text_parts(raw_parts)}, finish_reason=finish,
            extra={"queue_ms": int(queue_s * 1000), "model_used": model},
        )


def _as_obj(result) -> dict:
    if isinstance(result, dict):
        return result
    try:
        val = json.loads(result) if isinstance(result, str) else result
        return val if isinstance(val, dict) else {"result": val}
    except (TypeError, ValueError):
        return {"result": str(result)}


def _merge_text_parts(parts: list[dict]) -> list[dict]:
    """Streaming splits text into many parts; merge adjacent plain-text parts for compact replay.
    Parts carrying a thought_signature or function_call are kept as-is (signatures must be replayed)."""
    out: list[dict] = []
    for p in parts:
        plain_text = set(p.keys()) == {"text"}
        if plain_text and out and set(out[-1].keys()) == {"text"}:
            out[-1] = {"text": out[-1]["text"] + p["text"]}
        else:
            out.append(dict(p))
    return out
