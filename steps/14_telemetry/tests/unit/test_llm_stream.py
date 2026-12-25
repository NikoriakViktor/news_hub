"""Крок 13: потоковий метод клієнтів LLM — без мережі, SDK підмінено (як у test_llm.py)."""
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any

import fakeredis
import httpx
import pytest

from news_hub.llm import (AnthropicClient, CircuitBreaker, CircuitOpen, FakeLLM, GeminiClient, GuardedLLM,
                          InvalidLLMOutput, LLMUnavailable, TruncatedLLMOutput)

from .test_llm import gemini_error

pytestmark = pytest.mark.asyncio


async def collect(llm: Any) -> list[str]:
    return [piece async for piece in llm.stream("дані", system="система")]


async def collect_until_error(llm: Any, error: type[Exception]) -> list[str]:
    pieces: list[str] = []
    with pytest.raises(error):
        async for piece in llm.stream("дані", system="система"):
            pieces.append(piece)
    return pieces


# --- FakeLLM ----------------------------------------------------------------------------------------------------

async def test_fake_llm_gives_words() -> None:
    llm = FakeLLM(["Уряд ухвалив бюджет."])
    assert await collect(llm) == ["Уряд ", "ухвалив ", "бюджет."]
    assert (llm.calls, llm.systems) == (["дані"], ["система"])


async def test_fake_llm_breaks_in_the_middle() -> None:
    llm = FakeLLM(["Уряд ухвалив", LLMUnavailable("обрив")])
    assert await collect_until_error(llm, LLMUnavailable) == ["Уряд ", "ухвалив"]


# --- Gemini: інша модель пулу — лише до першого слова -------------------------------------------------------------

class GeminiStreams:
    """Замість client.aio.models: на кожен виклик — список шматків; виняток у списку — збій на цьому місці."""

    def __init__(self, *scripts: list[Any]) -> None:
        self.scripts, self.models = list(scripts), list[str]()

    async def generate_content_stream(self, *, model: str, **_: Any) -> AsyncIterator[Any]:
        self.models.append(model)
        script = self.scripts.pop(0)

        async def chunks() -> AsyncIterator[Any]:
            for item in script:
                if isinstance(item, Exception):
                    raise item
                yield SimpleNamespace(text=item)
        return chunks()


def gemini(*scripts: list[Any]) -> tuple[GeminiClient, GeminiStreams]:
    client, fake = GeminiClient(api_key="test-key"), GeminiStreams(*scripts)
    client._client = SimpleNamespace(aio=SimpleNamespace(models=fake))  # type: ignore[assignment]
    return client, fake


async def test_gemini_next_model_before_first_word() -> None:
    client, fake = gemini([gemini_error(503)], ["Уряд ", None, "ухвалив"])
    assert await collect(client) == ["Уряд ", "ухвалив"]
    assert fake.models == list(client.models[:2])


async def test_gemini_no_other_model_after_first_word() -> None:
    """Перші слова вже на екрані: продовжити чужим текстом не можна — чесний збій."""
    client, fake = gemini(["Уряд ", gemini_error(503)], ["Інший текст"])
    assert await collect_until_error(client, LLMUnavailable) == ["Уряд "]
    assert len(fake.models) == 1


async def test_gemini_network_break_in_the_middle() -> None:
    client, _ = gemini(["Уряд ", httpx.ReadError("обрив")])
    assert await collect_until_error(client, LLMUnavailable) == ["Уряд "]


# --- Claude: причина зупинки відома лише в кінці ------------------------------------------------------------------

def claude(words: list[str], stop_reason: str) -> AnthropicClient:
    class Stream:
        async def __aenter__(self) -> "Stream":
            return self

        async def __aexit__(self, *_: object) -> None:
            pass

        @property
        async def text_stream(self) -> AsyncIterator[str]:
            for word in words:
                yield word

        async def get_final_message(self) -> SimpleNamespace:
            return SimpleNamespace(stop_reason=stop_reason)

    client = AnthropicClient(api_key="test-key", model="claude-test")
    client._client = SimpleNamespace(messages=SimpleNamespace(stream=lambda **_: Stream()))  # type: ignore[assignment]
    return client


async def test_claude_stream() -> None:
    assert await collect(claude(["Уряд ", "ухвалив"], "end_turn")) == ["Уряд ", "ухвалив"]


@pytest.mark.parametrize(("stop_reason", "error"), [("max_tokens", TruncatedLLMOutput), ("refusal", InvalidLLMOutput)])
async def test_claude_bad_ending_is_error(stop_reason: str, error: type[Exception]) -> None:
    assert await collect_until_error(claude(["Уряд "], stop_reason), error) == ["Уряд "]


# --- запобіжник -------------------------------------------------------------------------------------------------

async def test_breaker_counts_broken_streams() -> None:
    breaker = CircuitBreaker(fakeredis.FakeAsyncRedis(decode_responses=True), threshold=2)
    llm = FakeLLM(["Одне", LLMUnavailable("обрив"), "Друге", LLMUnavailable("обрив"), "Третє"])
    guarded = GuardedLLM(llm, breaker)
    for word in ("Одне", "Друге"):
        assert await collect_until_error(guarded, LLMUnavailable) == [word]
    assert await collect_until_error(guarded, CircuitOpen) == []
    assert len(llm.calls) == 2                                    # третього виклику моделі не було
