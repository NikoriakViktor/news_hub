"""__table_args__: індекси й обмеження таблиці (Django: class Meta: indexes / constraints).

    __table_args__ = (
        Index("ix_notes_title", "title"),
        CheckConstraint("priority > 0", name="ck_notes_priority_positive"),
        UniqueConstraint("notebook_id", "title", name="uq_notes_notebook_title"),
    )

Запуск:  python 17_table_args.py                       (SQLite)
         DATABASE_URL=postgresql+psycopg://… python 17_table_args.py
"""
import os

from sqlalchemy import (CheckConstraint, ForeignKey, Index, String, UniqueConstraint, create_engine, select, text)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from sqlalchemy.schema import CreateIndex, CreateTable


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
    priority: Mapped[int | None]                                      # як compensation: Optional[int]
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))


url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
engine = create_engine(url)
print("база:", engine.dialect.name)

print("\n--- 1. DDL з __table_args__")
print(str(CreateTable(Note.__table__).compile(engine)).strip())
for ix in sorted(Note.__table__.indexes | Notebook.__table__.indexes, key=lambda i: i.name):
    print(str(CreateIndex(ix).compile(engine)).strip())

Base.metadata.drop_all(engine)
Base.metadata.create_all(engine)
with Session(engine) as s:
    s.add(Notebook(id=1, title="Робота"))
    s.commit()


def try_insert(label, **values):
    with Session(engine) as s:
        try:
            s.add(Note(notebook_id=1, **values))
            s.commit()
            print(f"    {label:34} → записано")
        except IntegrityError as e:
            print(f"    {label:34} → IntegrityError: {str(e.orig).splitlines()[0]}")


print("\n--- 2. Що пропускає база")
try_insert("priority=2", title="Звіт", priority=2)
try_insert("priority=-1", title="План", priority=-1)
try_insert("priority=None", title="Дзвінок", priority=None)
try_insert("той самий title у тому ж записнику", title="Звіт", priority=1)

print("\n--- 3. Чи використовує база індекс (EXPLAIN)")
with Session(engine) as s:
    for i in range(500):
        s.add(Note(notebook_id=1, title=f"нотатка {i}", priority=1))
    s.commit()
    if engine.dialect.name == "postgresql":
        s.execute(text("ANALYZE notes"))
        plan = s.execute(text("EXPLAIN SELECT id FROM notes WHERE title = 'нотатка 7'")).scalars().all()
    else:
        plan = [r[-1] for r in s.execute(text("EXPLAIN QUERY PLAN SELECT id FROM notes WHERE title = 'нотатка 7'"))]
    for line in plan:
        print("   ", line)

Base.metadata.drop_all(engine)
engine.dispose()
