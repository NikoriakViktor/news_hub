"""Крок 4. Помилка 404: «такої нотатки немає».

Що нового (порівняно з кроком 3):
    - `HTTPException(status_code=404, detail=...)` — відповісти клієнту помилкою;
    - `raise` зупиняє функцію, і FastAPI сам перетворює виняток на JSON-відповідь.

Запуск:
    fastapi dev

Що відкрити:
    http://127.0.0.1:8000/notes/2    → 200, нотатка
    http://127.0.0.1:8000/notes/99   → 404 {"detail": "Нотатку 99 не знайдено"}

Запам'ятай статуси:
    200 — усе добре;
    404 — такого ресурсу немає;
    422 — запит неправильний (наприклад, /notes/abc).
"""
from fastapi import FastAPI, HTTPException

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


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """Одна нотатка за її id. Немає такої — 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    if note_id not in NOTES:
        # raise, а не return: функція далі не виконується, клієнт отримує статус 404
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
