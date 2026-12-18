"""Рецензія: випадки, про які специфікація test_stats.py мовчала."""
from conftest import login


def test_stats_only_own_notes(client, taras) -> None:
    assert client.get("/notes/stats", headers=taras).json() == {"total": 1, "done": 0, "open": 1}


def test_stats_need_token(client) -> None:
    assert client.get("/notes/stats").status_code == 401


def test_stats_new_user_zeros(client) -> None:
    client.post("/users", json={"username": "marta", "password": "marta-pass-1"})
    marta = login(client, "marta", "marta-pass-1")
    assert client.get("/notes/stats", headers=marta).json() == {"total": 0, "done": 0, "open": 0}


def test_stats_after_delete(client, olena) -> None:
    client.delete("/notes/3", headers=olena)                  # 3 — єдина виконана
    assert client.get("/notes/stats", headers=olena).json() == {"total": 2, "done": 0, "open": 2}
