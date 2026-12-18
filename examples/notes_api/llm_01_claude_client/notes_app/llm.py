"""Мовна модель за одним інтерфейсом: Claude (справжня) або FakeLLM (тести, запуск без ключа).

Решта коду (assistant.py, routers/assistant.py) знає лише метод complete(...) і не знає, хто відповідає.
Так само, як storage.py ховає SQL: змінився провайдер — змінився один файл.

Налаштування — змінні середовища (ключ — лише там, ніколи в коді):
    LLM_PROVIDER=fake|claude      за замовчуванням fake: без ключа застосунок і тести працюють
    ANTHROPIC_MODEL               за замовчуванням claude-opus-5-5
    ANTHROPIC_API_KEY             або вхід `ant auth login` — SDK знайде облікові дані сам
    LLM_TIMEOUT=60  LLM_MAX_TOKENS=4000
    LLM_EFFORT=medium             low | medium | high: глибина міркувань, якщо промпт не задав свій

Django: те саме — SDK anthropic не залежить від фреймворку; клієнт створюють один раз (модуль або AppConfig.ready),
а не на кожен запит.
"""
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Annotated, Protocol

import anthropic
from fastapi import Depends
from pydantic import BaseModel

from .request_log import log_step

DEFAULT_MODEL = "claude-opus-5-5"
LLM_TIMEOUT = float(os.environ.get("LLM_TIMEOUT", "60"))
LLM_MAX_TOKENS = int(os.environ.get("LLM_MAX_TOKENS", "4000"))
# Для claude-opus-5-5 за замовчуванням API бере medium, але покладатися на це не варто:
# у різних моделей типове значення різне. Тому effort задаємо завжди, явно.
LLM_EFFORT = os.environ.get("LLM_EFFORT", "medium")


class LLMError(Exception):
    """Модель не відповіла: мережа, ключ, ліміт, відмова. Ендпоінт перетворює це на 503."""


@dataclass
class LLMReply:
    """Відповідь моделі й те, скільки вона коштувала: токени — це гроші, секунди — це очікування користувача."""
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


class LLMClient(Protocol):
    """Усе, що потрібно застосунку від моделі. ClaudeClient і FakeLLM мають саме цей метод."""

    def complete(self, *, messages: list[dict], system: str | None = None,
                 schema: type[BaseModel] | None = None, effort: str | None = None) -> LLMReply: ...


class ClaudeClient:
    """Claude через офіційний SDK anthropic (Messages API)."""

    def __init__(self, model: str = DEFAULT_MODEL, timeout: float = LLM_TIMEOUT, max_tokens: int = LLM_MAX_TOKENS,
                 effort: str = LLM_EFFORT) -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        # Облікові дані SDK шукає сам: ANTHROPIC_API_KEY або профіль `ant auth login`.
        # max_retries: SDK сам повторює запит при 429 і 5xx — свій цикл повторів не потрібен.
        self._client = anthropic.Anthropic(timeout=timeout, max_retries=2)

    def complete(self, *, messages: list[dict], system: str | None = None,
                 schema: type[BaseModel] | None = None, effort: str | None = None) -> LLMReply:
        output_config: dict = {"effort": effort or self.effort}   # low | medium | high: глибина міркувань і токени
        if schema is not None:
            # structured outputs: відповідь гарантовано відповідає JSON-схемі (transform_schema пристосовує схему Pydantic)
            output_config["format"] = {"type": "json_schema", "schema": anthropic.transform_schema(schema)}
        extra: dict = {"output_config": output_config}
        if system:
            extra["system"] = system
        start = time.perf_counter()
        try:
            # fallbacks="default": якщо модель відмовить (stop_reason "refusal"), API сам спробує запасну модель
            response = self._client.beta.messages.create(
                model=self.model, max_tokens=self.max_tokens, messages=messages,
                betas=["server-side-fallback-2026-07-01"], fallbacks="default", **extra,
            )
        except anthropic.APIError as error:
            raise LLMError(f"Claude: {type(error).__name__}: {error}") from error
        except TypeError as error:
            # Немає ні ANTHROPIC_API_KEY, ні входу `ant auth login`: SDK кидає TypeError ще до запиту.
            # Без цього рядка клієнт отримав би 500, а не зрозумілий 503.
            if "authentication" not in str(error):
                raise
            raise LLMError("Claude: немає облікових даних (ANTHROPIC_API_KEY або `ant auth login`)") from error
        if response.stop_reason == "refusal":
            raise LLMError("Claude відмовився відповідати на цей запит")
        if response.stop_reason == "max_tokens":
            raise LLMError(f"відповідь обрізано: не вистачило max_tokens={self.max_tokens}")
        text = "".join(block.text for block in response.content if block.type == "text")
        seconds = round(time.perf_counter() - start, 2)
        log_step(f"Claude {response.model}: {response.usage.input_tokens} → {response.usage.output_tokens} токенів, {seconds} с")
        return LLMReply(text=text, model=response.model, input_tokens=response.usage.input_tokens,
                        output_tokens=response.usage.output_tokens, seconds=seconds)

    def close(self) -> None:
        self._client.close()


@dataclass
class FakeLLM:
    """Модель без мережі: віддає заготовлені відповіді по черзі й запам'ятовує, що в неї питали.

    FakeLLM(['{"notes": [...]}']) — тест бачить у fake.calls і system, і messages, тобто сам промпт.
    """
    replies: list[str] = field(default_factory=lambda: ['{"notes": [{"title": "Купити молоко", "done": false}]}'])
    calls: list[dict] = field(default_factory=list)

    def complete(self, *, messages: list[dict], system: str | None = None,
                 schema: type[BaseModel] | None = None, effort: str | None = None) -> LLMReply:
        self.calls.append({"messages": messages, "system": system, "schema": schema, "effort": effort})
        text = self.replies[min(len(self.calls) - 1, len(self.replies) - 1)]
        return LLMReply(text=text, model="fake")


def get_llm() -> Iterator[LLMClient]:
    """Один клієнт на весь час роботи сервера (scope="lifespan"): з'єднання з API перевикористовуються."""
    provider = os.environ.get("LLM_PROVIDER", "fake")
    if provider == "claude":
        client = ClaudeClient(model=os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL))
        log_step("залежність get_llm: Claude", model=client.model)
        try:
            yield client
        finally:
            client.close()
    elif provider == "fake":
        log_step("залежність get_llm: FakeLLM (LLM_PROVIDER=claude — справжня модель)")
        yield FakeLLM()
    else:
        raise ValueError(f"невідомий LLM_PROVIDER: {provider!r} (fake або claude)")


LLMDep = Annotated[LLMClient, Depends(get_llm, scope="lifespan")]
