"""Таблиці й демо-дані, якщо база порожня."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .database import engine
from .models import Base, Note, Notebook


def init_db() -> None:
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        if s.scalar(select(Notebook.id).limit(1)) is not None:
            return
        s.add_all([
            Notebook(title="Робота", notes=[Note(title="Звіт", priority=3), Note(title="Дзвінок", done=True, priority=2),
                                           Note(title="План", priority=2)]),
            Notebook(title="Дім", notes=[Note(title="Купити молоко"), Note(title="Ремонт", priority=3)]),
            Notebook(title="Ідеї"),
        ])
        s.commit()
