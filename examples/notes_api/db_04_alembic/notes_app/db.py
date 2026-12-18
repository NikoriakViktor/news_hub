"""Підключення: engine один раз під час старту, сесія ORM на кожен запит.

    get_engine    ОДИН раз під час старту сервера (scope="lifespan"): engine і перевірка, що таблиця є;
                  під час зупинки — закрити пул
    get_session   НА КОЖЕН запит: сесія ORM — «робоче місце» з об'єктами NoteRow; після відповіді — закрити

Що змінилось порівняно з кроком 3:
    create_all + перші нотатки   →  нічого: таблицю створюють міграції (alembic upgrade head),
                                     перші нотатки додає міграція 0001
    сервер сам створював таблицю →  сервер лише перевіряє, що вона є, і підказує команду, якщо ні

Django: так само — сервер не створює таблиць, спершу `python manage.py migrate`.
"""
import os
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends
from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.orm import Session

from .request_log import log_sql, log_step


def get_engine() -> Iterator[Engine]:
    """Під час старту: engine і перевірка таблиці. Під час зупинки: engine.dispose()."""
    url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    log_step("залежність get_engine: створюємо engine під час старту сервера")
    log_step("адреса бази", url=url)
    engine = create_engine(url)
    if not inspect(engine).has_table("notes"):
        raise RuntimeError("У базі немає таблиці notes. Спершу виконай з папки db_04_alembic: alembic upgrade head")
    log_sql(engine)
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
