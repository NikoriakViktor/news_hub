"""Як завантажити зв'язані об'єкти: lazy (N+1), joinedload, selectinload — і скільки SQL іде в базу.

Записники й нотатки: Notebook 1 ── N Note (як WorkersOrm.resumes у поширеному прикладі).

Запуск:  python 09_loading.py
"""
import logging

from sqlalchemy import ForeignKey, String, create_engine, event, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, joinedload, mapped_column, relationship, selectinload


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


engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)

SQL: list[str] = []


@event.listens_for(engine, "before_cursor_execute")
def _count(conn, cursor, statement, parameters, context, executemany):
    SQL.append(" ".join(statement.split()))


with Session(engine) as s:
    s.add_all([
        Notebook(title="Робота", notes=[Note(title="Звіт"), Note(title="Дзвінок")]),
        Notebook(title="Дім", notes=[Note(title="Купити молоко")]),
        Notebook(title="Навчання", notes=[Note(title="FastAPI"), Note(title="SQLAlchemy"), Note(title="Alembic")]),
    ])
    s.commit()


def run(label, fn):
    SQL.clear()
    with Session(engine) as s:
        try:
            result = fn(s)
            print(f"--- {label}: запитів {len(SQL)}")
            for q in SQL:
                print("   ", q[:150] + ("…" if len(q) > 150 else ""))
            print("    →", result)
        except InvalidRequestError as e:
            print(f"--- {label}: {type(e).__name__}")
            print("   ", str(e).split(" (Background")[0])
    print()


def titles(notebooks):
    return [(nb.title, [n.title for n in nb.notes]) for nb in notebooks]


run("1. lazy (за замовчуванням): N+1",
    lambda s: titles(s.scalars(select(Notebook)).all()))

run("2. joinedload на колекції БЕЗ .unique()",
    lambda s: titles(s.execute(select(Notebook).options(joinedload(Notebook.notes))).scalars().all()))

run("3. joinedload на колекції з .unique()",
    lambda s: titles(s.execute(select(Notebook).options(joinedload(Notebook.notes))).unique().scalars().all()))

run("4. joinedload: що повернув би JOIN без unique — рядків стільки, скільки нотаток",
    lambda s: s.execute(select(Notebook.title, Note.title).join(Notebook.notes)).all())

run("5. selectinload на колекції — другий запит з IN (…)",
    lambda s: titles(s.scalars(select(Notebook).options(selectinload(Notebook.notes))).all()))

run("6. joinedload на «один» (Note.notebook) — unique не потрібен",
    lambda s: [(n.title, n.notebook.title) for n in s.scalars(select(Note).options(joinedload(Note.notebook))).all()])
