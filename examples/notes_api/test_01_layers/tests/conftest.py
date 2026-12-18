"""Спільне для всіх тестів.

1. Маркер за папкою: тест у tests/unit/ отримує @pytest.mark.unit, у tests/integration/ — integration.
   Писати маркер у кожному файлі не треба, і забути його не вийде.
2. Фікстури для інтеграційних тестів:
       db_path   свій файл SQLite на тест + `alembic upgrade head`
       client    TestClient із запущеним застосунком (lifespan: engine, Redis)
       olena     заголовки з токеном Олени: client.get("/notes", headers=olena)
       taras     те саме для Тараса
       frozen_clock  годинник стоїть: TTL у fakeredis не «росте», коли годинник машини стрибає

Django: TestCase сам створює тестову базу й обгортає кожен тест транзакцією; Client / APIClient — як client;
force_login / force_authenticate — як olena/taras, але без справжнього входу (у FastAPI — dependency_overrides, крок 2).
"""
from collections.abc import Iterator
from pathlib import Path
import time

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

PASSWORD = "Sup3r-secret!"          # пароль olena і taras з міграції 0003


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> float:
    """Годинник стоїть. fakeredis рахує TTL від time.time(); якщо годинник машини стрибне
    між SET і TTL (буває у WSL і віртуалках), TTL «виросте» й тест впаде без вини коду."""
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    return now


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Хук pytest: викликається, коли всі тести знайдено. Додаємо маркер за назвою папки."""
    for item in items:
        layer = Path(item.fspath).parent.name                 # "unit" або "integration"
        if layer in ("unit", "integration"):
            item.add_marker(layer)


@pytest.fixture
def db_path(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    command.upgrade(Config("alembic.ini"), "head")            # migrations/env.py читає DATABASE_URL
    return path


@pytest.fixture
def client(db_path) -> Iterator[TestClient]:
    from notes_app.main import app

    with TestClient(app) as c:                                # with → lifespan: engine і Redis для цього тесту
        yield c


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    """POST /token (форма) → заголовки для наступних запитів."""
    token = client.post("/token", data={"username": username, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def olena(client) -> dict[str, str]:
    return login(client, "olena")


@pytest.fixture
def taras(client) -> dict[str, str]:
    return login(client, "taras")
