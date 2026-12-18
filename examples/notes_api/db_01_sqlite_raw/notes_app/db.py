"""База даних на сирому SQL: модуль sqlite3 зі стандартної бібліотеки Python.

Два ресурси, як обіцяв крок 12:

    init_db          ОДИН раз під час старту сервера (scope="lifespan"):
                     створити таблицю notes, якщо її немає, і покласти три нотатки, якщо вона порожня
    get_connection   НА КОЖЕН запит: відкрити з'єднання з файлом бази, після відповіді — закрити

Файл бази — notes.db у папці, звідки запустили сервер (або шлях зі змінної середовища NOTES_DB).
SQLite — це база в одному файлі: окремий сервер бази не потрібен.

Django: таблицю створює `python manage.py migrate`, з'єднання відкриває і закриває сам Django.
"""
import os
import sqlite3
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends

from .request_log import log_sql, log_step

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS notes (
    id    INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT    NOT NULL,
    done  INTEGER NOT NULL DEFAULT 0
)
"""

FIRST_NOTES = [("Купити молоко", 0), ("Вивчити FastAPI", 0), ("Подзвонити мамі", 1)]


def init_db() -> Iterator[str]:
    """Під час старту сервера: таблиця і перші нотатки. Віддає шлях до файлу бази."""
    path = os.environ.get("NOTES_DB", "notes.db")
    log_step("залежність init_db: готуємо базу під час старту сервера")
    log_step("файл бази", path=path)
    with sqlite3.connect(path) as conn:                 # with: COMMIT наприкінці блоку
        log_sql(conn)
        conn.execute(CREATE_TABLE)
        if conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 0:
            conn.executemany("INSERT INTO notes (title, done) VALUES (?, ?)", FIRST_NOTES)
    conn.close()                                        # with у sqlite3 НЕ закриває з'єднання — лише COMMIT
    yield path


DbPathDep = Annotated[str, Depends(init_db, scope="lifespan")]


def get_connection(path: DbPathDep) -> Iterator[sqlite3.Connection]:
    """На кожен запит: нове з'єднання з файлом бази; після відповіді — закрити."""
    # check_same_thread=False: FastAPI може відкрити з'єднання в одному потоці, а виконати ендпоінт в іншому
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row                      # рядок результату — як словник: row["title"]
    log_sql(conn)                                       # друкувати кожен SQL у консоль сервера
    log_step("залежність get_connection: відкрили з'єднання")
    try:
        yield conn
    finally:
        conn.close()
        log_step("залежність get_connection: закрили з'єднання")


ConnectionDep = Annotated[sqlite3.Connection, Depends(get_connection)]
