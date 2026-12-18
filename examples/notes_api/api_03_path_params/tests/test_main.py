"""Тести кроку 3: перевіряють саме те, що обіцяє цей крок.

Запуск (з папки цього кроку):
    pytest -q

TestClient викликає застосунок напряму — сервер uvicorn для тестів не потрібен.
"""
import importlib

from fastapi.testclient import TestClient


def fresh_client() -> TestClient:
    """Свіжий застосунок: reload скидає словник NOTES до початкового стану."""
    module = importlib.reload(importlib.import_module("main"))
    return TestClient(module.app)


def test_step_03_path_params() -> None:
    c = fresh_client()
    assert c.get("/notes/2").json()["title"] == "Вивчити FastAPI"
    assert c.get("/notes/abc").status_code == 422
    assert c.get("/notes/99").json() is None              # ще без 404 — це виправить крок 4


def test_request_log_shows_flow() -> None:
    """У консолі видно: що прийшло, яку нашу функцію викликано, що пішло назад."""
    import logging

    from request_log import logger

    lines: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: lines.append(record.getMessage())
    logger.addHandler(handler)
    try:
        c = fresh_client()
        c.get("/notes/2")
        c.get("/notes/abc")
    finally:
        logger.removeHandler(handler)

    text = "\n".join(lines)
    assert "──► GET /notes/2" in text
    assert "ендпоінт get_note(note_id=2)" in text                # уже число, не рядок "2"
    assert "◄── 200 GET /notes/2" in text
    bad = next(line for line in lines if line.startswith("◄── 422"))
    assert "наш код не викликався" in bad                         # 422: FastAPI відповів сам
