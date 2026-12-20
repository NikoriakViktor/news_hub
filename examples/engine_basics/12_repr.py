"""__repr__ в Base для логів ендпоінтів: один раз для всіх моделей. І Annotated[str, 256] через type_annotation_map.

Історія: Дмитро друкує в лог список нотаток, щоб перевірити перенесення даних, і бачить лише адреси
в пам'яті (розділ 11+).

Біль: у лозі сервера «loaded <__main__.NoReprNote object at 0x7f…>» — не видно, яка це нотатка; а
«зручний» repr, що показує note.notebook, у кожному лог-рядку робить ще один SELECT, а в коді, де
сесію вже закрито (допоміжна функція з власним with SessionLocal()), — падає з DetachedInstanceError і
перетворює звичайний лог на 500. У Django __str__ моделі теж може піти в базу (self.notebook.title).
SQLAlchemy: __repr__ пишуть один раз у Base — лише колонки (repr_cols_num / repr_cols), без relationship;
такий repr не ходить у базу і працює після закриття сесії. Тут же Annotated[str, 256] + type_annotation_map —
мітка типу, яка стає VARCHAR(256).
Межа: колонки після commit() з expire_on_commit=True теж «протухають» — repr тоді перечитає їх SELECT-ом
(або впаде на від'єднаному об'єкті); repr — для людей у лозі, а не для JSON (для JSON — response_model, 18_dto.py).

    repr_cols_num = 3      показати перші N колонок
    repr_cols = ("title",) і ще ці — для конкретної моделі

Запуск:  python 12_repr.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 12_repr.py
"""
import logging
import re
import sys
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import ForeignKey, String, create_engine, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker
from sqlalchemy.schema import CreateTable

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch

str_256 = Annotated[str, 256]                     # мітка типу: «рядок до 256»


class Base(DeclarativeBase):
    type_annotation_map = {str_256: String(256)}  # мітка → тип колонки

    repr_cols_num = 3
    repr_cols: tuple[str, ...] = ()

    def __repr__(self) -> str:
        """Лише колонки: relationship у repr може піти в базу (див. блок 4)."""
        cols = [f"{col}={getattr(self, col)!r}"
                for idx, col in enumerate(self.__table__.columns.keys())
                if col in self.repr_cols or idx < self.repr_cols_num]
        return f"<{self.__class__.__name__} {', '.join(cols)}>"


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str_256]
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")


class Note(Base):
    __tablename__ = "notes"
    repr_cols_num = 2
    repr_cols = ("done",)

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str_256]
    content: Mapped[str] = mapped_column(default="")
    notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
    done: Mapped[bool] = mapped_column(default=False)
    notebook: Mapped[Notebook | None] = relationship(back_populates="notes")


class Plain(DeclarativeBase):
    pass


class NoReprNote(Plain):
    __tablename__ = "plain_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))


# лог сервера: рядки «лог: …»
log = logging.getLogger("notes.api")
_h = logging.StreamHandler(sys.stdout)
_h.setFormatter(logging.Formatter("    лог: %(message)s"))
log.addHandler(_h)
log.setLevel(logging.INFO)
log.propagate = False

engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        for md in (Base.metadata, Plain.metadata):
            md.drop_all(engine)
            md.create_all(engine)
        with SessionLocal() as s:
            s.add(Notebook(title="Робота", notes=[Note(title="Звіт"), Note(title="Дзвінок", done=True)]))
            s.add(NoReprNote(title="Купити молоко"))
            s.commit()
    yield
    with quiet():
        Base.metadata.drop_all(engine)
        Plain.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def fetch_note(note_id: int) -> Note:
    """Допоміжна функція з ВЛАСНОЮ сесією: повертає об'єкт, а сесію закриває."""
    with SessionLocal() as s:
        return s.get(Note, note_id)


@app.get("/plain/{note_id}")
def plain_note(note_id: int, session: SessionDep) -> dict:
    note = session.get(NoReprNote, note_id)
    log.info("завантажили %s", re.sub(r"0x[0-9a-f]+", "0x…", repr(note)))
    return {"id": note.id, "title": note.title}


@app.get("/notebooks/{nb_id}")
def get_notebook(nb_id: int, session: SessionDep) -> dict:
    nb = session.get(Notebook, nb_id)
    notes = session.scalars(select(Note).where(Note.notebook_id == nb_id).order_by(Note.id)).all()
    log.info("завантажили %r", nb)
    log.info("нотатки %r", notes)
    return {"title": nb.title, "notes": [n.title for n in notes]}


@app.get("/notes/{note_id}/log-relationship")
def note_log_relationship(note_id: int, session: SessionDep) -> dict:
    """repr, що показує зв'язок: лише заради рядка в лозі — ще один SELECT."""
    note = session.get(Note, note_id)
    log.info("<Note id=%s notebook=%r>", note.id, note.notebook)
    return {"id": note.id, "title": note.title}


@app.get("/notes/{note_id}/log-detached")
def note_log_detached(note_id: int) -> dict:
    note = fetch_note(note_id)                                  # сесію вже закрито
    log.info("<Note id=%s notebook=%r>", note.id, note.notebook)
    return {"id": note.id, "title": note.title}


@app.get("/notes/{note_id}/log-detached-base")
def note_log_detached_base(note_id: int) -> dict:
    note = fetch_note(note_id)
    log.info("завантажили %r", note)                            # repr з Base: лише колонки
    return {"id": note.id, "title": note.title}


print("--- 1. str_256 → VARCHAR(256)")
print(str(CreateTable(Note.__table__).compile(dialect=postgresql.psycopg.dialect())).strip())

print(f"\n=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 2. repr без власного __repr__: у лозі нічого не зрозуміло")
    send(client, "GET", "/plain/1")
    print("\n=== 3. repr з Base: repr_cols_num і repr_cols")
    send(client, "GET", "/notebooks/1")
    print("\n=== 4. А якщо в repr показати relationship (note.notebook)?")
    send(client, "GET", "/notes/1/log-relationship")
    print("\n    той самий лог, коли сесію вже закрила допоміжна функція:")
    send(client, "GET", "/notes/2/log-detached")
    print("\n    а repr з Base після закриття сесії:")
    send(client, "GET", "/notes/2/log-detached-base")
