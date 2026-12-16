"""Крок 7, розділ «Circuit breaker»: простий лічильник у пам'яті → гонка GET+SET → CircuitBreaker у Redis.

    python examples/llm_api/breaker_demo.py                       # fakeredis (без сервера)
    REDIS_URL=redis://localhost:6379/5 python examples/llm_api/breaker_demo.py   # справжній Redis

Гонку GET+SET видно лише на справжньому Redis: fakeredis не віддає керування між командами.
"""
import asyncio
import os
import time

import _step

import fakeredis
from redis.asyncio import Redis

from news_hub.analysis import SYSTEM_PROMPT, NewsAnalysis
from news_hub.llm import CircuitBreaker, CircuitOpen, FakeLLM, GuardedLLM, LLMUnavailable


class MemoryBreaker:
    """Перша думка: лічильник у пам'яті процесу."""

    def __init__(self, threshold: int = 5, cooldown: float = 300) -> None:
        self.failures, self.threshold, self.cooldown, self.open_until = 0, threshold, cooldown, 0.0

    def allowed(self) -> bool:
        return time.monotonic() >= self.open_until

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.threshold:
            self.open_until, self.failures = time.monotonic() + self.cooldown, 0


def make_redis() -> Redis:
    url = os.getenv("REDIS_URL")
    return Redis.from_url(url, decode_responses=True) if url else fakeredis.FakeAsyncRedis(decode_responses=True)


async def race(redis: Redis) -> None:
    await redis.delete("demo:getset", "demo:incr")

    async def get_then_set() -> None:
        value = int(await redis.get("demo:getset") or 0)
        await redis.set("demo:getset", value + 1, ex=60)

    await asyncio.gather(*(get_then_set() for _ in range(20)))
    await asyncio.gather(*(redis.incr("demo:incr") for _ in range(20)))
    print("20 одночасних збоїв → GET, потім SET:", await redis.get("demo:getset"))
    print("20 одночасних збоїв → INCR:          ", await redis.get("demo:incr"))
    await redis.delete("demo:getset", "demo:incr")


async def main() -> None:
    _step.show_log()
    print("--- лічильник у пам'яті: два процеси застосунку ---")
    worker_a, worker_b = MemoryBreaker(), MemoryBreaker()
    for n in range(6):
        (worker_a if n % 2 == 0 else worker_b).failure()
    print("6 збоїв, по 3 на процес → A відкритий:", not worker_a.allowed(), "| B відкритий:", not worker_b.allowed())

    redis = make_redis()
    print("\n--- гонка лічильника ---", "справжній Redis" if os.getenv("REDIS_URL") else "fakeredis")
    await race(redis)

    print("\n--- GuardedLLM + CircuitBreaker: провайдер лежить ---")
    breaker = CircuitBreaker(redis)
    await redis.delete(breaker.failures_key, breaker.open_key)
    print("threshold/window/cooldown:", breaker.threshold, breaker.window, breaker.cooldown,
          breaker.failures_key, breaker.open_key)
    fake = FakeLLM([LLMUnavailable("моделі Gemini зараз недоступні")] * 5)
    guarded = GuardedLLM(fake, breaker)
    for n in range(1, 7):
        try:
            await guarded.generate("<news>x</news>", system=SYSTEM_PROMPT, schema=NewsAnalysis)
        except CircuitOpen as error:
            print(n, "CircuitOpen", error.retry_after, "|", error)
            continue
        except LLMUnavailable:
            pass
        print(n, "LLMUnavailable | failures =", await redis.get(breaker.failures_key),
              "| open TTL =", await redis.ttl(breaker.open_key))
    print("provider calls:", len(fake.calls))
    await redis.delete(breaker.failures_key, breaker.open_key)

    print("\n--- Redis недоступний ---")
    broken = CircuitBreaker(Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2))
    await broken.record_failure()
    print("retry_after:", await broken.retry_after())
    await redis.aclose()


asyncio.run(main())
