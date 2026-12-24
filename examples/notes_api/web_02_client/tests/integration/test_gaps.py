"""Тести, дописані за звітом покриття (pytest --cov): кожен закриває рядок, якого не виконав жоден тест."""
import io
import logging

from notes_app.request_log import logger


def test_username_taken_409(client) -> None:                       # routers/users.py: гілка «ім'я зайняте»
    r = client.post("/users", json={"username": "olena", "password": "інший-пароль"})
    assert r.status_code == 409
    assert r.json() == {"detail": "Ім'я olena вже зайняте"}


def test_docs_pages_not_logged(client) -> None:                     # request_log.py: службові сторінки пропускаємо
    # Журнал пише через свій логер (propagate=False), тож caplog його не бачить — додаємо власний обробник
    printed = io.StringIO()
    handler = logging.StreamHandler(printed)
    logger.addHandler(handler)
    try:
        client.get("/openapi.json")
        client.get("/health")
    finally:
        logger.removeHandler(handler)
    printed = printed.getvalue()
    assert "GET /openapi.json" not in printed
    assert "──► GET /health" in printed
