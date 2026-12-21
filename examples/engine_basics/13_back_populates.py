"""back_populates в ендпоінті: що він робить, що буде без нього, і чим відрізняється backref.

Історія: Дмитро додає чернетку в записник «Робота» через список і одразу, ще до commit(), питає, у якому
вона записнику (розділ 11+).

Біль: POST /notebooks/1/notes додає нотатку через notebook.notes.append(draft) і одразу будує відповідь
з draft.notebook — а там None, бо другий бік зв'язку ще не знає про першу; відповідь бреше до commit.
У Django related_name з'являється сам, а obj.notebook = nb одразу видно лише з одного боку, поки не save().
SQLAlchemy: relationship(back_populates="...") з обох боків тримає обидва боки синхронними в пам'яті —
ще до SQL; backref="..." робить те саме з одного оголошення (другий атрибут створюється сам, у класі
його не видно). Межа: без back_populates SQLAlchemy лише попереджає SAWarning про конфлікт двох
relationship на одній FK, а після commit усе «саме виправиться» — тобто помилку легко не помітити.

Три варіанти одного зв'язку Notebook 1 ── N Note:
    1. back_populates з обох боків        (як у tables.py)
    2. два relationship без back_populates
    3. backref — relationship лише з одного боку, другий створюється сам

Запуск:  python 13_back_populates.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 13_back_populates.py
"""
import warnings
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import ForeignKey, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, configure_mappers, mapped_column, relationship, sessionmaker

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def build(variant: int):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        if variant == 1:
            notes: Mapped[list["Note"]] = relationship(back_populates="notebook")
        elif variant == 2:
            notes: Mapped[list["Note"]] = relationship()
        else:
            notes: Mapped[list["Note"]] = relationship(backref="notebook")   # Note.notebook з'явиться сам

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        if variant == 1:
            notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
        elif variant == 2:
            notebook: Mapped[Notebook | None] = relationship()

    return Base, Notebook, Note


def make_app(Base, Notebook, Note) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        with quiet():
            Base.metadata.drop_all(engine)
            Base.metadata.create_all(engine)
            with SessionLocal() as s:
                s.add(Notebook(title="Робота"))
                s.commit()
        yield
        with quiet():
            Base.metadata.drop_all(engine)

    app = FastAPI(lifespan=lifespan)
    install(app)

    def get_session() -> Iterator[Session]:
        with SessionLocal() as session:
            yield session

    @app.post("/notebooks/{nb_id}/notes", status_code=201)
    def add_note(nb_id: int, session: Annotated[Session, Depends(get_session)]) -> dict:
        """Django: nb.notes.add(draft) / Note.objects.create(notebook=nb, ...)."""
        work = session.get(Notebook, nb_id)
        draft = Note(title="Чернетка")
        work.notes.append(draft)
        before = draft.notebook.title if draft.notebook else None
        session.commit()
        return {"до commit: draft.notebook": before,
                "після commit: draft.notebook_id": draft.notebook_id,
                "draft.notebook": draft.notebook.title}

    return app


TITLES = {1: "back_populates з обох боків", 2: "два relationship БЕЗ back_populates",
          3: "backref — relationship лише в Notebook"}

print(f"=== база: {DB_NAME}")
for variant in (1, 2, 3):
    print(f"\n--- {variant}. {TITLES[variant]}")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Base, Notebook, Note = build(variant)
        configure_mappers()
        with TestClient(make_app(Base, Notebook, Note), raise_server_exceptions=False) as client:
            send(client, "POST", "/notebooks/1/notes")
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message).split(" If this is not")[0])
engine.dispose()
