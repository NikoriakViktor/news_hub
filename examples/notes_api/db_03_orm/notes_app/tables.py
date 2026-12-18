"""Таблиця notes як клас Python: модель SQLAlchemy ORM.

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
from sqlalchemy import String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Спільний предок усіх таблиць: Base.metadata знає про кожну."""


class NoteRow(Base):
    __tablename__ = "notes"

    id: Mapped[int] = mapped_column(primary_key=True)          # INTEGER PRIMARY KEY — номер дає база
    title: Mapped[str] = mapped_column(String(100))             # VARCHAR(100) NOT NULL: не Optional → NOT NULL
    done: Mapped[bool] = mapped_column(default=False)           # BOOLEAN NOT NULL

    def __repr__(self) -> str:
        return f"NoteRow(id={self.id}, title={self.title!r}, done={self.done})"
