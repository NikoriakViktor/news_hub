"""Підключення: engine один раз під час старту, сесія ORM на кожен запит.

    get_engine    ОДИН раз під час старту сервера (scope="lifespan"): engine, таблиці з класів
                  (create_all) і перші нотатки; під час зупинки — закрити пул
    get_session   НА КОЖЕН запит: сесія ORM — «робоче місце» з об'єктами NoteRow; після відповіді — закрити

Що змінилось порівняно з кроком 2:
    CREATE TABLE руками          →  Base.metadata.create_all(engine): таблиці з класів tables.py
    Connection + text("SQL")     →  Session: працюємо з об'єктами NoteRow, SQL складає SQLAlchemy

Офіційна документація FastAPI робить так само: engine один, сесія — залежність з yield на запит.

Django: create_all схожий на `migrate`, але НЕ вміє змінювати вже створену таблицю — для цього міграції (крок 4).
"""
import os
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, func, select
from sqlalchemy.orm import Session

from .request_log import log_sql, log_step
from .tables import Base, NoteRow

FIRST_NOTES = [("Купити молоко", False), ("Вивчити FastAPI", False), ("Подзвонити мамі", True)]


def get_engine() -> Iterator[Engine]:
    """Під час старту: engine, таблиці, перші нотатки. Під час зупинки: engine.dispose()."""
    url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    log_step("залежність get_engine: створюємо engine під час старту сервера")
    log_step("адреса бази", url=url)
    engine = create_engine(url)
    log_sql(engine)
    Base.metadata.create_all(engine)                    # CREATE TABLE для кожного класу, якого ще немає в базі
    with Session(engine) as session:
        if session.scalar(select(func.count()).select_from(NoteRow)) == 0:
            session.add_all([NoteRow(title=title, done=done) for title, done in FIRST_NOTES])
            session.commit()
    try:
        yield engine
    finally:
        engine.dispose()
        log_step("залежність get_engine: закрили з'єднання пулу (зупинка сервера)")


EngineDep = Annotated[Engine, Depends(get_engine, scope="lifespan")]


def get_session(engine: EngineDep) -> Iterator[Session]:
    """На кожен запит: нова сесія; після відповіді — закрити (незбережене відкотиться)."""
    with Session(engine) as session:
        log_step("залежність get_session: відкрили сесію")
        try:
            yield session
        finally:
            log_step("залежність get_session: закриваємо сесію")


SessionDep = Annotated[Session, Depends(get_session)]
