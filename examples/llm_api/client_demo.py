"""Крок 7, розділ «Один інтерфейс LLMClient»: що повертає make_llm і як поводиться FakeLLM.

    python examples/llm_api/client_demo.py

Без мережі й без справжніх ключів: GeminiClient і AnthropicClient при створенні лише зберігають ключ.
"""
import asyncio
import os

import _step  # noqa: F401  — шлях до steps/07_llm_api

from news_hub.analysis import SYSTEM_PROMPT, NewsAnalysis, build_prompt
from news_hub.llm import FakeLLM, LLMClient, LLMUnavailable, make_llm

OK = ('{"summary": "НБУ знизив облікову ставку.", "category": "Економіка", "sentiment": "позитивна", '
      '"keywords": ["НБУ", "облікова ставка"]}')
TITLE = "Нацбанк знизив облікову ставку до 13%"


def describe(llm: LLMClient | None) -> str:
    if llm is None:
        return "None"
    models = getattr(llm, "models", None) or getattr(llm, "model", "")
    return f"{type(llm).__name__} name={llm.name!r} {models}"


async def main() -> None:
    for name in ("LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODELS", "ANTHROPIC_API_KEY", "ANTHROPIC_MODEL",
                 "CLAUDE_MODEL", "CLAUDE_EFFORT"):
        os.environ.pop(name, None)

    print("--- make_llm ---")
    print("без змінних:", describe(make_llm()))
    print("LLM_PROVIDER=fake:", describe(make_llm("fake")))
    os.environ["GEMINI_API_KEY"] = "test-key-not-real"
    gemini = make_llm("gemini")
    print("gemini + ключ:", describe(gemini))
    os.environ["ANTHROPIC_API_KEY"] = "test-key-not-real"
    print("claude + ключ:", describe(make_llm("claude")))
    print("anthropic без ANTHROPIC_MODEL:", describe(make_llm("anthropic")))
    try:
        make_llm("openai")
    except ValueError as error:
        print("ValueError:", error)
    for llm in (gemini,):
        if llm is not None:
            await llm.aclose()

    print("\n--- FakeLLM: відповідь, збій, далі без сценарію ---")
    fake = FakeLLM([OK, LLMUnavailable("503")])
    for attempt in (1, 2, 3):
        try:
            reply = await fake.generate(build_prompt(TITLE), system=SYSTEM_PROMPT, schema=NewsAnalysis)
            print(attempt, reply)
        except LLMUnavailable as error:
            print(attempt, "LLMUnavailable:", error)
    print("calls:", len(fake.calls))
    print("systems однакові:", set(fake.systems) == {SYSTEM_PROMPT})


asyncio.run(main())
