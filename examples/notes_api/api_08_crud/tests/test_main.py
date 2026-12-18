"""Тести кроку 8: перевіряють саме те, що обіцяє цей крок.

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


def test_step_08_crud() -> None:
    c = fresh_client()
    assert c.patch("/notes/1", json={"done": True}).json() == {"id": 1, "title": "Купити молоко", "done": True}
    assert c.delete("/notes/1").status_code == 204
    assert c.get("/notes/1").status_code == 404
    assert c.delete("/notes/1").status_code == 404
