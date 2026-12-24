"""Тіло запиту: від ручного json.loads до Pydantic-моделі в ендпоінті.

Запуск: python body_demo.py
Розбір — «Частина II. Тіло запиту і валідація» у книзі.
"""
import json
from typing import Annotated

from fastapi import FastAPI, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field, ValidationError, field_validator

BODIES = ['{"title": "Купити хліб", "done": false}', '{"title": "", "done": "maybe"}', "not json",
          '{"title": "Купити хліб", "done": "true"}']


# --- 1. Простий Python: усе руками ---------------------------------------------------------
def create_note_plain(raw_body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(raw_body)                                   # байти → словник
    except json.JSONDecodeError:
        return 400, {"error": "тіло не JSON"}
    title = data.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 100:     # правила title
        return 400, {"error": "title: рядок 1–100 символів"}
    done = data.get("done", False)
    if not isinstance(done, bool):                                    # правила done
        return 400, {"error": "done: true або false"}
    return 201, {"title": title, "done": done}


# --- 2. Pydantic без FastAPI ---------------------------------------------------------------
class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    done: bool = False


# --- 3. FastAPI: модель у параметрі = тіло запиту -------------------------------------------
app = FastAPI()


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> NoteCreate:
    return note


# --- 4. Вкладені моделі й списки -----------------------------------------------------------
class Item(BaseModel):
    text: str = Field(min_length=1)
    count: int | None = None


class NoteWithItems(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    items: list[Item] = Field(min_length=1)
    tags: set[str] = set()


@app.post("/v2/notes", status_code=201)
def create_note_v2(note: NoteWithItems) -> NoteWithItems:
    return note


# --- 5. Шлях + рядок запиту + тіло в одному ендпоінті ---------------------------------------
@app.put("/notes/{note_id}")
def replace_note(note_id: int, note: NoteCreate, notify: Annotated[bool, Query()] = False) -> dict:
    return {"note_id": note_id, "notify": notify, "note": note.model_dump()}


# --- 6. Часткове оновлення: PATCH і exclude_unset --------------------------------------------
class NoteUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    title: str | None = Field(default=None, min_length=1, max_length=100)
    done: bool | None = None


STORED = {"title": "Купити молоко", "done": False}


@app.patch("/notes/1")
def update_note(changes: NoteUpdate) -> dict:
    fields = changes.model_dump(exclude_unset=True)  # лише поля, які клієнт справді надіслав
    STORED.update(fields)
    return {"changes": fields, "stored": STORED}


class NoteUpdateSafe(NoteUpdate):
    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value: object) -> object:
        """Валідатор не бачить значення за замовчуванням: пропущене поле проходить, явний null — ні."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value


@app.patch("/v2/notes/1")
def update_note_safe(changes: NoteUpdateSafe) -> dict:
    return {"changes": changes.model_dump(exclude_unset=True)}


def short(r) -> str:
    body = r.json()
    if r.status_code == 422:
        body = [(e["loc"], e["msg"]) for e in body["detail"]]
    return f"{r.status_code} {body}"


if __name__ == "__main__":
    print("1. простий Python")
    for b in BODIES:
        print(f"   {b:40} -> {create_note_plain(b.encode())}")
    print("2. Pydantic без FastAPI: NoteCreate.model_validate_json")
    for b in BODIES:
        try:
            print(f"   {b:40} -> {NoteCreate.model_validate_json(b)!r}")
        except ValidationError as e:
            print(f"   {b:40} -> {e.error_count()} помилки: {[(err['loc'], err['msg']) for err in e.errors()]}")
    c = TestClient(app)
    print("3. FastAPI: POST /notes")
    for b in BODIES:
        r = c.post("/notes", content=b.encode(), headers={"content-type": "application/json"})
        print(f"   {b:40} -> {short(r)}")
    r = c.post("/notes", json={"title": "Купити хліб", "color": "yellow"})
    print(f"   {'зайве поле color':40} -> {short(r)}")
    print("4. вкладені моделі")
    r = c.post("/v2/notes", json={"title": "На базар", "items": [{"text": "молоко"}, {"text": "яйця", "count": 10}],
                                  "tags": ["дім", "дім", "покупки"]})
    print(f"   два пункти, мітка двічі -> {short(r)}")
    r = c.post("/v2/notes", json={"title": "На базар", "items": [{"text": ""}]})
    print(f"   порожній текст пункту   -> {short(r)}")
    r = c.post("/v2/notes", json={"title": "На базар", "items": []})
    print(f"   без пунктів             -> {short(r)}")
    print("5. шлях + запит + тіло")
    r = c.put("/notes/3?notify=true", json={"title": "Подзвонити мамі ввечері", "done": False})
    print(f"   PUT /notes/3?notify=true -> {short(r)}")
    r = c.put("/notes/x", json={"title": "", "done": False})
    print(f"   PUT /notes/x (дві помилки) -> {short(r)}")
    print("6. PATCH: лише надіслані поля")
    print(f"   {{'done': True}}        -> {short(c.patch('/notes/1', json={'done': True}))}")
    print(f"   {{'title': None}}       -> {short(c.patch('/notes/1', json={'title': None}))}")
    print(f"   {{'tittle': 'X'}}       -> {short(c.patch('/notes/1', json={'tittle': 'X'}))}")
    print("   NoteUpdateSafe з валідатором not_null:")
    print(f"   {{'title': None}}       -> {short(c.patch('/v2/notes/1', json={'title': None}))}")
    print(f"   {{'done': True}}        -> {short(c.patch('/v2/notes/1', json={'done': True}))}")
    print("7. схема тіла в OpenAPI")
    print("  ", json.dumps(app.openapi()["components"]["schemas"]["NoteCreate"], ensure_ascii=False))
