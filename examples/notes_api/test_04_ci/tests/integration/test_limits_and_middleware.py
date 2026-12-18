"""Те, що обгортає кожен запит: заголовки middleware, CORS, GZip, ліміти."""
from conftest import PASSWORD


def test_middleware_headers_even_on_401(client) -> None:
    r = client.get("/notes", headers={"X-Request-ID": "taras-42"})
    assert r.status_code == 401
    assert r.headers["X-Request-ID"] == "taras-42"
    assert r.headers["X-Process-Time"].endswith("ms")


def test_cors_preflight(client) -> None:
    ok = client.options("/notes", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
    assert ok.status_code == 200
    bad = client.options("/notes", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert bad.status_code == 400


def test_gzip_only_big(client, olena) -> None:
    client.post("/notes", json={"title": "Довга", "content": "текст " * 150}, headers=olena)
    assert client.get("/notes", headers={**olena, "Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in client.get("/health", headers={"Accept-Encoding": "gzip"}).headers


def test_write_limit(client, olena) -> None:
    codes = [client.post("/notes", json={"title": f"№{i}"}, headers=olena).status_code for i in range(6)]
    assert codes == [201] * 5 + [429]
    assert client.get("/notes", headers=olena).status_code == 200


def test_login_limit(client) -> None:
    codes = [client.post("/token", data={"username": "olena", "password": f"x{i}"}).status_code for i in range(6)]
    assert codes == [401] * 5 + [429]
    assert client.post("/token", data={"username": "olena", "password": PASSWORD}).status_code == 429
