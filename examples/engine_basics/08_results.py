"""Що повертає запит: Row, scalars(), scalar_one(), first(), one_or_none(), mappings().

    session.execute(select(NoteRow))   → рядки Row, кожен — кортеж з ОДНОГО об'єкта: (NoteRow,)
    .scalars()                         → бере з кожного рядка перший елемент → самі об'єкти
    session.scalars(select(...))       → те саме коротше

Запуск:  python 08_results.py
"""
from sqlalchemy import String, create_engine, func, select, text
from sqlalchemy.exc import MultipleResultsFound, NoResultFound
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    done: Mapped[bool] = mapped_column(default=False)

    def __repr__(self) -> str:
        return f"NoteRow(id={self.id}, title={self.title!r})"


engine = create_engine("sqlite:///:memory:")
Base.metadata.create_all(engine)

with Session(engine) as session:
    session.add_all([NoteRow(title="Купити молоко"), NoteRow(title="Вивчити FastAPI"),
                     NoteRow(title="Подзвонити мамі", done=True)])
    session.commit()

    print("--- 1. execute(select(NoteRow)).all() — рядки Row")
    rows = session.execute(select(NoteRow)).all()
    print(rows)
    print("rows[0]:", rows[0], "| тип:", type(rows[0]).__name__, "| rows[0][0]:", rows[0][0])

    print("\n--- 2. execute(...).scalars().all() — перший елемент кожного рядка")
    print(session.execute(select(NoteRow)).scalars().all())

    print("\n--- 3. session.scalars(select(NoteRow)).all() — те саме коротше")
    print(session.scalars(select(NoteRow)).all())

    print("\n--- 4. Кілька колонок: execute — кортежі, scalars — лише ПЕРША колонка")
    print("execute:", session.execute(select(NoteRow.id, NoteRow.title)).all())
    print("scalars:", session.scalars(select(NoteRow.id, NoteRow.title)).all())

    print("\n--- 5. Сирий SQL: те саме з text()")
    print("execute:", session.execute(text("SELECT id FROM notes")).all())
    print("scalars:", session.execute(text("SELECT id FROM notes")).scalars().all())

    print("\n--- 6. Один результат")
    print("scalar(count):      ", session.scalar(select(func.count()).select_from(NoteRow)))
    print("scalars().first():  ", session.scalars(select(NoteRow).where(NoteRow.done)).first())
    print("scalars().one():    ", session.scalars(select(NoteRow).where(NoteRow.id == 2)).one())
    print("one_or_none() → id 99:", session.scalars(select(NoteRow).where(NoteRow.id == 99)).one_or_none())
    print("get(NoteRow, 99):   ", session.get(NoteRow, 99))
    for label, q in (("one() → id 99", select(NoteRow).where(NoteRow.id == 99)),
                     ("one() → усі", select(NoteRow))):
        try:
            session.scalars(q).one()
        except (NoResultFound, MultipleResultsFound) as e:
            print(f"{label:19} {type(e).__name__}: {e}")

    print("\n--- 7. mappings() — рядок як словник")
    print(session.execute(select(NoteRow.id, NoteRow.title)).mappings().first())
