"""Тести кроку 10: перевіряють саме те, що обіцяє цей крок.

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


def test_step_10_pagination_model() -> None:
    c = fresh_client()
    assert len(c.get("/notes?limit=2").json()) == 2
    assert [n["id"] for n in c.get("/notes?skip=1&limit=1").json()] == [2]
    assert c.get("/done?limit=0").status_code == 422          # правило з Pagination працює і тут
    params = [p["name"] for p in c.get("/openapi.json").json()["paths"]["/notes"]["get"]["parameters"]]
    assert {"skip", "limit"} <= set(params)                   # модель розгорнута в окремі параметри /docs


def test_step_10_dependency_404() -> None:
    c = fresh_client()
    assert c.get("/notes/99").json() == {"detail": "Нотатку 99 не знайдено"}
    assert c.delete("/notes/99").status_code == 404           # не 500: перевірку робить залежність
    assert c.delete("/notes/2").status_code == 204
