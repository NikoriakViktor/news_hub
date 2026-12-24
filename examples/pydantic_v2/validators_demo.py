"""field_validator, model_validator, computed_field: коли що, порядок, помилки.

    python validators_demo.py
"""
from datetime import date
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import (BaseModel, Field, ValidationInfo, ValidationError, computed_field, field_validator,
                      model_validator)


def errors(exc: ValidationError) -> list[tuple[str, tuple, str]]:
    return [(e["type"], e["loc"], e["msg"]) for e in exc.errors()]


def attempt(title: str, action) -> None:
    try:
        print(f"   {title:40} {action()!r}")
    except ValidationError as exc:
        print(f"   {title:40} ValidationError {errors(exc)}")
    except Exception as exc:
        print(f"   {title:40} {type(exc).__name__}: {exc}  ← не ValidationError")


class NoteCreate(BaseModel):
    tag: str
    budget: Decimal = Field(gt=0)
    spent: Decimal = Field(default=Decimal(0), ge=0)
    remind_on: date
    due: date

    @field_validator("tag", mode="before")        # сире значення: може бути будь-чим
    @classmethod
    def normalize(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("tag")                             # mode="after": уже str
    @classmethod
    def known_format(cls, value: str) -> str:
        if not value.isalnum() or len(value) < 3:
            raise ValueError("тег: щонайменше 3 літери чи цифри")
        return value

    @model_validator(mode="after")                     # усі поля вже перевірені
    def dates_and_budget(self) -> "NoteCreate":
        if self.remind_on >= self.due:
            raise ValueError("нагадування має бути раніше за термін")
        if self.spent > self.budget:
            raise ValueError("витрачено більше за бюджет")
        return self

    @computed_field                                    # не приймається на вході, з'являється на виході
    @property
    def left(self) -> Decimal:
        return self.budget - self.spent


ok = {"tag": "  Кухня ", "budget": "500", "spent": "150", "remind_on": "2026-12-24", "due": "2026-12-25"}

print("--- 1. before → after → model_validator → computed_field")
attempt("правильна нотатка", lambda: NoteCreate.model_validate(ok).model_dump(mode="json"))
attempt("tag=123 (before пропустив не-str)", lambda: NoteCreate.model_validate({**ok, "tag": 123}))
attempt("tag='ab'", lambda: NoteCreate.model_validate({**ok, "tag": "ab"}))
attempt("remind_on > due", lambda: NoteCreate.model_validate({**ok, "remind_on": "2026-12-28"}))
attempt("remind_on > due і budget=-1", lambda: NoteCreate.model_validate({**ok, "remind_on": "2026-12-28", "budget": -1}))
attempt("left у вхідних даних", lambda: NoteCreate.model_validate({**ok, "left": 1}).left)


print("--- 2. порядок кількох валідаторів одного поля")
class Tagged(BaseModel):
    tag: str

    @field_validator("tag", mode="before")
    @classmethod
    def before_1(cls, value: Any) -> Any:
        print("      before_1", repr(value)); return value

    @field_validator("tag", mode="before")
    @classmethod
    def before_2(cls, value: Any) -> Any:
        print("      before_2", repr(value)); return value

    @field_validator("tag")
    @classmethod
    def after_1(cls, value: str) -> str:
        print("      after_1", repr(value)); return value

    @field_validator("tag")
    @classmethod
    def after_2(cls, value: str) -> str:
        print("      after_2", repr(value)); return value

Tagged(tag="x")


print("--- 3. типові помилки")
class NoReturn(BaseModel):
    title: str

    @field_validator("title")
    @classmethod
    def check(cls, value: str) -> str:
        if not value:
            raise ValueError("порожня назва")
        # return value — забули
attempt("валідатор без return", lambda: NoReturn(title="Купити молоко").title)


class Unsafe(BaseModel):
    tag: str

    @field_validator("tag", mode="before")
    @classmethod
    def strip(cls, value: Any) -> Any:
        return value.strip()                           # для int — AttributeError
attempt("before без isinstance, tag=5", lambda: Unsafe(tag=5))


class WithAssert(BaseModel):
    priority: int

    @field_validator("priority")
    @classmethod
    def positive(cls, value: int) -> int:
        assert value > 0, "важливість має бути додатною"   # python -O видаляє assert
        return value
attempt("assert у валідаторі", lambda: WithAssert(priority=0))


class Reminder(BaseModel):
    remind_on: date
    due: date

    @field_validator("remind_on")
    @classmethod
    def before_due(cls, value: date, info: ValidationInfo) -> date:
        print("      info.data у валідаторі remind_on:", info.data)
        if value >= info.data["due"]:                  # due оголошено нижче — його ще немає
            raise ValueError("нагадування має бути раніше за термін")
        return value
attempt("info.data з полем, оголошеним нижче", lambda: Reminder(remind_on="2026-12-24", due="2026-12-25"))


print("--- 4. model_validator(mode='before'): вхід може бути не словником")
class Point(BaseModel):
    x: int
    y: int

    @model_validator(mode="before")
    @classmethod
    def from_pair(cls, data: Any) -> Any:
        if isinstance(data, (list, tuple)) and len(data) == 2:   # [1, 2] → {"x": 1, "y": 2}
            return {"x": data[0], "y": data[1]}
        return data
attempt("Point.model_validate([1, 2])", lambda: Point.model_validate([1, 2]))
attempt("Point.model_validate({'x': 1, 'y': 2})", lambda: Point.model_validate({"x": 1, "y": 2}))


print("--- 5. у FastAPI")
class UserCreate(BaseModel):
    username: str
    password: str
    password_repeat: str

    @model_validator(mode="after")
    def passwords_match(self) -> "UserCreate":
        if self.password != self.password_repeat:
            raise ValueError("паролі не збігаються")
        return self


app = FastAPI()


@app.post("/notes")
def create_note(note: NoteCreate) -> NoteCreate:
    return note


@app.post("/users")
def create_user(body: UserCreate) -> dict[str, str]:
    return {"username": body.username}


@app.post("/unsafe")
def unsafe(body: Unsafe) -> Unsafe:
    return body


client = TestClient(app, raise_server_exceptions=False)
print("  ", client.post("/notes", json=ok).json())
response = client.post("/users", json={"username": "olena", "password": "hunter2-secret", "password_repeat": "hunter3"})
print("  ", response.status_code, response.json()["detail"][0])
response = client.post("/unsafe", json={"tag": 5})
print("   /unsafe tag=5 →", response.status_code, response.text)
schemas = client.get("/openapi.json").json()["components"]["schemas"]
print("   OpenAPI:", sorted(name for name in schemas if name.startswith("Note")))
print("   NoteCreate-Output.left:", schemas["NoteCreate-Output"]["properties"]["left"],
      "| required:", "left" in schemas["NoteCreate-Output"]["required"])
print("   NoteCreate-Input має left:", "left" in schemas["NoteCreate-Input"]["properties"])
