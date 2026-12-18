"""Таблиці notes і users як класи Python: моделі SQLAlchemy ORM.

Крок 1 auth: нова таблиця users (UserRow). Крок 3 auth: notes.owner_id — власник нотатки. — ім'я і ХЕШ пароля, не сам пароль (міграція 0003).
Django: таблиця auth_user з моделі django.contrib.auth.models.User — уже є в кожному проєкті.

Крок 4 бази: поле content (текст нотатки). Таблицю тепер створюють і змінюють МІГРАЦІЇ Alembic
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
from sqlalchemy import ForeignKey, String, Text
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
    # НОВЕ в кроці 3 auth: чия нотатка. ForeignKey — у базі може бути лише id, який є в users (міграція 0004)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    def __repr__(self) -> str:
        return f"NoteRow(id={self.id}, title={self.title!r}, done={self.done}, content={self.content!r})"


class UserRow(Base):
    """НОВЕ в кроці 1 auth. Пароля тут немає — лише його хеш."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)     # UNIQUE: два «olena» база не прийме
    password_hash: Mapped[str] = mapped_column(String(200))

    def __repr__(self) -> str:
        return f"UserRow(id={self.id}, username={self.username!r})"      # хеш у repr не показуємо
