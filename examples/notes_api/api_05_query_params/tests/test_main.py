"""Тести кроку 5: перевіряють саме те, що обіцяє цей крок.

Запуск (з папки цього кроку):
    pytest -q

TestClient викликає застосунок напряму — сервер uvicorn для тестів не потрібен.
"""
import importlib

import pytest
from fastapi.testclient import TestClient


def fresh_client() -> TestClient:
    """Свіжий застосунок: reload скидає словник NOTES до початкового стану."""
    module = importlib.reload(importlib.import_module("main"))
    return TestClient(module.app)


@pytest.mark.parametrize(("query", "count"), [("", 3), ("?search=молоко", 1), ("?done=true", 1), ("?limit=2", 2)])
def test_step_05_query_params(query: str, count: int) -> None:
    c = fresh_client()
    assert len(c.get("/notes" + query).json()) == count


def test_step_05_bad_limit() -> None:
    c = fresh_client()
    assert c.get("/notes?limit=abc").status_code == 422
