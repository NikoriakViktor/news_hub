"""Annotated: колонка-шаблон, яку описують один раз і використовують у кожній таблиці.

    intpk      = Annotated[int, mapped_column(primary_key=True)]
    created_at = Annotated[datetime, mapped_column(server_default=func.now())]

Той самий Annotated, що й у FastAPI (Annotated[str, Query(...)]): тип + додаткові налаштування.

Запуск:  python -W always 07_annotated.py
"""
import datetime
import time
import warnings
from typing import Annotated

from sqlalchemy import DateTime, String, create_engine, func, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.schema import CreateTable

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


print("--- DDL для PostgreSQL")
for t in (Notebook, Note):
    print(str(CreateTable(t.__table__).compile(dialect=postgresql.psycopg.dialect())).strip(), "\n")

print("--- колонки різних таблиць — різні об'єкти:", Notebook.__table__.c.id is not Note.__table__.c.id)

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)
with Session(engine) as s:
    s.add(Note(title="Купити молоко"))
    s.commit()
    note = s.scalars(select(Note)).one()
    before = note.updated_at
    time.sleep(1.1)                                       # SQLite рахує CURRENT_TIMESTAMP до секунди
    note.title = "Купити молоко і хліб"
    s.commit()
    print("--- updated_at:", before, "→", note.updated_at)

print("--- onupdate=datetime.datetime.utcnow (як у прикладі) на Python 3.12+:")
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    value = datetime.datetime.utcnow()
for w in caught:
    print(f"{w.category.__name__}: {w.message}")
print("значення:", repr(value), "— без поясу")
print("замість нього:", repr(datetime.datetime.now(datetime.UTC).replace(microsecond=0)))
