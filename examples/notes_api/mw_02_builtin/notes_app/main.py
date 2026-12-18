"""Крок 2 middleware. Готові middleware: CORS (браузер з іншого сайту) і GZip (стиснення великих відповідей).

Що нового (порівняно з кроком 1):
    - main.py   CORSMiddleware і GZipMiddleware через app.add_middleware(...)
    - усе інше  БЕЗ ЗМІН

Готові middleware — класи; підключають їх app.add_middleware(Клас, налаштування=...).
Правило порядку те саме: останній підключений — найзовнішній.

    запит ──► request_log ──► CORS ──► add_request_id ──► add_process_time ──► GZip ──► ендпоінт

CORS стоїть зовні: на «попередній» запит браузера (OPTIONS) він відповідає сам, далі запит не йде.
GZip — найближче до ендпоінта: тут відповідь ще має Content-Length, і GZip бачить, що вона мала.
Middleware з @app.middleware("http") передають тіло далі потоком, без Content-Length;
якби GZip стояв зовні від них, він стискав би навіть {"status": "ok"} (перевірено тестом test_gzip_only_big_responses).

Django: SecurityMiddleware, SessionMiddleware, CsrfViewMiddleware … — уже в settings.MIDDLEWARE нового проєкту;
CORS — окремий пакет django-cors-headers; GZip — django.middleware.gzip.GZipMiddleware.
У FastAPI список порожній: підключаєш лише те, що потрібно.

Запуск (з папки mw_02_builtin):
    alembic upgrade head
    fastapi dev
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
    version="3.1.0",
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
