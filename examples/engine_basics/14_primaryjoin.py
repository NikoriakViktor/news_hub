"""Фільтрований зв'язок: primaryjoin — «лише закріплені нотатки записника».

    pinned_notes = relationship(primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)")

Три варіанти:
    A. primaryjoin + back_populates — як у поширеному прикладі (resumes_parttime з back_populates="worker")
    B. primaryjoin + viewonly=True + order_by — лише для читання
    C. без нового relationship: selectinload(Notebook.notes.and_(Note.is_pinned)) прямо в запиті

Запуск:  python 14_primaryjoin.py
"""
import warnings

from sqlalchemy import ForeignKey, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, configure_mappers, mapped_column, relationship, selectinload


def build(variant: str):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notes: Mapped[list["Note"]] = relationship(back_populates="notebook", order_by="Note.id")
        if variant == "A":
            pinned_notes: Mapped[list["Note"]] = relationship(
                back_populates="notebook",
                primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
            )
        elif variant == "B":
            pinned_notes: Mapped[list["Note"]] = relationship(
                primaryjoin="and_(Notebook.id == Note.notebook_id, Note.is_pinned == True)",
                order_by="Note.id.desc()",
                viewonly=True,
            )

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        is_pinned: Mapped[bool] = mapped_column(default=False)
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        notebook: Mapped["Notebook | None"] = relationship(back_populates="notes")

    return Base, Notebook, Note


def setup(variant):
    Base, Notebook, Note = build(variant)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        s.add(Notebook(title="Робота", notes=[Note(title="Звіт", is_pinned=True), Note(title="Дзвінок"),
                                             Note(title="План", is_pinned=True)]))
        s.commit()
    sql: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda c, cur, st, p, ctx, em: sql.append(" ".join(st.split())))
    return engine, Notebook, Note, sql


print("=== A. primaryjoin + back_populates (як resumes_parttime на відео)")
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    engine, Notebook, Note, sql = setup("A")
    with Session(engine) as s:
        nb = s.scalars(select(Notebook)).one()
        print("    pinned_notes →", [n.title for n in nb.pinned_notes])
        try:
            nb.pinned_notes.append(Note(title="Чернетка", is_pinned=False))
            s.commit()
            print("    append у pinned_notes: без помилки")
        except ValueError as e:
            print("    append у pinned_notes → ValueError:", str(e).replace(" at 0x", " at 0x…").split(" at 0x…")[0] + " at 0x…>" + str(e).split(">", 1)[1])
    with Session(engine) as s:
        nb = s.scalars(select(Notebook)).one()
        print("    після перечитування pinned_notes →", [n.title for n in nb.pinned_notes])
        print("    а notes →", [(n.title, n.is_pinned) for n in nb.notes])
for w in caught:
    print("   ", type(w.message).__name__ + ":", str(w.message).split(" If this is not")[0][:260])

print("\n=== B. primaryjoin + viewonly=True + order_by")
engine, Notebook, Note, sql = setup("B")
with Session(engine) as s:
    sql.clear()
    nb = s.scalars(select(Notebook).options(selectinload(Notebook.pinned_notes))).one()
    print("    pinned_notes →", [n.title for n in nb.pinned_notes])
    for q in sql:
        print("    SQL:", q)
    try:
        nb.pinned_notes.append(Note(title="Чернетка"))
        s.commit()
        print("    append «Чернетка» у viewonly: помилки немає, але в базі записника →",
              [n.title for n in s.scalars(select(Note).where(Note.notebook_id == nb.id))])
    except Exception as e:
        print("   ", type(e).__name__ + ":", str(e)[:200])

print("\n=== C. без окремого relationship: .and_() у запиті")
engine, Notebook, Note, sql = setup("C")
with Session(engine) as s:
    sql.clear()
    nb = s.scalars(select(Notebook).options(selectinload(Notebook.notes.and_(Note.is_pinned)))).one()
    print("    notes (лише закріплені в цьому запиті) →", [n.title for n in nb.notes])
    for q in sql:
        print("    SQL:", q)
