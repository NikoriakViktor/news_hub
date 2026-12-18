"""Крок 4 middleware. Rate limit: не більше 5 змін за хвилину з однієї адреси, далі — 429 і Retry-After.

Що нового (порівняно з кроком 3):
    - rate_limit.py   НОВИЙ: RateLimiter (лічильник у Redis) і залежність limit_writes
    - main.py         include_router(..., dependencies=[Depends(limit_writes)], responses={429: ...})
    - routers/notes.py, storage.py, cache.py, middleware.py — БЕЗ ЗМІН

Залежність, підключена в include_router, діє на КОЖЕН ендпоінт роутера — як middleware,
але лише для /notes, з доступом до інших залежностей (RedisDep) і з описом у /docs.

Django: rate limit немає; DRF — throttle_classes / DEFAULT_THROTTLE_RATES (теж на рівні view).

Запуск (з папки mw_04_rate_limit):
    alembic upgrade head
    fastapi dev
    RATE_LIMIT=2 RATE_WINDOW=30 fastapi dev       інший ліміт
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_writes
from .request_log import log_requests, log_step
from .routers import notes

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="3.3.0",
)

app.add_middleware(GZipMiddleware, minimum_size=500)   # найближчий до ендпоінта: бачить готову відповідь і її розмір
app.middleware("http")(add_process_time)
app.middleware("http")(add_request_id)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,                       # з яких сайтів можна
    allow_methods=["GET", "POST", "PATCH", "DELETE"],  # якими методами
    allow_headers=["Content-Type", "X-Request-ID"],    # які заголовки браузер може надіслати
    expose_headers=["X-Request-ID", "X-Process-Time"], # які заголовки відповіді JavaScript може прочитати
)
log_requests(app)                            # найзовнішній — друкує ──► і ◄──

# Залежність для всіх ендпоінтів роутера: сам роутер не змінюється
app.include_router(
    notes.router,
    dependencies=[Depends(limit_writes)],
    responses={429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
