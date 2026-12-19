"""__repr__ в Base: один раз для всіх моделей. І Annotated[str, 256] через type_annotation_map.

    repr_cols_num = 3      показати перші N колонок
    repr_cols = ("title",) і ще ці — для конкретної моделі

Запуск:  python 12_repr.py
"""
from typing import Annotated

from sqlalchemy import ForeignKey, String, create_engine, event, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship
from sqlalchemy.orm.exc import DetachedInstanceError
from sqlalchemy.schema import CreateTable

str_256 = Annotated[str, 256]                     # мітка типу: «рядок до 256»


class Base(DeclarativeBase):
    type_annotation_map = {str_256: String(256)}  # мітка → тип колонки

    repr_cols_num = 3
    repr_cols: tuple[str, ...] = ()

    def __repr__(self) -> str:
        """Лише колонки: relationship у repr може піти в базу (див. крок 4)."""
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


print("--- 1. str_256 → VARCHAR(256)")
print(str(CreateTable(Note.__table__).compile(dialect=postgresql.psycopg.dialect())).strip(), "\n")

print("--- 2. repr без власного __repr__")
print(NoReprNote(id=1, title="Купити молоко"), "\n")

engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)
SQL: list[str] = []
event.listen(engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: SQL.append(" ".join(st.split())))

with Session(engine) as s:
    s.add(Notebook(title="Робота", notes=[Note(title="Звіт"), Note(title="Дзвінок", done=True)]))
    s.commit()

print("--- 3. repr з Base: repr_cols_num і repr_cols")
with Session(engine) as s:
    nb = s.scalars(select(Notebook)).one()
    notes = s.scalars(select(Note)).all()
    print(nb)
    print(notes, "\n")

print("--- 4. А якщо в repr показати relationship (note.notebook)?")
with Session(engine) as s:
    note = s.scalars(select(Note).where(Note.title == "Звіт")).one()
    SQL.clear()
    print(f"<Note id={note.id} notebook={note.notebook!r}>")
    print("    додаткових SQL лише заради repr:", len(SQL))
    for q in SQL:
        print("   ", q)
note2 = None
with Session(engine) as s:
    note2 = s.scalars(select(Note).where(Note.title == "Дзвінок")).one()
print("    той самий repr після закриття сесії:")
try:
    print(f"<Note id={note2.id} notebook={note2.notebook!r}>")
except DetachedInstanceError as e:
    print("   ", type(e).__name__ + ":", str(e).split(" (Background")[0])
print("    а repr з Base після закриття сесії:", note2)
