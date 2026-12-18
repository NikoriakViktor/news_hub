"""Тести кроку 4 бази: CRUD з полем content, «дані пережили перезапуск», міграції.

Запуск (з папки цього кроку):
    pytest -q

Фікстура db_path (tests/conftest.py): свій файл бази на кожен тест і `alembic upgrade head` для нього.
"""
import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from notes_app.main import app


def test_crud(db_path) -> None:
    with TestClient(app) as c:
        created = c.post("/notes", json={"title": "Тест"}).json()
        assert created == {"id": 4, "title": "Тест", "done": False, "content": ""}
        assert c.patch("/notes/4", json={"content": "докладно"}).json()["content"] == "докладно"
        assert c.patch("/notes/4", json={"done": True}).json() == {"id": 4, "title": "Тест", "done": True,
                                                                     "content": "докладно"}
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
    rows = sqlite3.connect(db_path).execute("SELECT id, title, done, content FROM notes ORDER BY id").fetchall()
    assert rows[-1] == (4, "Перевірити таблицю", 1, "")      # bool у SQLite — 1 / 0


def test_note_from_orm_object() -> None:
    """from_attributes=True: модель Note читає поля з атрибутів об'єкта NoteRow."""
    from notes_app.schemas import Note
    from notes_app.tables import NoteRow

    row = NoteRow(id=1, title="А", done=False, content="")
    assert Note.model_validate(row) == Note(id=1, title="А", done=False, content="")


def test_migrations_up_and_down(db_path) -> None:
    """0002 додає колонку content, downgrade її прибирає; старі нотатки отримують content = ''."""
    def columns() -> list[str]:
        return [r[1] for r in sqlite3.connect(db_path).execute("PRAGMA table_info(notes)")]

    assert columns() == ["id", "title", "done", "content"]
    command.downgrade(Config("alembic.ini"), "0001")
    assert columns() == ["id", "title", "done"]
    command.upgrade(Config("alembic.ini"), "head")
    assert sqlite3.connect(db_path).execute("SELECT content FROM notes WHERE id = 1").fetchone() == ("",)


def test_no_table_gives_hint(tmp_path, monkeypatch) -> None:
    """Без `alembic upgrade head` сервер не стартує і підказує команду."""
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'empty.db'}")
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        with TestClient(app):
            pass


def test_quote_in_title_is_just_text(db_path) -> None:
    """Параметри ? — лапки і SQL у тексті залишаються текстом."""
    evil = "x'); DROP TABLE notes; --"
    with TestClient(app) as c:
        assert c.post("/notes", json={"title": evil}).status_code == 201
        assert c.get("/notes", params={"search": "DROP"}).json()[0]["title"] == evil
        assert len(c.get("/notes").json()) == 4
