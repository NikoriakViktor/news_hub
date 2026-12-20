"""Що повертає запит — і що з цього може віддати ендпоінт: Row, scalars(), scalar(), first(), one(), one_or_none(), get(), mappings().

Історія: Дмитро вибирає, що саме віддати з ендпоінта нотаток: рядки Row, об'єкти чи словники, і що робити,
коли нотатки з таким id немає (розділ 10).

Біль: ендпоінт з response_model=list[NoteOut] повертає session.execute(select(NoteRow)).all() — і
отримує 500, бо в списку не нотатки, а рядки Row з ОДНИМ елементом; або .one() на відсутньому id дає 500
замість 404. У Django Note.objects.all() завжди дає об'єкти, а .get() кидає DoesNotExist, який
get_object_or_404 перетворює на 404. SQLAlchemy розрізняє: execute() → Row (кортеж), .scalars() /
session.scalars() → перший елемент кожного рядка (самі об'єкти), кілька колонок → Row з атрибутами
(Pydantic читає їх через from_attributes), scalar() → одне значення, one_or_none() / get() → None
(ендпоінт робить 404), one() → NoResultFound / MultipleResultsFound.
Межа: SQLAlchemy не знає про HTTP — 404 і 409 вирішує ендпоінт (або обробник винятків), а
scalars() на кількох колонках мовчки лишає ПЕРШУ колонку.

    session.execute(select(NoteRow))   → рядки Row, кожен — кортеж з ОДНОГО об'єкта: (NoteRow,)
    .scalars()                         → бере з кожного рядка перший елемент → самі об'єкти
    session.scalars(select(...))       → те саме коротше

Запуск:  python 08_results.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 08_results.py
"""
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, create_engine, func, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch


class Base(DeclarativeBase):
    pass


class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(default=False)

    def __repr__(self) -> str:
        return f"NoteRow(id={self.id}, title={self.title!r})"


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
        with SessionLocal() as session:
            session.add_all([NoteRow(title="Купити молоко"), NoteRow(title="Вивчити FastAPI"),
                             NoteRow(title="Подзвонити мамі", done=True)])
            session.commit()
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


def show(label: str, value) -> None:
    """Що отримав Python у ендпоінті — до того, як FastAPI перетворить це на JSON."""
    print(f"    у Python ({label}): {value!r}")


@app.get("/notes/rows")
def notes_rows(session: SessionDep) -> list[NoteOut]:
    rows = session.execute(select(NoteRow)).all()
    show("execute().all()", rows)
    print("    rows[0]:", rows[0], "| тип:", type(rows[0]).__name__, "| rows[0][0]:", rows[0][0])
    return rows                                           # Row не має id і title → відповідь не пройде перевірку


@app.get("/notes")
def notes_scalars(session: SessionDep) -> list[NoteOut]:
    """Django: Note.objects.all()."""
    show("execute(...).scalars().all()", session.execute(select(NoteRow).order_by(NoteRow.id)).scalars().all())
    notes = session.scalars(select(NoteRow).order_by(NoteRow.id)).all()   # те саме коротше
    show("session.scalars(...).all()", notes)
    return notes


@app.get("/notes/columns")
def notes_columns(session: SessionDep) -> list[NoteOut]:
    """Django: Note.objects.values_list("id", "title"). Row з атрибутами id і title — from_attributes читає їх."""
    rows = session.execute(select(NoteRow.id, NoteRow.title).order_by(NoteRow.id)).all()
    show("execute(select(id, title))", rows)
    show("scalars(select(id, title))", session.scalars(select(NoteRow.id, NoteRow.title).order_by(NoteRow.id)).all())
    return rows


@app.get("/notes/raw-ids")
def notes_raw_ids(session: SessionDep) -> list[int]:
    show("execute(text(...))", session.execute(text("SELECT id FROM notes ORDER BY id")).all())
    return session.execute(text("SELECT id FROM notes ORDER BY id")).scalars().all()


@app.get("/notes/count")
def notes_count(session: SessionDep) -> dict:
    """Django: Note.objects.count()."""
    return {"count": session.scalar(select(func.count()).select_from(NoteRow))}


@app.get("/notes/first-done")
def first_done(session: SessionDep) -> NoteOut | None:
    """Django: Note.objects.filter(done=True).first()."""
    return session.scalars(select(NoteRow).where(NoteRow.done).order_by(NoteRow.id)).first()


@app.get("/notes/{note_id}")
def get_note(note_id: int, session: SessionDep) -> NoteOut:
    """Django: get_object_or_404(Note, pk=note_id). one_or_none() → None → 404 вирішує ендпоінт."""
    note = session.scalars(select(NoteRow).where(NoteRow.id == note_id)).one_or_none()
    if note is None:
        raise HTTPException(status_code=404, detail="Нотатку не знайдено")
    return note


@app.get("/notes/{note_id}/get")
def get_note_by_pk(note_id: int, session: SessionDep) -> NoteOut:
    """session.get — за первинним ключем; спершу дивиться в сесію, потім у базу."""
    note = session.get(NoteRow, note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Нотатку не знайдено")
    return note


@app.get("/notes/{note_id}/twice")
def get_note_twice(note_id: int, session: SessionDep) -> NoteOut:
    """Два get() в одній сесії: другий бере об'єкт з identity map сесії — без SQL."""
    first = session.get(NoteRow, note_id)
    second = session.get(NoteRow, note_id)
    print("    той самий об'єкт:", first is second)
    return second


@app.get("/notes/{note_id}/one")
def get_note_one(note_id: int, session: SessionDep) -> NoteOut:
    """.one() без обробки: немає рядка → NoResultFound → 500."""
    return session.scalars(select(NoteRow).where(NoteRow.id == note_id)).one()


@app.get("/notes-one")
def all_notes_one(session: SessionDep) -> NoteOut:
    """.one() на запиті без фільтра: рядків три → MultipleResultsFound → 500."""
    return session.scalars(select(NoteRow)).one()


@app.get("/notes-mappings")
def notes_mapping(session: SessionDep) -> dict:
    """mappings() — рядок як словник."""
    row = session.execute(select(NoteRow.id, NoteRow.title).order_by(NoteRow.id)).mappings().first()
    show("mappings().first()", row)
    return dict(row)


print(f"=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. execute(select(NoteRow)).all() — рядки Row, а не нотатки → відповідь не проходить response_model")
    send(client, "GET", "/notes/rows")
    print("\n=== 2. execute(...).scalars().all() і session.scalars(...).all() — перший елемент кожного рядка: самі об'єкти")
    send(client, "GET", "/notes")
    print("\n=== 3. Кілька колонок: execute — Row з атрибутами, scalars — лише ПЕРША колонка")
    send(client, "GET", "/notes/columns")
    print("\n=== 4. Сирий SQL: те саме з text()")
    send(client, "GET", "/notes/raw-ids")
    print("\n=== 5. Одне значення і один об'єкт")
    send(client, "GET", "/notes/count")
    send(client, "GET", "/notes/first-done")
    send(client, "GET", "/notes/2")
    print("\n=== 6. Немає такого id: one_or_none() і get() → 404; one() → 500")
    send(client, "GET", "/notes/99")
    send(client, "GET", "/notes/99/get")
    send(client, "GET", "/notes/99/one")
    send(client, "GET", "/notes-one")
    print("\n=== 7. get() двічі в одній сесії: один SELECT (identity map); наступний запит — нова сесія, SQL знову")
    send(client, "GET", "/notes/2/twice")
    send(client, "GET", "/notes/2/get")
    print("\n=== 8. mappings() — рядок як словник")
    send(client, "GET", "/notes-mappings")
