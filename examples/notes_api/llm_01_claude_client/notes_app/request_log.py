"""Логи запитів: показати в консолі сервера, як запит проходить через застосунок.

Цей файл — допоміжний, для показу на занятті. Його не треба розуміти на кроці 1:
достатньо знати, що він друкує в консоль uvicorn три види рядків.

    ──► GET /notes/2                         запит прийшов на сервер
        ендпоінт get_note(note_id=2)         яку НАШУ функцію викликав FastAPI і з якими значеннями
    ◄── 200 GET /notes/2 · 1.2 мс            що сервер відповів і скільки це тривало

Якщо між ──► і ◄── немає жодного рядка — FastAPI відповів сам, наш код не викликався
(адреси немає → 404, не той тип або немає поля → 422).

Як підключити (у кожному кроці вже підключено):

    app = FastAPI()
    log_requests(app)                                  # один раз, одразу після створення app

    @app.get("/notes/{note_id}")
    def get_note(note_id: int):
        log_step("ендпоінт get_note", note_id=note_id)  # перший рядок функції
        ...

Як це працює всередині: log_requests — теж middleware (у кроках mw_* — поруч з middleware.py).
Він підключений ОСТАННІМ, тому він найзовнішній: бачить запит першим, а відповідь — останнім.

log_layer — рядок від middleware: друкується, але не рахується як «наш ендпоінт викликався».
Тому для 404/422 від FastAPI видно і рядки middleware, і примітку «FastAPI відповів сам».
"""
import json
import logging
import re
import time
from contextvars import ContextVar
from urllib.parse import unquote

from fastapi import FastAPI, Request

# Окремий логер: друкує лише текст повідомлення, без дати й рівня, — щоб у консолі було коротко.
logger = logging.getLogger("notes.requests")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False

# Службові сторінки документації не логуємо — вони лише заважали б.
_SKIP = {"/docs", "/redoc", "/openapi.json", "/favicon.ico", "/docs/oauth2-redirect"}

# Список кроків поточного запиту: log_step дописує, middleware перевіряє, чи був хоч один.
_steps: ContextVar[list[str] | None] = ContextVar("request_steps", default=None)


def log_step(what: str, **values: object) -> None:
    """Записати в консоль, що викликалась наша функція і які значення вона отримала.

    log_step("ендпоінт get_note", note_id=2)  →      ендпоінт get_note(note_id=2)
    """
    args = ", ".join(f"{name}={value!r}" for name, value in values.items())
    line = f"{what}({args})" if values else what
    steps = _steps.get()
    if steps is not None:
        steps.append(line)
    logger.info("    %s", line)


def log_layer(line: str) -> None:
    """Рядок від middleware: друкуємо з відступом, але НЕ додаємо до кроків ендпоінта."""
    logger.info("  %s", line)


_SECRET = re.compile(r"(password=)[^&]*")        # тіло форми: username=olena&password=...


def _hide_secrets(data: object) -> object:
    """Паролі в журнал НЕ потрапляють: значення полів з «password» у назві → "***"."""
    if isinstance(data, dict):
        return {key: "***" if "password" in str(key) else _hide_secrets(value) for key, value in data.items()}
    return data


def _short_body(raw: bytes) -> str:
    """Тіло запиту одним рядком, без паролів: Swagger надсилає JSON з відступами — стискаємо."""
    text = raw.decode("utf-8", errors="replace")
    try:
        return json.dumps(_hide_secrets(json.loads(text)), ensure_ascii=False)
    except ValueError:
        return _SECRET.sub(r"\g<1>***", text)


def log_requests(app: FastAPI) -> None:
    """Підключити до застосунку друк кожного запиту: ──► що прийшло, ◄── що пішло назад."""

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        if request.url.path in _SKIP:
            return await call_next(request)

        # unquote: у браузері ?search=молоко передається як ?search=%D0%BC… — показуємо по-людськи
        target = unquote(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
        body = await request.body()
        incoming = f"\n──► {request.method} {target}"         # порожній рядок відділяє запити
        if body:
            incoming += f"   тіло: {_short_body(body)}"
        logger.info(incoming)

        steps: list[str] = []
        token = _steps.set(steps)
        start = time.perf_counter()
        try:
            response = await call_next(request)          # тут FastAPI шукає маршрут і викликає наш код
        finally:
            _steps.reset(token)
        ms = (time.perf_counter() - start) * 1000

        note = "" if steps else "   ← FastAPI відповів сам, наш код не викликався"
        logger.info("◄── %s %s %s · %.1f мс%s", response.status_code, request.method, target, ms, note)
        return response



def log_sql(engine) -> None:
    """Друкувати в консоль кожен SQL, який engine надсилає в базу, — і окремо його параметри.

    event.listens_for — «підписка» SQLAlchemy на подію «зараз виконаємо SQL».
    Офіційний спосіб побачити SQL — create_engine(url, echo=True): друкує те саме, але довше.
    """
    from sqlalchemy import event

    @event.listens_for(engine, "before_cursor_execute")
    def _print_sql(conn, cursor, statement, parameters, context, executemany):
        log_step("SQL  " + " ".join(statement.split()) + (f"   параметри: {parameters}" if parameters else ""))

    @event.listens_for(engine, "commit")
    def _print_commit(conn):
        log_step("SQL  COMMIT")
