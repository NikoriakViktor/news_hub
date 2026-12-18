"""Перед кожним тестом: свій файл бази і всі міграції Alembic — як `alembic upgrade head`."""
import time

import pytest
from alembic import command
from alembic.config import Config


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> float:
    """Годинник стоїть. fakeredis рахує TTL від time.time(); якщо годинник машини стрибне
    між SET і TTL (буває у WSL і віртуалках), TTL «виросте» й тест впаде без вини коду."""
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    return now


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    command.upgrade(Config("alembic.ini"), "head")            # migrations/env.py читає DATABASE_URL
    return path
