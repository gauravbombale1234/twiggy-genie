"""Azure OpenAI provider (chat.completions with tools, streaming). Selected with LLM_PROVIDER=azure_openai.

Needs AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, AZURE_OPENAI_DEPLOYMENT (and optionally
AZURE_OPENAI_API_VERSION)."""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

from openai import AsyncAzureOpenAI

from app.agent.llm.base import LLMEvent, TextDelta, ToolCallEvent, ToolSpec, TurnEnd


class AzureOpenAIProvider:
    name = "azure_openai"

    def __init__(self, endpoint: str, api_key: str, api_version: str, deployment: str,
                 temperature: float | None = 0.2, max_retries: int = 3, client=None):
        if not (endpoint and api_key and deployment):
            raise RuntimeError("AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY and AZURE_OPENAI_DEPLOYMENT must be set")
        # The SDK retries 429/5xx itself, honouring Azure's retry-after header.
        self.client = client or AsyncAzureOpenAI(azure_endpoint=endpoint, api_key=api_key, api_version=api_version,
                                                 max_retries=max_retries)
        self.model = deployment
        self.temperature = temperature

    @staticmethod
    def _messages(system: str, history: list[dict]) -> list[dict]:
        msgs: list[dict] = [{"role": "system", "content": system}]
        for m in history:
            if m["role"] == "user":
                msgs.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                msg: dict = {"role": "assistant", "content": m.get("text") or None}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [
                        {"id": tc["id"], "type": "function",
                         "function": {"name": tc["name"], "arguments": json.dumps(tc["args"])}}
                        for tc in m["tool_calls"]
                    ]
                msgs.append(msg)
            elif m["role"] == "tool":
                for r in m["results"]:
                    msgs.append({"role": "tool", "tool_call_id": r["id"], "content": json.dumps(r["result"])})
        return msgs

    async def stream(self, system: str, history: list[dict], tools: list[ToolSpec]) -> AsyncIterator[LLMEvent]:
        kwargs: dict = {}
        if self.temperature is not None:
            kwargs["temperature"] = self.temperature
        if tools:
            kwargs["tools"] = [{"type": "function",
                                "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                               for t in tools]
        stream = await self.client.chat.completions.create(
            **kwargs,
            model=self.model,
            messages=self._messages(system, history),
            stream=True,
            stream_options={"include_usage": True},
        )
        text_parts: list[str] = []
        pending: dict[int, dict] = {}
        usage_in = usage_out = 0
        finish = None
        async for chunk in stream:
            if chunk.usage:
                usage_in, usage_out = chunk.usage.prompt_tokens, chunk.usage.completion_tokens
            if not chunk.choices:
                continue
            choice = chunk.choices[0]
            finish = choice.finish_reason or finish
            delta = choice.delta
            if delta.content:
                text_parts.append(delta.content)
                yield TextDelta(delta.content)
            for tc in delta.tool_calls or []:
                slot = pending.setdefault(tc.index, {"id": "", "name": "", "args": ""})
                if tc.id:
                    slot["id"] = tc.id
                if tc.function and tc.function.name:
                    slot["name"] += tc.function.name
                if tc.function and tc.function.arguments:
                    slot["args"] += tc.function.arguments
        calls = []
        for slot in pending.values():
            try:
                args = json.loads(slot["args"] or "{}")
            except json.JSONDecodeError:
                args = {}
            ev = ToolCallEvent(id=slot["id"], name=slot["name"], args=args)
            calls.append(ev)
            yield ev
        yield TurnEnd(text="".join(text_parts), tool_calls=calls, input_tokens=usage_in, output_tokens=usage_out,
                      finish_reason=finish, extra={"model_used": self.model})
