"""Крок 7. Модель відповіді: що сервер обіцяє повернути.

Що нового (порівняно з кроком 6):
    - модель `Note` — нотатка, як її бачить клієнт (з id);
    - `response_model=Note` / `list[Note]` — FastAPI перевіряє і фільтрує відповідь;
    - у /docs з'явилась схема відповіді: клієнт знає, які поля прийдуть;
    - зайве поле (тут `secret`) у відповідь НЕ потрапить — лише поля моделі.

Запуск:
    fastapi dev

Що відкрити:
    http://127.0.0.1:8000/notes/1   → без поля secret, хоч у словнику воно є
    http://127.0.0.1:8000/docs      → внизу розділ Schemas: Note, NoteCreate
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки")
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

# У «базі» може бути службове поле, яке клієнтам показувати не треба
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False, "secret": "внутрішнє"},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False, "secret": "внутрішнє"},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True, "secret": "внутрішнє"},
}


class NoteCreate(BaseModel):
    """Вхід: що клієнт надсилає, щоб створити нотатку."""
    title: str
    done: bool = False


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    id: int
    title: str
    done: bool


@app.get("/notes", response_model=list[Note])
def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
    """Нотатки з пошуком, фільтром і обмеженням кількості."""
    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
    result = list(NOTES.values())
    if search:
        result = [n for n in result if search.lower() in n["title"].lower()]
    if done is not None:
        result = [n for n in result if n["done"] == done]
    return result[:limit]


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int):
    """Одна нотатка за її id. Немає такої — 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]                # словник із secret → FastAPI лишить лише id, title, done


@app.post("/notes", response_model=Note, status_code=201)
def create_note(note: NoteCreate):
    """Створити нотатку."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1
    NOTES[new_id] = {"id": new_id, **note.model_dump(), "secret": "внутрішнє"}
    return NOTES[new_id]
