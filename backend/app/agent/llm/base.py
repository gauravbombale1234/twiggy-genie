"""Provider-neutral LLM interface. Genie only talks to this, so switching from Gemini to
Azure OpenAI is a config change (LLM_PROVIDER=azure_openai), not a code change.

History format (stored in ChatSession.history):
  {"role": "user", "text": str}
  {"role": "assistant", "text": str, "tool_calls": [{"id", "name", "args"}], "raw": <provider-specific, optional>}
  {"role": "tool", "results": [{"id", "name", "result": dict}]}
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCallEvent:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class TurnEnd:
    """End of one model call: everything the model produced, plus token usage."""

    text: str
    tool_calls: list[ToolCallEvent]
    input_tokens: int = 0
    output_tokens: int = 0
    raw: Any = None  # provider-specific replay data (e.g. Gemini thought signatures)
    finish_reason: str | None = None
    extra: dict = field(default_factory=dict)


LLMEvent = TextDelta | ToolCallEvent | TurnEnd


class LLMProvider(Protocol):
    name: str
    model: str

    def stream(self, system: str, history: list[dict], tools: list[ToolSpec]) -> AsyncIterator[LLMEvent]:
        ...


def simplify_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Make an MCP/pydantic JSON schema friendly to every function-calling API:
    inline $refs, collapse Optional (anyOf [T, null]) to T, drop titles/defaults noise."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"].split("/")[-1]
                return walk(defs.get(ref, {}))
            if "anyOf" in node:
                options = [o for o in node["anyOf"] if not (isinstance(o, dict) and o.get("type") == "null")]
                base = {k: v for k, v in node.items() if k != "anyOf"}
                if len(options) == 1:
                    merged = {**walk(options[0]), **{k: walk(v) for k, v in base.items()}}
                    return {k: v for k, v in merged.items() if k not in ("title", "default")}
                node = {**base, "anyOf": options}
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title", "default", "additionalProperties")}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    out = walk(schema)
    out.setdefault("type", "object")
    out.setdefault("properties", {})
    return out
