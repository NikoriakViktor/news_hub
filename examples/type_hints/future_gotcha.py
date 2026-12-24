"""from __future__ import annotations: анотації стають рядками, і FastAPI мусить знайти NoteCreate за назвою.
Клас, оголошений усередині функції, він не знаходить — і мовчки робить note query-параметром.

    python future_gotcha.py
"""
from __future__ import annotations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

def make_app() -> FastAPI:
    class NoteCreate(BaseModel):
        title: str
    app = FastAPI()
    @app.post("/notes")
    def create_note(note: NoteCreate) -> NoteCreate:
        return note
    return app

try:
    r = TestClient(make_app()).post("/notes", json={"title": "Купити молоко"})
    print(r.status_code, r.text[:200])
except Exception as e:
    print(type(e).__name__, str(e).splitlines()[0][:200])
