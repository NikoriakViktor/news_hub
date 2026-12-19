"""contains_eager з лімітом: «у кожному записнику — лише N останніх нотаток».

    subq = (select(Note.id).where(Note.notebook_id == Notebook.id)
            .order_by(Note.id.desc()).limit(2)
            .scalar_subquery().correlate(Notebook))
    select(Notebook).join(Note, Note.id.in_(subq)).options(contains_eager(Notebook.notes))

Також: чому order_by(Notebook.id) у підзапиті не працює, декартів добуток від
select_from(кількох таблиць) і ланцюжок joinedload(...).joinedload(...).

Запуск:  python 16_eager_limit.py                       (SQLite)
         DATABASE_URL=postgresql+psycopg://… python 16_eager_limit.py
"""
import os
import warnings

from sqlalchemy import Column, ForeignKey, String, Table, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, contains_eager, joinedload, mapped_column, relationship


class Base(DeclarativeBase):
    pass


note_tags = Table("note_tags", Base.metadata,
                  Column("note_id", ForeignKey("notes.id"), primary_key=True),
                  Column("tag_id", ForeignKey("tags.id"), primary_key=True))


class Notebook(Base):
    __tablename__ = "notebooks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))
    notes: Mapped[list["Note"]] = relationship(back_populates="notebook")


class Note(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(50))
    notebook_id: Mapped[int] = mapped_column(ForeignKey("notebooks.id"))
    notebook: Mapped[Notebook] = relationship(back_populates="notes")
    tags: Mapped[list["Tag"]] = relationship(secondary=note_tags)


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(30))


url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
engine = create_engine(url)
Base.metadata.drop_all(engine)
engine.dispose()
Base.metadata.create_all(engine)
with Session(engine) as s:
    urgent, idea = Tag(name="терміново"), Tag(name="ідея")
    s.add_all([
        Notebook(title="Робота", notes=[Note(title="Звіт", tags=[urgent]), Note(title="Дзвінок"),
                                       Note(title="План", tags=[idea, urgent])]),
        Notebook(title="Дім", notes=[Note(title="Молоко"), Note(title="Хліб", tags=[urgent]),
                                    Note(title="Сир"), Note(title="Ремонт", tags=[idea])]),
    ])
    s.commit()

SQL: list[str] = []
event.listen(engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: SQL.append(" ".join(st.split())))
print("база:", engine.dialect.name)
show = lambda nbs: [(nb.title, sorted((n.id, n.title) for n in nb.notes)) for nb in nbs]


def last_notes(order_col):
    subq = (select(Note.id).where(Note.notebook_id == Notebook.id)
            .order_by(order_col).limit(2)
            .scalar_subquery().correlate(Notebook))
    return (select(Notebook).join(Note, Note.id.in_(subq))
            .options(contains_eager(Notebook.notes)).order_by(Notebook.id))


print("\n--- 1. По 2 останні нотатки: order_by(Note.id.desc()) у підзапиті")
with Session(engine) as s:
    SQL.clear()
    print("    →", show(s.execute(last_notes(Note.id.desc())).unique().scalars().all()))
    print("    запитів:", len(SQL))
    print("    SQL:", SQL[0])

print("\n--- 2. Те саме, але order_by(Notebook.id.desc()) у підзапиті")
with Session(engine) as s:
    try:
        print("    →", show(s.execute(last_notes(Notebook.id.desc())).unique().scalars().all()))
        print("    у межах одного записника Notebook.id однаковий → нотатки не відсортовано, «останні» не гарантовано")
    except Exception as e:
        print("   ", type(e).__name__ + ":", str(e).split("\n")[0])

print("\n--- 3. select_from(кількох таблиць) без умови з'єднання")
with Session(engine) as s, warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    rows = s.execute(select(Notebook.title, Note.title).select_from(Notebook, Note)).all()
    print("    рядків:", len(rows), "(2 записники × 7 нотаток — кожен з кожним)")
for w in caught:
    print("   ", type(w.message).__name__ + ":", str(w.message)[:230])

print("\n--- 4. Ланцюжок: записник → нотатки → теги")
with Session(engine) as s:
    SQL.clear()
    q = select(Notebook).options(joinedload(Notebook.notes).joinedload(Note.tags)).order_by(Notebook.id)
    nbs = s.execute(q).unique().scalars().all()
    for nb in nbs:
        print("   ", nb.title, [(n.title, [t.name for t in n.tags]) for n in sorted(nb.notes, key=lambda n: n.id)])
    print("    запитів:", len(SQL))
    print("    SQL:", SQL[0][:230] + "…")

Base.metadata.drop_all(engine)
engine.dispose()
