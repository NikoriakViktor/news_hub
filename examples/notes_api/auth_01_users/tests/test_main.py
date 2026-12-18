"""Тести кроку 1 middleware: CRUD як раніше + заголовки X-Process-Time, X-Request-ID і порядок «цибулі».

Запуск (з папки цього кроку):
    pytest -q

Фікстура db_path (tests/conftest.py): свій файл бази на кожен тест і `alembic upgrade head` для нього.
"""
from fastapi.testclient import TestClient

from notes_app import middleware
from notes_app.main import app


def test_crud_still_works(db_path) -> None:
    with TestClient(app) as c:
        assert c.post("/notes", json={"title": "Тест"}).json() == {"id": 4, "title": "Тест", "done": False,
                                                                     "content": ""}
        assert c.patch("/notes/4", json={"done": True}).json()["done"] is True
        assert c.delete("/notes/4").status_code == 204
        assert c.get("/notes/4").status_code == 404


def test_every_response_has_headers(db_path) -> None:
    with TestClient(app) as c:
        for response in (c.get("/notes"), c.get("/notes/99"), c.get("/no-such-page"), c.get("/notes?limit=0")):
            assert response.headers["X-Process-Time"].endswith("ms")
            assert len(response.headers["X-Request-ID"]) == 8


def test_request_id_from_client_is_kept(db_path) -> None:
    with TestClient(app) as c:
        assert c.get("/health", headers={"X-Request-ID": "taras-42"}).headers["X-Request-ID"] == "taras-42"


def test_onion_order(db_path, monkeypatch) -> None:
    """Підключений останнім (add_request_id) бачить запит першим, а відповідь — останнім."""
    trace: list[str] = []
    monkeypatch.setattr(middleware, "log_layer", trace.append)       # замість друку — у список
    with TestClient(app) as c:
        c.get("/health")
    names = [line.split()[1].rstrip(":") for line in trace]              # "middleware add_request_id: ДО …"
    assert names == ["add_request_id", "add_process_time", "add_process_time", "add_request_id"]
    assert ["ДО" in line for line in trace] == [True, True, False, False]


FRONT = "http://localhost:5173"


def test_cors_preflight_answered_by_middleware(db_path) -> None:
    """Браузер перед PATCH з іншого сайту питає OPTIONS — відповідає CORSMiddleware, ендпоінт не викликається."""
    with TestClient(app) as c:
        ok = c.options("/notes/1", headers={"Origin": FRONT, "Access-Control-Request-Method": "PATCH"})
        assert ok.status_code == 200
        assert ok.headers["access-control-allow-origin"] == FRONT
        bad = c.options("/notes/1", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "PATCH"})
        assert bad.status_code == 400
        assert bad.text == "Disallowed CORS origin"


def test_cors_simple_request_gets_headers(db_path) -> None:
    with TestClient(app) as c:
        r = c.get("/notes", headers={"Origin": FRONT})
        assert r.headers["access-control-allow-origin"] == FRONT
        assert "X-Request-ID" in r.headers["access-control-expose-headers"]
        assert "access-control-allow-origin" not in c.get("/notes", headers={"Origin": "https://evil.example"}).headers


def test_gzip_only_big_responses(db_path) -> None:
    with TestClient(app) as c:
        assert c.post("/notes", json={"title": "Довга", "content": "текст " * 150}).status_code == 201
        big = c.get("/notes", headers={"Accept-Encoding": "gzip"})
        assert big.headers["content-encoding"] == "gzip"
        assert big.json()[-1]["title"] == "Довга"                   # клієнт розпакував сам
        small = c.get("/health", headers={"Accept-Encoding": "gzip"})
        assert "content-encoding" not in small.headers


def test_list_is_cached_until_write(db_path) -> None:
    """Зміна в базі ПОВЗ API не видна, поки живе кеш; запис через API скидає кеш."""
    import sqlite3

    with TestClient(app) as c:
        assert len(c.get("/notes").json()) == 3                                    # MISS → SQL → SET
        with sqlite3.connect(db_path) as db:                                       # хтось змінив базу напряму
            db.execute("INSERT INTO notes (title, done, content) VALUES ('Повз API', 0, '')")
        assert len(c.get("/notes").json()) == 3                                    # HIT: старий список
        assert len(c.get("/notes?limit=20").json()) == 4                           # інший ключ → MISS → SQL
        c.post("/notes", json={"title": "Через API"})                              # INCR notes:version
        assert len(c.get("/notes").json()) == 5                                    # нова версія → MISS → SQL


def test_cache_keys_and_version(db_path) -> None:
    from notes_app.cache import NoteCache
    import fakeredis

    cache = NoteCache(fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True))
    assert cache.key(limit=10, search="") == cache.key(search="", limit=10)       # порядок не важливий
    assert cache.key(limit=10).startswith("notes:list:v0:")
    cache.invalidate()
    assert cache.key(limit=10).startswith("notes:list:v1:")


def test_cache_has_ttl(frozen_clock) -> None:
    """Кожен збережений список живе CACHE_TTL секунд — Redis видалить його сам."""
    import fakeredis
    from notes_app.cache import CACHE_TTL, NoteCache

    redis = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    cache = NoteCache(redis)
    key = cache.key(limit=10)
    cache.set(key, [])
    assert 0 < redis.ttl(key) <= CACHE_TTL == 60


def test_rate_limit_on_writes(frozen_clock, db_path) -> None:
    with TestClient(app) as c:
        statuses = [c.post("/notes", json={"title": f"№{i}"}).status_code for i in range(6)]
        assert statuses == [201, 201, 201, 201, 201, 429]
        blocked = c.patch("/notes/1", json={"done": True})
        assert blocked.status_code == 429
        assert 0 < int(blocked.headers["Retry-After"]) <= 60
        assert blocked.headers["X-RateLimit-Remaining"] == "0"
        assert blocked.json()["detail"].startswith("Забагато змін: не більше 5 за 60 с.")
        assert blocked.headers["X-Request-ID"]                       # middleware працюють і для 429
        assert c.get("/notes").status_code == 200                    # читати можна


def test_rate_limit_headers_count_down(db_path) -> None:
    with TestClient(app) as c:
        assert c.post("/notes", json={"title": "А"}).headers["X-RateLimit-Remaining"] == "4"
        assert c.delete("/notes/4").headers["X-RateLimit-Remaining"] == "3"
        assert "X-RateLimit-Remaining" not in c.get("/notes").headers


def test_window_key_always_has_ttl(frozen_clock) -> None:
    """INCR і EXPIRE NX однією транзакцією: у ключа завжди є TTL."""
    import fakeredis
    from notes_app.rate_limit import RateLimiter

    redis = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    limiter = RateLimiter(redis, limit=2, window=30)
    assert [limiter.hit("1.2.3.4", "write")[0] for _ in range(3)] == [True, True, False]
    assert 0 < redis.ttl("rate:write:1.2.3.4") <= 30


def test_429_in_docs() -> None:
    schema = app.openapi()
    assert "429" in schema["paths"]["/notes"]["post"]["responses"]


# ── Крок 1 auth: користувачі й паролі ─────────────────────────────────────────

def test_register_returns_no_password(db_path) -> None:
    with TestClient(app) as c:
        r = c.post("/users", json={"username": "marta", "password": "Sup3r-secret!"})
        assert r.status_code == 201
        assert r.json() == {"id": 3, "username": "marta"}               # olena=1, taras=2 — з міграції 0003


def test_register_rules(db_path) -> None:
    with TestClient(app) as c:
        assert c.post("/users", json={"username": "olena", "password": "Sup3r-secret!"}).status_code == 409
        assert c.post("/users", json={"username": "marta", "password": "short"}).status_code == 422
        assert c.post("/users", json={"username": "Марта", "password": "Sup3r-secret!"}).status_code == 422


def test_only_hash_in_table(db_path) -> None:
    import sqlite3
    from notes_app.security import verify_password

    rows = dict(sqlite3.connect(db_path).execute("SELECT username, password_hash FROM users").fetchall())
    assert rows["olena"].startswith("$argon2id$")
    assert "Sup3r-secret!" not in rows["olena"]
    assert rows["olena"] != rows["taras"]                                  # той самий пароль — різна сіль
    assert verify_password("Sup3r-secret!", rows["olena"])
    assert not verify_password("sup3r-secret!", rows["olena"])


def test_password_hidden_in_log() -> None:
    from notes_app.request_log import _short_body

    assert _short_body(b'{"username": "marta", "password": "Sup3r-secret!"}') == '{"username": "marta", "password": "***"}'
    assert _short_body(b"grant_type=password&username=olena&password=Sup3r-secret!") == \
        "grant_type=password&username=olena&password=***"
