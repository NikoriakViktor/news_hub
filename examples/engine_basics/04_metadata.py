"""MetaData і Table (Core): таблиця як об'єкт Python, а не рядок SQL.

    metadata_obj   каталог таблиць: знає про кожну Table, яку в ньому описали
    Table(...)     опис таблиці: ім'я, колонки, типи, ключі
    create_all     CREATE TABLE для кожної таблиці каталогу, якої ще немає в базі

Запуск:  python 04_metadata.py
"""
import os

from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, create_engine, insert, select

url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")
engine = create_engine(url, echo=True)

metadata_obj = MetaData()

notes_table = Table(
    "notes",
    metadata_obj,
    Column("id", Integer, primary_key=True),
    Column("title", String(200), nullable=False),
    Column("done", Boolean, nullable=False, default=False),
)

print("--- каталог:", list(metadata_obj.tables), "| колонки:", notes_table.c.keys())

print("--- 1. create_all: SQLAlchemy сам пише CREATE TABLE")
metadata_obj.create_all(engine)

print("--- 2. insert() і select() замість рядків SQL")
with engine.begin() as conn:
    # однакові ключі в кожному словнику: набір колонок береться з ПЕРШОГО словника
    conn.execute(insert(notes_table), [{"title": "Купити молоко", "done": False}, {"title": "Вивчити FastAPI", "done": True}])
    rows = conn.execute(select(notes_table.c.id, notes_table.c.title).where(notes_table.c.done.is_(False))).all()
    print(f"{rows=}")

print("--- 3. drop_all")
metadata_obj.drop_all(engine)
