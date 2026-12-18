"""Підключення через SQLAlchemy: engine (пул з'єднань) і з'єднання на запит. SQL — той самий, що в кроці 1.

    get_engine       ОДИН раз під час старту сервера (scope="lifespan"): створити engine,
                     таблицю і перші нотатки; під час зупинки — закрити всі з'єднання пулу
    get_connection   НА КОЖЕН запит: взяти з'єднання з пулу; після відповіді — повернути в пул

Що дає engine порівняно з sqlite3.connect (крок 1):
    - адреса бази — один рядок DATABASE_URL: sqlite:///notes.db  або  postgresql+psycopg://user:pass@host/db
    - пул з'єднань: з'єднання не відкриваються щоразу заново, а беруться з пулу і повертаються
    - іменовані параметри :title замість ? — SQLAlchemy сам перекладе їх у формат конкретної бази

Django: DATABASES у settings.py — те саме, що DATABASE_URL тут.
"""
import os
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Connection, Engine, create_engine, text

from .request_log import log_sql, log_step

CREATE_TABLE = text("""
CREATE TABLE IF NOT EXISTS notes (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT    NOT NULL,
    done  INTEGER NOT NULL DEFAULT 0
)
""")

FIRST_NOTES = [
    {"title": "Купити молоко", "done": False},
    {"title": "Вивчити FastAPI", "done": False},
    {"title": "Подзвонити мамі", "done": True},
]


def get_engine() -> Iterator[Engine]:
    """Під час старту: engine, таблиця, перші нотатки. Під час зупинки: engine.dispose()."""
    url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    log_step("залежність get_engine: створюємо engine під час старту сервера")
    log_step("адреса бази", url=url)
    engine = create_engine(url)
    log_sql(engine)                                     # друкувати кожен SQL у консоль сервера
    with engine.begin() as conn:                        # begin(): одна транзакція, COMMIT наприкінці блоку
        conn.execute(CREATE_TABLE)
        if conn.execute(text("SELECT COUNT(*) FROM notes")).scalar_one() == 0:
            conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done)"), FIRST_NOTES)
    try:
        yield engine
    finally:
        engine.dispose()                                # закрити всі з'єднання пулу
        log_step("залежність get_engine: закрили з'єднання пулу (зупинка сервера)")


EngineDep = Annotated[Engine, Depends(get_engine, scope="lifespan")]


def get_connection(engine: EngineDep) -> Iterator[Connection]:
    """На кожен запит: з'єднання з пулу; після відповіді — назад у пул."""
    with engine.connect() as conn:
        log_step("залежність get_connection: взяли з'єднання з пулу")
        try:
            yield conn
        finally:
            log_step("залежність get_connection: повертаємо з'єднання в пул")


ConnectionDep = Annotated[Connection, Depends(get_connection)]
