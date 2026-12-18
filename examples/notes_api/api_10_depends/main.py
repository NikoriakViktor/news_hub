"""Крок 10. Залежності (Depends): спільний код для кількох ендпоінтів.

Проблема (подивись на крок 9):
    - `find_note(note_id)` ми викликаємо вручну в get, patch і delete —
      забув в одному місці → там немає 404 (а є 500);
    - параметри `limit` з правилами треба повторювати в кожному ендпоінті, де є список.

Рішення — два різні інструменти для двох різних проблем:

    1. ЗАЛЕЖНІСТЬ — коли перед ендпоінтом треба щось ЗРОБИТИ (знайти, перевірити, відкрити):
           note: Annotated[dict, Depends(get_note_or_404)]
           ^ ім'я  ^ тип результату  ^ яку функцію викликати перед ендпоінтом

    2. МОДЕЛЬ ПАРАМЕТРІВ — коли треба лише ЗІБРАТИ кілька параметрів запиту з правилами:
           page: Annotated[Pagination, Query()]
           ^ ім'я  ^ модель Pydantic  ^ поля моделі — з рядка запиту (?skip=&limit=)

Що нового (порівняно з кроком 9):
    - `get_note_or_404` — залежність: дістає нотатку за `note_id` зі шляху або кидає 404;
    - ендпоінти отримують ГОТОВУ нотатку і вже не перевіряють, чи вона є;
    - `Pagination` — модель параметрів skip/limit, спільна для двох списків.

Звідки що береться:

    GET /notes          ← page: Pagination           ← ?skip=&limit= (модель параметрів)
    GET /done           ← page: Pagination           ← ?skip=&limit= (модель параметрів)
    GET /notes/{id}     ← note ← get_note_or_404     ← note_id (зі шляху)
    PATCH /notes/{id}   ← note ← get_note_or_404     ← note_id (зі шляху)   + тіло NoteUpdate
    DELETE /notes/{id}  ← note ← get_note_or_404     ← note_id (зі шляху)

Запуск:
    fastapi dev

Що спробувати:
    http://127.0.0.1:8000/notes?limit=2      → 2 нотатки
    http://127.0.0.1:8000/done?limit=0       → 422: правило з Pagination працює і тут
    http://127.0.0.1:8000/notes/99           → 404 від get_note_or_404, ендпоінт не викликався
    /docs → у GET /notes окремі параметри skip і limit: FastAPI розгорнув модель Pagination.
"""
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки", version="0.10.0")
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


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
    id: int
    title: str
    done: bool


# ---------------------------------------------------------------------------
# Модель параметрів: лише ЗБИРАЄ параметри рядка запиту з правилами.
# Нічого не робить — тому це не залежність, а модель.
# ---------------------------------------------------------------------------

class Pagination(BaseModel):
    """Сторінка списку: ?skip=&limit=. Правила описані ОДИН раз."""
    skip: int = Field(0, ge=0, description="скільки нотаток пропустити")
    limit: int = Field(10, ge=1, le=100, description="скільки нотаток віддати (1–100)")


# Query() каже: поля моделі беруться з рядка запиту (без Query() модель читалась би з тіла)
PageParams = Annotated[Pagination, Query()]


# ---------------------------------------------------------------------------
# Залежність: звичайна функція, яку FastAPI викликає ПЕРЕД ендпоінтом.
# Її параметри FastAPI заповнює так само, як параметри ендпоінта: зі шляху, з рядка запиту, з тіла.
# ---------------------------------------------------------------------------

def get_note_or_404(note_id: int) -> dict:
    """Нотатка за `note_id` зі шляху. Немає — 404, і ендпоінт навіть не викликається."""
    log_step("залежність get_note_or_404", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


# Скорочення, щоб не писати Annotated[...] у кожному ендпоінті
NoteDep = Annotated[dict, Depends(get_note_or_404)]


# ---------------------------------------------------------------------------
# Ендпоінти
# ---------------------------------------------------------------------------

@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(page: PageParams, search: str = ""):
    """Нотатки з пошуком. skip і limit приходять у моделі Pagination."""
    log_step("ендпоінт list_notes", page=page, search=search)
    result = [n for n in NOTES.values() if search.lower() in n["title"].lower()]
    return result[page.skip:page.skip + page.limit]


@app.get("/done", response_model=list[Note], tags=["notes"], summary="Виконані нотатки")
def list_done(page: PageParams):
    """Лише виконані — та сама модель Pagination без жодного повторення правил."""
    log_step("ендпоінт list_done", page=page)
    result = [n for n in NOTES.values() if n["done"]]
    return result[page.skip:page.skip + page.limit]


@app.get("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Одна нотатка")
def get_note(note: NoteDep):
    """Нотатка вже знайдена залежністю — просто повертаємо її."""
    log_step("ендпоінт get_note", note=note)
    return note


@app.patch("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep):
    """Нотатка — із залежності, зміни — з тіла запиту."""
    log_step("ендпоінт update_note", changes=changes, note=note)
    note.update(changes.model_dump(exclude_unset=True))
    return note


@app.delete("/notes/{note_id}", status_code=204, tags=["notes"], summary="Видалити нотатку")
def delete_note(note: NoteDep):
    """Видаляємо нотатку, яку знайшла залежність."""
    log_step("ендпоінт delete_note", note=note)
    del NOTES[note["id"]]
