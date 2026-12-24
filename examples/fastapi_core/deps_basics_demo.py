"""Залежності: від однієї спільної функції до дерева залежностей.

Запуск: python deps_basics_demo.py
Розбір — «Частина II. Залежності: `Depends`» у книзі.
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

app = FastAPI()
LOG: list[str] = []


# 1. Найпростіша залежність: спільні параметри двох ендпоінтів
def common_parameters(search: str | None = None, skip: int = 0, limit: int = 10) -> dict:
    LOG.append("common_parameters")
    return {"search": search, "skip": skip, "limit": limit}


CommonsDep = Annotated[dict, Depends(common_parameters)]


@app.get("/notes")
def list_notes(commons: CommonsDep) -> dict:
    return {"notes": commons}


@app.get("/done")
def list_done(commons: CommonsDep) -> dict:
    return {"done": commons}


# 2. Клас як залежність
class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10) -> None:
        self.skip, self.limit = skip, limit


@app.get("/v2/notes")
def list_notes_v2(page: Annotated[Pagination, Depends()]) -> dict:  # Depends() = Depends(Pagination)
    return {"skip": page.skip, "limit": page.limit}


# 3. Залежність, що сама має залежність; кеш у межах запиту
def get_token(x_token: Annotated[str, Header()]) -> str:
    LOG.append("get_token")
    return x_token


def get_current_user(token: Annotated[str, Depends(get_token)]) -> str:
    LOG.append("get_current_user")
    if token != "secret":
        raise HTTPException(401, "невірний токен")
    return "olena"


UserDep = Annotated[str, Depends(get_current_user)]


@app.get("/me")
def me(user: UserDep, token: Annotated[str, Depends(get_token)]) -> dict:
    LOG.append("ендпоінт /me")
    return {"user": user, "token_len": len(token)}


# 4. Залежність без значення: лише перевірка
@app.delete("/notes/{note_id}", dependencies=[Depends(get_current_user)])
def delete_note(note_id: int) -> dict:
    LOG.append("ендпоінт delete")
    return {"deleted": note_id}


# 5. Залежність з yield: відкрити → віддати → прибрати
def get_db() -> Iterator[str]:
    LOG.append("відкрили з'єднання")
    try:
        yield "db-1"
    finally:
        LOG.append("закрили з'єднання")


@app.get("/count")
def count(db: Annotated[str, Depends(get_db)]) -> dict:
    LOG.append(f"ендпоінт працює з {db}")
    return {"db": db, "count": 3}


def run(c: TestClient, label: str, method: str, url: str, **kw) -> None:
    LOG.clear()
    r = c.request(method, url, **kw)
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    print(f"   {label:30} → {r.status_code} {body}")
    print(f"   {'':30}   журнал: {LOG}")


if __name__ == "__main__":
    c = TestClient(app)
    print("1. спільні параметри")
    run(c, "GET /notes?search=мол&limit=5", "GET", "/notes?search=мол&limit=5")
    run(c, "GET /done", "GET", "/done")
    run(c, "GET /done?limit=abc", "GET", "/done?limit=abc")
    print("   OpenAPI: параметри /notes і /done")
    for path in ("/notes", "/done"):
        params = [(p["name"], p["in"]) for p in app.openapi()["paths"][path]["get"]["parameters"]]
        print(f"   {path:6} {params}")
    print("2. клас як залежність")
    run(c, "GET /v2/notes?skip=20", "GET", "/v2/notes?skip=20")
    print("3. дерево залежностей")
    run(c, "GET /me (X-Token: secret)", "GET", "/me", headers={"X-Token": "secret"})
    run(c, "GET /me (X-Token: wrong)", "GET", "/me", headers={"X-Token": "wrong"})
    run(c, "GET /me (без заголовка)", "GET", "/me")
    print("4. dependencies=[...]")
    run(c, "DELETE /notes/3 (secret)", "DELETE", "/notes/3", headers={"X-Token": "secret"})
    print("5. yield")
    run(c, "GET /count", "GET", "/count")
    print("6. підміна в тесті")
    app.dependency_overrides[get_current_user] = lambda: "тестовий користувач"
    run(c, "GET /me (без перевірки токена)", "GET", "/me", headers={"X-Token": "anything"})
    app.dependency_overrides.clear()
