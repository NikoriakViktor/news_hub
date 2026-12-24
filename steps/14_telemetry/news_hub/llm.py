"""Клієнти LLM за одним інтерфейсом: Gemini (основний), Anthropic (другий), FakeLLM (тести й локальний запуск).

Основа — `app/services/ai_service.py` стартового шаблону бота:
пул моделей Gemini з переходом на наступну при збої й circuit breaker у Redis.
Рефакторинг кроку 7:
- один інтерфейс `LLMClient` — решта коду (analysis.py, api.py) не знає, який провайдер відповідає;
- `client.aio.models.generate_content` — асинхронний клієнт google-genai: запит не блокує цикл подій,
  тож `asyncio.to_thread` і новий `genai.Client` на кожен виклик не потрібні;
- помилку провайдера видно за кодом (`APIError.code`), а не за словами в тексті винятку;
  400/401/403 — наша помилка (запит, ключ): інша модель тут не допоможе, пул не перебираємо;
- збій — це виняток (`LLMUnavailable`), а не рядок «AI недоступний», який легко сплутати з відповіддю;
- breaker окремо від провайдера (`GuardedLLM` обгортає будь-який `LLMClient`), лічильник — атомарний.

Налаштування — змінні середовища (ключі — лише там, ніколи в коді):
    LLM_PROVIDER=gemini|claude|anthropic|fake   GEMINI_API_KEY   GEMINI_MODELS=модель1,модель2
    ANTHROPIC_API_KEY   CLAUDE_MODEL (claude-haiku-5-5)   ANTHROPIC_MODEL (для anthropic)
    LLM_TIMEOUT=30   LLM_MAX_TOKENS=2048
Claude (`LLM_PROVIDER=claude`): проста й дешева модель `claude-haiku-5-5` за замовчуванням, `effort: low`;
JSON за схемою — structured outputs (`output_config.format`); `stop_reason` перевіряється до читання тексту.
Крок 13: другий метод клієнта — `stream`: звичайний текст частинами, щойно модель їх написала (підсумок дня).
"""
import asyncio
import json
import logging
import os
import re
import time
from collections import deque
from collections.abc import AsyncGenerator, Callable, Iterable
from contextlib import aclosing
from dataclasses import dataclass
from typing import Literal, Protocol

import aiohttp
import anthropic
from anthropic.types import OutputConfigParam
import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types
from pydantic import BaseModel
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .telemetry import outside

logger = logging.getLogger("news_hub")

# Швидкі моделі першими: у кожної своя квота, тож коли одна вичерпала ліміт (429) чи перевантажена (503),
# наступна ще може відповісти. Моделі старіють: gemini-2.0-* уже повертають 404 (перевірено 10.12.2026).
# Аліаси «-latest» Google переводить на свіжу модель сам — пул старіє повільніше.
# Перевизначення без зміни коду: GEMINI_MODELS=модель1,модель2.
MODEL_POOL: list[str] = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.5-flash", "gemini-2.5-flash"]

LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "30"))            # секунд на один запит до моделі
LLM_MAX_TOKENS = int(os.getenv("LLM_MAX_TOKENS", "2048"))      # стеля відповіді: платимо за фактичні токени

# Коди, після яких варто спробувати іншу модель: 404 — модель прибрали, 429 — квота, 5xx — перевантаження
RETRY_NEXT_MODEL = {404, 408, 429, 500, 502, 503, 504}
# 503/504 — модель перевантажена «саме зараз»: за мить вона часто вже відповідає. Тому перед тим як здатися,
# пробуємо першу перевантажену модель ще раз — один раз, після короткої паузи і лише якщо вкладаємось у тайм-аут.
RETRY_SAME_MODEL = {503, 504}
RETRY_BACKOFF = 1.0                                             # секунд паузи перед повтором
# Мережеві збої: SDK ходить через aiohttp, якщо він встановлений (у нас — так), інакше через httpx
# (google-genai < 3) або httpx2 (google-genai 3.x: форк httpx з тими самими класами винятків).
# Тайм-аут aiohttp — TimeoutError (у 3.10 — asyncio.TimeoutError, окремий клас).
try:
    import httpx2
    _HTTPX2_ERRORS: tuple[type[BaseException], ...] = (httpx2.TransportError,)
except ImportError:                                  # google-genai < 3 і без httpx2
    _HTTPX2_ERRORS = ()
NETWORK_ERRORS: tuple[type[BaseException], ...] = (TimeoutError, asyncio.TimeoutError, aiohttp.ClientError,
                                                    httpx.TransportError, *_HTTPX2_ERRORS)


class LLMError(Exception):
    """Базова помилка шару LLM."""


class LLMUnavailable(LLMError):
    """Провайдер не відповів (усі моделі пулу або помилка запиту) → API повертає 502."""


class InvalidLLMOutput(LLMError):
    """Відповідь моделі не годиться: двічі не пройшла схему, модель відмовилась чи обрізала відповідь → 502.

    Не рахується як збій провайдера в breaker: модель відповіла, лише не те.
    """


class TruncatedLLMOutput(InvalidLLMOutput):
    """Відповідь обрізано на стелі max_tokens (крок 9): JSON неповний. Пакетний виклик може повторити меншим
    пакетом (describe.py); для решти це та сама невалідна відповідь."""


class CircuitOpen(LLMError):
    """Breaker відкритий: провайдера не викликаємо, поки не мине retry_after секунд → 503."""

    def __init__(self, retry_after: int) -> None:
        super().__init__(f"LLM тимчасово вимкнено після серії збоїв; спробуй через {retry_after} с")
        self.retry_after = retry_after


@dataclass(frozen=True)
class LLMReply:
    """Відповідь моделі + те, що потрібно для журналу й рахунку: яка модель, скільки токенів."""
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0


class LLMClient(Protocol):
    """Будь-який провайдер: промпт + системна інструкція + схема відповіді → JSON-текст."""

    name: str

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       max_tokens: int | None = None) -> LLMReply:
        """max_tokens — стеля саме цього виклику (пакетний опис новин); None — стеля клієнта (LLM_MAX_TOKENS)."""
        ...

    def stream(self, prompt: str, *, system: str) -> AsyncGenerator[str]:
        """Крок 13: текст (не JSON) частинами. Збій — той самий LLMError, але вже посеред тексту."""
        ...

    async def aclose(self) -> None:
        """Закрити HTTP-з'єднання клієнта (lifespan при зупинці застосунку)."""


# ---------------------------------------------------------------------------
# Gemini — основний провайдер (безкоштовний ключ: aistudio.google.com)
# ---------------------------------------------------------------------------

class GeminiClient:
    name = "gemini"

    def __init__(self, api_key: str, models: Iterable[str] = MODEL_POOL, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS) -> None:
        self.models = list(models)
        self.max_tokens = max_tokens
        self.timeout = timeout
        # Один клієнт на весь застосунок: він тримає пул HTTP-з'єднань
        # api_version явно: google-genai 3.0 змінив типову версію з v1beta на v1, а книгу (structured
        # output з response_json_schema, пул моделей) перевірено на v1beta
        self._client = genai.Client(api_key=api_key,
                                    http_options=genai_types.HttpOptions(api_version="v1beta",
                                                                         timeout=int(timeout * 1000)))

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       max_tokens: int | None = None) -> LLMReply:
        config = genai_types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",   # лише JSON…
            # …і саме такої структури. response_json_schema — повна JSON Schema; старіше поле response_schema
            # приймає лише підмножину OpenAPI і відхиляє схему з additionalProperties (extra="forbid") — 400
            response_json_schema=schema.model_json_schema(),
            temperature=0.2,                         # класифікація, а не творчість: менше випадковості
            max_output_tokens=max_tokens or self.max_tokens,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True),  # інструментів немає
        )
        failures: list[str] = []
        attempts = list(self.models)          # черга спроб: повтор перевантаженої моделі додається в кінець
        retried = False
        began = time.monotonic()
        for index, model in enumerate(attempts):
            if index >= len(self.models):     # це повтор: пауза, але не довше за бюджет одного тайм-ауту
                if time.monotonic() - began + RETRY_BACKOFF > self.timeout:
                    break
                await asyncio.sleep(RETRY_BACKOFF)
            start = time.perf_counter()
            try:
                response = await self._client.aio.models.generate_content(model=model, contents=prompt,
                                                                          config=config)
            except genai_errors.APIError as error:
                failures.append(f"{model}: {error.code}")
                logger.warning("gemini %s → %s за %.1f с: %s", model, error.code, time.perf_counter() - start,
                               error.message)
                if error.code not in RETRY_NEXT_MODEL:
                    # подробиці провайдера — лише в лог; назовні — коротка причина
                    raise LLMUnavailable(f"gemini відхилив запит ({error.code})") from error
                if error.code in RETRY_SAME_MODEL and not retried:
                    attempts.append(model)
                    retried = True
                continue
            except NETWORK_ERRORS as error:                 # тайм-аут, обрив з'єднання
                failures.append(f"{model}: {type(error).__name__}")
                logger.warning("gemini %s → %s", model, type(error).__name__)
                continue
            # обрізано на стелі — JSON неповний (getattr: відповідь без candidates — не обрізана)
            candidates = getattr(response, "candidates", None) or []
            if candidates and str(getattr(candidates[0], "finish_reason", "") or "").endswith("MAX_TOKENS"):
                logger.warning("gemini %s: відповідь обрізано на %s токенах", model, max_tokens or self.max_tokens)
                raise TruncatedLLMOutput(f"{self.name}: відповідь обрізано (max_tokens)")
            usage = response.usage_metadata
            reply = LLMReply(
                text=response.text or "", model=model,
                input_tokens=(usage.prompt_token_count or 0) if usage else 0,
                # «думки» моделі (thinking) оплачуються як вихідні токени
                output_tokens=((usage.candidates_token_count or 0) + (usage.thoughts_token_count or 0))
                if usage else 0,
            )
            logger.info("gemini %s: %s+%s токенів за %.1f с", model, reply.input_tokens, reply.output_tokens,
                        time.perf_counter() - start)
            return reply
        # Перелік моделей і кодів — для людини, що читає лог, а не для користувача бота
        logger.warning("gemini: жодна модель не відповіла: %s", ", ".join(failures))
        raise LLMUnavailable("моделі Gemini зараз недоступні")

    async def stream(self, prompt: str, *, system: str) -> AsyncGenerator[str]:
        """Інша модель пулу — лише доки клієнт не отримав жодного слова: почати чужий текст з середини не можна."""
        config = genai_types.GenerateContentConfig(
            system_instruction=system, temperature=0.2, max_output_tokens=self.max_tokens,
            automatic_function_calling=genai_types.AutomaticFunctionCallingConfig(disable=True))
        for model in self.models:
            started = False
            try:
                async for chunk in await self._client.aio.models.generate_content_stream(
                        model=model, contents=prompt, config=config):
                    if chunk.text:
                        started = True
                        yield chunk.text
                if started:
                    return
                logger.warning("gemini %s: порожній потік", model)
            except genai_errors.APIError as error:
                logger.warning("gemini %s (потік) → %s: %s", model, error.code, error.message)
                if started or error.code not in RETRY_NEXT_MODEL:
                    raise LLMUnavailable(f"gemini перервав відповідь ({error.code})") from error
            except NETWORK_ERRORS as error:
                logger.warning("gemini %s (потік) → %s", model, type(error).__name__)
                if started:
                    raise LLMUnavailable("gemini: з'єднання обірвалось") from error
        raise LLMUnavailable("моделі Gemini зараз недоступні")

    async def aclose(self) -> None:
        await self._client.aio.aclose()


# ---------------------------------------------------------------------------
# Anthropic — та сама роль, інший провайдер. Модель — лише зі змінної ANTHROPIC_MODEL.
# ---------------------------------------------------------------------------

CLAUDE_MODEL = "claude-haiku-5-5"       # проста й дешева модель Claude; перевизначення — CLAUDE_MODEL
Effort = Literal["low", "medium", "high", "xhigh", "max"]
EFFORTS: tuple[Effort, ...] = ("low", "medium", "high", "xhigh", "max")
CLAUDE_EFFORT: Effort = "low"           # класифікація й короткі відповіді: глибоке «обдумування» не потрібне


class AnthropicClient:
    """Claude через офіційний SDK `anthropic` (AsyncAnthropic). Без temperature/top_p/top_k і без prefill:
    Haiku 5.5 на них відповідає 400; глибину відповіді задає `output_config.effort`."""

    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: float = LLM_TIMEOUT,
                 max_tokens: int = LLM_MAX_TOKENS, effort: Effort | None = None, name: str = "anthropic") -> None:
        self.model = model
        self.max_tokens = max_tokens
        self.effort = effort
        self.name = name
        # SDK сам повторює запит при 429/5xx і обриві з'єднання (max_retries) — власного циклу повторів немає;
        # timeout — на одну спробу, як у Gemini (LLM_TIMEOUT)
        self._client = anthropic.AsyncAnthropic(api_key=api_key, timeout=timeout, max_retries=2)

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       max_tokens: int | None = None) -> LLMReply:
        # structured outputs: відповідь — JSON за схемою (transform_schema пристосовує схему Pydantic);
        # перевірку Pydantic після відповіді це не скасовує — вона межа довіри
        output_config: OutputConfigParam = {"format": {"type": "json_schema",
                                                       "schema": anthropic.transform_schema(schema)}}
        if self.effort is not None:
            output_config["effort"] = self.effort
        start = time.perf_counter()
        try:
            response = await self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens or self.max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config=output_config,
            )
        # від конкретного до загального: кожен клас — свій висновок (і свій рядок у лозі)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as error:
            raise self._unavailable(error, f"ключ не прийнято ({error.status_code})") from error
        except anthropic.RateLimitError as error:
            raise self._unavailable(error, "ліміт запитів (429)") from error
        except anthropic.InternalServerError as error:                 # 5xx, зокрема 529 «перевантажено»
            raise self._unavailable(error, f"сервіс перевантажений ({error.status_code})") from error
        except anthropic.APIStatusError as error:                      # 400, 404 (немає моделі) та інші
            raise self._unavailable(error, f"відхилив запит ({error.status_code})") from error
        except anthropic.APIConnectionError as error:                  # мережа, тайм-аут (APITimeoutError)
            raise self._unavailable(error, "немає з'єднання") from error
        # stop_reason — до читання тексту: відмова чи обрізаний JSON — не відповідь
        if response.stop_reason == "refusal":
            logger.warning("claude %s: відмова (refusal)", self.model)
            raise InvalidLLMOutput(f"{self.name}: модель відмовилась відповідати")
        if response.stop_reason == "max_tokens":
            logger.warning("claude %s: відповідь обрізано на %s токенах", self.model, max_tokens or self.max_tokens)
            raise TruncatedLLMOutput(f"{self.name}: відповідь обрізано (max_tokens)")
        text = "".join(block.text for block in response.content if block.type == "text")
        reply = LLMReply(text=text, model=response.model, input_tokens=response.usage.input_tokens,
                         output_tokens=response.usage.output_tokens)
        logger.info("%s %s: %s+%s токенів за %.1f с", self.name, reply.model, reply.input_tokens,
                    reply.output_tokens, time.perf_counter() - start)
        return reply

    async def stream(self, prompt: str, *, system: str) -> AsyncGenerator[str]:
        extra: OutputConfigParam = {"effort": self.effort} if self.effort is not None else {}
        try:
            async with self._client.messages.stream(
                    model=self.model, max_tokens=self.max_tokens, system=system,
                    messages=[{"role": "user", "content": prompt}], output_config=extra) as stream:
                async for text in stream.text_stream:
                    yield text
                final = await stream.get_final_message()
        except anthropic.APIStatusError as error:
            raise self._unavailable(error, f"перервав відповідь ({error.status_code})") from error
        except anthropic.APIError as error:                 # мережа, тайм-аут, подія error посеред потоку
            raise self._unavailable(error, "відповідь обірвалась") from error
        except NETWORK_ERRORS as error:                     # обрив під час читання: SDK його не загортає
            logger.warning("%s %s (потік) → %s", self.name, self.model, type(error).__name__)
            raise LLMUnavailable(f"{self.name}: з'єднання обірвалось") from error
        if final.stop_reason == "refusal":                  # причина зупинки відома лише в кінці
            raise InvalidLLMOutput(f"{self.name}: модель відмовилась відповідати")
        if final.stop_reason == "max_tokens":
            raise TruncatedLLMOutput(f"{self.name}: відповідь обрізано (max_tokens)")

    def _unavailable(self, error: anthropic.APIError, reason: str) -> LLMUnavailable:
        """Подробиці SDK — у лог; назовні (API, бот) — коротка причина без нутрощів провайдера."""
        logger.warning("%s %s → %s: %s", self.name, self.model, type(error).__name__, error)
        return LLMUnavailable(f"{self.name}: {reason}")

    async def aclose(self) -> None:
        await self._client.close()


# ---------------------------------------------------------------------------
# FakeLLM — без мережі й ключа: тести, локальний запуск, LLM_PROVIDER=fake
# ---------------------------------------------------------------------------

def demo_reply(prompt: str) -> str:
    """Правдоподібна відповідь без моделі: нейтральна, категорія «Інше», ключові слова — довгі слова заголовка."""
    title = prompt.split("<news>")[-1].split("</news>")[0].strip() if "<news>" in prompt else prompt
    words = [word.strip(".,:;!?«»\"'()") for word in title.split()]
    keywords = list(dict.fromkeys(word.lower() for word in words if len(word) > 4))[:5]
    return json.dumps({"summary": title[:300], "category": "Інше", "sentiment": "нейтральна",
                       "keywords": keywords}, ensure_ascii=False)


class FakeLLM:
    """Відповідає за сценарієм: FakeLLM(['{…}', LLMUnavailable('…')]) — по черзі; черга порожня → demo_reply.

    `calls` — усі промпти, які отримав клієнт: тест перевіряє, що саме пішло б у модель і скільки разів.
    """

    name = "fake"

    def __init__(self, replies: Iterable[str | Exception] = (),
                 fallback: Callable[[str], str] = demo_reply, word_delay: float = 0.0) -> None:
        self.replies: deque[str | Exception] = deque(replies)
        self.fallback = fallback
        self.word_delay = word_delay               # крок 13: секунд між словами потоку — як у справжньої моделі
        self.calls: list[str] = []
        self.systems: list[str] = []
        self.limits: list[int | None] = []         # max_tokens кожного виклику (None — стеля клієнта)

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       max_tokens: int | None = None) -> LLMReply:
        self.calls.append(prompt)
        self.systems.append(system)
        self.limits.append(max_tokens)
        reply = self.replies.popleft() if self.replies else self.fallback(prompt)
        if isinstance(reply, Exception):
            raise reply
        return LLMReply(text=reply, model="fake", input_tokens=len(prompt) // 4, output_tokens=len(reply) // 4)

    async def stream(self, prompt: str, *, system: str) -> AsyncGenerator[str]:
        """Відповідь зі сценарію — по слову. LLMError у сценарії після тексту — збій посередині."""
        self.calls.append(prompt)
        self.systems.append(system)
        reply = self.replies.popleft() if self.replies else self.fallback(prompt)
        if isinstance(reply, Exception):
            raise reply
        for word in re.findall(r"\S+\s*", reply):
            await asyncio.sleep(self.word_delay)
            yield word
        if self.replies and isinstance(self.replies[0], Exception):
            raise self.replies.popleft()            # type: ignore[misc]

    async def aclose(self) -> None:
        pass


# ---------------------------------------------------------------------------
# Circuit breaker у Redis: спільний для всіх процесів застосунку й переживає перезапуск
# ---------------------------------------------------------------------------

class CircuitBreaker:
    """N збоїв поспіль (за `window` секунд) → «відкрито» на `cooldown` секунд: провайдера не викликаємо.

    Закрито ─N збоїв→ Відкрито ─минув TTL→ Закрито (ключ зник сам). Успіх обнуляє лічильник.
    Лічильник — INCR (атомарно): при одночасних збоях жоден не губиться.
    """

    def __init__(self, redis: Redis, name: str = "llm", threshold: int = 5, window: int = 300,
                 cooldown: int = 300) -> None:
        self._redis = redis
        self.threshold, self.window, self.cooldown = threshold, window, cooldown
        self.failures_key, self.open_key = f"cb:{name}:failures", f"cb:{name}:open"

    async def retry_after(self) -> int:
        """0 — закрито (можна викликати); >0 — відкрито, стільки секунд лишилось."""
        try:
            ttl: int = await self._redis.ttl(self.open_key)
        except RedisError:
            logger.warning("breaker: Redis недоступний — вважаємо закритим")
            return 0                              # Redis упав — не вимикаємо через це LLM
        return max(ttl, 0)

    async def record_failure(self) -> None:
        try:
            async with self._redis.pipeline(transaction=True) as pipe:
                pipe.incr(self.failures_key)
                pipe.expire(self.failures_key, self.window, nx=True)     # вікно — від першого збою
                failures, _ = await pipe.execute()
            if failures >= self.threshold:
                await self._redis.set(self.open_key, 1, ex=self.cooldown)
                await self._redis.delete(self.failures_key)             # після паузи — рахуємо заново
                logger.error("breaker: відкрито після %s збоїв на %s с", failures, self.cooldown)
        except RedisError:
            logger.warning("breaker: Redis недоступний — збій не записано")

    async def record_success(self) -> None:
        try:
            await self._redis.delete(self.failures_key)
        except RedisError:
            pass


class GuardedLLM:
    """Будь-який LLMClient + breaker: той самий інтерфейс, тож код, що викликає, не змінюється."""

    def __init__(self, inner: LLMClient, breaker: CircuitBreaker) -> None:
        self.inner, self.breaker = inner, breaker
        self.name = inner.name

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       max_tokens: int | None = None) -> LLMReply:
        if wait := await self.breaker.retry_after():
            raise CircuitOpen(wait)
        try:
            with outside("llm generate", **{"gen_ai.request.model": self.name}):          # крок 14
                reply = await self.inner.generate(prompt, system=system, schema=schema, max_tokens=max_tokens)
        except LLMUnavailable:
            await self.breaker.record_failure()
            raise
        await self.breaker.record_success()
        return reply

    async def stream(self, prompt: str, *, system: str) -> AsyncGenerator[str]:
        if wait := await self.breaker.retry_after():
            raise CircuitOpen(wait)
        try:
            with outside("llm stream", **{"gen_ai.request.model": self.name}):
                async with aclosing(self.inner.stream(prompt, system=system)) as pieces:
                    async for piece in pieces:
                        yield piece
        except LLMUnavailable:
            await self.breaker.record_failure()
            raise
        await self.breaker.record_success()

    async def aclose(self) -> None:
        await self.inner.aclose()


ANALYSIS_OFF = ("Аналіз моделлю вимкнено: на сервері немає ключа LLM (або LLM_PROVIDER=fake). "
                "Щоб увімкнути — задай GEMINI_API_KEY (чи LLM_PROVIDER=claude з ANTHROPIC_API_KEY) "
                "і перезапусти API.")


def is_real_llm(llm: LLMClient | None) -> bool:
    """Крок 9: чи є справжня модель. FakeLLM лише повторює заголовок — показувати це людям як «аналіз» не можна."""
    return llm is not None and llm.name != "fake"


def make_llm(provider: str | None = None) -> LLMClient | None:
    """Клієнт за змінними середовища; None — ключа немає (API відповідатиме 503 «LLM не налаштовано»)."""
    provider = provider or os.getenv("LLM_PROVIDER", "gemini")
    if provider == "fake":
        return FakeLLM()
    if provider == "gemini":
        if not (key := os.getenv("GEMINI_API_KEY")):
            return None
        models = [m.strip() for m in os.getenv("GEMINI_MODELS", "").split(",") if m.strip()] or MODEL_POOL
        return GeminiClient(key, models)
    if provider == "claude":                 # Claude: модель за замовчуванням — проста й дешева
        if not (key := os.getenv("ANTHROPIC_API_KEY")):
            return None
        effort = os.getenv("CLAUDE_EFFORT", "").strip() or CLAUDE_EFFORT       # порожньо в .env — як не задано
        if effort not in EFFORTS:
            raise ValueError(f"CLAUDE_EFFORT: {effort!r} — одне з {', '.join(EFFORTS)}")
        return AnthropicClient(key, os.getenv("CLAUDE_MODEL", "").strip() or CLAUDE_MODEL,
                               effort=EFFORTS[EFFORTS.index(effort)], name="claude")
    if provider == "anthropic":              # крок 7: модель — лише з ANTHROPIC_MODEL
        key, model = os.getenv("ANTHROPIC_API_KEY"), os.getenv("ANTHROPIC_MODEL")
        return AnthropicClient(key, model) if key and model else None
    raise ValueError(f"невідомий LLM_PROVIDER: {provider!r} (gemini, claude, anthropic або fake)")
