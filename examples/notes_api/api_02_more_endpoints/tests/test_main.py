"""Тести кроку 2: перевіряють саме те, що обіцяє цей крок.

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


def test_step_02_more_endpoints() -> None:
    c = fresh_client()
    assert c.get("/about").json()["notes_count"] == 3
    assert len(c.get("/notes").json()) == 3
    assert c.get("/nothing").status_code == 404
