"""Крок 9. Правила для даних і гарна документація.

Що нового (порівняно з кроком 8):
    - `Field(min_length=1, max_length=100)` — правила для полів моделі;
    - `Annotated[int, Query(ge=1, le=100)] = 10` — правила для параметрів запиту: limit=0 → 422;
      тип і правила — в Annotated, значення за замовчуванням — після `=`, як звичайно в Python;
    - `summary=` і `tags=` — короткий заголовок і група ендпоінта в /docs;
    - `description=` у FastAPI(...) — опис усього API вгорі /docs.

Запуск:
    fastapi dev

Як спробувати:
    POST /notes тіло {"title": ""}     → 422: String should have at least 1 character
    GET /notes?limit=0                 → 422: Input should be greater than or equal to 1
    http://127.0.0.1:8000/docs         → ендпоінти згруповані: notes, system
"""
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from request_log import log_requests, log_step

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.",
    version="0.9.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


class NoteCreate(BaseModel):
    """Вхід для POST."""
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")


class NoteUpdate(BaseModel):
    """Вхід для PATCH: надсилаєш лише те, що міняєш."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value):
        """None означає «поле не надіслали». Явний null у тілі — помилка 422, а не «стерти поле»."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    id: int = Field(description="номер нотатки, дає сервер", examples=[1])
    title: str = Field(description="текст нотатки", examples=["Купити молоко"])
    done: bool = Field(description="чи виконано", examples=[False])


def find_note(note_id: int) -> dict:
    """Нотатка за id або 404."""
    log_step("функція find_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


@app.get("/health", tags=["system"], summary="Сервер працює")
def health():
    """Відповідає {"status": "ok"}, якщо сервер запущений."""
    log_step("ендпоінт health")
    return {"status": "ok"}


@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(
    search: Annotated[str, Query(max_length=50, description="шукати текст у назві")] = "",
    done: Annotated[bool | None, Query(description="true — виконані, false — невиконані")] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="скільки нотаток віддати (1–100)")] = 10,
):
    """Нотатки з пошуком, фільтром і обмеженням кількості."""
    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
    result = list(NOTES.values())
    if search:
        result = [n for n in result if search.lower() in n["title"].lower()]
    if done is not None:
        result = [n for n in result if n["done"] == done]
    return result[:limit]


@app.get("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Одна нотатка")
def get_note(note_id: int):
    """Нотатка за її id. Немає — 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    return find_note(note_id)


@app.post("/notes", response_model=Note, status_code=201, tags=["notes"], summary="Створити нотатку")
def create_note(note: NoteCreate):
    """Створює нотатку і повертає її з новим id. Порожній title → 422."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1
    NOTES[new_id] = {"id": new_id, **note.model_dump()}
    return NOTES[new_id]


@app.patch("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Змінити нотатку")
def update_note(note_id: int, changes: NoteUpdate):
    """Змінює лише поля з тіла запиту."""
    log_step("ендпоінт update_note", note_id=note_id, changes=changes)
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))
    return note


@app.delete("/notes/{note_id}", status_code=204, tags=["notes"], summary="Видалити нотатку")
def delete_note(note_id: int):
    """Видаляє нотатку. Успіх — 204 без тіла."""
    log_step("ендпоінт delete_note", note_id=note_id)
    find_note(note_id)
    del NOTES[note_id]
