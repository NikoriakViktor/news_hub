"""Перед кожним тестом: свій файл бази і всі міграції Alembic — як `alembic upgrade head`.

login(client, "olena") — отримати токен і додати заголовок Authorization до всіх запитів цього клієнта.
"""
import time

import pytest
from alembic import command
from alembic.config import Config

PASSWORD = "Sup3r-secret!"          # пароль olena і taras з міграції 0003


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


def login(client, username: str = "olena", password: str = PASSWORD) -> str:
    response = client.post("/token", data={"username": username, "password": password})   # data= → форма
    token = response.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return token
