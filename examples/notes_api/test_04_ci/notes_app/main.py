"""Крок 4 тестів: справжній Redis і CI. Код застосунку не змінився (лише цей опис).

Що нового (порівняно з test_03_coverage):
    - tests/conftest.py                    clean_real_redis: FLUSHDB бази /15 перед кожним тестом, якщо REDIS_URL задано
    - tests/unit/test_redis_url.py         + гілка без REDIS_URL: у CI її інакше не виконав би жоден тест
    - tests/integration/test_real_redis.py НОВИЙ: застосунок і вікно ліміту на справжньому Redis (без REDIS_URL — skip)
    - docker-compose.yml                   НОВИЙ: Redis 7 на порту 6390
    - ci/tests.yml                         НОВИЙ: GitHub Actions — спершу unit, потім integration з Redis-сервісом

    pytest -q                                          fakeredis; тести справжнього Redis — s (пропущено)
    docker compose up -d redis
    REDIS_URL=redis://localhost:6390/15 pytest --cov   усе на справжньому Redis + покриття

Django: python manage.py test — TestCase, Client, APIClient.

Запуск (з папки test_04_ci):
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
