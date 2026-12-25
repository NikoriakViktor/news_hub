"""API через TestClient: запити йдуть у застосунок без мережі й без uvicorn.

Фікстура `client` (conftest.py) дає порожню тестову базу і скрапер-заглушку.
"""
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from news_hub.api import MAX_BODY_SIZE, app, get_scrapers
from news_hub.scraper import ScrapeOutcome


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_empty_store(client: TestClient) -> None:
    assert client.get("/api/news").json() == []
    assert client.get("/api/news/count").json() == {"count": 0}


def test_scrape_snapshot_then_filter(client: TestClient) -> None:
    report = client.post("/api/scrape", json={"source": "snapshot"}).json()
    assert (report["news_found"], report["news_valid"], report["news_saved"]) == (168, 168, 168)

    uk = client.get("/api/news", params={"lang": "uk", "limit": 1000}).json()
    # мова — з літер заголовка (крок 9); 6 заголовків без «своїх» літер — за адресою: rbc.ua /rus/ → uk (2),
    # /ukr/ → ru (4, усі справді російські: «Реформа ВСУ», «Условий для снижения нет…»)
    assert len(uk) == 138 and all(n["lang"] == "uk" for n in uk)
    assert client.get("/api/news/stats").json()["lang"] == {"ru": 30, "uk": 138}


@pytest.mark.parametrize(("params", "expected"), [
    ({"source": "auto.rbc.ua"}, 1),
    ({"category": "Новини", "source": "rbc.ua"}, 167),
    ({"category": "Спорт"}, 0),
    ({"source": "auto.rbc.ua", "lang": "ru"}, 0),                  # фільтри поєднуються через AND
])
def test_filters_combine(client: TestClient, params: dict[str, str], expected: int) -> None:
    """Крок 5: фільтри category і source не перевіряв жоден тест (покриття: repository.py, рядки 71, 73)."""
    client.post("/api/scrape", json={"source": "snapshot"})
    assert len(client.get("/api/news", params={**params, "limit": 1000}).json()) == expected


def test_scrape_twice_saves_nothing_new(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    again = client.post("/api/scrape", json={"source": "snapshot"}).json()
    assert (again["news_saved"], again["news_total"]) == (0, 168)


def test_live_scrape_uses_scraper_and_rejects_bad_items(client: TestClient) -> None:
    report = client.post("/api/scrape", json={"mode": "sequential"}).json()
    assert (report["news_found"], report["news_valid"], report["news_saved"]) == (2, 1, 1)
    assert report["rejected"][0].startswith("https://www.rbc.ua/ukr/news/short-2.html: title:")


@pytest.mark.parametrize(("method", "url", "kwargs", "field"), [
    ("get", "/api/news", {"params": {"limit": 0}}, "limit"),
    ("get", "/api/news", {"params": {"lang": "de"}}, "lang"),
    ("post", "/api/scrape", {"json": {"mode": "fast"}}, "mode"),
    ("post", "/api/scrape", {"json": {"pages": ["https://example.com/"]}}, "pages"),
    ("post", "/api/scrape", {"json": {"pages": ["https://fakerbc.ua/"]}}, "pages"),     # крок 5
])
def test_bad_input_is_422(client: TestClient, method: str, url: str, kwargs: dict, field: str) -> None:
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == field


def test_delete_all(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    assert client.delete("/api/news").json() == {"deleted": 168}
    assert client.get("/api/news/count").json() == {"count": 0}


def test_openapi_lists_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/health", "/health/ready", "/api/news", "/api/news/count", "/api/news/stats", "/api/scrape",
                          "/api/news/{news_id}", "/api/news/search", "/api/scrape/jobs", "/api/scrape/jobs/{job_id}",
                          "/api/news/{news_id}/analyze", "/api/analyze/jobs", "/api/analyze/jobs/{job_id}",  # крок 7
                          "/api/admin/token", "/api/sources", "/api/sources/{source_id}",          # крок 8
                          "/api/sources/{source_id}/fetch", "/api/webhooks/scrape", "/api/webhooks/tick",
                          "/api/telegram/webhook", "/api/features", "/api/digest", "/api/ask",       # крок 9
                          "/api/news/{news_id}/explain", "/api/subscriptions/{chat_id}",
                          "/api/subscriptions/{chat_id}/{subscription_id}", "/api/chats/{chat_id}/settings",
                          "/app", "/api/webapp/auth", "/api/subscriptions/{chat_id}/topics",
                          "/api/subscriptions/{chat_id}/topics/{topic_id}", "/api/events", "/api/news/{news_id}/event",
                          "/api/events/top", "/api/events/{event_id}", "/api/events/{event_id}/analysis",
                          "/api/analytics", "/api/analytics/summary",
                          "/api/news/export", "/api/jobs/{job_id}/events", "/api/analytics/summary/stream",      # крок 13
                          "/api/search"}      # ready — крок 10; WebSocket /ws/news в OpenAPI немає
    assert set(paths["/api/news/{news_id}"]) == {"get", "patch", "delete"}
    assert set(paths["/api/news"]) == {"get", "post", "delete"}


def test_custom_pages_reach_scraper_as_strings(client: TestClient) -> None:
    """Непокрита гілка (coverage): правильний список pages — дійшов до скрапера рядками, а не HttpUrl."""
    received: list[list[str] | None] = []

    async def spy(pages: list[str] | None) -> ScrapeOutcome:
        received.append(pages)
        return ScrapeOutcome(pages=[], news=[], total_time=0.0)

    app.dependency_overrides[get_scrapers] = lambda: {"async": spy, "sequential": spy}
    pages = ["https://www.rbc.ua/ukr/news/", "https://auto.rbc.ua/"]
    assert client.post("/api/scrape", json={"pages": pages}).status_code == 200
    assert received == [pages]


def test_body_over_limit_is_413(client: TestClient, anon: TestClient) -> None:
    """Крок 8: max_body_size — завелике тіло відхиляється до JSON, Pydantic і перевірки JWT."""
    big = {"title": "Гривня " + "x" * MAX_BODY_SIZE, "url": "https://www.rbc.ua/ukr/news/hryvnia-1.html"}
    for c in (client, anon):                      # і адмін, і анонім: тіло читається раніше, ніж перевіряють вхід
        response = c.post("/api/news", json=big)
        assert (response.status_code, response.text) == (413, "Content Too Large")

    def chunks() -> Iterator[bytes]:              # без Content-Length: ліміт рахує прочитані байти
        yield b'{"title": "'
        yield b"y" * (MAX_BODY_SIZE + 1)
        yield b'", "url": "https://www.rbc.ua/ukr/news/hryvnia-2.html"}'

    assert client.post("/api/news", content=chunks(), headers={"Content-Type": "application/json"}).status_code == 413
    assert client.get("/api/news/count").json() == {"count": 0}
