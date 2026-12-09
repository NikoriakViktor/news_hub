"""Ліміти тіла запиту (FastAPI 0.164+) і форм (0.165+): max_body_size і form_limits.

Задача: API приймає маленький JSON, але один роутер приймає завантаження файлів. Без ліміту
сервер прочитає в пам'ять будь-яке тіло, а Pydantic перевірить його лише після цього.

Запуск:  python body_limits_demo.py
"""
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, FastAPI, File, Form, Request
from fastapi.testclient import TestClient

KiB = 1024

app = FastAPI(max_body_size=1 * KiB)                   # 1) ліміт застосунку: 1 КіБ на все тіло
uploads = APIRouter(prefix="/uploads", max_body_size=100 * KiB)   # 2) роутер завантажень — більший


@app.post("/items")
def create_item(item: dict[str, str]) -> dict[str, int]:
    return {"fields": len(item)}


@uploads.post("/")
def upload(file: Annotated[bytes, File()]) -> dict[str, int]:
    return {"size": len(file)}


@uploads.post("/small", max_body_size=10 * KiB)     # 3) ендпоінт може задати свій ліміт
def upload_small(file: Annotated[bytes, File()]) -> dict[str, int]:
    return {"size": len(file)}


@app.post("/notes", max_body_size=100 * KiB, form_limits={"max_fields": 3, "max_part_size": 2 * KiB})
def create_note(title: Annotated[str, Form()], text: Annotated[str, Form()]) -> dict[str, int]:
    return {"title": len(title), "text": len(text)}


app.include_router(uploads)


def show(label: str, response: object) -> None:
    status, text = response.status_code, response.text  # type: ignore[attr-defined]
    print(f"  {label:<52} → {status} {text[:70]}")


with TestClient(app) as c:
    print("Ліміт застосунку (1 КіБ) — POST /items:")
    show("JSON на 100 байтів", c.post("/items", json={"title": "x" * 80}))
    show("JSON на 2 КіБ", c.post("/items", json={"title": "x" * 2 * KiB}))

    def chunks() -> Iterator[bytes]:                     # тіло шматками, без Content-Length
        yield b'{"title": "'
        for _ in range(4):
            yield b"y" * 512
        yield b'"}'

    show("2 КіБ шматками, без Content-Length", c.post("/items", content=chunks(),
                                                       headers={"Content-Type": "application/json"}))
    show("невалідний JSON на 2 КіБ (Pydantic до нього не дійде)", c.post("/items", content=b"{" * 2 * KiB,
                                                                           headers={"Content-Type": "application/json"}))

    print("\nРоутер (100 КіБ) і ендпоінт (10 КіБ) — успадкування:")
    show("POST /uploads/      файл 50 КіБ", c.post("/uploads/", files={"file": b"z" * 50 * KiB}))
    show("POST /uploads/small файл 50 КіБ", c.post("/uploads/small", files={"file": b"z" * 50 * KiB}))
    show("POST /uploads/small файл 5 КіБ", c.post("/uploads/small", files={"file": b"z" * 5 * KiB}))

    print("\nform_limits (max_fields=3, max_part_size=2 КіБ) — POST /notes:")
    show("2 поля", c.post("/notes", data={"title": "t", "text": "x"}))
    show("5 полів", c.post("/notes", data={"title": "t", "text": "x", "a": "1", "b": "2", "c": "3"}))
    show("поле text на 3 КіБ", c.post("/notes", data={"title": "t", "text": "x" * 3 * KiB}))


print("\nMiddleware, що читає тіло, читає його ДО вибору маршруту — для нього діє ліміт застосунку:")
app2 = FastAPI(max_body_size=1 * KiB)
big = APIRouter(max_body_size=100 * KiB)


@big.post("/upload")
def upload2(file: Annotated[bytes, File()]) -> dict[str, int]:
    return {"size": len(file)}


app2.include_router(big)


@app2.middleware("http")
async def read_body(request: Request, call_next):  # type: ignore[no-untyped-def]
    await request.body()                                 # наприклад, middleware, що логує або підписує тіло
    return await call_next(request)


with TestClient(app2) as c:
    show("POST /upload файл 50 КіБ (роутер дозволяє 100 КіБ)", c.post("/upload", files={"file": b"z" * 50 * KiB}))
