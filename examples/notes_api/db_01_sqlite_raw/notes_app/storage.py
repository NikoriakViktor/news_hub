"""Сховище нотаток на сирому SQL. Ті самі методи, що в NoteStorage кроку 12, — тому роутер не змінився.

Було (крок 12): словник у пам'яті  self._notes[note_id]
Стало:          таблиця notes у файлі notes.db — SQL-запити через з'єднання conn

Значення в SQL — ЛИШЕ через знаки ? (параметри), ніколи через f-рядок: так база
отримує текст окремо від команди і SQL-ін'єкція неможлива (див. sql_injection_demo.py).

Django: те саме робить ORM — Note.objects.filter(...) сам складає SQL з параметрами.
"""
import sqlite3

from .db import ConnectionDep
from .schemas import Note, NoteCreate


def row_to_note(row: sqlite3.Row) -> Note:
    """Рядок таблиці → модель Note. done у SQLite — 0 або 1, Pydantic перетворить на False / True."""
    return Note(id=row["id"], title=row["title"], done=row["done"])


class NoteStorage:
    """Нотатки в таблиці notes. Назовні, як і раніше, віддає моделі Note."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        """SELECT з пошуком, фільтром і сторінкою. Умови WHERE додаємо лише ті, що задані."""
        sql = "SELECT id, title, done FROM notes WHERE title LIKE ?"
        params: list[object] = [f"%{search}%"]
        if done is not None:
            sql += " AND done = ?"
            params.append(done)
        sql += " ORDER BY id LIMIT ? OFFSET ?"
        params += [limit, skip]
        return [row_to_note(row) for row in self.conn.execute(sql, params)]

    def get(self, note_id: int) -> Note | None:
        """Нотатка за id або None."""
        row = self.conn.execute("SELECT id, title, done FROM notes WHERE id = ?", (note_id,)).fetchone()
        return row_to_note(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        """INSERT; id видає база (AUTOINCREMENT). Без commit() запис зник би після закриття з'єднання."""
        cursor = self.conn.execute("INSERT INTO notes (title, done) VALUES (?, ?)", (data.title, data.done))
        self.conn.commit()
        return Note(id=cursor.lastrowid, **data.model_dump())

    def update(self, note_id: int, changes: dict) -> Note:
        """Беремо нотатку, накладаємо зміни (як у кроці 12) і записуємо обидва поля."""
        note = self.get(note_id).model_copy(update=changes)
        self.conn.execute("UPDATE notes SET title = ?, done = ? WHERE id = ?", (note.title, note.done, note_id))
        self.conn.commit()
        return note

    def delete(self, note_id: int) -> None:
        """DELETE і commit()."""
        self.conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))
        self.conn.commit()


def get_storage(conn: ConnectionDep) -> NoteStorage:
    """Сховище на один запит: обгортка над з'єднанням цього запиту."""
    return NoteStorage(conn)
