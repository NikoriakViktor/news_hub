"""Сховище нотаток: той самий SQL, що в кроці 1, але через SQLAlchemy — text() і іменовані параметри.

Що змінилось порівняно з кроком 1:
    ?                     →  :title, :done        іменовані параметри; значення — словником
    conn.execute(sql, ())  →  conn.execute(text(sql), {...})
    row["title"]          →  .mappings(): рядок як словник; .first(), .scalar_one()
    cursor.lastrowid      →  INSERT ... RETURNING id: база одразу повертає новий рядок

Як і в кроці 1: значення ніколи не вставляємо в текст SQL самі — лише через параметри.

Django: те саме дає connection.cursor() — сирий SQL у Django-проєкті.
"""
from sqlalchemy import Connection, RowMapping, text

from .db import ConnectionDep
from .schemas import Note, NoteCreate


def row_to_note(row: RowMapping) -> Note:
    """Рядок таблиці → Note. done у SQLite — 0 або 1, Pydantic перетворить на False / True."""
    return Note(id=row["id"], title=row["title"], done=row["done"])


class NoteStorage:
    """Нотатки в таблиці notes. Назовні, як і раніше, віддає моделі Note."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        """SELECT з пошуком, фільтром і сторінкою. Умови WHERE додаємо лише ті, що задані."""
        sql = "SELECT id, title, done FROM notes WHERE title LIKE :pattern"
        params: dict[str, object] = {"pattern": f"%{search}%", "limit": limit, "skip": skip}
        if done is not None:
            sql += " AND done = :done"
            params["done"] = done
        sql += " ORDER BY id LIMIT :limit OFFSET :skip"
        return [row_to_note(row) for row in self.conn.execute(text(sql), params).mappings()]

    def get(self, note_id: int) -> Note | None:
        """Нотатка за id або None."""
        row = self.conn.execute(text("SELECT id, title, done FROM notes WHERE id = :id"),
                                {"id": note_id}).mappings().first()
        return row_to_note(row) if row else None

    def create(self, data: NoteCreate) -> Note:
        """INSERT ... RETURNING: база вставляє рядок і одразу віддає його разом з новим id."""
        row = self.conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done) "
                                     "RETURNING id, title, done"),
                                data.model_dump()).mappings().one()
        self.conn.commit()
        return row_to_note(row)

    def update(self, note_id: int, changes: dict) -> Note:
        """Беремо нотатку, накладаємо зміни і записуємо обидва поля."""
        note = self.get(note_id).model_copy(update=changes)
        self.conn.execute(text("UPDATE notes SET title = :title, done = :done WHERE id = :id"),
                          note.model_dump())
        self.conn.commit()
        return note

    def delete(self, note_id: int) -> None:
        """DELETE і commit()."""
        self.conn.execute(text("DELETE FROM notes WHERE id = :id"), {"id": note_id})
        self.conn.commit()


def get_storage(conn: ConnectionDep) -> NoteStorage:
    """Сховище на один запит: обгортка над з'єднанням цього запиту."""
    return NoteStorage(conn)
