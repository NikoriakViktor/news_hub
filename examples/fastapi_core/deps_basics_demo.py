"""Залежності: від однієї спільної функції до дерева залежностей.

Запуск: python deps_basics_demo.py
Розбір — «Частина III. Залежності: основи» у книзі.
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient

app = FastAPI()
LOG: list[str] = []


# 1. Найпростіша залежність: спільні параметри двох ендпоінтів
def common_parameters(q: str | None = None, skip: int = 0, limit: int = 100) -> dict:
    LOG.append("common_parameters")
    return {"q": q, "skip": skip, "limit": limit}


CommonsDep = Annotated[dict, Depends(common_parameters)]


@app.get("/items")
def read_items(commons: CommonsDep) -> dict:
    return {"items": commons}


@app.get("/users")
def read_users(commons: CommonsDep) -> dict:
    return {"users": commons}


# 2. Клас як залежність
class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10) -> None:
        self.skip, self.limit = skip, limit


@app.get("/books")
def read_books(page: Annotated[Pagination, Depends()]) -> dict:     # Depends() = Depends(Pagination)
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
@app.delete("/books/{book_id}", dependencies=[Depends(get_current_user)])
def delete_book(book_id: int) -> dict:
    LOG.append("ендпоінт delete")
    return {"deleted": book_id}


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
    run(c, "GET /items?q=dune&limit=5", "GET", "/items?q=dune&limit=5")
    run(c, "GET /users", "GET", "/users")
    run(c, "GET /users?limit=abc", "GET", "/users?limit=abc")
    print("   OpenAPI: параметри /items і /users")
    for path in ("/items", "/users"):
        params = [(p["name"], p["in"]) for p in app.openapi()["paths"][path]["get"]["parameters"]]
        print(f"   {path:6} {params}")
    print("2. клас як залежність")
    run(c, "GET /books?skip=20", "GET", "/books?skip=20")
    print("3. дерево залежностей")
    run(c, "GET /me (X-Token: secret)", "GET", "/me", headers={"X-Token": "secret"})
    run(c, "GET /me (X-Token: wrong)", "GET", "/me", headers={"X-Token": "wrong"})
    run(c, "GET /me (без заголовка)", "GET", "/me")
    print("4. dependencies=[...]")
    run(c, "DELETE /books/3 (secret)", "DELETE", "/books/3", headers={"X-Token": "secret"})
    print("5. yield")
    run(c, "GET /count", "GET", "/count")
    print("6. підміна в тесті")
    app.dependency_overrides[get_current_user] = lambda: "тестовий користувач"
    run(c, "GET /me (без перевірки токена)", "GET", "/me", headers={"X-Token": "anything"})
    app.dependency_overrides.clear()
