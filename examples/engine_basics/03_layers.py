"""Шари SQLAlchemy Core: діалект, драйвер (DBAPI), пул — на одному engine; і той самий select() для двох баз."""
import os

from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine, select
from sqlalchemy.dialects import postgresql, sqlite

url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
engine = create_engine(url)

print("Engine           ", engine)
print("Dialect          ", engine.dialect.name)
print("DBAPI (драйвер)  ", engine.dialect.driver, "→ модуль", engine.dialect.dbapi.__name__)
print("Connection Pool  ", type(engine.pool).__name__)

# Schema / Types: опис таблиці
notes = Table("notes", MetaData(), Column("id", Integer, primary_key=True), Column("title", String(200)))

# SQL Expression Language: запит як об'єкт Python
stmt = select(notes.c.title).where(notes.c.title.ilike("%молоко%")).limit(5)

print("\nSQLite:    ", stmt.compile(dialect=sqlite.dialect()))
print("\nPostgreSQL:", stmt.compile(dialect=postgresql.psycopg.dialect()))
