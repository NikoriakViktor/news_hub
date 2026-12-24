"""Той самий код на Pydantic 1 і Pydantic 2: що змінилося для того, хто мігрує.

    pip install "pydantic<2" && python migration_demo.py
    pip install "pydantic>=2" && python migration_demo.py
"""
import warnings
from typing import Optional

import pydantic
from pydantic import BaseModel, ValidationError

V2 = pydantic.VERSION.startswith("2")
print(f"=== Pydantic {pydantic.VERSION}")


def attempt(title: str, action) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            result = repr(action())
        except ValidationError as exc:
            result = "ValidationError: " + "; ".join(str(e["type"]) for e in exc.errors())
        except Exception as exc:
            result = f"{type(exc).__name__}: {str(exc).splitlines()[0][:90]}"
    note = f"  ⚠ {caught[0].category.__name__}" if caught else ""
    print(f"   {title:39} {result[:90]}{note}")


class Note(BaseModel):
    title: str
    priority: int
    content: Optional[str]                # без значення за замовчуванням


print("--- перетворення типів")
attempt("title=123 (int → str)", lambda: Note(title=123, priority=1, content=None).title)
attempt("priority='5' (str → int)", lambda: Note(title="a", priority="5", content=None).priority)
attempt("priority=1.5 (float → int)", lambda: Note(title="a", priority=1.5, content=None).priority)
attempt("priority=True (bool → int)", lambda: Note(title="a", priority=True, content=None).priority)
attempt("Optional[str] без content", lambda: Note(title="a", priority=1))

print("--- старі методи")
note = Note(title="a", priority=1, content=None)
attempt(".dict()", lambda: note.dict())
attempt(".json()", lambda: note.json())
attempt(".parse_obj({...})", lambda: Note.parse_obj({"title": "a", "priority": 1, "content": None}))
attempt(".copy(update=...)", lambda: note.copy(update={"priority": 2}).priority)
attempt(".schema()['required']", lambda: Note.schema()["required"])
if V2:
    attempt(".model_dump()", lambda: note.model_dump())
    attempt(".model_copy(update=...)", lambda: note.model_copy(update={"priority": "2"}).priority)


class Row:
    title, priority, content = "a", 1, None


print("--- class Config: orm_mode")
def orm_mode():
    class Out(BaseModel):
        title: str

        class Config:
            orm_mode = True
    return Out.from_orm(Row())
attempt("Config.orm_mode + from_orm()", orm_mode)


print("--- @validator")
def old_validator():
    from pydantic import validator

    class Titled(BaseModel):
        title: str

        @validator("title")
        def strip(cls, value):
            return value.strip()
    return Titled(title="  a ").title
attempt("@validator", old_validator)


class User(BaseModel):
    username: str


class Admin(User):
    password_hash: str


class NoteWithOwner(BaseModel):
    owner: User


print("--- підклас у полі базового типу")
attempt("NoteWithOwner(owner=Admin(...)).dict()", lambda: NoteWithOwner(owner=Admin(username="o", password_hash="h")).dict())
