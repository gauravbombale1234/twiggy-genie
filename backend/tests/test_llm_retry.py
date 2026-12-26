"""Gemini provider resilience: overload -> fallback model; broken fallback -> back to primary; no retry after text."""
from __future__ import annotations

import pytest
from google.genai import errors as ge

import app.agent.llm.gemini as gemini_mod
from app.agent.llm.base import TurnEnd
from app.agent.llm.gemini import GeminiProvider


class FakeModels:
    def __init__(self, script):
        self.script = list(script)
        self.calls: list[str] = []

    async def generate_content_stream(self, model, contents, config):
        self.calls.append(model)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step

        async def gen():
            for chunk in step:
                yield chunk
        return gen()


def provider(script):
    p = GeminiProvider("k", "primary", max_rpm=1000, max_retries=3, fallback_model="fallback")
    fm = FakeModels(script)
    p.client = type("C", (), {"aio": type("A", (), {"models": fm})()})()
    return p, fm


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    async def _sleep(_):
        return None
    monkeypatch.setattr(gemini_mod.asyncio, "sleep", _sleep)


@pytest.mark.anyio
async def test_overload_then_broken_fallback_recovers_on_primary():
    p, fm = provider([ge.ServerError(503, {"error": {"message": "overloaded"}}),
                      ge.ClientError(404, {"error": {"message": "model gone"}}), []])
    events = [e async for e in p.stream("sys", [{"role": "user", "text": "hi"}], [])]
    assert fm.calls == ["primary", "fallback", "primary"]
    assert isinstance(events[-1], TurnEnd)


@pytest.mark.anyio
async def test_non_retryable_error_is_raised():
    p, fm = provider([ge.ClientError(400, {"error": {"message": "bad request"}})])
    with pytest.raises(ge.ClientError):
        [e async for e in p.stream("sys", [{"role": "user", "text": "hi"}], [])]
    assert fm.calls == ["primary"]


@pytest.fixture
def anyio_backend():
    return "asyncio"
