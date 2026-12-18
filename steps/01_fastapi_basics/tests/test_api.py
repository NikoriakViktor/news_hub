"""API через TestClient: запити йдуть у застосунок без мережі й без uvicorn.

Живий скрапінг підмінюємо через `app.dependency_overrides` — тест не залежить від rbc.ua.
Тести з назвою `test_pain_*` фіксують, що цей код пропускає. Крок 2 їх перевертає.
"""
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from news_hub.api import app, get_scrapers
from news_hub.scraper import PageResult, ScrapeOutcome

FAKE_NEWS: list[dict] = [
    {"title": "Уряд затвердив новий бюджет на рік", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
     "category": "", "description": "", "datetime": "10:30"},
    {"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/short-2.html",
     "category": "", "description": "", "datetime": ""},
]


async def fake_scraper(pages: list[str] | None) -> ScrapeOutcome:
    page = PageResult(url=(pages or ["https://www.rbc.ua/ukr/news/"])[0], start=0.0, end=0.1, count=2)
    return ScrapeOutcome(pages=[page], news=FAKE_NEWS, total_time=0.1)


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:          # with → спрацює lifespan: нове порожнє сховище
        yield c
    app.dependency_overrides.clear()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_empty_store(client: TestClient) -> None:
    assert client.get("/api/news").json() == []
    assert client.get("/api/news/count").json() == {"count": 0}


def test_scrape_snapshot_then_filter(client: TestClient) -> None:
    report = client.post("/api/scrape", json={"source": "snapshot"}).json()
    assert (report["news_found"], report["news_saved"], report["news_total"]) == (168, 168, 168)

    uk = client.get("/api/news", params={"lang": "uk", "limit": 1000}).json()
    assert len(uk) == 30 and all("/ukr/" in n["url"] for n in uk)
    assert client.get("/api/news/stats").json()["lang"] == {"ru": 138, "uk": 30}


def test_scrape_twice_saves_nothing_new(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    again = client.post("/api/scrape", json={"source": "snapshot"}).json()
    assert (again["news_saved"], again["news_total"]) == (0, 168)


@pytest.mark.parametrize(("method", "url", "kwargs", "field"), [
    ("get", "/api/news", {"params": {"limit": 0}}, "limit"),
    ("get", "/api/news", {"params": {"lang": "en"}}, "lang"),
    ("post", "/api/scrape", {"json": {"mode": "fast"}}, "mode"),
])
def test_bad_input_is_422(client: TestClient, method: str, url: str, kwargs: dict, field: str) -> None:
    response = getattr(client, method)(url, **kwargs)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][-1] == field


def test_foreign_page_is_422_checked_by_hand(client: TestClient) -> None:
    response = client.post("/api/scrape", json={"pages": ["https://example.com/"]})
    assert response.status_code == 422
    assert response.json() == {"detail": "сервер завантажує лише сторінки rbc.ua, а не 'example.com'"}


def test_delete_all(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    assert client.delete("/api/news").json() == {"deleted": 168}
    assert client.get("/api/news/count").json() == {"count": 0}


def test_openapi_lists_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {"/health", "/api/news", "/api/news/count", "/api/news/stats", "/api/scrape"}


# --- Що болить: крок 2 перевертає ці тести -------------------------------------------------------------------

def test_pain_garbage_reaches_client(client: TestClient) -> None:
    """Заголовок «Коротко» — сміття з верстки. Ніхто не перевірив: він у сховищі й у відповіді."""
    report = client.post("/api/scrape", json={"mode": "sequential"}).json()
    assert (report["news_found"], report["news_saved"]) == (2, 2)
    assert "Коротко" in [n["title"] for n in client.get("/api/news").json()]


def test_pain_docs_do_not_know_fields(client: TestClient) -> None:
    """У /docs відповідь GET /api/news — «масив чогось»: полів новини там немає."""
    schema = client.get("/openapi.json").json()["paths"]["/api/news"]["get"]["responses"]["200"]
    items = schema["content"]["application/json"]["schema"]["items"]
    assert "properties" not in items


def test_pain_lang_guessed_from_string() -> None:
    """Мова — шматок рядка в URL. Російська новина, у шляху якої далі трапився сегмент /ukr/, стає «українською»."""
    from news_hub.store import guess_lang
    assert guess_lang({"url": "https://www.rbc.ua/rus/news/ukr/1.html"}) == "uk"
