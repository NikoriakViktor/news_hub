"""Крок 4 бази. Міграції Alembic: схема бази — у файлах-міграціях; нове поле content.

Що нового (порівняно з кроком 3):
    - migrations/, alembic.ini  НОВІ: Alembic; 0001 — таблиця notes і перші нотатки, 0002 — колонка content
    - tables.py       нове поле content
    - schemas.py      поле content у NoteCreate, NoteUpdate, Note
    - db.py           без create_all: таблицю створюють міграції, сервер лише перевіряє, що вона є
    - routers/notes.py, storage.py — БЕЗ ЗМІН

Запуск (з папки db_04_alembic):
    alembic upgrade head                     спершу: створити / оновити таблиці (Django: migrate)
    fastapi dev
У консолі сервера видно кожен SQL-запит (рядки "SQL  ...").
"""
from fastapi import FastAPI

from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "запити — SQLAlchemy ORM, схема — міграції Alembic.",
    version="2.0.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
