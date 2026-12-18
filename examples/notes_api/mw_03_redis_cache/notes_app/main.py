"""Крок 3 middleware. Кеш у Redis: однаковий список нотаток удруге — з кешу, без SQL.

Що нового (порівняно з кроком 2):
    - cache.py         НОВИЙ: get_redis (scope="lifespan"), NoteCache, CachedNoteStorage
    - dependencies.py  StorageDep → CachedNoteStorage
    - main.py          лише цей опис
    - routers/notes.py, storage.py, middleware.py — БЕЗ ЗМІН

Кеш — не middleware: middleware не знає, що таке «нотатка» і коли список застарів.
Кешуємо там, де відомо і що читаємо, і коли змінюємо, — у сховищі.

Django: те саме вбудованим кешем cache.get/cache.set; або весь сайт middleware
UpdateCacheMiddleware + FetchFromCacheMiddleware (кешує цілі відповіді, про нотатки не знає).

Запуск (з папки mw_03_redis_cache):
    alembic upgrade head
    fastapi dev                               Redis у пам'яті (fakeredis)
    docker run -d --name notes-redis -p 6379:6379 redis:7-alpine        справжній Redis
    REDIS_URL=redis://localhost:6379/0 fastapi dev
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .request_log import log_requests, log_step
from .routers import notes

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="3.2.0",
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

app.include_router(notes.router)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
