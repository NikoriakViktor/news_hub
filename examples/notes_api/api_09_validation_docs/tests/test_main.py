"""Тести кроку 9: перевіряють саме те, що обіцяє цей крок.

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


def test_step_09_validation() -> None:
    c = fresh_client()
    assert c.post("/notes", json={"title": ""}).status_code == 422
    assert c.get("/notes?limit=0").status_code == 422
    tags = {t for path in c.get("/openapi.json").json()["paths"].values() for op in path.values() for t in op["tags"]}
    assert tags == {"notes", "system"}


def test_step_09_patch_null_is_422() -> None:
    """{"title": null} у PATCH — помилка входу 422, а не 500 на виході і зіпсована нотатка."""
    c = fresh_client()
    r = c.patch("/notes/1", json={"title": None})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "title"]
    assert c.get("/notes/1").json()["title"] == "Купити молоко"
