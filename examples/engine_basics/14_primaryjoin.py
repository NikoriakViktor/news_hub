"""Фільтрований зв'язок за ендпоінтом GET /notebooks/{id}/pinned: primaryjoin — «лише закріплені нотатки записника».

Історія: Тарас хоче на сторінці записника бачити лише закріплені нотатки. Дмитро пробує окремий атрибут
notebook.pinned_notes (розділ 11+).

Біль: ендпоінт «закріплені нотатки записника» або фільтрує список у Python (тягне всі нотатки з бази),
або кожного разу пише .where(Note.is_pinned) — і в кількох ендпоінтах умова розходиться. У Django —
Prefetch("notes", queryset=Note.objects.filter(is_pinned=True), to_attr="pinned_notes").
SQLAlchemy: relationship(primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)") —
окремий атрибут pinned_notes з умовою в SQL; або без нового атрибута — selectinload(Notebook.notes.and_(Note.is_pinned))
у конкретному запиті. Межа: такий зв'язок — для читання. З back_populates (поширений приклад) перший же
POST, що робить append, падає з ValueError (500) і SAWarning про overlap; з viewonly=True append мовчки
не зберігається — 201, а в базі нічого (блок B).

Три варіанти:
    A. primaryjoin + back_populates — як у поширеному прикладі (resumes_parttime з back_populates="worker")
    B. primaryjoin + viewonly=True + order_by — лише для читання
    C. без нового relationship: selectinload(Notebook.notes.and_(Note.is_pinned)) прямо в запиті

Запуск:  python 14_primaryjoin.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 14_primaryjoin.py
"""
import warnings
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.orm import (DeclarativeBase, Mapped, Session, configure_mappers, mapped_column, relationship,
                            selectinload, sessionmaker)

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def build(variant: str):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notes: Mapped[list["Note"]] = relationship(back_populates="notebook", order_by="Note.id")
        if variant == "A":
            pinned_notes: Mapped[list["Note"]] = relationship(
                back_populates="notebook",
                primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
            )
        elif variant == "B":
            pinned_notes: Mapped[list["Note"]] = relationship(
                primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
                order_by="Note.id.desc()",
                viewonly=True,
            )

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        is_pinned: Mapped[bool] = mapped_column(default=False)
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        notebook: Mapped["Notebook | None"] = relationship(back_populates="notes")

    return Base, Notebook, Note


def make_app(variant: str) -> FastAPI:
    Base, Notebook, Note = build(variant)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with quiet():
            Base.metadata.drop_all(engine)
            Base.metadata.create_all(engine)
            with SessionLocal() as s:
                s.add(Notebook(title="Робота", notes=[Note(title="Звіт", is_pinned=True), Note(title="Дзвінок"),
                                                     Note(title="План", is_pinned=True)]))
                s.commit()
        yield
        with quiet():
            Base.metadata.drop_all(engine)

    app = FastAPI(lifespan=lifespan)
    install(app)

    def get_session() -> Iterator[Session]:
        with SessionLocal() as session:
            yield session

    SessionDep = Annotated[Session, Depends(get_session)]

    @app.get("/notebooks/{nb_id}/pinned")
    def pinned(nb_id: int, session: SessionDep) -> list[str]:
        if variant == "C":                                         # умова — у запиті, а не в моделі
            q = select(Notebook).where(Notebook.id == nb_id).options(selectinload(Notebook.notes.and_(Note.is_pinned)))
            return [n.title for n in session.scalars(q).one().notes]
        q = select(Notebook).where(Notebook.id == nb_id).options(selectinload(Notebook.pinned_notes))
        return [n.title for n in session.scalars(q).one().pinned_notes]

    @app.post("/notebooks/{nb_id}/pinned", status_code=201)
    def add_to_pinned(nb_id: int, session: SessionDep) -> dict:
        nb = session.get(Notebook, nb_id)
        nb.pinned_notes.append(Note(title="Чернетка", is_pinned=False))
        session.commit()
        return {"append": "без помилки"}

    @app.get("/notebooks/{nb_id}/notes")
    def all_notes(nb_id: int, session: SessionDep) -> list[list]:
        return [[n.title, n.is_pinned] for n in session.get(Notebook, nb_id).notes]

    return app


def run(variant: str, title: str, steps) -> None:
    print(f"\n=== {variant}. {title}")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        app = make_app(variant)
        configure_mappers()
        with TestClient(app, raise_server_exceptions=False) as client:
            for method, url in steps:
                send(client, method, url)
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message).split(" If this is not")[0][:260])


print(f"=== база: {DB_NAME}")
run("A", "primaryjoin + back_populates (як у поширених прикладах)",
    [("GET", "/notebooks/1/pinned"), ("POST", "/notebooks/1/pinned"), ("GET", "/notebooks/1/pinned"),
     ("GET", "/notebooks/1/notes")])
run("B", "primaryjoin + viewonly=True + order_by",
    [("GET", "/notebooks/1/pinned"), ("POST", "/notebooks/1/pinned"), ("GET", "/notebooks/1/notes")])
run("C", "без окремого relationship: .and_() у запиті",
    [("GET", "/notebooks/1/pinned")])
engine.dispose()
