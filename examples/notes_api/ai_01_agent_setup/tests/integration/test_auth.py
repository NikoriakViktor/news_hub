"""Вхід через HTTP: форма POST /token, заголовок Authorization, 401."""
import base64
import json

from conftest import PASSWORD


def test_notes_need_token(client) -> None:
    r = client.get("/notes")
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


def test_me(client, olena) -> None:
    assert client.get("/users/me", headers=olena).json() == {"id": 1, "username": "olena"}


def test_wrong_password_and_unknown_user_look_the_same(client) -> None:
    wrong = client.post("/token", data={"username": "olena", "password": "sup3r-secret!"})
    nobody = client.post("/token", data={"username": "nobody", "password": PASSWORD})
    assert wrong.status_code == nobody.status_code == 401
    assert wrong.json() == nobody.json()


def test_login_is_form_not_json(client) -> None:
    assert client.post("/token", json={"username": "olena", "password": PASSWORD}).status_code == 422


def test_forged_payload_is_401(client, olena) -> None:
    header, payload, signature = olena["Authorization"].removeprefix("Bearer ").split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    forged = base64.urlsafe_b64encode(json.dumps({**claims, "sub": "taras"}).encode()).rstrip(b"=").decode()
    assert client.get("/users/me", headers={"Authorization": f"Bearer {header}.{forged}.{signature}"}).status_code == 401


def test_register_then_login(client) -> None:
    assert client.post("/users", json={"username": "marta", "password": "marta-pass-1"}).json() == \
        {"id": 3, "username": "marta"}
    token = client.post("/token", data={"username": "marta", "password": "marta-pass-1"}).json()["access_token"]
    assert client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).json()["username"] == "marta"
