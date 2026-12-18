"""Тести кроку 12: перевіряють саме те, що обіцяє цей крок.

Запуск (з папки цього кроку):
    pytest -q

TestClient викликає застосунок напряму — сервер uvicorn для тестів не потрібен.
`with TestClient(app) as c:` — запускає і зупиняє застосунок, як сервер: без цього
lifespan-залежність get_storage не створиться.
"""
from fastapi.testclient import TestClient

from notes_app.main import app
from notes_app.storage import NoteStorage, get_storage


def test_step_12_crud() -> None:
    with TestClient(app) as c:                             # старт: get_storage створює сховище
        created = c.post("/notes", json={"title": "Тест"}).json()
        assert created == {"id": 4, "title": "Тест", "done": False}
        assert c.patch("/notes/4", json={"title": "Тест 2"}).json()["title"] == "Тест 2"
        assert [n["id"] for n in c.get("/notes?skip=1&limit=2").json()] == [2, 3]
        assert c.get("/notes?limit=0").status_code == 422    # правило з Pagination
        assert c.delete("/notes/4").status_code == 204
        assert c.get("/notes/4").status_code == 404
        assert c.get("/health").json() == {"status": "ok"}


def test_step_12_storage_created_once() -> None:
    created: list[NoteStorage] = []

    def counting_storage():
        storage = NoteStorage()
        created.append(storage)
        yield storage

    app.dependency_overrides[get_storage] = counting_storage   # підміна — ДО старту застосунку
    try:
        with TestClient(app) as c:
            c.post("/notes", json={"title": "А"})
            c.get("/notes")
            c.delete("/notes/1")
        assert len(created) == 1                           # scope="lifespan": одне сховище на всі запити
    finally:
        app.dependency_overrides.clear()


def test_step_12_router_and_return_types() -> None:
    spec = app.openapi()["paths"]
    assert set(spec) == {"/health", "/notes", "/notes/{note_id}"}           # prefix="/notes" з роутера
    assert spec["/notes/{note_id}"]["get"]["tags"] == ["notes"]             # tags з роутера
    schema = spec["/notes/{note_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema == {"$ref": "#/components/schemas/Note"}                  # з анотації -> Note
