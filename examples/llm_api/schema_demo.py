"""Крок 7, розділ «JSON за схемою + Pydantic»: що бачить модель, що ловить NewsAnalysis, як працює повтор.

    python examples/llm_api/schema_demo.py

Без мережі: «модель» — FakeLLM зі сценарієм.
"""
import asyncio
import json

import _step

from pydantic import ValidationError

from news_hub.analysis import NewsAnalysis, analyze_news
from news_hub.llm import FakeLLM, InvalidLLMOutput

OK = ('{"summary": "НБУ знизив облікову ставку.", "category": "Економіка", "sentiment": "позитивна", '
      '"keywords": ["НБУ", "облікова ставка"]}')
BAD_SENTIMENT = OK.replace("позитивна", "дуже погана")
TITLE = "Нацбанк знизив облікову ставку до 13%"

BAD_REPLIES = {
    "балачки": 'Звісно! Ось аналіз: {"summary": "…"}',
    "не з переліку": BAD_SENTIMENT,
    "розділ сайту": OK.replace("Економіка", "Новини"),
    "зайве поле": OK[:-1] + ', "mood": "сумно"}',
    "порожньо": "",
    "6 слів": OK.replace('["НБУ", "облікова ставка"]', '["a", "b", "c", "d", "e", "f"]'),
    "обрізано": OK[:60],
}


async def main() -> None:
    _step.show_log()
    print("--- схема, яку отримує модель ---")
    print(json.dumps(NewsAnalysis.model_json_schema(), ensure_ascii=False, indent=2))

    print("\n--- NewsAnalysis на поганих відповідях ---")
    for name, text in BAD_REPLIES.items():
        try:
            NewsAnalysis.model_validate_json(text)
            print(f"{name}: пройшло")
        except ValidationError as error:
            first = error.errors()[0]
            print(f"{name}: {error.error_count()} | {first['type']} | loc={first['loc']} | {first['msg']}")
    spaced = NewsAnalysis.model_validate_json(
        '{"summary": "  НБУ знизив ставку.  ", "category": "Економіка", "sentiment": "нейтральна", "keywords": []}')
    print("пробіли:", spaced)

    print("\n--- повтор: перша відповідь погана, друга добра ---")
    fake = FakeLLM([BAD_SENTIMENT, OK])
    print(await analyze_news(TITLE, fake))
    print("другий промпт:")
    print(fake.calls[1])

    print("\n--- двічі погано ---")
    fake = FakeLLM(["не json", OK.replace("Економіка", "Новини")])
    try:
        await analyze_news(TITLE, fake)
    except InvalidLLMOutput as error:
        print("InvalidLLMOutput:", error)
    print("calls:", len(fake.calls))


asyncio.run(main())
