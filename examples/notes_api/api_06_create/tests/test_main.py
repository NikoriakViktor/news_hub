"""Тести кроку 6: перевіряють саме те, що обіцяє цей крок.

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


def test_step_06_create() -> None:
    c = fresh_client()
    response = c.post("/notes", json={"title": "Прочитати книгу"})
    assert response.status_code == 201
    assert response.json() == {"id": 4, "title": "Прочитати книгу", "done": False}
    assert c.post("/notes", json={}).status_code == 422
