"""Крок 2 auth. Вхід: POST /token видає JWT; нотатки — лише з заголовком Authorization: Bearer <токен>.

Що нового (порівняно з кроком 1):
    - security.py       create_access_token / read_token (PyJWT), SECRET_KEY зі змінної середовища
    - routers/auth.py   НОВИЙ: POST /token (форма OAuth2PasswordRequestForm)
    - dependencies.py   OAuth2PasswordBearer, get_current_user → CurrentUser
    - routers/users.py  GET /users/me
    - main.py           роутер нотаток вимагає CurrentUser; кнопка Authorize у /docs
    - routers/notes.py  БЕЗ ЗМІН: нотатки поки що спільні для всіх, хто увійшов (власник — крок 3)

Django + DRF: simplejwt, POST /api/token/; без токена — 401 з WWW-Authenticate: Bearer.

Запуск (з папки auth_02_token):
    alembic upgrade head
    fastapi dev
    SECRET_KEY=... uvicorn notes_app.main:app      у production — свій ключ: python -c "import secrets; print(secrets.token_hex(32))"
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_writes
from .request_log import log_requests, log_step
from .dependencies import get_current_user
from .routers import auth, notes, users

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="4.1.0",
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
app.include_router(auth.router)


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    """Відповідає {"status": "ok"}, якщо сервер запущений. Залежностей немає."""
    log_step("ендпоінт health")
    return {"status": "ok"}
