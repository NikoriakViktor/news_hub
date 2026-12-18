"""Крок 1 middleware. Власні middleware: X-Process-Time і X-Request-ID для кожного запиту.

Що нового (порівняно з db_04_alembic):
    - middleware.py   НОВИЙ: add_process_time і add_request_id
    - main.py         підключення middleware; log_requests тепер ПІСЛЯ них (найзовнішній)
    - request_log.py  log_layer — рядки middleware в консолі
    - routers/notes.py, storage.py, db.py — БЕЗ ЗМІН

Порядок: middleware, підключений ОСТАННІМ, — найзовнішній («цибуля»):

    запит   ──► request_log ──► add_request_id ──► add_process_time ──► ендпоінт
    відповідь ◄── request_log ◄── add_request_id ◄── add_process_time ◄──┘

Django: навпаки — ПЕРШИЙ у списку MIDDLEWARE найзовнішній.

Запуск (з папки mw_01_middleware):
    alembic upgrade head
    fastapi dev
"""
from fastapi import FastAPI

from .middleware import add_process_time, add_request_id
from .request_log import log_requests, log_step
from .routers import notes

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="3.0.0",
)

# Те саме, що декоратор @app.middleware("http") над функцією. Останній підключений — найзовнішній.
app.middleware("http")(add_process_time)     # 1-й: найближчий до ендпоінта
app.middleware("http")(add_request_id)       # 2-й: обгортає add_process_time
log_requests(app)                            # 3-й: найзовнішній — друкує ──► і ◄── (див. request_log.py)

app.include_router(notes.router)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
