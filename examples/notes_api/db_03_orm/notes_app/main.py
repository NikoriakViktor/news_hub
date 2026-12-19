"""Крок 3 бази. ORM: таблиця — клас NoteRow, запити — select(), рядки — об'єкти.

Що нового (порівняно з кроком 2):
    - tables.py       НОВИЙ: Base і NoteRow — таблиця notes як клас (як models.py у Django)
    - db.py           create_all замість CREATE TABLE; get_session (сесія ORM на запит) замість get_connection
    - storage.py      select(NoteRow), session.get/add/delete/commit замість тексту SQL
    - schemas.py      Note: from_attributes=True — модель уміє читати об'єкт NoteRow
    - routers/notes.py — БЕЗ ЗМІН
    - debug_page.py   НОВИЙ, допоміжний: сторінка / — запит, шари, які він пройшов, SQL і відповідь

Запуск (з папки db_03_orm):
    fastapi dev
У консолі сервера видно кожен SQL-запит (рядки "SQL  ...").
Те саме в браузері: http://127.0.0.1:8000/ — сторінка-налагоджувач.
"""
from fastapi import FastAPI

from .debug_page import mount_debug_page
from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "запити — SQLAlchemy ORM.",
    version="2.0.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py
mount_debug_page(app)                # сторінка / : запит → шари → SQL → відповідь (див. debug_page.py)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
