"""Крок 1 бази. Той самий API нотаток — але нотатки в базі SQLite, на сирому SQL.

Що нового (порівняно з api_12_project):
    - db.py           НОВИЙ: init_db (таблиця, один раз під час старту) і get_connection (з'єднання на запит)
    - storage.py      ті самі методи list/get/create/update/delete — всередині SQL замість словника
    - dependencies.py StorageDep: сховище на кожен запит, над з'єднанням цього запиту
    - routers/notes.py, schemas.py — БЕЗ ЗМІН

Нотатки тепер переживають перезапуск сервера: вони у файлі notes.db.

Запуск (з папки db_01_sqlite_raw):
    fastapi dev
У консолі сервера видно кожен SQL-запит (рядки "SQL  ...").
"""
from fastapi import FastAPI

from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "запити — на сирому SQL.",
    version="2.0.0",
)
log_requests(app)                    # друкує кожен запит у консоль uvicorn (див. request_log.py)

app.include_router(notes.router)     # усі ендпоінти /notes з routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
