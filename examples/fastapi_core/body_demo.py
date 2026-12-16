"""Тіло запиту: від ручного json.loads до Pydantic-моделі в ендпоінті.

Запуск: python body_demo.py
Розбір — «Частина III. Тіло запиту і валідація» у книзі.
"""
import json
from typing import Annotated

from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError, field_validator

BODIES = ['{"title": "Solaris", "year": 1961}', '{"title": "", "year": 3000}', "not json",
          '{"title": "Solaris", "year": "1961"}']


# --- 1. Простий Python: усе руками ---------------------------------------------------------
def create_book_plain(raw_body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(raw_body)                                   # байти → словник
    except json.JSONDecodeError:
        return 400, {"error": "тіло не JSON"}
    title = data.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 100:     # правила title
        return 400, {"error": "title: рядок 1–100 символів"}
    year = data.get("year")
    if not isinstance(year, int) or not 1450 <= year <= 2100:        # правила year
        return 400, {"error": "year: число 1450–2100"}
    return 201, {"title": title, "year": year}


# --- 2. Pydantic без FastAPI ---------------------------------------------------------------
class BookIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=1450, le=2100)


# --- 3. FastAPI: модель у параметрі = тіло запиту -------------------------------------------
app = FastAPI()


@app.post("/books", status_code=201)
def create_book(book: BookIn) -> BookIn:
    return book


# --- 4. Вкладені моделі й списки -----------------------------------------------------------
class Author(BaseModel):
    name: str = Field(min_length=1)
    born: int | None = None


class BookFull(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    authors: list[Author] = Field(min_length=1)
    tags: set[str] = set()


@app.post("/v2/books", status_code=201)
def create_book_v2(book: BookFull) -> BookFull:
    return book


# --- 5. Шлях + рядок запиту + тіло в одному ендпоінті ---------------------------------------
@app.put("/shelves/{shelf_id}/books")
def put_on_shelf(shelf_id: int, book: BookIn, notify: Annotated[bool, Query()] = False) -> dict:
    return {"shelf_id": shelf_id, "notify": notify, "book": book.model_dump()}


# --- 6. Часткове оновлення: PATCH і exclude_unset --------------------------------------------
class BookPatch(BaseModel):
    model_config = {"extra": "forbid"}
    title: str | None = Field(default=None, min_length=1, max_length=100)
    year: int | None = Field(default=None, ge=1450, le=2100)


STORED = {"title": "Dune", "year": 1965}


@app.patch("/books/1")
def patch_book(patch: BookPatch) -> dict:
    changes = patch.model_dump(exclude_unset=True)   # лише поля, які клієнт справді надіслав
    STORED.update(changes)
    return {"changes": changes, "stored": STORED}


class BookPatchSafe(BookPatch):
    @field_validator("title", "year")
    @classmethod
    def not_null(cls, value: object) -> object:
        """Валідатор не бачить значення за замовчуванням: пропущене поле проходить, явний null — ні."""
        if value is None:
            raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
        return value


@app.patch("/v2/books/1")
def patch_book_safe(patch: BookPatchSafe) -> dict:
    return {"changes": patch.model_dump(exclude_unset=True)}


def short(r) -> str:
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    return f"{r.status_code} {body}"


if __name__ == "__main__":
    print("1. простий Python")
    for b in BODIES:
        print(f"   {b:38} -> {create_book_plain(b.encode())}")
    print("2. Pydantic без FastAPI: BookIn.model_validate_json")
    for b in BODIES:
        try:
            print(f"   {b:38} -> {BookIn.model_validate_json(b)!r}")
        except ValidationError as e:
            print(f"   {b:38} -> {e.error_count()} помилки: {[(err['loc'], err['msg']) for err in e.errors()]}")
    c = TestClient(app)
    print("3. FastAPI: POST /books")
    for b in BODIES:
        r = c.post("/books", content=b, headers={"content-type": "application/json"})
        print(f"   {b:38} -> {short(r)}")
    r = c.post("/books", json={"title": "Dune", "year": 1965, "price": 10})
    print(f"   {'зайве поле price':38} -> {short(r)}")
    print("4. вкладені моделі")
    r = c.post("/v2/books", json={"title": "Good Omens", "authors": [{"name": "Pratchett"}, {"name": "Gaiman", "born": 1960}],
                                  "tags": ["fantasy", "fantasy", "humor"]})
    print(f"   два автори, тег двічі -> {short(r)}")
    r = c.post("/v2/books", json={"title": "X", "authors": [{"name": ""}]})
    print(f"   порожнє ім'я автора   -> {short(r)}")
    r = c.post("/v2/books", json={"title": "X", "authors": []})
    print(f"   без авторів           -> {short(r)}")
    print("5. шлях + запит + тіло")
    r = c.put("/shelves/3/books?notify=true", json={"title": "Solaris", "year": 1961})
    print(f"   PUT /shelves/3/books?notify=true -> {short(r)}")
    r = c.put("/shelves/x/books", json={"title": "", "year": 1961})
    print(f"   PUT /shelves/x/books (дві помилки) -> {short(r)}")
    print("6. PATCH: лише надіслані поля")
    print(f"   {{'year': 1966}}        -> {short(c.patch('/books/1', json={'year': 1966}))}")
    print(f"   {{'title': None}}       -> {short(c.patch('/books/1', json={'title': None}))}")
    print(f"   {{'tittle': 'X'}}       -> {short(c.patch('/books/1', json={'tittle': 'X'}))}")
    print("   BookPatchSafe з валідатором not_null:")
    print(f"   {{'title': None}}       -> {short(c.patch('/v2/books/1', json={'title': None}))}")
    print(f"   {{'year': 1966}}        -> {short(c.patch('/v2/books/1', json={'year': 1966}))}")
    print("7. схема тіла в OpenAPI")
    print("  ", json.dumps(app.openapi()["components"]["schemas"]["BookIn"], ensure_ascii=False))
