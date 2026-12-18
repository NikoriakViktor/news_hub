"""Крок 1 LLM: Claude у застосунку нотаток. POST /assistant/drafts — текст → чернетки нотаток.

Що нового (порівняно з ai_02_spec_review):
    - notes_app/llm.py               НОВИЙ: LLMClient — ClaudeClient (SDK anthropic) або FakeLLM; get_llm (scope="lifespan")
    - notes_app/assistant.py         НОВИЙ: промпт, NoteDraft/NoteDrafts, розбір і перевірка відповіді моделі
    - notes_app/routers/assistant.py НОВИЙ: POST /assistant/drafts; збій моделі → 503
    - notes_app/rate_limit.py        + limit_llm: 5 викликів моделі за хвилину
    - main.py                        /assistant — лише з токеном і з limit_llm
    - tests/unit/test_llm.py, test_assistant.py, tests/integration/test_assistant_api.py  НОВІ
    - requirements.txt               + anthropic

    LLM_PROVIDER=fake (за замовчуванням) — без ключа; LLM_PROVIDER=claude — справжній Claude
    (облікові дані: `ant auth login` або ANTHROPIC_API_KEY).

Django: python manage.py test — TestCase, Client, APIClient.

Запуск (з папки llm_01_claude_client):
    alembic upgrade head
    fastapi dev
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
    version="4.4.0",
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
