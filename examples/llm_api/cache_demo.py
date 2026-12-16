"""Крок 7, розділ «База, кеш і вартість»: спершу словник у пам'яті, потім AnalysisCache у Redis.

    python examples/llm_api/cache_demo.py
"""
import asyncio

import _step

import fakeredis

from news_hub import analysis
from news_hub.analysis import AnalysisCache, analyze_news, text_hash
from news_hub.llm import FakeLLM

TITLE = "Нацбанк знизив облікову ставку до 13%"


async def main() -> None:
    print("--- простий Python: словник за id новини ---")
    by_id: dict[int, str] = {}
    calls = 0
    for news_id in (1, 1, 169):            # 169 — той самий заголовок після DELETE і нового збору
        if news_id not in by_id:
            calls += 1
            by_id[news_id] = f"аналіз «{TITLE}»"
    print("викликів моделі:", calls, "| ключі:", list(by_id))

    print("\n--- AnalysisCache: ключ — хеш тексту ---")
    redis = fakeredis.FakeAsyncRedis(decode_responses=True)
    cache, fake = AnalysisCache(redis), FakeLLM()
    first = await analyze_news(TITLE, fake, cache)
    second = await analyze_news(f"  {TITLE} ", fake, cache)
    print("first:", first.model, first.cached, first.input_tokens, first.output_tokens)
    print("second:", second.model, second.cached, second.input_tokens, second.output_tokens)
    print("calls:", len(fake.calls), "| keys:", await redis.keys("llm:*"))

    print("\n--- PROMPT_VERSION у ключі ---")
    print("v1:", text_hash(TITLE))
    analysis.PROMPT_VERSION = 2
    print("v2:", text_hash(TITLE), "| у кеші:", await cache.get(TITLE))


asyncio.run(main())
