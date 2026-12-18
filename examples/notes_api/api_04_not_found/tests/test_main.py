"""Тести кроку 4: перевіряють саме те, що обіцяє цей крок.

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


def test_step_04_not_found() -> None:
    c = fresh_client()
    response = c.get("/notes/99")
    assert response.status_code == 404
    assert response.json() == {"detail": "Нотатку 99 не знайдено"}
