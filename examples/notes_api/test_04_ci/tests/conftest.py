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
import os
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


@pytest.fixture(autouse=True)
def clean_real_redis() -> None:
    """Крок 4 тестів. REDIS_URL задано (docker, CI) → тести йдуть на справжній Redis, а він спільний для всіх тестів.
    Лічильники лімітів і кеш з попереднього тесту зіпсували б наступний, тож перед кожним тестом — FLUSHDB.
    Тому адреса — окрема база /15, не та, де живуть дані розробки."""
    url = os.environ.get("REDIS_URL")
    if url:
        assert url.rstrip("/").split("/")[-1] == "15", "для тестів — лише база Redis /15: FLUSHDB стирає все"
        from redis import Redis

        with Redis.from_url(url) as client:
            client.flushdb()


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


# ── Крок 2 тестів: підміна залежностей ────────────────────────────────────────
# app.dependency_overrides[справжня] = підміна — FastAPI викликає підміну замість справжньої залежності.
# Ключ — сама функція (get_current_user), не анотація CurrentUser. Після тесту — clear(), інакше підміна
# «протече» в наступні тести.
import fakeredis  # noqa: E402

from notes_app.cache import get_redis  # noqa: E402
from notes_app.dependencies import get_current_user  # noqa: E402
from notes_app.rate_limit import limit_login, limit_writes  # noqa: E402
from notes_app.schemas import User  # noqa: E402


@pytest.fixture
def app():
    from notes_app.main import app

    yield app
    app.dependency_overrides.clear()


@pytest.fixture
def redis(app) -> fakeredis.FakeRedis:
    """Redis, який тест бачить сам: можна подивитись ключі й TTL після запиту.

    Пиши `redis` у параметрах тесту ПЕРЕД `client`: залежність з scope="lifespan" розв'язується, коли
    TestClient стартує, і підміна після старту не діє.
    """
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    return fake


@pytest.fixture
def as_user(app):
    """as_user(2, "taras") — наступні запити від Тараса без токена й без POST /token.

    Django: APIClient.force_authenticate(user) / Client.force_login(user).
    """
    def switch(user_id: int, username: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: User(id=user_id, username=username)

    return switch


@pytest.fixture
def no_limits(app) -> None:
    """Ліміти вимкнено: тест на 20 нотаток не впирається в 429. Django: @override_settings(REST_FRAMEWORK=...)."""
    app.dependency_overrides[limit_writes] = lambda: None
    app.dependency_overrides[limit_login] = lambda: None


@pytest.fixture
def make_note(client):
    """Фабрика: make_note("Хліб", done=True) → створена через API нотатка (dict). Поточний користувач — з as_user."""
    def make(title: str = "Нотатка", **fields) -> dict:
        response = client.post("/notes", json={"title": title, **fields})
        assert response.status_code == 201, response.text
        return response.json()

    return make
