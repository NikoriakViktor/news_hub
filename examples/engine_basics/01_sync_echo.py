"""Синхронний engine з echo=True: SQLAlchemy сам друкує кожен SQL, що йде в базу.

Запуск:  python 01_sync_echo.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55440/notes python 01_sync_echo.py
"""
import os

from sqlalchemy import create_engine, text

url = os.environ.get("DATABASE_URL", "sqlite:///:memory:")

engine = create_engine(
    url,
    echo=True,           # друкувати SQL; у продакшні — False
    # pool_size=5,       # скільки з'єднань пул тримає відкритими (SQLite в пам'яті пулу не має)
    # max_overflow=10,   # скільки ще можна відкрити понад pool_size у пік
)

print("--- 1. Перше з'єднання")
with engine.connect() as conn:
    res = conn.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
    print(f"{res.all()=}")

print("--- 2. Таблиця і запис з параметром: echo показує параметри окремо")
with engine.begin() as conn:                          # begin(): COMMIT наприкінці блоку
    conn.execute(text("CREATE TABLE demo_notes (title VARCHAR(200))"))
    conn.execute(text("INSERT INTO demo_notes (title) VALUES (:title)"), {"title": "Купити молоко"})
    print(conn.execute(text("SELECT title FROM demo_notes")).all())
    conn.execute(text("DROP TABLE demo_notes"))
