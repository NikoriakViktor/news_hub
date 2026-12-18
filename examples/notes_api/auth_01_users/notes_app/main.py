"""Крок 1 auth. Користувачі: таблиця users, пароль — лише як хеш Argon2, реєстрація POST /users.

Що нового (порівняно з mw_04_rate_limit):
    - security.py                 НОВИЙ: hash_password / verify_password (pwdlib, Argon2)
    - migrations/0003             НОВА: таблиця users, користувачі olena і taras
    - tables.py, schemas.py       UserRow; UserCreate (з паролем) і User (без)
    - storage.py, dependencies.py UserStorage, UserStorageDep
    - routers/users.py            НОВИЙ: POST /users
    - request_log.py              паролі в журналі замінюються на ***
    - routers/notes.py            БЕЗ ЗМІН: нотатки поки що спільні (вхід — крок 2, власник — крок 3)

Django: модель User, таблиця auth_user, make_password/check_password — уже вбудовані.

Запуск (з папки auth_01_users):
    alembic upgrade head
    fastapi dev
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_writes
from .request_log import log_requests, log_step
from .routers import notes, users

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="4.0.0",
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


app.include_router(users.router, dependencies=[Depends(limit_writes)])    # реєстрація — теж зміна, теж ліміт


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
