"""JWT чи REST API: один ресурс /notes і три способи довести, хто прийшов.

python jwt_vs_rest_demo.py
"""
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.testclient import TestClient

DEMO_KEY = "demo-key-for-this-example-only-32+bytes"
NOTES = {"olena": ["Купити молоко"], "taras": ["Вивчити FastAPI"]}
sessions: dict[str, str] = {}                               # sid → користувач
api_keys = {"key-backup-script": "olena"}                   # ключ → користувач
lookups = 0                                                 # скільки разів ходили у сховище


def find(storage: dict[str, str], key: str | None) -> str | None:
    global lookups
    lookups += 1
    return storage.get(key or "")


def current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> str:
    user = None
    if authorization and authorization.startswith("Bearer "):
        try:
            user = jwt.decode(authorization.removeprefix("Bearer "), DEMO_KEY, algorithms=["HS256"],
                              options={"require": ["exp", "sub"]})["sub"]
        except jwt.InvalidTokenError:
            pass
    elif x_api_key:
        user = find(api_keys, x_api_key)
    else:
        user = find(sessions, request.cookies.get("sid"))
    if user is None:
        raise HTTPException(401, "увійдіть")
    return user


UserDep = Annotated[str, Depends(current_user)]
app = FastAPI()


@app.get("/notes")
def list_notes(user: UserDep) -> list[str]:                 # ресурс не знає, як саме людина ввійшла
    return NOTES[user]


@app.post("/session", status_code=204)
def create_session(response: Response) -> None:             # пароль тут пропущено: розділ не про нього
    sid = secrets.token_urlsafe(16)
    sessions[sid] = "olena"
    response.set_cookie("sid", sid, httponly=True, samesite="lax")


@app.delete("/session", status_code=204)
def delete_session(request: Request) -> None:
    sessions.pop(request.cookies.get("sid", ""), None)


def new_token(user: str) -> str:
    return jwt.encode({"sub": user, "exp": datetime.now(timezone.utc) + timedelta(minutes=15)}, DEMO_KEY, algorithm="HS256")


def show(name: str, response) -> None:
    print(f"   {name:<22} → {response.status_code} {response.json()}")


browser, phone = TestClient(app), TestClient(app)
bearer = {"Authorization": f"Bearer {new_token('olena')}"}

print("--- 1. REST без посвідчення")
show("GET /notes", phone.get("/notes"))

print("--- 2. той самий GET /notes, три посвідчення")
browser.post("/session")
show("cookie сесії", browser.get("/notes"))
show("JWT у заголовку", phone.get("/notes", headers=bearer))
show("API-ключ", phone.get("/notes", headers={"X-API-Key": "key-backup-script"}))

print("--- 3. скільки разів сервер ходив у сховище за 100 запитів")
for name, client, headers in (("cookie сесії", browser, {}), ("JWT у заголовку", phone, bearer)):
    lookups = 0
    for _ in range(100):
        client.get("/notes", headers=headers)
    print(f"   {name:<22} → {lookups}")

print("--- 4. Олена вийшла")
stolen = dict(browser.cookies)                              # зловмисник скопіював cookie до виходу
browser.delete("/session")
show("стара cookie", TestClient(app, cookies=stolen).get("/notes"))
show("старий JWT", phone.get("/notes", headers=bearer))
