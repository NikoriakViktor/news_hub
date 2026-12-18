"""Крок 2. Кілька ендпоінтів і перші дані.

Що нового (порівняно з кроком 1):
    - кілька ендпоінтів в одному застосунку;
    - дані — звичайний словник у пам'яті `NOTES`;
    - функція може повертати список — у JSON це масив `[...]`.

Запуск:
    fastapi dev

Що відкрити:
    http://127.0.0.1:8000/          → привітання
    http://127.0.0.1:8000/about     → опис застосунку
    http://127.0.0.1:8000/notes     → список нотаток
    http://127.0.0.1:8000/nothing   → 404: такої адреси немає, FastAPI відповів сам
"""
from fastapi import FastAPI

from request_log import log_requests, log_step

app = FastAPI(title="Нотатки")       # title видно вгорі сторінки /docs
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

# «База даних» поки що — словник у пам'яті: id нотатки → нотатка.
# Після перезапуску сервера зміни зникнуть — для навчання це нормально.
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


@app.get("/")
def hello():
    """Привітання."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}


@app.get("/about")
def about():
    """Що це за застосунок."""
    log_step("ендпоінт about")
    return {"app": "Нотатки", "version": 2, "notes_count": len(NOTES)}


@app.get("/notes")
def list_notes():
    """Усі нотатки списком."""
    log_step("ендпоінт list_notes")
    return list(NOTES.values())          # dict.values() → список словників → JSON-масив
