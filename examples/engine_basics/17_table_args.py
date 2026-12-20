"""__table_args__ і POST /notes: індекси й обмеження таблиці (Django: class Meta: indexes / constraints) → IntegrityError → 409 / 422.

Історія: Через тиждень після перенесення Тарас знаходить у записнику «Робота» дві нотатки «Звіт» і нотатку
з пріоритетом -1. Форма такого не пропустила б, але скрипт імпорту писав у базу напряму (розділ 11+).

Біль: два одночасні POST /notes з однаковою назвою в одному записнику проходять перевірку
«чи немає вже такої» в Python і обидва записуються; priority=-1 проходить, якщо схему забули обмежити;
пошук за title повільний на тисячах нотаток. У Django: Meta.constraints (UniqueConstraint, CheckConstraint) і Meta.indexes.
SQLAlchemy: __table_args__ = (Index(...), CheckConstraint(...), UniqueConstraint(...), {"comment": ...}) —
обмеження живуть у базі (CREATE TABLE … CHECK / UNIQUE, окремий CREATE INDEX), і база відмовляє будь-кому;
застосунок ловить IntegrityError і віддає 409 (дублікат) або 422 (порушено CHECK) замість 500.
Межа: CHECK пропускає NULL (priority=None — записано); словник у __table_args__ має бути ОСТАННІМ, інакше
ArgumentError; текст помилки різний у SQLite і PostgreSQL — розбирати його в коді крихко (тут — за назвою
обмеження); а нове обмеження на вже створеній таблиці — це міграція, не create_all.

    __table_args__ = (
        Index("ix_notes_title", "title"),
        CheckConstraint("priority > 0", name="ck_notes_priority_positive"),
        UniqueConstraint("notebook_id", "title", name="uq_notes_notebook_title"),
    )

Запуск:  python 17_table_args.py                       (SQLite)
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 17_table_args.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.schema import CreateIndex, CreateTable

from http_trace import DB_NAME, IS_PG, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50), index=True)        # скорочення: Index("ix_notebooks_title", "title")


class Note(Base):
    __tablename__ = "notes"
    __table_args__ = (
        Index("ix_notes_title", "title"),
        CheckConstraint("priority > 0", name="ck_notes_priority_positive"),
        UniqueConstraint("notebook_id", "title", name="uq_notes_notebook_title"),
        {"comment": "нотатки користувача"},                          # словник — завжди ОСТАННІМ
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    priority: Mapped[int | None]                                      # Optional[int]: NULL дозволено
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            s.add(Notebook(id=1, title="Робота"))
            s.commit()
    yield
    with quiet():
        Base.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


@app.exception_handler(IntegrityError)
async def integrity_error(request, exc):
    """Порушено CHECK → 422 (значення неправильне); UNIQUE → 409 (такий запис уже є)."""
    message = str(exc.orig).splitlines()[0]
    status = 422 if "ck_notes_priority_positive" in message else 409
    return JSONResponse(status_code=status, content={"detail": message})


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


class NoteIn(BaseModel):
    title: str
    priority: int | None = None            # навмисно без ge=1: перевіряє база
    notebook_id: int = 1


@app.post("/notes", status_code=201)
def create_note(data: NoteIn, session: SessionDep) -> dict:
    """Django: Note.objects.create(...) — IntegrityError з Meta.constraints."""
    note = Note(**data.model_dump())
    session.add(note)
    session.commit()
    return {"id": note.id, "title": note.title, "priority": note.priority}


@app.post("/notes/bulk", status_code=201)
def create_many(n: int, session: SessionDep) -> dict:
    session.add_all([Note(notebook_id=1, title=f"нотатка {i}", priority=1) for i in range(n)])
    session.commit()
    return {"inserted": n}


@app.get("/debug/explain")
def explain(title: str, session: SessionDep) -> list[str]:
    """Чи використовує база індекс ix_notes_title для WHERE title = …"""
    if IS_PG:
        session.execute(text("ANALYZE notes"))
        return list(session.execute(text("EXPLAIN SELECT id FROM notes WHERE title = :t"), {"t": title}).scalars())
    return [r[-1] for r in session.execute(text("EXPLAIN QUERY PLAN SELECT id FROM notes WHERE title = :t"), {"t": title})]


print(f"база: {DB_NAME}")
print("\n--- 1. DDL з __table_args__")
print(str(CreateTable(Note.__table__).compile(engine)).strip())
for ix in sorted(Note.__table__.indexes | Notebook.__table__.indexes, key=lambda i: i.name):
    print(str(CreateIndex(ix).compile(engine)).strip())

with TestClient(app, raise_server_exceptions=False) as client:
    print("\n--- 2. Що пропускає база")
    send(client, "POST", "/notes", json={"title": "Звіт", "priority": 2})
    send(client, "POST", "/notes", json={"title": "План", "priority": -1})
    send(client, "POST", "/notes", json={"title": "Дзвінок", "priority": None})
    print("\n    той самий title у тому ж записнику:")
    send(client, "POST", "/notes", json={"title": "Звіт", "priority": 1})

    print("\n--- 3. Чи використовує база індекс (EXPLAIN)")
    with quiet():
        send(client, "POST", "/notes/bulk?n=500")
    send(client, "GET", "/debug/explain?title=нотатка 7")
