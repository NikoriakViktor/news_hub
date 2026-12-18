"""Крок 8. Повний CRUD: змінити і видалити.

Що нового (порівняно з кроком 7):
    - `@app.patch` — змінити частину полів;
    - `@app.delete` — видалити, відповідь 204 без тіла;
    - модель `NoteUpdate` — усі поля необов'язкові;
    - `model_dump(exclude_unset=True)` — лише ті поля, які клієнт реально надіслав;
    - функція `find_note` — спільна перевірка «є така нотатка?» для трьох ендпоінтів.

CRUD = Create · Read · Update · Delete:
    POST   /notes            створити
    GET    /notes            список
    GET    /notes/{id}       одна
    PATCH  /notes/{id}       змінити
    DELETE /notes/{id}       видалити

Запуск:
    fastapi dev

Як спробувати в /docs:
    PATCH /notes/1  тіло {"done": true}   → title лишився, done став true
    DELETE /notes/1                       → 204
    GET /notes/1                          → 404
"""
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки")
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


class NoteCreate(BaseModel):
    """Вхід для POST: title обов'язковий."""
    title: str
    done: bool = False


class NoteUpdate(BaseModel):
    """Вхід для PATCH: усе необов'язкове — надсилаєш лише те, що міняєш."""
    title: str | None = None
    done: bool | None = None


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    id: int
    title: str
    done: bool


def find_note(note_id: int) -> dict:
    """Нотатка за id або 404. Одна перевірка замість трьох однакових if."""
    log_step("функція find_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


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
    """Одна нотатка за її id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return find_note(note_id)


@app.post("/notes", response_model=Note, status_code=201)
def create_note(note: NoteCreate):
    """Створити нотатку."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1
    NOTES[new_id] = {"id": new_id, **note.model_dump()}
    return NOTES[new_id]


@app.patch("/notes/{note_id}", response_model=Note)
def update_note(note_id: int, changes: NoteUpdate):
    """Змінити нотатку: лише поля, які прийшли в тілі."""
    log_step("ендпоінт update_note", note_id=note_id, changes=changes)
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))   # {"done": true} → змінюється лише done
    return note


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    """Видалити нотатку. 204 No Content — успіх без тіла відповіді."""
    log_step("ендпоінт delete_note", note_id=note_id)
    find_note(note_id)                   # немає → 404
    del NOTES[note_id]
