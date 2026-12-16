"""Помилки фікстур: ScopeMismatch, падіння до yield, падіння після yield. Сторінка «Фікстури».

pytest -q demos/test_fixture_errors.py      # навмисно червоне: 1 passed, 3 errors
"""
from collections.abc import Iterator

import pytest

from tests.fakes import FakeMailer


@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()


@pytest.fixture(scope="session")
def shared_outbox(mailer: FakeMailer) -> list[tuple[str, str, str]]:
    """session-фікстура просить function-фікстуру — pytest не дозволяє."""
    return mailer.outbox


def test_scope_mismatch(shared_outbox: list[tuple[str, str, str]]) -> None:
    assert shared_outbox == []


@pytest.fixture
def broken_setup() -> Iterator[str]:
    raise ConnectionError("SMTP-сервер не відповідає")     # до yield: тест навіть не запуститься
    yield "ніколи"


def test_setup_fails(broken_setup: str) -> None:
    assert broken_setup


@pytest.fixture
def broken_teardown() -> Iterator[str]:
    yield "ресурс"
    raise RuntimeError("не вдалося закрити з'єднання")     # після yield: тест уже пройшов


def test_teardown_fails(broken_teardown: str) -> None:
    assert broken_teardown == "ресурс"
