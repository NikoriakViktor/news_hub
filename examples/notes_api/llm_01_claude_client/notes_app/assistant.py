"""Помічник: вільний текст → чернетки нотаток. Промпт тут, модель — у llm.py, HTTP — у routers/assistant.py.

Модель повертає ТЕКСТ. Довіряти йому не можна: перевіряємо Pydantic, як будь-який вхід від клієнта.
"""
import json

from pydantic import BaseModel, Field, ValidationError

from .llm import LLMClient, LLMError
from .request_log import log_step


class NoteDraft(BaseModel):
    """Одна чернетка: ще не збережена нотатка."""
    title: str = Field(min_length=1, max_length=200, description="коротка дія: «Купити молоко»")
    done: bool = Field(False, description="true, якщо користувач пише, що вже зробив")


class NoteDrafts(BaseModel):
    """Відповідь моделі цілком. Об'єкт, а не голий список: так схему легше розширити."""
    notes: list[NoteDraft]


# Крок 1: найпростіший промпт — інструкція і текст в одному повідомленні. У кроці 2 — варіанти кращі.
PROMPT = """Розбий текст користувача на окремі нотатки-справи.
Відповідь — лише JSON без пояснень: {{"notes": [{{"title": "…", "done": false}}]}}

Текст: {text}"""


def parse_drafts(text: str) -> list[NoteDraft]:
    """JSON з відповіді моделі → перевірені чернетки. Модель іноді обгортає JSON у ```json … ``` — знімаємо."""
    cleaned = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        return NoteDrafts.model_validate(json.loads(cleaned)).notes
    except (json.JSONDecodeError, ValidationError) as error:
        raise LLMError(f"модель повернула не той формат: {error}") from error


def extract_notes(text: str, llm: LLMClient) -> list[NoteDraft]:
    reply = llm.complete(messages=[{"role": "user", "content": PROMPT.format(text=text)}])
    drafts = parse_drafts(reply.text)
    log_step(f"помічник: {len(drafts)} чернеток", model=reply.model)
    return drafts
