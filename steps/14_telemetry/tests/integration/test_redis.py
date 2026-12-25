"""Крок 4: кеш, middleware, rate limit і фоновий збір (Redis — fakeredis або TEST_REDIS_URL)."""
import asyncio
from collections.abc import Iterator

import fakeredis
import pytest
from fastapi.testclient import TestClient

from news_hub.api import app, get_repo, get_scrapers
from news_hub.cache import NewsCache
from news_hub.middleware import RATE_LIMIT_REQUESTS
from news_hub.scraper import ScrapeOutcome

from .conftest import ADMIN_PASSWORD

NEW = {"title": "Гривня зміцнилася до долара на міжбанку", "url": "https://www.rbc.ua/ukr/news/hryvnia-777.html"}


def test_cache_miss_then_hit(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    first = client.get("/api/news", params={"lang": "uk", "limit": 3})
    second = client.get("/api/news", params={"lang": "uk", "limit": 3})
    assert (first.headers["X-Cache"], second.headers["X-Cache"]) == ("MISS", "HIT")
    assert first.json() == second.json() and len(first.json()) == 3
    assert client.get("/api/news", params={"lang": "ru", "limit": 3}).headers["X-Cache"] == "MISS"   # інші параметри


def test_write_invalidates_cache(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    client.get("/api/news/stats")
    assert client.get("/api/news/stats").headers["X-Cache"] == "HIT"
    client.post("/api/news", json=NEW)
    after = client.get("/api/news/stats")
    assert (after.headers["X-Cache"], after.json()["total"]) == ("MISS", 169)


def test_failed_write_keeps_cache(client: TestClient) -> None:
    client.post("/api/news", json=NEW)
    client.get("/api/news/stats")
    assert client.post("/api/news", json=NEW).status_code == 409          # запис не відбувся
    assert client.get("/api/news/stats").headers["X-Cache"] == "HIT"


def test_request_id_and_timing_headers(client: TestClient) -> None:
    response = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"
    assert response.headers["X-Process-Time"].endswith("ms")
    assert len(client.get("/health").headers["X-Request-ID"]) == 8          # згенерований


def test_rate_limit_429_with_retry_after(client: TestClient) -> None:
    responses = [client.post("/api/scrape", json={"source": "snapshot"}) for _ in range(RATE_LIMIT_REQUESTS + 2)]
    statuses = [response.status_code for response in responses]
    # якщо колись знову впаде — у повідомленні буде, що саме відповів сервер (а не лише «списки різні»)
    assert statuses == [200] * RATE_LIMIT_REQUESTS + [429, 429], [r.text[:120] for r in responses if r.status_code != 200]
    blocked = client.post("/api/scrape", json={"source": "snapshot"})
    assert 0 < int(blocked.headers["Retry-After"]) <= 61       # +1 с: годинник (WSL, CI) може смикнутися назад
    assert blocked.headers["X-RateLimit-Remaining"] == "0"
    assert client.get("/api/news/count").status_code == 200                # GET не обмежується


def test_rate_limit_key_without_ttl_heals(client: TestClient) -> None:
    """Старий код ставив TTL лише при count == 1: ключ без TTL блокував назавжди. EXPIRE NX його лікує."""
    redis = app.state.redis
    client.portal.call(redis.set, "rate:scrape:testclient", 99)             # «залишок» після збою, без TTL
    assert client.post("/api/scrape", json={"source": "snapshot"}).status_code == 429
    assert 0 < client.portal.call(redis.ttl, "rate:scrape:testclient") <= 60


def test_background_job_done(client: TestClient) -> None:
    started = client.post("/api/scrape/jobs", json={"source": "snapshot"})
    assert started.status_code == 202 and started.json()["status"] == "queued"
    job = client.get(f"/api/scrape/jobs/{started.json()['job_id']}").json()   # TestClient виконує задачу до повернення
    assert (job["status"], job["news_found"], job["news_saved"]) == ("done", 168, 168)
    assert job["finished_at"] and client.get("/api/news/count").json() == {"count": 168}


def test_background_job_failure_is_recorded(client: TestClient) -> None:
    async def broken(pages: list[str] | None) -> ScrapeOutcome:
        raise ConnectionError("rbc.ua не відповідає")

    app.dependency_overrides[get_scrapers] = lambda: {"async": broken, "sequential": broken}
    job_id = client.post("/api/scrape/jobs", json={}).json()["job_id"]
    job = client.get(f"/api/scrape/jobs/{job_id}").json()
    assert (job["status"], job["error"]) == ("failed", "ConnectionError: rbc.ua не відповідає")


def test_job_invalidates_cache_and_unknown_job_404(client: TestClient) -> None:
    client.get("/api/news/count")
    client.get("/api/news/stats")
    client.post("/api/scrape/jobs", json={"source": "snapshot"})
    assert client.get("/api/news/stats").json()["total"] == 168             # не застарілий 0 з кешу
    assert client.get("/api/scrape/jobs/nope").status_code == 404


# --- Redis недоступний: кеш і ліміт — прискорення, а не умова роботи -------------------------------

@pytest.fixture
def redis_down(client: TestClient) -> Iterator[None]:
    """Redis «упав»: кожна команда — ConnectionError (FakeServer з connected=False); база працює."""
    server = fakeredis.FakeServer()
    server.connected = False
    working = app.state.redis
    app.state.redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    yield
    app.state.redis = working


def test_redis_down_feed_comes_from_db(client: TestClient, redis_down: None, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level("WARNING", logger="news_hub"):
        assert client.post("/api/scrape", json={"source": "snapshot"}).status_code == 200
        response = client.get("/api/news", params={"limit": 3}, headers={"X-Request-ID": "nored1"})
    assert response.status_code == 200 and len(response.json()) == 3       # з бази, без кешу
    assert (response.headers["X-Cache"], response.headers["X-Request-ID"]) == ("MISS", "nored1")
    stats = client.get("/api/news/stats")
    assert stats.status_code == 200 and stats.json()["total"] == 168
    assert "Redis недоступний" in caplog.text                              # видно в журналі, а не в 500


def test_redis_down_write_succeeds(client: TestClient, redis_down: None) -> None:
    created = client.post("/api/news", json=NEW)
    assert created.status_code == 201                       # COMMIT пройшов — і клієнт це бачить
    assert client.get(f"/api/news/{created.json()['id']}").json()["url"] == NEW["url"]
    assert client.get("/api/news/count").json() == {"count": 1}


def test_redis_down_rate_limit_fails_open(client: TestClient, redis_down: None) -> None:
    responses = [client.post("/api/scrape", json={"source": "snapshot"}) for _ in range(RATE_LIMIT_REQUESTS + 2)]
    assert [r.status_code for r in responses] == [200] * (RATE_LIMIT_REQUESTS + 2)
    assert "X-RateLimit-Remaining" not in responses[-1].headers            # ліміт не рахувався


def test_cache_works_again_when_redis_is_back(client: TestClient) -> None:
    client.post("/api/scrape", json={"source": "snapshot"})
    working = app.state.redis
    server = fakeredis.FakeServer()
    server.connected = False
    app.state.redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    assert client.get("/api/news/stats").headers["X-Cache"] == "MISS"
    app.state.redis = working
    assert [client.get("/api/news/stats").headers["X-Cache"] for _ in range(2)] == ["MISS", "HIT"]


def test_news_cache_each_call_degrades_to_miss() -> None:
    """Redis падає між командами: кожен метод NewsCache — промах або пропуск, а не виняток."""
    async def scenario() -> tuple[str | None, None, int | None, bool]:
        server = fakeredis.FakeServer()
        redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
        reader = NewsCache(redis)
        key = await reader.key("list", {"limit": 3})                    # ще працює
        server.connected = False
        writer = NewsCache(redis)
        return await reader.get(key), await writer.set(key, "[]"), await NewsCache(redis).invalidate(), \
            reader.available or writer.available

    assert asyncio.run(scenario()) == (None, None, None, False)


def test_after_a_failure_readers_do_not_wait_for_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Крок 14: перший запит чекає тайм-аут, наступні читають без кешу; пауза минула — кеш знову працює."""
    async def scenario() -> tuple[bool, bool, bool, int | None]:
        server = fakeredis.FakeServer()
        redis = fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
        server.connected = False
        await NewsCache(redis).key("list", {})                          # цей запит «чекав»
        server.connected = True
        during = NewsCache(redis)
        await during.key("list", {})
        await during.set("k", "[]")                                     # під час паузи нічого не пише
        nothing_written = await redis.get("k") is None
        version = await NewsCache(redis).invalidate()                   # а нову версію кешу — завжди
        monkeypatch.setattr("news_hub.cache.time.monotonic", lambda: float("inf"))
        return during.available, nothing_written, NewsCache(redis).available, version

    assert asyncio.run(scenario()) == (False, True, True, 1)


def test_unhandled_error_is_500_with_request_id(client: TestClient) -> None:
    def broken_repo() -> None:
        raise RuntimeError("база впала посеред запиту")

    app.dependency_overrides[get_repo] = broken_repo
    with pytest.raises(RuntimeError, match="база впала"):                  # у тесті виняток видно як є
        client.get("/api/news/count")
    quiet = TestClient(app, raise_server_exceptions=False)                 # так відповідає сервер
    response = quiet.get("/api/news/count", headers={"X-Request-ID": "err42"})
    del app.dependency_overrides[get_repo]
    assert (response.status_code, response.headers["X-Request-ID"]) == (500, "err42")
    assert response.json() == {"detail": "Internal Server Error"}        # траса — у журнал, не клієнту


def test_redis_down_login_fails_closed(anon: TestClient, redis_down: None) -> None:
    """Вхід без лічильника спроб — необмежений підбір пароля: тут політика інша — 503, а не пропуск."""
    response = anon.post("/api/admin/token", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert (response.status_code, response.headers["Retry-After"]) == (503, "60")


def test_redis_down_readiness_still_reports_it(anon: TestClient, redis_down: None) -> None:
    """Стрічка працює з бази, але /health/ready чесно каже, що Redis лежить."""
    assert anon.get("/api/news").status_code == 200
    ready = anon.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json() == {"status": "unavailable", "checks": {"database": "ok", "redis": "ConnectionError"}}
