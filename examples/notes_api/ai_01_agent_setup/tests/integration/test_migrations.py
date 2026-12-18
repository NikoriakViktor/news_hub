"""Міграції: схема бази після upgrade і назад."""
import sqlite3

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient


def columns(db_path, table: str) -> list[str]:
    return [row[1] for row in sqlite3.connect(db_path).execute(f"PRAGMA table_info({table})")]


def test_head_schema(db_path) -> None:
    assert columns(db_path, "notes") == ["id", "title", "done", "content", "owner_id"]
    assert columns(db_path, "users") == ["id", "username", "password_hash"]


def test_down_and_up(db_path) -> None:
    command.downgrade(Config("alembic.ini"), "0002")
    assert columns(db_path, "notes") == ["id", "title", "done", "content"]
    assert columns(db_path, "users") == []
    command.upgrade(Config("alembic.ini"), "head")
    assert columns(db_path, "notes")[-1] == "owner_id"


def test_no_table_gives_hint(tmp_path, monkeypatch) -> None:
    from notes_app.main import app

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'empty.db'}")
    with pytest.raises(RuntimeError, match="alembic upgrade head"):
        with TestClient(app):
            pass
