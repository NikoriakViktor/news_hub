"""Чотири види зв'язків за ендпоінтами нотаток: один до одного, багато до одного, один до багатьох, багато до багатьох.

Історія: Перший пункт зі списку Дмитра — зв'язки: Олена з профілем, її записник «Робота», нотатки з тегами
«дім» і «покупки» (розділ 11+).

Біль: API має віддати користувача з профілем і записниками, нотатку з записником і тегами, а з
голими FK у кожному ендпоінті — окремий SELECT і ручне складання JSON; а «один профіль на користувача»
без обмеження в базі тримається лише на чесному слові. У Django: OneToOneField, ForeignKey + related_name,
ManyToManyField. SQLAlchemy: ForeignKey — у базі, relationship() — у Python; unique=True на FK робить 1:1,
list[...] — сторона «багато», secondary=note_tags — M:N; back_populates тримає обидва боки синхронними ще до commit.
Ендпоінти нижче віддають ці зв'язки через response_model, POST другого профілю — 409 від UNIQUE у базі.
Межа: relationship не створює обмежень у базі — без unique=True база прийме два профілі, а SQLAlchemy лише
попередить SAWarning і віддасть один з них (блок 6); і кожне звернення до зв'язку — SQL (N+1, див. 09_loading.py).

    User 1 ── 1 UserProfile      OneToOneField     FK + unique=True, relationship без list
    Note N ── 1 Notebook         ForeignKey        FK у «багатьох», relationship на один об'єкт
    Notebook 1 ── N Note         related_name      та сама FK, з іншого боку — list[...]
    Note N ── N Tag              ManyToManyField   таблиця-зв'язка + relationship(secondary=...)

Запуск:  python 10_relationships.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 10_relationships.py
"""
import warnings
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import Column, ForeignKey, String, Table, create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
from sqlalchemy.schema import CreateTable

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


note_tags = Table(                                        # M:N — таблиця-зв'язка
    "note_tags", Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    profile: Mapped["UserProfile | None"] = relationship(back_populates="user")       # 1:1 — один об'єкт
    notebooks: Mapped[list["Notebook"]] = relationship(back_populates="user")         # 1:N — список


class UserProfile(Base):
    __tablename__ = "user_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)  # unique → 1:1
    bio: Mapped[str] = mapped_column(String(200), default="")
    user: Mapped[User] = relationship(back_populates="profile")


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    user: Mapped[User] = relationship(back_populates="notebooks")                     # N:1 — один об'єкт
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")             # 1:N — список


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(secondary=note_tags, back_populates="tags")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")          # N:1
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes")  # M:N


# Що буде, якщо забути unique=True на 1:1 — окремий каталог таблиць
class Base2(DeclarativeBase):
    pass


class U2(Base2):
    __tablename__ = "u2"
    id: Mapped[int] = mapped_column(primary_key=True)
    profile: Mapped["P2 | None"] = relationship()


class P2(Base2):
    __tablename__ = "p2"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("u2.id"))             # без unique=True


# ── схеми відповіді: вкладені об'єкти = зв'язки ──────────────────────────────
class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class ProfileOut(ORM):
    bio: str


class NotebookShort(ORM):
    title: str


class UserOut(ORM):
    username: str
    profile: ProfileOut | None             # 1:1
    notebooks: list[NotebookShort]         # 1:N


class TagOut(ORM):
    name: str


class NoteOut(ORM):
    id: int
    title: str
    notebook: NotebookShort | None         # N:1
    tags: list[TagOut]                     # M:N


class NoteShort(ORM):
    title: str


class UserIn(BaseModel):
    username: str
    bio: str = ""


class NoteIn(BaseModel):
    title: str
    notebook_id: int
    tags: list[str] = []


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        for md in (Base.metadata, Base2.metadata):
            md.drop_all(engine)
            md.create_all(engine)
    yield
    with quiet():
        Base.metadata.drop_all(engine)
        Base2.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


@app.exception_handler(IntegrityError)
async def conflict(request, exc):
    return JSONResponse(status_code=409, content={"detail": str(exc.orig).splitlines()[0]})


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


@app.post("/users", status_code=201)
def create_user(data: UserIn, session: SessionDep) -> dict:
    """Django: User.objects.create(...) + UserProfile.objects.create(user=...). Тут — одним об'єктом."""
    user = User(username=data.username, profile=UserProfile(bio=data.bio))
    session.add(user)
    session.commit()
    return {"id": user.id}


@app.post("/users/{user_id}/notebooks", status_code=201)
def create_notebook(user_id: int, data: NotebookShort, session: SessionDep) -> dict:
    nb = Notebook(title=data.title, user_id=user_id)
    session.add(nb)
    session.commit()
    return {"id": nb.id}


@app.post("/notes", status_code=201)
def create_note(data: NoteIn, session: SessionDep) -> NoteOut:
    """Django: note.tags.add(*tags). Тег з такою назвою беремо з бази або створюємо."""
    tags = []
    for name in data.tags:
        tag = session.scalars(select(Tag).where(Tag.name == name)).first() or Tag(name=name)
        tags.append(tag)
    note = Note(title=data.title, notebook_id=data.notebook_id, tags=tags)
    session.add(note)
    session.commit()
    return note


@app.get("/users/{user_id}")
def get_user(user_id: int, session: SessionDep) -> UserOut:
    """1:1 і 1:N: user.profile — один об'єкт, user.notebooks — список."""
    return session.get(User, user_id)


@app.get("/notes/{note_id}")
def get_note(note_id: int, session: SessionDep) -> NoteOut:
    """N:1 і M:N: note.notebook — один об'єкт, note.tags — список через note_tags."""
    return session.get(Note, note_id)


@app.get("/tags/{name}/notes")
def notes_by_tag(name: str, session: SessionDep) -> list[NoteShort]:
    """M:N з іншого боку: tag.notes (Django: tag.note_set.all() або related_name)."""
    return session.scalars(select(Tag).where(Tag.name == name)).one().notes


@app.post("/notebooks/{notebook_id}/draft", status_code=201)
def add_draft(notebook_id: int, session: SessionDep) -> dict:
    """back_populates: додали нотатку з одного боку (notebook.notes) — видно з іншого (draft.notebook)."""
    work = session.get(Notebook, notebook_id)
    draft = Note(title="Чернетка")
    work.notes.append(draft)
    print("    draft.notebook →", draft.notebook.title, "(ще до commit)")
    session.commit()
    return {"id": draft.id, "notebook_id": draft.notebook_id}


@app.post("/users/{user_id}/profile", status_code=201)
def add_profile(user_id: int, data: ProfileOut, session: SessionDep) -> dict:
    """Другий профіль для того самого користувача — UNIQUE на user_profiles.user_id не пускає."""
    session.add(UserProfile(user_id=user_id, bio=data.bio))
    session.commit()
    return {"ok": True}


@app.get("/note-tags")
def link_rows(session: SessionDep) -> list[list[int]]:
    """Таблиця-зв'язка в базі: пари (note_id, tag_id)."""
    return [list(r) for r in session.execute(select(note_tags).order_by(note_tags.c.note_id, note_tags.c.tag_id))]


@app.post("/u2-demo", status_code=201)
def u2_demo(session: SessionDep) -> dict:
    session.add(U2(id=1))
    session.add_all([P2(user_id=1), P2(user_id=1)])
    session.commit()
    return {"профілів у базі для u2.id=1": 2}


@app.get("/u2/{u_id}/profile")
def u2_profile(u_id: int, session: SessionDep) -> dict:
    return {"profile.id": session.get(U2, u_id).profile.id}


print("=== DDL (PostgreSQL)")
for t in (UserProfile.__table__, Note.__table__, note_tags):
    print(str(CreateTable(t).compile(dialect=postgresql.psycopg.dialect())).strip(), "\n")

print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. Створити: користувач з профілем (1:1), записник (N:1), нотатки з тегами (M:N)")
    send(client, "POST", "/users", json={"username": "olena", "bio": "люблю списки"})
    send(client, "POST", "/users/1/notebooks", json={"title": "Робота"})
    send(client, "POST", "/notes", json={"title": "Купити молоко", "notebook_id": 1, "tags": ["дім", "покупки"]})
    send(client, "POST", "/notes", json={"title": "Звіт", "notebook_id": 1, "tags": ["дім"]})

    print("\n=== 2. 1:1 і 1:N: GET користувача — profile один об'єкт, notebooks список")
    send(client, "GET", "/users/1")
    print("\n=== 3. N:1 і M:N: GET нотатки — notebook один об'єкт, tags список")
    send(client, "GET", "/notes/1")
    print("\n=== 4. M:N з іншого боку: нотатки тегу «дім»")
    send(client, "GET", "/tags/дім/notes")

    print("\n=== 5. back_populates: додали нотатку з одного боку — видно з іншого")
    send(client, "POST", "/notebooks/1/draft")

    print("\n=== 6. 1:1: другий профіль для olena — unique=True не пускає → 409")
    send(client, "POST", "/users/1/profile", json={"bio": "другий"})

    print("\n=== 7. M:N: таблиця-зв'язка у базі")
    send(client, "GET", "/note-tags")

    print("\n=== 8. 1:1 БЕЗ unique=True: база приймає два профілі")
    send(client, "POST", "/u2-demo")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        send(client, "GET", "/u2/1/profile")
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message)[:140])
