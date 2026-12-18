"""Крок 3 тестів: покриття. Код застосунку не змінився (лише цей опис).

Що нового (порівняно з test_02_overrides):
    - .coveragerc                        НОВИЙ: гілки, fail_under = 100, що не рахуємо (__repr__)
    - tests/integration/test_gaps.py     НОВИЙ: 409 «ім'я зайняте», службові сторінки не в журналі
    - tests/unit/test_redis_url.py       НОВИЙ: get_redis з REDIS_URL — monkeypatch замість справжнього Redis
    - requirements.txt                   + pytest-cov
    - migrations/env.py                  fileConfig(..., disable_existing_loggers=False): тест знайшов, що після
                                         міграції з коду журнал запитів мовчав

    pytest --cov                         тести + звіт покриття (рядки й гілки)
    pytest --cov --cov-report=html       звіт у htmlcov/index.html: непокриті рядки — червоним

Django: python manage.py test — TestCase, Client, APIClient.

Запуск (з папки test_03_coverage):
    alembic upgrade head
    fastapi dev
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_login, limit_writes
from .request_log import log_requests, log_step
from .dependencies import get_current_user
from .routers import auth, notes, users

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="4.3.0",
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
    dependencies=[Depends(get_current_user), Depends(limit_writes)],     # спершу «хто ти», потім ліміт
    responses={401: {"description": "Немає токена або він недійсний"},
               429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)


app.include_router(users.router, dependencies=[Depends(limit_writes)])    # реєстрація — теж зміна, теж ліміт
app.include_router(
    auth.router,
    dependencies=[Depends(limit_login)],                    # кожна спроба входу рахується
    responses={429: {"description": "Забагато спроб входу: зачекай Retry-After секунд"}},
)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
