"""Стратегія завантаження в моделі (lazy=...) і contains_eager — зв'язок з власного JOIN.

    relationship(lazy="select")    за замовчуванням: SELECT при першому звертанні (N+1)
    relationship(lazy="selectin")  завжди другим запитом з IN (…) — без options() у кожному запиті
    relationship(lazy="joined")    завжди LEFT OUTER JOIN
    relationship(lazy="raise")     звернення без явного завантаження → помилка (зручно для async)
    options(contains_eager(...))   колекцію заповнює ТВІЙ join — разом з його фільтром

Запуск:  python 15_lazy_contains_eager.py
"""
from sqlalchemy import ForeignKey, String, create_engine, event, select
from sqlalchemy.exc import InvalidRequestError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, contains_eager, mapped_column, relationship


def build(lazy: str):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notes: Mapped[list["Note"]] = relationship(back_populates="notebook", lazy=lazy, order_by="Note.id")

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        is_pinned: Mapped[bool] = mapped_column(default=False)
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        notebook: Mapped["Notebook | None"] = relationship(back_populates="notes")

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add_all([
            Notebook(title="Робота", notes=[Note(title="Звіт", is_pinned=True), Note(title="Дзвінок"),
                                           Note(title="План", is_pinned=True)]),
            Notebook(title="Дім", notes=[Note(title="Купити молоко")]),
        ])
        s.commit()
    sql: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: sql.append(" ".join(st.split())))
    return engine, Notebook, Note, sql


def report(label, sql, result):
    print(f"--- {label}: запитів {len(sql)}")
    for q in sql:
        print("    SQL:", q[:170] + ("…" if len(q) > 170 else ""))
    print("    →", result, "\n")


titles = lambda nbs: [(nb.title, [n.title for n in nb.notes]) for nb in nbs]

for lazy in ("select", "selectin", "joined"):
    engine, Notebook, Note, sql = build(lazy)
    with Session(engine) as s:
        sql.clear()
        try:
            result = titles(s.scalars(select(Notebook)).all())
        except InvalidRequestError as e:
            result = f"{type(e).__name__}: {str(e)[:120]}"
        report(f'lazy="{lazy}", запит просто select(Notebook)', sql, result)

engine, Notebook, Note, sql = build("raise")
with Session(engine) as s:
    nb = s.scalars(select(Notebook)).first()
    try:
        nb.notes
    except InvalidRequestError as e:
        print('--- lazy="raise": звернення до nb.notes без явного завантаження')
        print("    ", type(e).__name__ + ":", str(e).split(" (Background")[0], "\n")

print("=== contains_eager: колекцію заповнює твій JOIN з фільтром")
engine, Notebook, Note, sql = build("select")
with Session(engine) as s:
    sql.clear()
    query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
             .options(contains_eager(Notebook.notes)))
    result = titles(s.execute(query).unique().scalars().all())
    report("join + where(Note.is_pinned) + contains_eager", sql, result)

with Session(engine) as s:
    sql.clear()
    query = select(Notebook).join(Notebook.notes).where(Note.is_pinned)
    result = titles(s.execute(query).unique().scalars().all())
    report("той самий join БЕЗ contains_eager", sql, result)

print("=== Пастка: колекція вже завантажена в цій сесії")
with Session(engine) as s:
    work = s.scalars(select(Notebook).where(Notebook.title == "Робота")).one()
    print("    спершу повні notes:", [n.title for n in work.notes])
    query = (select(Notebook).join(Notebook.notes).where(Note.is_pinned)
             .options(contains_eager(Notebook.notes)))
    s.execute(query).unique().scalars().all()
    print("    після contains_eager з фільтром:", [n.title for n in work.notes])
    s.execute(query.execution_options(populate_existing=True)).unique().scalars().all()
    print("    з populate_existing=True:", [n.title for n in work.notes])
