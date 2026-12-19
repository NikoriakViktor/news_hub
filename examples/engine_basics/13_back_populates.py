"""back_populates: що він робить, що буде без нього, і чим відрізняється backref.

Три варіанти одного зв'язку Notebook 1 ── N Note:
    1. back_populates з обох боків        (як у tables.py)
    2. два relationship без back_populates
    3. backref — relationship лише з одного боку, другий створюється сам

Запуск:  python 13_back_populates.py
"""
import warnings

from sqlalchemy import ForeignKey, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, configure_mappers, mapped_column, relationship


def build(variant: int):
    class Base(DeclarativeBase):
        pass

    class Notebook(Base):
        __tablename__ = "notebooks"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        if variant == 1:
            notes: Mapped[list["Note"]] = relationship(back_populates="notebook")
        elif variant == 2:
            notes: Mapped[list["Note"]] = relationship()
        else:
            notes: Mapped[list["Note"]] = relationship(backref="notebook")   # Note.notebook з'явиться сам

    class Note(Base):
        __tablename__ = "notes"
        id: Mapped[int] = mapped_column(primary_key=True)
        title: Mapped[str] = mapped_column(String(50))
        notebook_id: Mapped[int | None] = mapped_column(ForeignKey("notebooks.id"))
        if variant == 1:
            notebook: Mapped[Notebook | None] = relationship(back_populates="notes")
        elif variant == 2:
            notebook: Mapped[Notebook | None] = relationship()

    return Base, Notebook, Note


TITLES = {1: "back_populates з обох боків", 2: "два relationship БЕЗ back_populates",
          3: "backref — relationship лише в Notebook"}

for variant in (1, 2, 3):
    print(f"--- {variant}. {TITLES[variant]}")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        Base, Notebook, Note = build(variant)
        configure_mappers()
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as s:
            work, draft = Notebook(title="Робота"), Note(title="Чернетка")
            work.notes.append(draft)
            print("    до commit:    draft.notebook →", draft.notebook.title if draft.notebook else None)
            s.add(work)
            s.commit()
            print("    після commit: draft.notebook_id →", draft.notebook_id, "| draft.notebook →", draft.notebook.title)
    for w in caught:
        print("   ", type(w.message).__name__ + ":", str(w.message).split(" If this is not")[0])
    print()
