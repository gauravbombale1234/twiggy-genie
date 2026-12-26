"""Offline tests for the Azure OpenAI provider: a fake client replays a streamed tool call."""
import asyncio
from types import SimpleNamespace as NS

from app.agent.llm.azure_openai import AzureOpenAIProvider
from app.agent.llm.base import TextDelta, ToolCallEvent, ToolSpec, TurnEnd
from app.core.config import Settings


def _chunk(content=None, tool_calls=None, finish=None, usage=None):
    choices = [] if usage else [NS(finish_reason=finish, delta=NS(content=content, tool_calls=tool_calls))]
    return NS(choices=choices, usage=usage)


def _tc(index, id=None, name=None, args=None):
    return NS(index=index, id=id, function=NS(name=name, arguments=args))


class FakeCompletions:
    def __init__(self, chunks):
        self.chunks, self.kwargs = chunks, None

    async def create(self, **kwargs):
        self.kwargs = kwargs

        async def gen():
            for c in self.chunks:
                yield c
        return gen()


def _provider(chunks, temperature=0.2):
    comp = FakeCompletions(chunks)
    client = NS(chat=NS(completions=comp))
    return AzureOpenAIProvider("https://x.openai.azure.com/", "k", "2024-10-21", "dep", temperature=temperature,
                               client=client), comp


async def _collect(p, history, tools):
    return [e async for e in p.stream("SYS", history, tools)]


def test_streamed_tool_call_is_assembled():
    chunks = [
        _chunk(content="Looking"),
        _chunk(tool_calls=[_tc(0, id="call_1", name="search_restaurants", args='{"query": "do')]),
        _chunk(tool_calls=[_tc(0, args='sa"}')]),
        _chunk(finish="tool_calls"),
        _chunk(usage=NS(prompt_tokens=120, completion_tokens=15)),
    ]
    p, comp = _provider(chunks)
    tools = [ToolSpec(name="search_restaurants", description="d", parameters={"type": "object", "properties": {}})]
    events = asyncio.run(_collect(p, [{"role": "user", "text": "dosa"}], tools))
    assert isinstance(events[0], TextDelta)
    call = next(e for e in events if isinstance(e, ToolCallEvent))
    assert (call.id, call.name, call.args) == ("call_1", "search_restaurants", {"query": "dosa"})
    end = events[-1]
    assert isinstance(end, TurnEnd) and end.input_tokens == 120 and end.finish_reason == "tool_calls"
    assert comp.kwargs["temperature"] == 0.2 and comp.kwargs["tools"][0]["function"]["name"] == "search_restaurants"


def test_reasoning_deployment_omits_temperature_and_empty_tools():
    p, comp = _provider([_chunk(content="hi", finish="stop")], temperature=None)
    asyncio.run(_collect(p, [{"role": "user", "text": "hi"}], []))
    assert "temperature" not in comp.kwargs and "tools" not in comp.kwargs


def test_history_maps_to_openai_messages():
    history = [
        {"role": "user", "text": "dosa"},
        {"role": "assistant", "text": "", "tool_calls": [{"id": "c1", "name": "view_cart", "args": {}}]},
        {"role": "tool", "results": [{"id": "c1", "name": "view_cart", "result": {"items": []}}]},
    ]
    msgs = AzureOpenAIProvider._messages("SYS", history)
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "tool"]
    assert msgs[2]["content"] is None and msgs[2]["tool_calls"][0]["function"]["arguments"] == "{}"
    assert msgs[3]["tool_call_id"] == "c1"


def test_blank_temperature_env_means_none(monkeypatch):
    monkeypatch.setenv("AZURE_OPENAI_TEMPERATURE", "")
    assert Settings().azure_openai_temperature is None
