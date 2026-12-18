"""Перед кожним тестом: свій файл бази і всі міграції Alembic — як `alembic upgrade head`."""
import pytest
from alembic import command
from alembic.config import Config


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    command.upgrade(Config("alembic.ini"), "head")            # migrations/env.py читає DATABASE_URL
    return path
