"""Крок 2 бази. Той самий SQL — але через SQLAlchemy: engine, пул з'єднань, text() і параметри :name.

Що нового (порівняно з кроком 1):
    - db.py           get_engine (engine один раз під час старту) і get_connection (з'єднання з пулу на запит)
    - storage.py      той самий SQL у text(...), параметри :title замість ?, INSERT ... RETURNING
    - requirements    + sqlalchemy
    - routers/notes.py, schemas.py — БЕЗ ЗМІН; dependencies.py — лише коментарі

Адреса бази — змінна DATABASE_URL (без неї — sqlite:///notes.db).

Запуск (з папки db_02_engine_text):
    fastapi dev
У консолі сервера видно кожен SQL-запит (рядки "SQL  ...").
"""
from fastapi import FastAPI

from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "запити — SQL через SQLAlchemy text().",
    version="2.0.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
