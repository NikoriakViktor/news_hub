"""Крок 14: що потрапляє у трасування — і що не потрапляє."""
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode
from redis.exceptions import ConnectionError as RedisDown
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from news_hub import telemetry
from news_hub.telemetry import APP_TELEMETRY, hide_personal, outside, trace_id, trace_sql


@pytest.fixture
def spans(monkeypatch: pytest.MonkeyPatch) -> Iterator[InMemorySpanExporter]:
    """Свій провайдер на тест: глобальний змінити можна лише раз на процес."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "tracer", provider.get_tracer("test"))
    yield exporter
    provider.shutdown()


def everything(span: ReadableSpan) -> str:
    return " ".join([span.name, str(span.status.description), str(dict(span.attributes or {})), str(span.events)])


def test_outside_measures_a_call(spans: InMemorySpanExporter) -> None:
    with outside("redis GET", **{"db.system.name": "redis"}):
        pass
    (span,) = spans.get_finished_spans()
    assert span.name == "redis GET" and span.attributes == {"db.system.name": "redis"}
    assert span.status.status_code is StatusCode.UNSET


def test_outside_keeps_the_error_type_but_not_its_text(spans: InMemorySpanExporter) -> None:
    with pytest.raises(RedisDown), outside("redis GET"):
        raise RedisDown("chat_id=5551234")
    (span,) = spans.get_finished_spans()
    assert span.status.status_code is StatusCode.ERROR and span.status.description == "ConnectionError"
    assert "5551234" not in everything(span)


def test_sql_text_without_values(spans: InMemorySpanExporter) -> None:
    engine = create_engine("sqlite://")
    trace_sql(engine)
    with engine.connect() as connection:
        connection.execute(text("SELECT :word"), {"word": "таємне слово"})
    (span,) = spans.get_finished_spans()
    assert span.name == "sql SELECT" and span.attributes is not None
    assert span.attributes["db.query.text"] == "SELECT ?" and "таємне" not in everything(span)


def test_failed_sql_is_marked_and_closed(spans: InMemorySpanExporter) -> None:
    engine = create_engine("sqlite://")
    trace_sql(engine)
    with engine.connect() as connection, pytest.raises(OperationalError):
        connection.execute(text("SELECT * FROM nowhere WHERE a = :a"), {"a": "таємне"})
    (span,) = spans.get_finished_spans()
    assert span.status.status_code is StatusCode.ERROR and "таємне" not in everything(span)


@pytest.mark.parametrize("path, query, shown_path, shown_query", [
    ("/api/subscriptions/5551234/topics", "", "/api/subscriptions/{chat_id}/topics", None),
    ("/api/chats/5551234/settings", "", "/api/chats/{chat_id}/settings", None),
    ("/api/search", "q=%D0%B1%D0%BE%D1%80%D1%89&limit=5", "/api/search", "q=…&limit=5"),
    ("/api/news", "limit=50&newest=true", "/api/news", "limit=50&newest=true"),
])
def test_address_without_personal_data(spans: InMemorySpanExporter, path: str, query: str, shown_path: str,
                                       shown_query: str | None) -> None:
    with telemetry.tracer.start_as_current_span("GET", attributes={"url.path": path, "url.query": query}):
        hide_personal(path, query)
    (span,) = spans.get_finished_spans()
    assert span.attributes is not None and span.attributes["url.path"] == shown_path
    assert span.attributes["url.query"] == (shown_query or "")


def test_no_trace_id_outside_a_request() -> None:
    assert trace_id() is None


def test_trace_id_is_the_id_of_the_current_span(spans: InMemorySpanExporter) -> None:
    with telemetry.tracer.start_as_current_span("запит") as span:
        assert trace_id() == trace.format_trace_id(span.get_span_context().trace_id)


@pytest.mark.parametrize("path, skipped", [("/health", True), ("/health/ready", True), ("/api/news", False)])
def test_health_checks_are_not_traced(path: str, skipped: bool) -> None:
    assert APP_TELEMETRY["exclude"]({"path": path}) is skipped


def test_exception_logs_are_off() -> None:
    assert APP_TELEMETRY["logs"] is False


def test_app_works_without_a_collector() -> None:
    from news_hub.api import app
    assert TestClient(app).get("/health").status_code == 200
