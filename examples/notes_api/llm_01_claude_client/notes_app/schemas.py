"""Моделі: яким має бути вхід, що отримає клієнт і як виглядає сторінка списку.

Крок 4: у NoteCreate, NoteUpdate і Note нове поле content — разом з колонкою в tables.py і міграцією 0002.
Pagination — та сама, що в api_12_project.
Крок 1 auth: UserCreate (вхід реєстрації, з паролем) і User (вихід, БЕЗ пароля і хешу).
Note — та сама, лише з from_attributes=True: Pydantic уміє читати поля з атрибутів об'єкта NoteRow
(row.title), а не лише зі словника (row["title"]). Так Note.model_validate(row) перетворює рядок ORM на модель.

Django REST framework: це робить ModelSerializer — серіалізатор, який читає поля з об'єкта моделі.
"""
from typing import Annotated

from fastapi import Query
from pydantic import BaseModel, ConfigDict, Field, field_validator


class NoteCreate(BaseModel):
    """Вхід для POST /notes."""
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")
    content: str = Field("", max_length=1000, description="текст нотатки, необов'язковий", examples=["Житній, половинку"])


class NoteUpdate(BaseModel):
    """Вхід для PATCH /notes/{id}: надсилаєш лише те, що міняєш."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None
    content: str | None = Field(None, max_length=1000)

    @field_validator("title", "done", "content")
    @classmethod
    def not_null(cls, value):
        """None означає «поле не надіслали». Явний null у тілі — помилка 422, а не «стерти поле»."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    model_config = ConfigDict(from_attributes=True)     # читати поля з атрибутів об'єкта: row.id, row.title
    id: int = Field(description="номер нотатки, дає сервер", examples=[1])
    title: str = Field(description="текст нотатки", examples=["Купити молоко"])
    done: bool = Field(description="чи виконано", examples=[False])
    content: str = Field(description="текст нотатки", examples=["2,5 %, дві пляшки"])


class NoteStats(BaseModel):
    """Вихід GET /notes/stats: лічильники нотаток поточного користувача."""
    total: int = Field(description="усього нотаток", examples=[3])
    done: int = Field(description="виконаних", examples=[1])
    open: int = Field(description="невиконаних", examples=[2])


class Pagination(BaseModel):
    """Сторінка списку: ?skip=&limit=. Лише збирає параметри — тому модель, а не залежність."""
    skip: int = Field(0, ge=0, description="скільки нотаток пропустити")
    limit: int = Field(10, ge=1, le=100, description="скільки нотаток віддати (1–100)")


# Query(): поля моделі беруться з рядка запиту, а не з тіла
PageParams = Annotated[Pagination, Query()]


class UserCreate(BaseModel):
    """Вхід для POST /users: реєстрація."""
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9_]+$",
                          description="латиниця в нижньому регістрі, цифри, _", examples=["marta"])
    password: str = Field(min_length=8, max_length=128, description="щонайменше 8 символів", examples=["Sup3r-secret!"])


class User(BaseModel):
    """Вихід: користувач, як його бачить клієнт. Пароля і хешу тут немає — їх не віддаємо НІКОЛИ."""
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(examples=[1])
    username: str = Field(examples=["olena"])


class Token(BaseModel):
    """Відповідь POST /token. Назви полів — зі стандарту OAuth2: їх чекає кнопка Authorize у /docs."""
    access_token: str
    token_type: str = "bearer"
