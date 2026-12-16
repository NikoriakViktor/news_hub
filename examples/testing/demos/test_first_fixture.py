"""Перша фікстура і перший yield. Сторінка «Фікстури».

pytest -q -s demos/test_first_fixture.py      # -s: показати print з фікстур
Останній тест червоний навмисно: прибирання після yield виконується й тоді.
"""
import os
from collections.abc import Iterator

import pytest

from newsapp.digest import send_digest
from tests.fakes import FakeMailer


@pytest.fixture
def mailer() -> FakeMailer:
    print("\n  [mailer] новий FakeMailer")
    return FakeMailer()


def test_olena(mailer: FakeMailer) -> None:
    send_digest(["olena@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["olena@example.com"]


def test_taras(mailer: FakeMailer) -> None:
    send_digest(["taras@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["taras@example.com"]


@pytest.fixture
def smtp_host() -> Iterator[str]:
    old = os.environ.get("SMTP_HOST")
    os.environ["SMTP_HOST"] = "mail.test"                  # підготовка — до yield
    print("\n  [smtp_host] SMTP_HOST=mail.test")
    yield "mail.test"                                      # тут виконується тест
    if old is None:                                        # прибирання — після yield
        os.environ.pop("SMTP_HOST", None)
    else:
        os.environ["SMTP_HOST"] = old
    print(f"  [smtp_host] повернули SMTP_HOST={os.environ.get('SMTP_HOST')}")


def test_host_is_set(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == smtp_host


def test_fails_but_cleanup_runs(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == "інший"
