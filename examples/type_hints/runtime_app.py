"""Які анотації FastAPI і Pydantic читають під час роботи програми.

    python runtime_demo.py
"""
from typing import Annotated, Any, Literal, Protocol

from fastapi import Depends, FastAPI, Query
from pydantic import BaseModel, Field
from typing_extensions import TypedDict      # Pydantic приймає TypedDict з typing лише на Python 3.12+

Priority = Literal["low", "normal", "high"]


class NoteCreate(BaseModel):
    title: Annotated[str, Field(min_length=1)]   # Annotated: тип для mypy + обмеження для Pydantic
    priority: Priority
    remind_at: str | None = None                 # можна не передавати, можна передати null
    due: str | None                              # можна передати null, але НЕ можна не передати
    tags: list[str] = []


class Note(BaseModel):
    id: int
    title: str
    priority: Priority


class Point(TypedDict):           # місце нотатки на дошці застосунку
    x: int
    y: int


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class PrintNotifier:                              # не наслідує Notifier — підходить за формою
    def send(self, text: str) -> None:
        print("   notifier:", text)


def get_notifier() -> Notifier:
    return PrintNotifier()


app = FastAPI(title="Нотатки")
NOTES: list[dict[str, Any]] = []


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate, notifier: Annotated[Notifier, Depends(get_notifier)]) -> Note:
    row = {"id": len(NOTES) + 1, **note.model_dump(), "secret": "internal"}
    NOTES.append(row)
    notifier.send(f"нова нотатка {note.title!r}")
    return row                                   # type: ignore[return-value]  # FastAPI сам зробить Note


@app.get("/notes")
def list_notes(priority: Priority | None = None,
               limit: Annotated[int, Query(ge=1, le=50)] = 10) -> list[Note]:
    return [Note(**note) for note in NOTES if priority in (None, note["priority"])][:limit]


@app.get("/raw")
def raw_notes() -> list[dict[str, Any]]:                # тип відповіді без схеми: віддасть усе, що є
    return NOTES


@app.post("/points")
def move(point: Point) -> Point:
    return {"x": point["x"] + 1, "y": point["y"] + 1}
