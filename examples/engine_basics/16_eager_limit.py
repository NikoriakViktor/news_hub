"""contains_eager з лімітом в ендпоінті GET /notebooks/last-notes?limit=2: «у кожному записнику — лише N останніх нотаток».

Історія: Тарас просить на картці кожного записника показувати дві останні нотатки. Дмитро дописує .limit(2)
(розділ 11+).

Біль: головна сторінка показує записники з двома останніми нотатками. .limit(2) у головному запиті
обрізає ЗАПИСНИКИ, а не нотатки; завантажити всі нотатки й обрізати в Python — тягнути з бази тисячі
рядків заради двох. У Django — Prefetch з підзапитом / Window(RowNumber()), і теж не одним рядком.
SQLAlchemy: корельований підзапит select(Note.id)…order_by(Note.id.desc()).limit(2).scalar_subquery().correlate(Notebook)
у join + contains_eager(Notebook.notes) — один SQL на будь-яку кількість записників; ланцюжок
joinedload(...).joinedload(...) — записник → нотатки → теги одним запитом.
Межа: order_by(Notebook.id) у підзапиті нічого не сортує (PostgreSQL мовчки віддає перші нотатки, SQLite
падає з no such column → 500); записники без нотаток JOIN відкидає; а select_from(кількох таблиць) без
умови з'єднання дає декартів добуток (2 × 7 = 14 рядків) лише з SAWarning — у відповіді це не помилка.

    subq = (select(Note.id).where(Note.notebook_id == Notebook.id)
            .order_by(Note.id.desc()).limit(2)
            .scalar_subquery().correlate(Notebook))
    select(Notebook).join(Note, Note.id.in_(subq)).options(contains_eager(Notebook.notes))

Запуск:  python 16_eager_limit.py                       (SQLite)
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 16_eager_limit.py
"""
import warnings
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Query
from fastapi.testclient import TestClient
from sqlalchemy import Column, ForeignKey, String, Table, create_engine, select
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, contains_eager, joinedload, mapped_column, relationship,
                            sessionmaker)

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


note_tags = Table("note_tags", Base.metadata,
                  Column("note_id", ForeignKey("notes.id"), primary_key=True),
                  Column("tag_id", ForeignKey("tags.id"), primary_key=True))


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))
    notebook: Mapped[Notebook] = relationship(back_populates="notes")
    tags: Mapped[list["Tag"]] = relationship(secondary=note_tags)


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30))


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            urgent, idea = Tag(name="терміново"), Tag(name="ідея")
            s.add_all([
                Notebook(title="Робота", notes=[Note(title="Звіт", tags=[urgent]), Note(title="Дзвінок"),
                                               Note(title="План", tags=[idea, urgent])]),
                Notebook(title="Дім", notes=[Note(title="Молоко"), Note(title="Хліб", tags=[urgent]),
                                            Note(title="Сир"), Note(title="Ремонт", tags=[idea])]),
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


def last_notes(order_col, limit: int):
    subq = (select(Note.id).where(Note.notebook_id == Notebook.id)
            .order_by(order_col).limit(limit)
            .scalar_subquery().correlate(Notebook))
    return (select(Notebook).join(Note, Note.id.in_(subq))
            .options(contains_eager(Notebook.notes)).order_by(Notebook.id))


def show(notebooks) -> list[dict]:
    """Порядок нотаток у колекції від contains_eager не гарантовано — сортуємо за id для відповіді."""
    return [{"title": nb.title, "notes": sorted([n.id, n.title] for n in nb.notes)} for nb in notebooks]


@app.get("/notebooks/last-notes")
def notebooks_last_notes(session: SessionDep, limit: Annotated[int, Query(ge=1, le=10)] = 2) -> list[dict]:
    return show(session.execute(last_notes(Note.id.desc(), limit)).unique().scalars().all())


@app.get("/notebooks/last-notes-parent-order")
def notebooks_last_notes_wrong(session: SessionDep, limit: int = 2) -> list[dict]:
    """Те саме, але order_by(Notebook.id.desc()) у підзапиті — як у поширеному прикладі."""
    return show(session.execute(last_notes(Notebook.id.desc(), limit)).unique().scalars().all())


@app.get("/pairs")
def pairs(session: SessionDep) -> dict:
    rows = session.execute(select(Notebook.title, Note.title).select_from(Notebook, Note)).all()
    return {"рядків": len(rows), "перші 3": [list(r) for r in rows[:3]]}


@app.get("/notebooks/with-tags")
def notebooks_with_tags(session: SessionDep) -> list[dict]:
    q = select(Notebook).options(joinedload(Notebook.notes).joinedload(Note.tags)).order_by(Notebook.id)
    return [{"title": nb.title, "notes": [[n.title, [t.name for t in n.tags]] for n in sorted(nb.notes, key=lambda n: n.id)]}
            for nb in session.execute(q).unique().scalars().all()]


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n--- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті — один SQL")
    send(client, "GET", "/notebooks/last-notes?limit=2")

    print("\n--- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті")
    print("    у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано")
    send(client, "GET", "/notebooks/last-notes-parent-order?limit=2")

    print("\n--- 3. select_from(кількох таблиць) без умови з'єднання: 2 записники × 7 нотаток — кожен з кожним")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        send(client, "GET", "/pairs")
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message)[:230])

    print("\n--- 4. Ланцюжок: записник → нотатки → теги, joinedload().joinedload() — один SQL")
    send(client, "GET", "/notebooks/with-tags")
