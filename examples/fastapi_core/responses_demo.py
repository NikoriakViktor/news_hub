"""Відповідь: модель відповіді, код статусу, HTTPException, свій обробник помилок.

Запуск: python responses_demo.py
Розбір — «Частина III. Відповідь і помилки» у книзі.
"""
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

app = FastAPI()


class BookIn(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    year: int = Field(ge=1450, le=2100)


class BookOut(BaseModel):
    id: int
    title: str
    year: int


class BookInternal(BookOut):
    isbn_internal: str           # службове поле: клієнту його бачити не треба


BOOKS: dict[int, BookInternal] = {1: BookInternal(id=1, title="Dune", year=1965, isbn_internal="X-1")}


# 1. Без моделі відповіді: віддається все, що повернула функція
@app.get("/raw/books/{book_id}")
def get_raw(book_id: int) -> dict:
    return BOOKS[book_id].model_dump()


# 2. Тип результату = форма відповіді: зайве відфільтровано
@app.get("/books/{book_id}", response_model=BookOut)
def get_book(book_id: int) -> BookInternal:
    if book_id not in BOOKS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"книги {book_id} немає")
    return BOOKS[book_id]


# 3. Створення: 201 і заголовок Location
@app.post("/books", status_code=status.HTTP_201_CREATED, response_model=BookOut)
def create_book(book: BookIn, response: Response) -> BookInternal:
    book_id = max(BOOKS) + 1
    BOOKS[book_id] = BookInternal(id=book_id, isbn_internal=f"X-{book_id}", **book.model_dump())
    response.headers["Location"] = f"/books/{book_id}"
    return BOOKS[book_id]


# 4. Видалення: 204 без тіла
@app.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_book(book_id: int) -> None:
    if BOOKS.pop(book_id, None) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"книги {book_id} немає")


# 5. Помилка «як усі»: return замість raise
@app.get("/wrong/books/{book_id}")
def get_wrong(book_id: int) -> dict:
    if book_id not in BOOKS:
        return {"error": "not found"}            # клієнт отримає 200!
    return BOOKS[book_id].model_dump()


# 6. Функція повернула не те, що обіцяла
@app.get("/broken/books/{book_id}", response_model=BookOut)
def get_broken(book_id: int) -> dict:
    return {"id": book_id, "title": "Без року"}  # year забули


# 7. Своя помилка предметної області + обробник
class BookOnLoan(Exception):
    def __init__(self, book_id: int, until: str) -> None:
        self.book_id, self.until = book_id, until


@app.exception_handler(BookOnLoan)
async def on_loan_handler(request: Request, exc: BookOnLoan) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT,
                        content={"detail": f"книга {exc.book_id} на руках до {exc.until}"},
                        headers={"Retry-After": "86400"})


def lend(book_id: int) -> None:                  # «глибоко в коді»: про HTTP не знає
    raise BookOnLoan(book_id, until="2026-12-20")


@app.post("/books/{book_id}/loan")
def loan(book_id: int) -> dict:
    lend(book_id)
    return {"ok": True}


def show(label: str, r) -> None:
    extra = f" Location={r.headers['location']}" if "location" in r.headers else ""
    extra += f" Retry-After={r.headers['retry-after']}" if "retry-after" in r.headers else ""
    body = r.text if not r.content or r.headers.get("content-type") != "application/json" else r.json()
    print(f"   {label:34} → {r.status_code} {body!r}{extra}")


if __name__ == "__main__":
    c = TestClient(app, raise_server_exceptions=False)
    print("1–2. модель відповіді")
    show("GET /raw/books/1", c.get("/raw/books/1"))
    show("GET /books/1", c.get("/books/1"))
    show("GET /books/7", c.get("/books/7"))
    print("3–4. коди успіху")
    show("POST /books", c.post("/books", json={"title": "Solaris", "year": 1961}))
    show("DELETE /books/2", c.delete("/books/2"))
    show("DELETE /books/2 (вдруге)", c.delete("/books/2"))
    print("5. помилка через return")
    show("GET /wrong/books/7", c.get("/wrong/books/7"))
    print("6. функція повернула не ту форму")
    show("GET /broken/books/1", c.get("/broken/books/1"))
    print("7. своя помилка + exception_handler")
    show("POST /books/1/loan", c.post("/books/1/loan"))
    print("8. що бачить OpenAPI")
    op = app.openapi()["paths"]["/books"]["post"]["responses"]
    print("   POST /books responses:", sorted(op))
    print("   схема 201:", op["201"]["content"]["application/json"]["schema"])
