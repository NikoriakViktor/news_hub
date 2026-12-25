"""Перевірка: форма JSON з DTO і кількість SQL-запитів на кожен ендпоінт."""
import pytest
from fastapi.testclient import TestClient

from dto_app import database
from dto_app.main import app
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    event.listen(engine, "before_cursor_execute", database._count_sql)
    event.listen(engine, "connect", database._foreign_keys)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "session_factory", sessionmaker(engine, expire_on_commit=False))
    import dto_app.seed as seed
    monkeypatch.setattr(seed, "engine", engine)
    with TestClient(app) as c:
        yield c


def test_page(client):
    r = client.get("/")
    assert r.status_code == 200 and "Notes DTO API" in r.text


def test_notebooks_nested_and_two_queries(client):
    r = client.get("/api/notebooks")
    data = r.json()
    assert [nb["title"] for nb in data] == ["Робота", "Дім", "Ідеї"]
    assert [n["title"] for n in data[0]["notes"]] == ["Звіт", "Дзвінок", "План"]
    assert data[2]["notes"] == []
    assert r.headers["X-SQL-Count"] == "2"


def test_lazy_is_n_plus_one(client):
    r = client.get("/api/notebooks/lazy")
    assert r.json() == client.get("/api/notebooks").json()
    assert r.headers["X-SQL-Count"] == "4"            # 1 + по одному на кожен з 3 записників


def test_notes_with_notebook_one_query(client):
    r = client.get("/api/notes")
    assert r.json()[0]["notebook"] == {"id": 1, "title": "Робота"}
    assert r.headers["X-SQL-Count"] == "1"


def test_last_notes(client):
    data = client.get("/api/notebooks/last-notes", params={"limit": 2}).json()
    assert [(nb["title"], [n["title"] for n in nb["notes"]]) for nb in data] == \
        [("Робота", ["Дзвінок", "План"]), ("Дім", ["Купити молоко", "Ремонт"])]


def test_stats(client):
    data = client.get("/api/stats").json()
    assert data[0] == {"title": "Робота", "notes_count": 3, "done_count": 1, "avg_priority": pytest.approx(7 / 3)}


def test_post_note_and_validation(client):
    r = client.post("/api/notes", json={"title": "Нова", "notebook_id": 3})
    assert r.status_code == 201 and r.json()["id"] == 6 and "created_at" in r.json()
    assert r.headers["X-SQL-Count"] == "1"            # INSERT … RETURNING; без expire_on_commit=False — 2
    assert client.post("/api/notes", json={"notebook_id": 3}).status_code == 422


def test_post_to_missing_notebook_does_not_break_the_list(client):
    r = client.post("/api/notes", json={"title": "Нічия", "notebook_id": 99})
    assert r.status_code == 404 and r.json() == {"detail": "Записника 99 немає"}
    assert client.get("/api/notes").status_code == 200        # раніше: 201, а потім 500 для всіх


@pytest.mark.parametrize("body", [{"title": ""}, {"title": "я" * 201}, {"title": "Ок", "priority": 4}])
def test_post_limits(client, body):
    assert client.post("/api/notes", json={"notebook_id": 1, **body}).status_code == 422
