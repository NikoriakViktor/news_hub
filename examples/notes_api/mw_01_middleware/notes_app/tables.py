"""Таблиця notes як клас Python: модель SQLAlchemy ORM.

Крок 4: нове поле content (текст нотатки). Таблицю тепер створюють і змінюють МІГРАЦІЇ Alembic
(migrations/versions/), а не create_all: create_all не вміє додати колонку до вже існуючої таблиці.

Один клас = одна таблиця, один атрибут = одна колонка. SQL CREATE TABLE з кроків 1–2
SQLAlchemy тепер складає сам: Base.metadata.create_all(engine).

Django: це models.py —
    class Note(models.Model):
        title = models.CharField(max_length=100)
        done = models.BooleanField(default=False)
Різниця: у Django id додається сам, тут — явно; і таблицю тут звуть так, як написали в __tablename__.

NoteRow — НЕ те саме, що Note зі schemas.py:
    NoteRow  — рядок таблиці (SQLAlchemy): як дані ЛЕЖАТЬ у базі
    Note     — модель Pydantic: що клієнт ОТРИМУЄ в JSON
"""
from sqlalchemy import String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Спільний предок усіх таблиць: Base.metadata знає про кожну."""


class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)          # INTEGER PRIMARY KEY — номер дає база
    title: Mapped[str] = mapped_column(String(100))             # VARCHAR(100) NOT NULL: не Optional → NOT NULL
    done: Mapped[bool] = mapped_column(default=False)           # BOOLEAN NOT NULL
    # НОВЕ в кроці 4. server_default — значення для рядків, які ВЖЕ є в таблиці під час міграції
    content: Mapped[str] = mapped_column(Text, default="", server_default="")

    def __repr__(self) -> str:
        return f"NoteRow(id={self.id}, title={self.title!r}, done={self.done}, content={self.content!r})"
