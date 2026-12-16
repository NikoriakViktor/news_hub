"""Параметри шляху і рядка запиту — від найпростішого до складнішого.

Запуск: python path_query_demo.py   (FastAPI >= 0.166; без сервера — через TestClient)
Розбір — «Частина III. Параметри шляху і запиту» у книзі.
"""
from typing import Annotated, Literal

from fastapi import FastAPI, Path, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

app = FastAPI(title="Бібліотека")

BOOKS = [
    {"id": 1, "title": "Dune", "year": 1965, "lang": "en"},
    {"id": 2, "title": "Solaris", "year": 1961, "lang": "pl"},
    {"id": 3, "title": "Тигролови", "year": 1944, "lang": "uk"},
]


# 1. Параметр шляху: частина самої адреси
@app.get("/books/{book_id}")
def get_book(book_id: int) -> dict:
    return {"book_id": book_id, "type": type(book_id).__name__}


# 2. Параметр шляху з обмеженням
@app.get("/v2/books/{book_id}")
def get_book_v2(book_id: Annotated[int, Path(ge=1, description="номер книги, від 1")]) -> dict:
    return {"book_id": book_id}


# 3. Параметри рядка запиту: усе після ?
@app.get("/books")
def list_books(skip: int = 0, limit: int = 10) -> list[dict]:
    return BOOKS[skip: skip + limit]


# 4. Обов'язковий, необов'язковий, булевий
@app.get("/search")
def search(q: str, lang: str | None = None, exact: bool = False) -> dict:
    return {"q": q, "lang": lang, "exact": exact}


# 5. Правила для рядка запиту: Annotated + Query
@app.get("/v2/books")
def list_books_v2(
    q: Annotated[str | None, Query(min_length=2, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    lang: Literal["uk", "en", "pl"] | None = None,
) -> list[dict]:
    found = [b for b in BOOKS if (not q or q.lower() in b["title"].lower()) and (not lang or b["lang"] == lang)]
    return found[:limit]


# 6. Список у рядку запиту: ?tag=a&tag=b
@app.get("/tags")
def tags(tag: Annotated[list[str], Query()] = []) -> dict:  # noqa: B006 — FastAPI копіює значення за замовчуванням
    return {"tag": tag}


# 7. Порядок маршрутів
@app.get("/users/{user_id}")
def get_user(user_id: int) -> dict:
    return {"user_id": user_id}


@app.get("/users/me")                      # оголошено ПІСЛЯ — сюди запит не дійде
def me() -> dict:
    return {"user": "я"}


@app.get("/members/me")                    # конкретний шлях — першим
def member_me() -> dict:
    return {"member": "я"}


@app.get("/members/{member_id}")
def get_member(member_id: int) -> dict:
    return {"member_id": member_id}


# 8. Багато параметрів — одна модель
class BookFilter(BaseModel):
    model_config = {"extra": "forbid"}     # невідомий параметр → 422, а не мовчання

    q: str | None = Field(default=None, min_length=2)
    year_from: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=100)


@app.get("/v3/books")
def list_books_v3(f: Annotated[BookFilter, Query()]) -> dict:
    return f.model_dump()


def show(client: TestClient, url: str) -> None:
    r = client.get(url)
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    print(f"   GET {url:34} → {r.status_code} {body}")


if __name__ == "__main__":
    c = TestClient(app)
    print("1. параметр шляху")
    for u in ("/books/7", "/books/abc"):
        show(c, u)
    print("2. параметр шляху з Path(ge=1)")
    for u in ("/v2/books/0", "/v2/books/2"):
        show(c, u)
    print("3. рядок запиту зі значеннями за замовчуванням")
    for u in ("/books", "/books?skip=1&limit=1", "/books?limit=abc", "/books?limti=1"):
        show(c, u)
    print("4. обов'язковий, необов'язковий, булевий")
    for u in ("/search?q=dune", "/search", "/search?q=dune&lang=en&exact=yes", "/search?q=dune&exact=maybe"):
        show(c, u)
    print("5. Annotated + Query: правила")
    for u in ("/v2/books?q=s", "/v2/books?limit=500", "/v2/books?lang=de", "/v2/books?q=sol&lang=pl"):
        show(c, u)
    print("6. список")
    for u in ("/tags?tag=sf&tag=classic", "/tags"):
        show(c, u)
    print("7. порядок маршрутів")
    for u in ("/users/me", "/members/me", "/members/5"):
        show(c, u)
    print("8. модель для рядка запиту")
    for u in ("/v3/books?q=sol&year_from=1950", "/v3/books?limti=5"):
        show(c, u)
    print("9. як FastAPI описав параметри в OpenAPI")
    for p in app.openapi()["paths"]["/v2/books"]["get"]["parameters"]:
        print(f"   {p['name']:6} in={p['in']:5} required={p['required']!s:5} schema={p['schema']}")
