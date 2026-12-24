"""Крок 2 web: контракт API і згенерований клієнт.

Що нового (порівняно з web_01_frontend):
    - openapi.json, export_openapi.py       НОВІ: контракт API у git і скрипт, що його записує
    - operation_id                          імена операцій у контракті = імена функцій: list_notes, create_note
    - frontend/                             НОВА: сторінка на TypeScript, src/client згенеровано з openapi.json
    - dist/assets/app.js                    тепер його збирає `npm run build`
    - tests/integration/test_contract.py    НОВИЙ: застосунок і openapi.json мають збігатися

Django: контракт дає окремий пакет drf-spectacular: python manage.py spectacular --file schema.yml

Запуск (з папки web_02_client):
    alembic upgrade head
    fastapi dev                   # сторінка — http://127.0.0.1:8000/, документація — /docs
"""
import os

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.routing import APIRoute

from .middleware import add_process_time, add_request_id
from .rate_limit import limit_llm, limit_login, limit_writes
from .request_log import log_requests, log_step
from .dependencies import get_current_user
from .routers import assistant, auth, notes, users

# Сайти, з яких браузер може звертатися до API. Тарасів вебфронтенд під час розробки — localhost:5173.
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")


def operation_id(route: APIRoute) -> str:
    """Ім'я операції в openapi.json — ім'я функції. З нього генератор робить назву методу: list_notes → listNotes."""
    return route.name


app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у базі SQLite (notes.db), "
                "схема — міграції Alembic. Кожна відповідь має заголовки X-Request-ID і X-Process-Time.",
    version="5.1.0",
    generate_unique_id_function=operation_id,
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
