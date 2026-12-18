"""Крок 6. Створити нотатку: POST і модель Pydantic.

Що нового (порівняно з кроком 5):
    - `@app.post` — метод для створення;
    - дані приходять у ТІЛІ запиту як JSON, а не в адресі;
    - модель `NoteCreate(BaseModel)` описує, яким має бути тіло;
    - параметр-модель FastAPI бере з тіла і перевіряє: немає title → 422;
    - `status_code=201` — «створено».

Запуск:
    fastapi dev

Як спробувати:
    Відкрий http://127.0.0.1:8000/docs → POST /notes → Try it out → тіло:
        {"title": "Прочитати книгу"}
    → 201 {"id": 4, "title": "Прочитати книгу", "done": false}
    Тіло {} → 422: Field required (title обов'язковий).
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
    """Що клієнт надсилає, щоб створити нотатку. id не надсилає — його дає сервер."""
    title: str              # обов'язкове: немає значення за замовчуванням
    done: bool = False      # необов'язкове: не прийшло → False


@app.get("/notes")
def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
    """Нотатки з пошуком, фільтром і обмеженням кількості."""
    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
    result = list(NOTES.values())
    if search:
        result = [n for n in result if search.lower() in n["title"].lower()]
    if done is not None:
        result = [n for n in result if n["done"] == done]
    return result[:limit]


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """Одна нотатка за її id. Немає такої — 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate):
    """Створити нотатку. Тіло — JSON з полем title (і, за бажанням, done)."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1                   # наступний вільний id
    NOTES[new_id] = {"id": new_id, **note.model_dump()}  # модель → словник
    return NOTES[new_id]
