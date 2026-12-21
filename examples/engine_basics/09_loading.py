"""N+1 у списковому ендпоінті і стратегії завантаження: lazy, joinedload, selectinload — скільки SQL на ОДИН HTTP-запит.

Історія: Дмитро показує Тарасу сторінку зі списком записників і нотаток у кожному. Сторінка працює, але Тарас
дивиться в журнал SQL і рахує запити (розділ 11+).

Біль: GET /notebooks з response_model, де є notes: list[NoteOut], на трьох записниках робить 4 SQL,
а на тисячі — 1001: FastAPI серіалізує відповідь, звертається до nb.notes, і кожне звертання — окремий SELECT.
У Django це той самий N+1, і ліки — select_related / prefetch_related. SQLAlchemy: options(selectinload(...))
— другий запит з IN (…) (≈ prefetch_related), options(joinedload(...)) — LEFT OUTER JOIN (≈ select_related);
кількість SQL на запит перестає залежати від кількості записників.
Межа: joinedload на колекції множить рядки — без .unique() SQLAlchemy відмовляється повертати об'єкти
(InvalidRequestError → 500), а без ORDER BY порядок нотаток у колекції — який дасть база; стратегію
обирає той, хто пише запит, — SQLAlchemy сам N+1 не помітить (лічильник «SQL-запитів» нижче — помітить).

Записники й нотатки: Notebook 1 ── N Note (як WorkersOrm.resumes у поширеному прикладі).

Запуск:  python 09_loading.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 09_loading.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, joinedload, mapped_column, relationship,
                            selectinload, sessionmaker)

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(100))
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))
    notebook: Mapped[Notebook] = relationship(back_populates="notes")


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str


class NotebookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    notes: list[NoteOut]                   # серіалізація звернеться до notebook.notes


class NotebookShort(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str


class NoteWithNotebook(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    title: str
    notebook: NotebookShort                # серіалізація звернеться до note.notebook


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as s:
            s.add_all([
                Notebook(title="Робота", notes=[Note(title="Звіт"), Note(title="Дзвінок")]),
                Notebook(title="Дім", notes=[Note(title="Купити молоко")]),
                Notebook(title="Навчання", notes=[Note(title="FastAPI"), Note(title="SQLAlchemy"), Note(title="Alembic")]),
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


@app.get("/notebooks/lazy")
def notebooks_lazy(session: SessionDep) -> list[NotebookOut]:
    """Django: Notebook.objects.all() і nb.notes.all() у шаблоні/серіалізаторі → N+1."""
    return session.scalars(select(Notebook)).all()


@app.get("/notebooks/joined-no-unique")
def notebooks_joined_no_unique(session: SessionDep) -> list[NotebookOut]:
    return session.execute(select(Notebook).options(joinedload(Notebook.notes))).scalars().all()


@app.get("/notebooks/joined")
def notebooks_joined(session: SessionDep) -> list[NotebookOut]:
    return session.execute(select(Notebook).options(joinedload(Notebook.notes))).unique().scalars().all()


@app.get("/notebooks/join-rows")
def notebooks_join_rows(session: SessionDep) -> list[list[str]]:
    """Що повертає сам JOIN без unique: рядків стільки, скільки нотаток."""
    return [list(r) for r in session.execute(select(Notebook.title, Note.title).join(Notebook.notes)).all()]


@app.get("/notebooks")
def notebooks_selectin(session: SessionDep) -> list[NotebookOut]:
    """Django: Notebook.objects.prefetch_related("notes")."""
    return session.scalars(select(Notebook).options(selectinload(Notebook.notes))).all()


@app.get("/notes")
def notes_with_notebook(session: SessionDep) -> list[NoteWithNotebook]:
    """Django: Note.objects.select_related("notebook")."""
    return session.scalars(select(Note).options(joinedload(Note.notebook))).all()


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. lazy (за замовчуванням): N+1 — 1 SELECT записників + по SELECT на кожен")
    send(client, "GET", "/notebooks/lazy")
    print("\n=== 2. joinedload на колекції БЕЗ .unique()")
    send(client, "GET", "/notebooks/joined-no-unique")
    print("\n=== 3. joinedload на колекції з .unique() — один запит")
    send(client, "GET", "/notebooks/joined")
    print("\n=== 4. joinedload: що повернув би JOIN без unique — рядків стільки, скільки нотаток")
    send(client, "GET", "/notebooks/join-rows")
    print("\n=== 5. selectinload на колекції — другий запит з IN (…)")
    send(client, "GET", "/notebooks")
    print("\n=== 6. joinedload на «один» (Note.notebook) — unique не потрібен")
    send(client, "GET", "/notes")
