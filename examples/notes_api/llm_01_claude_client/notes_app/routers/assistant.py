"""Помічник нотаток: POST /assistant/drafts — текст → чернетки (у базу НЕ пише).

Чому чернетки, а не одразу нотатки: модель помиляється. Людина дивиться і вирішує, що зберегти
(POST /notes для кожної). Виклик моделі коштує грошей — тому лише з токеном і з окремим лімітом (main.py).
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..assistant import NoteDraft, extract_notes
from ..llm import LLMDep, LLMError
from ..request_log import log_step

router = APIRouter(prefix="/assistant", tags=["assistant"])


class DraftRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000, examples=["Завтра купити молоко і подзвонити мамі"])


@router.post("/drafts", summary="Текст → чернетки нотаток (LLM)")
def make_drafts(body: DraftRequest, llm: LLMDep) -> list[NoteDraft]:
    """Модель розбиває текст на справи. Модель недоступна або відповіла не за форматом → 503."""
    log_step("ендпоінт make_drafts", chars=len(body.text))
    try:
        return extract_notes(body.text, llm)
    except LLMError as error:
        raise HTTPException(status_code=503, detail=f"Помічник недоступний: {error}") from error
