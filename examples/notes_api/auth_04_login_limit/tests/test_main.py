"""Тести кроку 2 auth: вхід, токен, CurrentUser; нотатки лише з токеном.

Запуск (з папки цього кроку):
    pytest -q
"""
import base64
import json
from datetime import UTC, datetime, timedelta

import jwt
from fastapi.testclient import TestClient

from conftest import PASSWORD, login
from notes_app.main import app
from notes_app.security import ALGORITHM, SECRET_KEY


def test_notes_need_token(db_path) -> None:
    with TestClient(app) as c:
        r = c.get("/notes")
        assert r.status_code == 401
        assert r.headers["WWW-Authenticate"] == "Bearer"
        assert r.json() == {"detail": "Not authenticated"}                 # це сказав OAuth2PasswordBearer


def test_login_and_crud(db_path) -> None:
    with TestClient(app) as c:
        token = login(c)
        assert token.count(".") == 2                                       # header.payload.signature
        assert c.get("/users/me").json() == {"id": 1, "username": "olena"}
        assert len(c.get("/notes").json()) == 3
        assert c.post("/notes", json={"title": "З токеном"}).status_code == 201


def test_wrong_password_and_unknown_user_look_the_same(db_path) -> None:
    with TestClient(app) as c:
        wrong = c.post("/token", data={"username": "olena", "password": "sup3r-secret!"})
        nobody = c.post("/token", data={"username": "nobody", "password": PASSWORD})
        assert wrong.status_code == nobody.status_code == 401
        assert wrong.json() == nobody.json() == {"detail": "Невірне ім'я або пароль"}


def test_login_is_form_not_json(db_path) -> None:
    with TestClient(app) as c:
        r = c.post("/token", json={"username": "olena", "password": PASSWORD})
        assert r.status_code == 422
        assert {e["loc"][-1] for e in r.json()["detail"]} == {"username", "password"}


def test_payload_is_readable_but_not_editable(db_path) -> None:
    with TestClient(app) as c:
        token = login(c)
        header, payload, signature = token.split(".")
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        assert claims["sub"] == "olena"                                    # прочитати може будь-хто
        forged = base64.urlsafe_b64encode(json.dumps({**claims, "sub": "taras"}).encode()).rstrip(b"=").decode()
        c.headers["Authorization"] = f"Bearer {header}.{forged}.{signature}"
        assert c.get("/users/me").status_code == 401                       # підпис не збігся


def test_expired_and_foreign_key_tokens(db_path) -> None:
    past = datetime.now(UTC) - timedelta(minutes=1)
    expired = jwt.encode({"sub": "olena", "exp": past}, SECRET_KEY, algorithm=ALGORITHM)
    foreign = jwt.encode({"sub": "olena", "exp": past + timedelta(hours=1)}, "зовсім інший ключ підпису, теж довгий", algorithm=ALGORITHM)
    with TestClient(app) as c:
        for token in (expired, foreign, "abc"):
            r = c.get("/users/me", headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 401
            assert r.json() == {"detail": "Потрібен дійсний токен: POST /token"}


def test_register_then_login(db_path) -> None:
    with TestClient(app) as c:
        assert c.post("/users", json={"username": "marta", "password": "marta-pass-1"}).status_code == 201
        login(c, "marta", "marta-pass-1")
        assert c.get("/users/me").json()["username"] == "marta"


def test_password_hidden_in_log() -> None:
    from notes_app.request_log import _short_body

    assert _short_body(b"grant_type=password&username=olena&password=Sup3r-secret!") == \
        "grant_type=password&username=olena&password=***"


def test_authorize_button_in_docs() -> None:
    schema = app.openapi()
    assert schema["components"]["securitySchemes"]["OAuth2PasswordBearer"]["flows"]["password"]["tokenUrl"] == "token"


# ── Крок 3 auth: власник ───────────────────────────────────────────────────────

def test_each_user_sees_only_own_notes(db_path) -> None:
    with TestClient(app) as c:
        login(c, "olena")
        assert [n["id"] for n in c.get("/notes").json()] == [1, 2, 3]
        login(c, "taras")
        assert [n["title"] for n in c.get("/notes").json()] == ["Купити корм коту"]


def test_foreign_note_is_404_not_403(db_path) -> None:
    with TestClient(app) as c:
        login(c, "taras")
        for response in (c.get("/notes/1"), c.patch("/notes/1", json={"done": True}), c.delete("/notes/1")):
            assert response.status_code == 404
            assert response.json() == {"detail": "Нотатку 1 не знайдено"}       # як для неіснуючої
        login(c, "olena")
        assert c.get("/notes/1").json()["done"] is False                       # нотатка Олени ціла


def test_owner_comes_from_token_not_body(db_path) -> None:
    import sqlite3

    with TestClient(app) as c:
        login(c, "taras")
        created = c.post("/notes", json={"title": "Моя", "owner_id": 1}).json()  # owner_id у тілі ігнорується
    owner = sqlite3.connect(db_path).execute("SELECT owner_id FROM notes WHERE id = ?", (created["id"],)).fetchone()
    assert owner == (2,)


def test_cache_does_not_mix_users(db_path) -> None:
    with TestClient(app) as c:
        login(c, "olena")
        assert len(c.get("/notes").json()) == 3                                 # кеш Олени: notes:1:list:...
        login(c, "taras")
        assert len(c.get("/notes").json()) == 1                                 # кеш Тараса — інший ключ
        c.post("/notes", json={"title": "Ще одна"})                             # INCR notes:2:version
        login(c, "olena")
        assert len(c.get("/notes").json()) == 3                                 # кеш Олени не скинуто й не зіпсовано


# ── Крок 4 auth: ліміт спроб входу ────────────────────────────────────────────

def test_login_attempts_limited(frozen_clock, db_path) -> None:
    with TestClient(app) as c:
        statuses = [c.post("/token", data={"username": "olena", "password": f"guess-{i}"}).status_code
                    for i in range(6)]
        assert statuses == [401, 401, 401, 401, 401, 429]
        blocked = c.post("/token", data={"username": "olena", "password": PASSWORD})   # навіть правильний
        assert blocked.status_code == 429
        assert 0 < int(blocked.headers["Retry-After"]) <= 60
        assert blocked.json()["detail"].startswith("Забагато спроб входу: не більше 5 за 60 с.")


def test_login_limit_separate_from_writes(db_path) -> None:
    with TestClient(app) as c:
        login(c)                                                  # 1 спроба входу
        assert [c.post("/notes", json={"title": f"№{i}"}).status_code for i in range(5)] == [201] * 5
        assert c.post("/notes", json={"title": "№6"}).status_code == 429          # ліміт змін
        assert c.post("/token", data={"username": "olena", "password": PASSWORD}).status_code == 200
