"""Помічник нотаток: POST /assistant/drafts — текст → чернетки (у базу НЕ пише).

Чому чернетки, а не одразу нотатки: модель помиляється. Людина дивиться і вирішує, що зберегти
(POST /notes для кожної). Виклик моделі коштує грошей — тому лише з токеном і з окремим лімітом (main.py).
"""
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..assistant import NoteDraft, extract_notes
from ..llm import LLMDep, LLMError
from ..prompts import DEFAULT_VARIANT, VARIANTS
from ..request_log import log_step

router = APIRouter(prefix="/assistant", tags=["assistant"])


PromptName = Literal[tuple(VARIANTS)]           # у /docs — випадний список варіантів; інше ім'я → 422


class DraftRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000, examples=["Завтра купити молоко і подзвонити мамі"])


@router.post("/drafts", summary="Текст → чернетки нотаток (LLM)")
def make_drafts(body: DraftRequest, llm: LLMDep, prompt: PromptName = DEFAULT_VARIANT) -> list[NoteDraft]:
    """Модель розбиває текст на справи. ?prompt= — варіант промпту (prompts.py), для порівняння.
    Модель недоступна або відповіла не за форматом → 503."""
    log_step("ендпоінт make_drafts", chars=len(body.text), prompt=prompt)
    try:
        return extract_notes(body.text, llm, prompt)
    except LLMError as error:
        raise HTTPException(status_code=503, detail=f"Помічник недоступний: {error}") from error
