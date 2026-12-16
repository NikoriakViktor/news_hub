"""Крок 7, розділ «Асинхронний клієнт і пул моделей»: справжній GeminiClient, але без мережі.

    python examples/llm_api/pool_demo.py

`client.aio.models` підмінено об'єктом, що відповідає за сценарієм (помилка з кодом або відповідь) —
так само роблять тести tests/unit/test_llm.py. Видно порядок моделей, рішення за кодом і журнал.
"""
import asyncio
from types import SimpleNamespace
from typing import Any

import _step

from google.genai import errors as genai_errors

from news_hub import llm as llm_module
from news_hub.analysis import NewsAnalysis
from news_hub.llm import GeminiClient, LLMUnavailable

OK_JSON = '{"summary": "Уряд ухвалив бюджет", "category": "Економіка", "sentiment": "нейтральна", "keywords": []}'


def error(code: int) -> genai_errors.APIError:
    return genai_errors.APIError(code, {"error": {"code": code, "message": f"provider says {code}", "status": "X"}})


def ok() -> SimpleNamespace:
    usage = SimpleNamespace(prompt_token_count=120, candidates_token_count=40, thoughts_token_count=15)
    return SimpleNamespace(text=OK_JSON, usage_metadata=usage)


class ScriptedModels:
    def __init__(self, *outcomes: Any) -> None:
        self.outcomes, self.tried = list(outcomes), []

    async def generate_content(self, **kwargs: Any) -> Any:
        self.tried.append(kwargs["model"])
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


async def run(title: str, *outcomes: Any) -> None:
    print(f"\n===== {title} =====")
    client = GeminiClient(api_key="test-key-not-real")
    models = ScriptedModels(*outcomes)
    client._client = SimpleNamespace(aio=SimpleNamespace(models=models))  # type: ignore[assignment]
    try:
        reply = await client.generate("<news>Уряд ухвалив бюджет</news>", system="система", schema=NewsAnalysis)
        print("reply:", reply.model, reply.input_tokens, reply.output_tokens)
    except LLMUnavailable as exc:
        print("LLMUnavailable:", exc)
    print("tried:", models.tried)


async def main() -> None:
    _step.show_log()
    llm_module.RETRY_BACKOFF = 0.0          # у демо не чекаємо секунду перед повтором
    print("MODEL_POOL:", llm_module.MODEL_POOL)
    await run("503, 429, ok", error(503), error(429), ok())
    await run("400 — наш запит хибний", error(400), ok())
    await run("усі зайняті (429)", *[error(429)] * 4)
    await run("перша перевантажена (503), решта 429, повтор першої", error(503), error(429), error(429), error(429), ok())
    await run("тайм-аут мережі, потім ok", TimeoutError(), ok())


asyncio.run(main())
