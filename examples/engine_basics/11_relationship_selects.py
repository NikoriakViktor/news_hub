"""Фільтри через зв'язки в ендпоінтах: SELECT для кожного виду зв'язку — з SQL, який іде в базу, і аналогом у Django.

Історія: Тарас надсилає Дмитрові список питань, на які API має відповідати: «Хто з користувачів з Києва?»,
«У яких записниках є молоко?»… На кожне питання — свій ендпоінт (розділ 11+).

Біль: GET /notes?tag=дім, GET /notebooks/empty, «нотатки з обома тегами», «скільки нотаток у записнику» —
у Django це filter(tags__name=...), annotate(Count(...)), а з голим SQL кожен такий ендпоінт — JOIN через
таблицю-зв'язку руками. SQLAlchemy: join(Note.tags) іде по relationship, has()/any() дають EXISTS,
outerjoin + group_by + func.count — annotate, having — «обидва теги», selectinload — prefetch_related;
додати/прибрати тег — note.tags.append()/remove(), і SQLAlchemy сам пише INSERT/DELETE у note_tags.
Межа: це все ще SQL, який вирішуєш ти: join по колекції дублює рядки (потрібен distinct або any()),
а note.tags.remove() спершу завантажує всю колекцію тегів нотатки (SELECT перед DELETE, блок 5).

Дані:
    olena: профіль (Київ); записники «Робота» (Купити молоко, Звіт, Чернетка) і «Дім» (Полити квіти)
    taras: профіль (Львів); записники «Спорт» (Біг) і «Ідеї» (порожній)
    теги olena: «дім» → Купити молоко, Звіт, Полити квіти;  «покупки» → Купити молоко

Запуск:  python 11_relationship_selects.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 11_relationship_selects.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Query
from fastapi.testclient import TestClient
from sqlalchemy import Column, ForeignKey, String, Table, create_engine, func, select
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, joinedload, mapped_column, relationship,
                            selectinload, sessionmaker)

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


note_tags = Table(
    "note_tags", Base.metadata,
    Column("note_id", ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True),
)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    profile: Mapped["UserProfile | None"] = relationship(back_populates="user")
    notebooks: Mapped[list["Notebook"]] = relationship(back_populates="user")


class UserProfile(Base):
    __tablename__ = "user_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    city: Mapped[str] = mapped_column(String(50), default="")
    user: Mapped[User] = relationship(back_populates="profile")


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(100))
    user: Mapped[User] = relationship(back_populates="notebooks")
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook", order_by="Note.id")


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(secondary=note_tags, back_populates="tags", order_by="Note.id")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(String(200))
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
    tags: Mapped[list[Tag]] = relationship(secondary=note_tags, back_populates="notes", order_by="Tag.id")


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            olena = User(username="olena", profile=UserProfile(city="Київ"))
            taras = User(username="taras", profile=UserProfile(city="Львів"))
            work = Notebook(title="Робота", user=olena)
            garden = Notebook(title="Дім", user=olena)
            sport = Notebook(title="Спорт", user=taras)
            ideas = Notebook(title="Ідеї", user=taras)                # порожній записник
            home, buy = Tag(name="дім"), Tag(name="покупки")
            s.add_all([ideas,
                Note(title="Купити молоко", notebook=work, tags=[home, buy]),
                Note(title="Звіт", notebook=work, tags=[home]),
                Note(title="Чернетка", notebook=work),
                Note(title="Полити квіти", notebook=garden, tags=[home]),
                Note(title="Біг", notebook=sport),
            ])
            s.commit()
    yield
    with quiet():
        Base.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def titles(notes) -> list[str]:
    return [n.title for n in notes]


# ── 1:1  User ── UserProfile ────────────────────────────────────────────────
@app.get("/users/by-city")
def users_by_city(city: str, session: SessionDep) -> list[str]:
    return [u.username for u in session.scalars(select(User).join(User.profile).where(UserProfile.city == city))]


@app.get("/users/with-profile")
def users_with_profile(session: SessionDep) -> list[list[str]]:
    return [[u.username, u.profile.city] for u in session.scalars(select(User).options(joinedload(User.profile)))]


# ── N:1  Note → Notebook ────────────────────────────────────────────────────
@app.get("/notes/by-notebook")
def notes_by_notebook(notebook: str, session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).join(Note.notebook).where(Notebook.title == notebook)))


@app.get("/notes/by-notebook-has")
def notes_by_notebook_has(notebook: str, session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).where(Note.notebook.has(Notebook.title == notebook))))


@app.get("/notes/by-user")
def notes_by_user(username: str, session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).join(Note.notebook).join(Notebook.user)
                                  .where(User.username == username).order_by(Note.id)))


# ── 1:N  Notebook → notes ───────────────────────────────────────────────────
@app.get("/notebooks/with-note")
def notebooks_with_note(contains: str, session: SessionDep) -> list[str]:
    return [nb.title for nb in session.scalars(select(Notebook).where(Notebook.notes.any(Note.title.contains(contains))))]


@app.get("/notebooks/counts")
def notebooks_counts(session: SessionDep) -> list[list]:
    return [list(r) for r in session.execute(select(Notebook.title, func.count(Note.id)).outerjoin(Notebook.notes)
                                             .group_by(Notebook.id).order_by(Notebook.id))]


@app.get("/notebooks/empty")
def notebooks_empty(session: SessionDep) -> list[str]:
    return [nb.title for nb in session.scalars(select(Notebook).where(~Notebook.notes.any()))]


# ── M:N  Note ── Tag ────────────────────────────────────────────────────────
@app.get("/notes/by-tag")
def notes_by_tag(tag: str, session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).join(Note.tags).where(Tag.name == tag).order_by(Note.id)))


@app.get("/notes/by-tag-any")
def notes_by_tag_any(tag: str, session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).where(Note.tags.any(Tag.name == tag))))


@app.get("/notes/by-all-tags")
def notes_by_all_tags(session: SessionDep, tag: Annotated[list[str], Query()]) -> list[str]:
    return titles(session.scalars(select(Note).join(Note.tags).where(Tag.name.in_(tag))
                                  .group_by(Note.id).having(func.count(Tag.id) == len(tag))))


@app.get("/notes/untagged")
def notes_untagged(session: SessionDep) -> list[str]:
    return titles(session.scalars(select(Note).where(~Note.tags.any()).order_by(Note.id)))


@app.get("/tags/counts")
def tags_counts(session: SessionDep) -> list[list]:
    return [list(r) for r in session.execute(select(Tag.name, func.count(note_tags.c.note_id)).outerjoin(note_tags)
                                             .group_by(Tag.id).order_by(Tag.id))]


@app.get("/notes/with-tags")
def notes_with_tags(session: SessionDep) -> list[list]:
    return [[n.title, [t.name for t in n.tags]]
            for n in session.scalars(select(Note).options(selectinload(Note.tags)).order_by(Note.id))]


# ── M:N: додати й прибрати тег ──────────────────────────────────────────────
@app.post("/tags/move")
def move_tag(tag: str, from_note: str, to_note: str, session: SessionDep) -> list[list[str]]:
    """Django: milk.tags.remove(buy); report.tags.add(buy). Одна транзакція — один commit."""
    src = session.scalars(select(Note).where(Note.title == from_note)).one()
    dst = session.scalars(select(Note).where(Note.title == to_note)).one()
    t = session.scalars(select(Tag).where(Tag.name == tag)).one()
    src.tags.remove(t)
    dst.tags.append(t)
    session.commit()
    return [list(r) for r in session.execute(select(Note.title, Tag.name).join(Note.tags).order_by(Note.id, Tag.id))]


REQUESTS = [
    ("1:1  User ── UserProfile", None, None),
    ("користувачі з Києва (фільтр через профіль)", 'User.objects.filter(profile__city="Київ")',
     "/users/by-city?city=Київ"),
    ("користувач разом з профілем — один запит", 'User.objects.select_related("profile")', "/users/with-profile"),
    ("N:1  Note → Notebook", None, None),
    ("нотатки із записника «Робота»", 'Note.objects.filter(notebook__title="Робота")',
     "/notes/by-notebook?notebook=Робота"),
    ("те саме через has() — EXISTS замість JOIN", 'Note.objects.filter(notebook__title="Робота")',
     "/notes/by-notebook-has?notebook=Робота"),
    ("нотатки Олени — через два зв'язки: Note → Notebook → User", 'Note.objects.filter(notebook__user__username="olena")',
     "/notes/by-user?username=olena"),
    ("1:N  Notebook → notes", None, None),
    ("записники, де є нотатка зі словом «молоко» — any()",
     'Notebook.objects.filter(notes__title__contains="молоко").distinct()', "/notebooks/with-note?contains=молоко"),
    ("скільки нотаток у кожному записнику — outerjoin + group_by",
     'Notebook.objects.annotate(n=Count("notes")).values_list("title", "n")', "/notebooks/counts"),
    ("записники без жодної нотатки — ~any()", 'Notebook.objects.filter(notes__isnull=True)', "/notebooks/empty"),
    ("M:N  Note ── Tag", None, None),
    ("нотатки з тегом «дім» — JOIN через таблицю-зв'язку", 'Note.objects.filter(tags__name="дім")',
     "/notes/by-tag?tag=дім"),
    ("нотатки з тегом «покупки» — any()", 'Note.objects.filter(tags__name="покупки")', "/notes/by-tag-any?tag=покупки"),
    ("нотатки з ОБОМА тегами «дім» і «покупки» — group_by + having",
     'Note.objects.filter(tags__name="дім").filter(tags__name="покупки")', "/notes/by-all-tags?tag=дім&tag=покупки"),
    ("нотатки без тегів", 'Note.objects.filter(tags__isnull=True)', "/notes/untagged"),
    ("скільки нотаток на тег", 'Tag.objects.annotate(n=Count("notes")).values_list("name", "n")', "/tags/counts"),
    ("нотатки з тегами — selectinload, без N+1", 'Note.objects.prefetch_related("tags")', "/notes/with-tags"),
]

print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    for label, django, url in REQUESTS:
        if url is None:
            print(f"\n=================== {label}")
            continue
        print(f"\n--- {label}")
        print(f"    Django: {django}")
        send(client, "GET", url)

    print("\n=================== M:N: додати й прибрати тег")
    print("    Django: milk.tags.remove(buy); report.tags.add(buy)")
    send(client, "POST", "/tags/move?tag=покупки&from_note=Купити молоко&to_note=Звіт")
