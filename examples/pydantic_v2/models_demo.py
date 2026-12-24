"""Pydantic 2: Field, model_validate, model_dump(mode=...), exclude_unset — що відбувається насправді.

    python models_demo.py
"""
import json
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SerializeAsAny, ValidationError, field_validator


def errors(exc: ValidationError) -> list[tuple[str, tuple, object]]:
    return [(e["type"], e["loc"], e["input"]) for e in exc.errors()]


class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    budget: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    tags: list[str] = Field(default_factory=list, max_length=5)


print("--- 1. Field: обмеження")
try:
    NoteCreate.model_validate({"title": "", "budget": -10, "color": "червоний", "tags": ["a"] * 6})
except ValidationError as exc:
    for item in errors(exc):
        print("  ", item)


class Note(BaseModel):
    id: UUID
    title: str
    budget: Decimal
    created_at: datetime
    link: HttpUrl
    tags: set[str] = set()


note = Note.model_validate({
    "id": "6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f", "title": "Купити на борщ", "budget": "350.50",
    "created_at": "2026-11-11T12:05:00+00:00", "link": "https://recipes.example", "tags": ["кухня"],
})

print("--- 2. model_dump(): mode='python' проти mode='json'")
python_dump, json_dump = note.model_dump(), note.model_dump(mode="json")
for key in python_dump:
    print(f"   {key:10} {type(python_dump[key]).__name__:9} → {json_dump[key]!r}")
try:
    json.dumps(python_dump)
except TypeError as exc:
    print("   json.dumps(model_dump()):", exc)
print("   model_dump_json():", note.model_dump_json()[:80], "...")


@dataclass
class UserRow:                  # замість рядка з бази: об'єкт з атрибутами, не словник
    id: int
    username: str
    password_hash: str


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class UserNoAttrs(BaseModel):
    id: int
    username: str


print("--- 3. model_validate з об'єкта")
row = UserRow(1, "olena", "$argon2id$...")
print("   from_attributes=True:", User.model_validate(row))
try:
    UserNoAttrs.model_validate(row)
except ValidationError as exc:
    print("   без from_attributes:", errors(exc)[0][0])


class NoteUpdate(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None
    done: bool = False


print("--- 4. exclude_unset, exclude_defaults, exclude_none")
for body in ({"content": "2,5 %"}, {"title": None}, {"done": False}):
    changes = NoteUpdate.model_validate(body)
    print(f"   тіло {json.dumps(body, ensure_ascii=False):22} model_dump()={changes.model_dump()}")
    print(f"   {'':27} exclude_unset={changes.model_dump(exclude_unset=True)}  "
          f"exclude_defaults={changes.model_dump(exclude_defaults=True)}  "
          f"exclude_none={changes.model_dump(exclude_none=True)}  fields_set={changes.model_fields_set}")


class NoteUpdateSafe(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None

    @field_validator("title", "content")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        if value is None:                 # валідатор не бачить значення за замовчуванням — лише передане
            raise ValueError("поле можна не передавати, але не можна передати null")
        return value


print("--- 4b. явний null у PATCH")
print("   без тіла:", NoteUpdateSafe.model_validate({}).model_dump(exclude_unset=True))
try:
    NoteUpdateSafe.model_validate({"title": None})
except ValidationError as exc:
    print("   {'title': None}:", errors(exc), exc.errors()[0]["msg"])


class Admin(User):
    password_hash: str


class NoteWithOwner(BaseModel):
    owner: User
    any_owner: SerializeAsAny[User]


print("--- 5. підклас у полі базового типу")
admin = Admin(id=1, username="dmytro", password_hash="$argon2id$...")
print("  ", NoteWithOwner(owner=admin, any_owner=admin).model_dump())


class Account(BaseModel):
    username: str
    password_hash: str = Field(exclude=True)


print("--- 6. Field(exclude=True)")
print("  ", Account(username="olena", password_hash="$argon2id$...").model_dump())
