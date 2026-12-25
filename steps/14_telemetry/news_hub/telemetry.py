"""Телеметрія: де саме минув час запиту. Крок 14.

FastAPI сам записує запит, залежності, ендпоінт і серіалізацію. Тут — те, чого фреймворк знати не може:
звернення до бази, Redis і моделі. Куди надсилати, вирішують змінні середовища, а не код:

    FASTAPI_OTEL_AUTO_CONFIGURE=true
    OTEL_SERVICE_NAME=news-hub
    OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318

Без них tracer нічого не робить: ні мережі, ні помітних витрат.

Правило: у відрізок (span) пишемо, ЩО робили і СКІЛЬКИ, але не дані людей: ні значень параметрів SQL,
ні ключів кешу, ні тексту промптів і відповідей.
"""
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qsl

from opentelemetry import trace
from opentelemetry.trace import Span, SpanKind, Status, StatusCode
from sqlalchemy import event
from sqlalchemy.engine import Engine

tracer = trace.get_tracer("news_hub")

# Перевірки «чи живий» іде кожні кілька секунд і лише засмічує список запитів
QUIET_PATHS = frozenset({"/health", "/health/ready"})

# logs=False: записи про винятки містять повідомлення й трасу, а там бувають чужі дані (chat_id, рядок запиту)
APP_TELEMETRY: Any = {"logs": False, "exclude": lambda scope: scope.get("path") in QUIET_PATHS}


# Адреса запиту теж буває особистою: chat_id у шляху, слова пошуку й питання в параметрах
_CHAT_IN_PATH = re.compile(r"^/api/(subscriptions|chats)/[^/]+")
SAFE_QUERY = frozenset({"limit", "skip", "newest", "lang", "category", "source", "ai_category", "sentiment",
                        "period", "after_id"})


def hide_personal(path: str, query: str) -> None:
    """Переписати адресу в поточному відрізку: FastAPI записує її повністю, ще до нашого коду."""
    span = trace.get_current_span()
    if not span.is_recording():
        return
    span.set_attribute("url.path", _CHAT_IN_PATH.sub(r"/api/\1/{chat_id}", path))
    if query:
        shown = (f"{key}={value if key in SAFE_QUERY else '…'}" for key, value in parse_qsl(query, keep_blank_values=True))
        span.set_attribute("url.query", "&".join(shown))


def trace_id() -> str | None:
    """id трасування поточного запиту — щоб знайти його у Jaeger за рядком журналу. None — нічого не записуємо."""
    context = trace.get_current_span().get_span_context()
    return format(context.trace_id, "032x") if context.is_valid else None


@contextmanager
def outside(name: str, **attributes: str | int) -> Iterator[Span]:
    """Відрізок навколо звернення назовні: `with outside("redis GET", **{"db.system.name": "redis"}):`

    Помилка позначає відрізок лише назвою типу. `start_as_current_span` записав би й повідомлення з трасою.
    Поточним відрізок не стає: так само він працює і в генераторі, який віддає шматки між `yield`.
    """
    span = tracer.start_span(name, kind=SpanKind.CLIENT, attributes=attributes)
    try:
        yield span
    except Exception as error:
        span.set_status(Status(StatusCode.ERROR, type(error).__name__))
        raise
    finally:
        span.end()


def trace_sql(engine: Engine) -> None:
    """Кожна команда SQL — окремий відрізок. У ньому текст команди з `?` чи `$1`, без самих значень."""

    @event.listens_for(engine, "before_cursor_execute")
    def _start(conn: Any, _cursor: Any, statement: str, _params: Any, context: Any, _many: bool) -> None:
        operation = statement.split(None, 1)[0].upper() if statement.strip() else "SQL"
        context._news_hub_span = tracer.start_span(f"sql {operation}", kind=SpanKind.CLIENT, attributes={
            "db.system.name": conn.dialect.name, "db.operation.name": operation, "db.query.text": statement})

    @event.listens_for(engine, "after_cursor_execute")
    def _end(_conn: Any, _cursor: Any, _statement: str, _params: Any, context: Any, _many: bool) -> None:
        if (span := getattr(context, "_news_hub_span", None)) is not None:
            span.end()

    @event.listens_for(engine, "handle_error")
    def _error(failure: Any) -> None:
        span = getattr(failure.execution_context, "_news_hub_span", None)
        if span is not None and span.is_recording():
            span.set_status(Status(StatusCode.ERROR, type(failure.original_exception).__name__))   # без тексту помилки
            span.end()
