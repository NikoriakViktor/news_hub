"""Тести кроку 11: перевіряють саме те, що обіцяє цей крок.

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


def test_step_11_chain_order() -> None:
    c = fresh_client()
    c.get("/notes/1")
    assert c.get("/events").json() == [
        "get_storage: відкрили", "get_note_or_404", "ендпоінт get_note", "get_storage: закрили",
    ]


def test_step_11_teardown_after_404() -> None:
    c = fresh_client()
    assert c.get("/notes/99").status_code == 404
    assert c.get("/events").json() == ["get_storage: відкрили", "get_note_or_404", "get_storage: закрили"]


def test_step_11_cached_once_per_request() -> None:
    c = fresh_client()
    assert c.delete("/notes/1").status_code == 204
    assert c.get("/events").json().count("get_storage: відкрили") == 1   # потрібна двічі, викликана раз


def test_step_11_override_in_tests() -> None:
    module = importlib.reload(importlib.import_module("main"))
    module.app.dependency_overrides[module.get_storage] = lambda: {7: {"id": 7, "title": "Тестова", "done": False}}
    c = TestClient(module.app)
    assert c.get("/notes").json() == [{"id": 7, "title": "Тестова", "done": False}]
    assert c.get("/notes/1").status_code == 404               # справжніх нотаток тест не бачить
