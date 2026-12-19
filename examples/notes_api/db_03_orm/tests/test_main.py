"""Тести кроку 3 бази: той самий CRUD, що в кроці 12, + «дані пережили перезапуск».

Запуск (з папки цього кроку):
    pytest -q

Кожен тест отримує свій порожній файл бази: monkeypatch.setenv("DATABASE_URL", ...) — до старту застосунку.
`with TestClient(app) as c:` запускає застосунок, як сервер: тоді get_engine (scope="lifespan") створить таблицю.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from notes_app.main import app


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    return path


def test_crud(db_path) -> None:
    with TestClient(app) as c:
        created = c.post("/notes", json={"title": "Тест"}).json()
        assert created == {"id": 4, "title": "Тест", "done": False}
        assert c.patch("/notes/4", json={"done": True}).json() == {"id": 4, "title": "Тест", "done": True}
        assert [n["id"] for n in c.get("/notes?skip=1&limit=2").json()] == [2, 3]
        assert [n["id"] for n in c.get("/notes?done=true").json()] == [3, 4]
        assert [n["title"] for n in c.get("/notes", params={"search": "мол"}).json()] == ["Купити молоко"]
        assert c.get("/notes?limit=0").status_code == 422
        assert c.delete("/notes/4").status_code == 204
        assert c.get("/notes/4").status_code == 404
        assert c.patch("/notes/4", json={"done": True}).status_code == 404


def test_data_survives_restart(db_path) -> None:
    with TestClient(app) as c:                              # перший «запуск сервера»
        c.post("/notes", json={"title": "Не забути"})
    with TestClient(app) as c:                              # другий запуск: та сама база
        titles = [n["title"] for n in c.get("/notes").json()]
        assert "Не забути" in titles
        assert len(titles) == 4                             # перші нотатки не додались вдруге


def test_rows_in_table(db_path) -> None:
    with TestClient(app) as c:
        c.post("/notes", json={"title": "Перевірити таблицю", "done": True})
    rows = sqlite3.connect(db_path).execute("SELECT id, title, done FROM notes ORDER BY id").fetchall()
    assert rows[-1] == (4, "Перевірити таблицю", 1)          # bool у SQLite — 1 / 0


def test_note_from_orm_object() -> None:
    """from_attributes=True: модель Note читає поля з атрибутів об'єкта NoteRow."""
    from notes_app.schemas import Note
    from notes_app.tables import NoteRow

    assert Note.model_validate(NoteRow(id=1, title="А", done=False)) == Note(id=1, title="А", done=False)


def test_quote_in_title_is_just_text(db_path) -> None:
    """Параметри ? — лапки і SQL у тексті залишаються текстом."""
    evil = "x'); DROP TABLE notes; --"
    with TestClient(app) as c:
        assert c.post("/notes", json={"title": evil}).status_code == 201
        assert c.get("/notes", params={"search": "DROP"}).json()[0]["title"] == evil
        assert len(c.get("/notes").json()) == 4


def test_debug_page_and_trace(db_path) -> None:
    """Сторінка / і кроки запиту за X-Trace-Id: ендпоінт, SQL; на 422 — ні ендпоінта, ні SQL."""
    with TestClient(app) as c:
        assert "Шлях останнього запиту" in c.get("/").text
        r = c.post("/notes", json={"title": "Через сторінку"})
        steps = c.get(f"/debug/traces/{r.headers['X-Trace-Id']}").json()["steps"]
        assert any(s.startswith("ендпоінт create_note") for s in steps)
        assert any(s.startswith("SQL  INSERT INTO notes") for s in steps)
        bad = c.post("/notes", json={"title": ""})
        trace = c.get(f"/debug/traces/{bad.headers['X-Trace-Id']}").json()
        assert trace["status"] == 422
        assert not any(s.startswith(("ендпоінт", "SQL")) for s in trace["steps"])
