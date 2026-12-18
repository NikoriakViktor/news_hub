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
