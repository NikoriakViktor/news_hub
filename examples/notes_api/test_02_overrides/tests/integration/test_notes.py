"""CRUD і правило власника через HTTP."""
import sqlite3


def test_crud(client, olena) -> None:
    created = client.post("/notes", json={"title": "Тест", "content": "докладно"}, headers=olena).json()
    assert created == {"id": 5, "title": "Тест", "done": False, "content": "докладно"}  # 1–3 Олени, 4 Тараса
    assert client.patch("/notes/5", json={"done": True}, headers=olena).json()["done"] is True
    assert [n["id"] for n in client.get("/notes?done=true", headers=olena).json()] == [3, 5]
    assert client.delete("/notes/5", headers=olena).status_code == 204
    assert client.get("/notes/5", headers=olena).status_code == 404


def test_each_user_sees_only_own_notes(client, olena, taras) -> None:
    assert [n["id"] for n in client.get("/notes", headers=olena).json()] == [1, 2, 3]
    assert [n["title"] for n in client.get("/notes", headers=taras).json()] == ["Купити корм коту"]


def test_foreign_note_is_404(client, taras) -> None:
    for r in (client.get("/notes/1", headers=taras), client.patch("/notes/1", json={"done": True}, headers=taras),
              client.delete("/notes/1", headers=taras)):
        assert r.status_code == 404


def test_owner_from_token_not_body(client, taras, db_path) -> None:
    note_id = client.post("/notes", json={"title": "Моя", "owner_id": 1}, headers=taras).json()["id"]
    assert sqlite3.connect(db_path).execute("SELECT owner_id FROM notes WHERE id = ?", (note_id,)).fetchone() == (2,)


def test_list_cached_until_write(client, olena, db_path) -> None:
    assert len(client.get("/notes", headers=olena).json()) == 3
    with sqlite3.connect(db_path) as db:                                        # зміна повз API
        db.execute("INSERT INTO notes (title, done, content, owner_id) VALUES ('Повз API', 0, '', 1)")
    assert len(client.get("/notes", headers=olena).json()) == 3                # з кешу
    client.post("/notes", json={"title": "Через API"}, headers=olena)          # скидає кеш
    assert len(client.get("/notes", headers=olena).json()) == 5
