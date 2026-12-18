"""Тести кроку 7: перевіряють саме те, що обіцяє цей крок.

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


def test_step_07_response_model_hides_secret() -> None:
    c = fresh_client()
    assert c.get("/notes/1").json() == {"id": 1, "title": "Купити молоко", "done": False}
    assert "secret" not in c.post("/notes", json={"title": "Нова"}).json()
