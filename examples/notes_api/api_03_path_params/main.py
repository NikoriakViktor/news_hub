"""Крок 3. Параметр шляху: одна нотатка за id.

Що нового (порівняно з кроком 2):
    - `/notes/{note_id}` — частина адреси стає параметром функції;
    - анотація `note_id: int` — FastAPI сам перетворить "2" на 2,
      а "abc" не пропустить: відповість 422 ще до виклику функції.

Запуск:
    fastapi dev

Що відкрити:
    http://127.0.0.1:8000/notes/2     → {"id": 2, "title": "Вивчити FastAPI", "done": false}
    http://127.0.0.1:8000/notes/abc   → 422: "Input should be a valid integer"
    http://127.0.0.1:8000/notes/99    → null — нотатки немає, але й помилки немає. Виправимо в кроці 4.
"""
from fastapi import FastAPI

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки")
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


@app.get("/notes")
def list_notes():
    """Усі нотатки списком."""
    log_step("ендпоінт list_notes")
    return list(NOTES.values())


# {note_id} у адресі і параметр note_id у функції мають однакову назву — так FastAPI їх зв'язує.
@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """Одна нотатка за її id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return NOTES.get(note_id)            # немає такого id → None → у JSON це null
