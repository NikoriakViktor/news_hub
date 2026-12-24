"""Крок 1 web: сторінка нотаток у браузері — app.frontend().

Що нового (порівняно з llm_02_prompt_variants):
    - dist/index.html, dist/assets/app.js   НОВІ: сторінка (вхід, список, одна нотатка) без фреймворку
    - app.frontend("/", directory="dist")   віддає її з того самого сервера, що й API: CORS не потрібен
    - tests/integration/test_frontend.py    НОВИЙ

Адреси сторінки (/, /my/4) не збігаються з адресами API (/notes/4): API завжди має перевагу.

Django: WhiteNoise або nginx для файлів і TemplateView з re_path в кінці urls.py для решти адрес.

Запуск (з папки web_01_frontend):
    alembic upgrade head
    fastapi dev                   # сторінка — http://127.0.0.1:8000/, документація — /docs
    fastapi dev --host 0.0.0.0    # щоб відкрити з іншого комп'ютера в тій самій мережі
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_llm, limit_login, limit_writes
from .request_log import log_requests, log_step
from .dependencies import get_current_user
from .routers import assistant, auth, notes, users

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="5.0.0",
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


app.include_router(
    assistant.router,
    dependencies=[Depends(get_current_user), Depends(limit_llm)],   # модель коштує грошей: лише з токеном і з лімітом
    responses={401: {"description": "Немає токена або він недійсний"},
               429: {"description": "Забагато запитів до помічника"},
               503: {"description": "Модель недоступна або відповіла не за форматом"}},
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


# Сторінка в браузері. Файли шукаються лише тоді, коли жоден ендпоінт вище не підійшов.
app.frontend("/", directory="dist")
