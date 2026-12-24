"""Alembic: як підключитись до бази і де взяти опис таблиць.

Цей файл створила команда `alembic init migrations`; змінено три речі (позначені ★):
    ★ адреса бази — зі змінної DATABASE_URL, як у застосунку (notes_app/db.py)
    ★ target_metadata = Base.metadata — з tables.py: так --autogenerate бачить класи таблиць
    ★ render_as_batch=True — SQLite не вміє багато видів ALTER TABLE; batch-режим обходить це
"""
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from notes_app.tables import Base

config = context.config
if config.config_file_name is not None:
    # disable_existing_loggers=False: інакше міграція, запущена з коду (тести, conftest), вимикає
    # вже створені логери — і журнал запитів notes.requests замовкає. Знайшов тест test_docs_pages_not_logged.
    fileConfig(config.config_file_name, disable_existing_loggers=False)

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///notes.db")     # ★
target_metadata = Base.metadata                                         # ★


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: не виконувати, а надрукувати SQL міграцій."""
    context.configure(url=DATABASE_URL, target_metadata=target_metadata, literal_binds=True,
                      render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Звичайний режим: підключитись до бази і виконати міграції."""
    engine = create_engine(DATABASE_URL)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          render_as_batch=True)                         # ★
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
