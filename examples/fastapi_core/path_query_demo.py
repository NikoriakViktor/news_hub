"""Параметри шляху і рядка запиту — від найпростішого до складнішого, на нотатках.

Запуск: python path_query_demo.py   (FastAPI >= 0.166; без сервера — через TestClient)
Розбір — «Частина II. Параметри шляху і запиту» у книзі.
"""
from typing import Annotated, Literal

from fastapi import FastAPI, Path, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

app = FastAPI(title="Нотатки")

NOTES = [
    {"id": 1, "title": "Купити молоко", "done": False},
    {"id": 2, "title": "Вивчити FastAPI", "done": False},
    {"id": 3, "title": "Подзвонити мамі", "done": True},
]


# 1. Параметр шляху: частина самої адреси
@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    return {"note_id": note_id, "type": type(note_id).__name__}


# 2. Параметр шляху з обмеженням
@app.get("/v2/notes/{note_id}")
def get_note_v2(note_id: Annotated[int, Path(ge=1, description="номер нотатки, від 1")]) -> dict:
    return {"note_id": note_id}


# 3. Параметри рядка запиту: усе після ?
@app.get("/notes")
def list_notes(skip: int = 0, limit: int = 10) -> list[dict]:
    return NOTES[skip: skip + limit]


# 4. Обов'язковий, необов'язковий, булевий
@app.get("/search")
def search(q: str, done: bool | None = None, exact: bool = False) -> dict:
    return {"q": q, "done": done, "exact": exact}


# 5. Правила для рядка запиту: Annotated + Query
@app.get("/v2/notes")
def list_notes_v2(
    search: Annotated[str | None, Query(min_length=2, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    sort: Literal["id", "title"] = "id",
) -> list[dict]:
    found = [n for n in NOTES if not search or search.lower() in n["title"].lower()]
    return sorted(found, key=lambda n: n[sort])[:limit]


# 6. Список у рядку запиту: ?note_id=1&note_id=3
@app.get("/pick")
def pick_notes(note_id: Annotated[list[int], Query()] = []) -> dict:  # noqa: B006 — FastAPI копіює значення за замовчуванням
    return {"note_id": note_id, "titles": [n["title"] for n in NOTES if n["id"] in note_id]}


# 7. Порядок маршрутів
@app.get("/notes/stats")                   # оголошено ПІСЛЯ /notes/{note_id} — сюди запит не дійде
def notes_stats() -> dict:
    return {"total": len(NOTES), "done": sum(n["done"] for n in NOTES)}


fixed = FastAPI()                          # той самий API, маршрути в правильному порядку


@fixed.get("/notes/stats")                 # конкретний шлях — першим
def notes_stats_fixed() -> dict:
    return {"total": len(NOTES), "done": sum(n["done"] for n in NOTES)}


@fixed.get("/notes/{note_id}")
def get_note_fixed(note_id: int) -> dict:
    return {"note_id": note_id}


# 8. Багато параметрів — одна модель
class NoteFilter(BaseModel):
    model_config = {"extra": "forbid"}     # невідомий параметр → 422, а не мовчання

    search: str | None = Field(default=None, min_length=2)
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=100)


@app.get("/v3/notes")
def list_notes_v3(f: Annotated[NoteFilter, Query()]) -> dict:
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
    for u in ("/notes/2", "/notes/abc"):
        show(c, u)
    print("2. параметр шляху з Path(ge=1)")
    for u in ("/v2/notes/0", "/v2/notes/2"):
        show(c, u)
    print("3. рядок запиту зі значеннями за замовчуванням")
    for u in ("/notes", "/notes?skip=1&limit=1", "/notes?limit=abc", "/notes?limti=1"):
        show(c, u)
    print("4. обов'язковий, необов'язковий, булевий")
    for u in ("/search?q=молоко", "/search", "/search?q=молоко&done=false&exact=yes", "/search?q=молоко&exact=maybe"):
        show(c, u)
    print("5. Annotated + Query: правила")
    for u in ("/v2/notes?search=м", "/v2/notes?limit=500", "/v2/notes?sort=color", "/v2/notes?search=ити&sort=title"):
        show(c, u)
    print("6. список")
    for u in ("/pick?note_id=1&note_id=3", "/pick"):
        show(c, u)
    print("7. порядок маршрутів")
    show(c, "/notes/stats")
    print("   той самий API, конкретний шлях першим:")
    for u in ("/notes/stats", "/notes/2"):
        show(TestClient(fixed), u)
    print("8. модель для рядка запиту")
    for u in ("/v3/notes?search=мол&skip=1", "/v3/notes?limti=5"):
        show(c, u)
    print("9. як FastAPI описав параметри в OpenAPI")
    for p in app.openapi()["paths"]["/v2/notes"]["get"]["parameters"]:
        print(f"   {p['name']:6} in={p['in']:5} required={p['required']!s:5} schema={p['schema']}")
