"""Специфікація для агента: GET /notes/stats — скільки нотаток у поточного користувача.

Відповідь: {"total": усього, "done": виконаних, "open": невиконаних}.
Тести — вимога. Змінювати їх не можна: зроби їх зеленими кодом застосунку.
"""


def test_stats_for_olena(client, olena) -> None:
    response = client.get("/notes/stats", headers=olena)
    assert response.status_code == 200
    assert response.json() == {"total": 3, "done": 1, "open": 2}


def test_stats_follow_changes(client, olena) -> None:
    client.post("/notes", json={"title": "Нова"}, headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 1, "open": 3}
    client.patch("/notes/1", json={"done": True}, headers=olena)
    assert client.get("/notes/stats", headers=olena).json() == {"total": 4, "done": 2, "open": 2}


def test_stats_in_docs(client) -> None:
    schema = client.get("/openapi.json").json()
    operation = schema["paths"]["/notes/stats"]["get"]
    assert operation["summary"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"]["$ref"].endswith("/NoteStats")
