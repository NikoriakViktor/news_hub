"""ConfigDict: extra, frozen, from_attributes — що кожен робить і де ламається.

    python config_demo.py
"""
import asyncio
import json
import warnings

from fastapi import FastAPI
from fastapi.exceptions import ResponseValidationError
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import ForeignKey, String, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, selectinload


# побічний ефект невдалого лінивого завантаження в async — не заважає читати вивід
warnings.filterwarnings("ignore", message="coroutine .* was never awaited")


def show(title: str, action) -> None:
    try:
        print(f"   {title:42} {action()}")
    except ValidationError as exc:
        error = exc.errors()[0]
        print(f"   {title:42} ValidationError: {error['type']} {error['loc']} — {error['msg'].splitlines()[0][:95]}")
    except Exception as exc:
        print(f"   {title:42} {type(exc).__name__}: {str(exc).splitlines()[0][:80]}")


# --- 1. extra ---------------------------------------------------------------------------------
class Ignore(BaseModel):
    username: str


class Forbid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str


class Allow(BaseModel):
    model_config = ConfigDict(extra="allow")
    username: str


data = {"username": "olena", "is_admin": True}
print("--- 1. extra: що буде з полем, якого немає в моделі")
show('"ignore" (за замовчуванням)', lambda: repr(Ignore.model_validate(data)))
show('"forbid"', lambda: Forbid.model_validate(data))
allowed = Allow.model_validate(data)
show('"allow": модель', lambda: repr(allowed))
show('"allow": model_extra', lambda: allowed.model_extra)
show('"allow": model_dump()', lambda: allowed.model_dump())
show('JSON Schema "forbid"', lambda: json.dumps(Forbid.model_json_schema()))
show('JSON Schema "allow"', lambda: json.dumps(Allow.model_json_schema()))


# --- 2. frozen --------------------------------------------------------------------------------
class FrozenNote(BaseModel):
    model_config = ConfigDict(frozen=True)
    title: str
    tags: list[str] = []


class Point(BaseModel):
    model_config = ConfigDict(frozen=True)
    x: int
    y: int


class Account(BaseModel):
    id: int = Field(frozen=True)
    username: str


note = FrozenNote(title="Купити молоко", tags=["дім"])
print("--- 2. frozen")
show("note.title = ...", lambda: setattr(note, "title", "Купити хліб"))
show("note.tags.append(...) — вкладене", lambda: (note.tags.append("чужий"), note.tags)[1])
show("model_copy(update=...)", lambda: repr(note.model_copy(update={"title": 42})))
show("hash(Point) і множина", lambda: len({Point(x=1, y=2), Point(x=1, y=2), Point(x=2, y=2)}))
show("hash(FrozenNote) — у полі list", lambda: hash(note))
show("Field(frozen=True): account.id = 2", lambda: setattr(Account(id=1, username="a"), "id", 2))
show("Field(frozen=True): account.username = 'b'", lambda: (lambda a: (setattr(a, "username", "b"), a.username)[1])(Account(id=1, username="a")))


# --- 3. validate_assignment -------------------------------------------------------------------
class Loose(BaseModel):
    priority: int


class Checked(BaseModel):
    model_config = ConfigDict(validate_assignment=True)
    priority: int


print("--- 3. присвоєння без frozen: перевіряється лише з validate_assignment")
show("Loose: priority = 'висока'", lambda: (lambda m: (setattr(m, "priority", "висока"), repr(m))[1])(Loose(priority=1)))
show("Checked: priority = 'висока'", lambda: setattr(Checked(priority=1), "priority", "висока"))
show("Checked: priority = '5' (lax)", lambda: (lambda m: (setattr(m, "priority", "5"), repr(m))[1])(Checked(priority=1)))


# --- 4. успадкування ConfigDict ---------------------------------------------------------------
class Base(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    title: str


class Child(Base):
    model_config = ConfigDict(from_attributes=True)


print("--- 4. успадкування: конфіг дочірнього класу зливається з батьківським")
show("Child.model_config", lambda: Child.model_config)
show("Child(title='  x  ').title = ...", lambda: setattr(Child(title="  x  "), "title", "y"))


# --- 5. from_attributes з ORM -----------------------------------------------------------------
class Db(DeclarativeBase):
    pass


class UserRow(Db):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    password_hash: Mapped[str] = mapped_column(String(200))
    is_admin: Mapped[bool] = mapped_column(default=False)
    notes: Mapped[list["NoteRow"]] = relationship(back_populates="owner")


class NoteRow(Db):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    owner: Mapped[UserRow] = relationship(back_populates="notes")


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    owner: User


class UserNoConfig(BaseModel):            # без from_attributes
    id: int
    username: str


class NoteNestedNoConfig(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    owner: UserNoConfig


class UserWithNotes(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    notes: list[Note]                      # нотатка → власник → нотатки → ... лише якщо моделі так описані


engine = create_async_engine("sqlite+aiosqlite://")


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Db.metadata.create_all)
    make = async_sessionmaker(engine, expire_on_commit=False)
    async with make() as session:
        owner = UserRow(username="olena", password_hash="$argon2id$secret")
        session.add(NoteRow(title="Купити молоко", owner=owner))
        await session.commit()

    print("--- 5. from_attributes з SQLAlchemy")
    async with make() as session:
        row = (await session.execute(select(NoteRow).options(selectinload(NoteRow.owner)))).scalar_one()
        show("вкладений owner із selectinload", lambda: repr(Note.model_validate(row)))
        show("вкладена модель без from_attributes", lambda: NoteNestedNoConfig.model_validate(row))
        show("password_hash у результаті?", lambda: "password_hash" in Note.model_validate(row).model_dump()["owner"])

    print("--- 6. async: ліниве завантаження зв'язку")
    async with make() as session:
        row = (await session.execute(select(NoteRow))).scalar_one()
        show("без selectinload → note.owner", lambda: Note.model_validate(row))
    async with make() as session:
        owner = (await session.execute(select(UserRow))).scalar_one()
        show("UserWithNotes без selectinload", lambda: UserWithNotes.model_validate(owner))

    print("--- 7. маршрут FastAPI: response_model з від'єднаним об'єктом")
    app = FastAPI()

    @app.get("/notes/1", response_model=Note)
    async def get_note() -> NoteRow:
        async with make() as s:
            return (await s.execute(select(NoteRow))).scalar_one()      # сесія закрилась, owner не завантажено

    response = TestClient(app, raise_server_exceptions=False).get("/notes/1")
    print(f"   GET /notes/1 → {response.status_code} {response.text[:60]}")
    try:
        TestClient(app).get("/notes/1")
    except ResponseValidationError as exc:
        error = exc.errors()[0]
        print(f"   {'причина':42} ResponseValidationError: {error['type']} {error['loc']} — {error['msg'][:70]}")
    await engine.dispose()


asyncio.run(main())


# --- 8. масове присвоєння ---------------------------------------------------------------------
class UserCreate(BaseModel):
    username: str


class UserCreateAllow(BaseModel):
    model_config = ConfigDict(extra="allow")
    username: str


class UserCreateForbid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str


attack = {"username": "stranger", "is_admin": True}
print("--- 8. масове присвоєння: UserRow(**body.model_dump())")
show("ignore → is_admin", lambda: UserRow(**UserCreate.model_validate(attack).model_dump()).is_admin)
show("allow → is_admin", lambda: UserRow(**UserCreateAllow.model_validate(attack).model_dump()).is_admin)
show("forbid", lambda: UserCreateForbid.model_validate(attack))
show("сирий dict з request.json()", lambda: UserRow(**attack).is_admin)

app = FastAPI()


@app.post("/users", status_code=201)
def create_user(body: UserCreateForbid) -> dict[str, str]:
    return {"username": body.username}


client = TestClient(app)
response = client.post("/users", json=attack)
print(f"   POST /users (forbid) → {response.status_code} {response.json()['detail'][0]['type']} {response.json()['detail'][0]['loc']}")
