"""Annotated для колонок у FastAPI-проєкті: шаблон колонки описують один раз — і кожна модель, і кожен ендпоінт отримують те саме.

Історія: Третє питання Тараса — про повтори: id, title, created_at, updated_at переписані в кожному класі.
Дмитро описує шаблони колонок один раз на проєкт (розділ 11+).

Біль: у застосунку п'ять таблиць, і в кожній id, title, created_at, updated_at переписані руками —
десь забули timezone=True, десь onupdate, і PATCH в одній таблиці оновлює updated_at, а в іншій ні.
У Django це вирішує абстрактна модель (class TimeStamped(models.Model): class Meta: abstract = True).
SQLAlchemy: intpk = Annotated[int, mapped_column(primary_key=True)], created_at / updated_at —
так само; type_annotation_map у Base робить КОЖЕН datetime з поясом. Той самий Annotated, що й у FastAPI
(Annotated[Session, Depends(get_session)]): тип + додаткові налаштування.
Межа: шаблон — це лише колонка (не зв'язки, не __table_args__); а default=datetime.utcnow з чужих
прикладів на Python 3.12+ дає DeprecationWarning і час без поясу — у JSON клієнт отримає рядок без «Z» (блок 3).

    intpk      = Annotated[int, mapped_column(primary_key=True)]
    created_at = Annotated[datetime, mapped_column(server_default=func.now())]

Запуск:  python 07_annotated.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 07_annotated.py
"""
import datetime
import time
import warnings
from collections.abc import Iterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict
from sqlalchemy import DateTime, String, create_engine, func
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.schema import CreateTable

from http_trace import DB_NAME, URL, install, memory_sqlite, quiet, send, watch

# ── шаблони колонок: один раз на проєкт ─────────────────────────────────────
intpk = Annotated[int, mapped_column(primary_key=True)]
str200 = Annotated[str, mapped_column(String(200))]
created_at = Annotated[datetime.datetime, mapped_column(server_default=func.now())]
updated_at = Annotated[datetime.datetime, mapped_column(server_default=func.now(), onupdate=func.now())]


class Base(DeclarativeBase):
    type_annotation_map = {datetime.datetime: DateTime(timezone=True)}    # кожен datetime — з поясом


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[intpk]
    title: Mapped[str200]
    created_at: Mapped[created_at]


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[intpk]
    title: Mapped[str200]
    content: Mapped[str] = mapped_column(default="")     # Annotated і звичайний mapped_column разом
    created_at: Mapped[created_at]
    updated_at: Mapped[updated_at]


class Reminder(Base):
    """Як у поширеному прикладі: default=datetime.datetime.utcnow і DateTime без поясу."""
    __tablename__ = "reminders"
    id: Mapped[intpk]
    remind_at: Mapped[datetime.datetime] = mapped_column(DateTime, default=datetime.datetime.utcnow)


engine = create_engine(URL, echo=True, **memory_sqlite(URL))
watch(engine)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@asynccontextmanager
async def lifespan(app: FastAPI):
    with quiet():
        Base.metadata.drop_all(engine)
        Base.metadata.create_all(engine)
    yield
    with quiet():
        Base.metadata.drop_all(engine)
    engine.dispose()


app = FastAPI(lifespan=lifespan)
install(app)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]             # Annotated і тут: тип + Depends


class NoteIn(BaseModel):
    title: str


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    created_at: datetime.datetime
    updated_at: datetime.datetime


@app.post("/notes", status_code=201)
def create_note(data: NoteIn, session: SessionDep) -> NoteOut:
    note = Note(title=data.title)
    session.add(note)
    session.commit()                       # created_at/updated_at ставить база; INSERT … RETURNING їх повертає
    return NoteOut.model_validate(note)


@app.patch("/notes/{note_id}")
def rename_note(note_id: int, data: NoteIn, session: SessionDep) -> NoteOut:
    note = session.get(Note, note_id)
    note.title = data.title
    session.commit()                       # onupdate з шаблону updated_at → updated_at=now() в UPDATE
    return NoteOut.model_validate(note)    # нове updated_at знає лише база → SQLAlchemy перечитає його SELECT-ом


@app.post("/reminders", status_code=201)
def create_reminder(session: SessionDep) -> dict:
    reminder = Reminder()
    session.add(reminder)
    session.commit()
    return {"remind_at": reminder.remind_at, "repr": repr(reminder.remind_at)}


print("--- DDL для PostgreSQL: шаблони перетворились на колонки")
for t in (Notebook, Note):
    print(str(CreateTable(t.__table__).compile(dialect=postgresql.psycopg.dialect())).strip(), "\n")
print("--- колонки різних таблиць — різні об'єкти:", Notebook.__table__.c.id is not Note.__table__.c.id)

print(f"\n=== база: {DB_NAME}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. POST: created_at і updated_at ставить база (server_default з шаблону)")
    send(client, "POST", "/notes", json={"title": "Купити молоко"})
    time.sleep(1.1)                                       # SQLite рахує CURRENT_TIMESTAMP до секунди
    print("\n=== 2. PATCH: updated_at оновлює onupdate з шаблону")
    send(client, "PATCH", "/notes/1", json={"title": "Купити молоко і хліб"})

    print("\n=== 3. default=datetime.datetime.utcnow (як у прикладі) на Python 3.12+")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        send(client, "POST", "/reminders")
    for w in caught:
        print(f"    {w.category.__name__}: {w.message}")
    print("    значення без поясу → у JSON немає «Z» чи «+00:00»; клієнт не знає, що це UTC")
    print("    замість нього: default=lambda: datetime.datetime.now(datetime.UTC) і DateTime(timezone=True)")
