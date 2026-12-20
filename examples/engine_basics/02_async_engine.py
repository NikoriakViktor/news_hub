"""Асинхронний engine у FastAPI: async def ендпоінт, AsyncSession, await на кожному зверненні до бази.

Історія: Дмитро думає про свій майбутній новинний бот: сервіс, який довго чекає на мережу. Перш ніж будувати
його, він пробує async на знайомому API нотаток (розділ 9).

Біль: async def ендпоінт зі звичайним (синхронним) драйвером блокує event loop, поки база думає, —
і всі інші запити стоять. Django тут майже не допомагає: async views є, але ORM усередині синхронний.
SQLAlchemy: create_async_engine + AsyncSession (драйвери aiosqlite / asyncpg) — SQL той самий,
що в 01_sync_echo.py, але з'єднання, запит і закриття пулу — через await, і поки база відповідає,
сервер обслуговує інші запити. Межа: забутий await не дає SQL-помилки — ендпоінт отримує корутину
замість результату й падає з AttributeError (500); а ліниве завантаження зв'язків в async не працює
взагалі (MissingGreenlet, див. 15_lazy_contains_eager.py).

Запуск:  python 02_async_engine.py
         DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:55439/notes python 02_async_engine.py
         (async-адресу скрипт складе сам: +psycopg → +asyncpg)
"""
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from http_trace import ASYNC_URL, DB_NAME, install, send, watch

async_engine = create_async_engine(ASYNC_URL, echo=True)                 # sqlite+aiosqlite / postgresql+asyncpg
watch(async_engine)


@asynccontextmanager
async def lifespan(app: FastAPI):
    print("--- старт (lifespan): async with engine.begin() + await")
    async with async_engine.begin() as conn:                             # async with: з'єднання з пулу
        await conn.execute(text("CREATE TABLE notes (id INTEGER PRIMARY KEY, title VARCHAR(200))"))
        await conn.execute(text("INSERT INTO notes (id, title) VALUES (1, 'Купити молоко'), (2, 'Вивчити FastAPI')"))
    yield
    print("\n--- зупинка (lifespan): DROP TABLE і await engine.dispose()")
    async with async_engine.begin() as conn:
        await conn.execute(text("DROP TABLE notes"))
    await async_engine.dispose()                                          # закрити пул: теж await


app = FastAPI(lifespan=lifespan)
install(app)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Сесія на запит: async with … yield. Закриття сесії після відповіді — теж асинхронне."""
    async with AsyncSession(async_engine) as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_session)]


@app.get("/notes")
async def list_notes(session: SessionDep) -> list[dict]:
    res = await session.execute(text("SELECT id, title FROM notes ORDER BY id"))   # await → результат
    return [dict(r) for r in res.mappings().all()]


@app.get("/notes/first-forgot-await")
async def first_note_forgot_await(session: SessionDep) -> dict:
    res = session.execute(text("SELECT id, title FROM notes ORDER BY id"))         # без await
    print("    без await:", re.sub(r"0x[0-9a-f]+", "0x…", repr(res)))
    return dict(res.first()._mapping)                                             # у корутини немає .first()


print(f"=== база: {DB_NAME}, драйвер: {async_engine.dialect.driver}, пул: {type(async_engine.pool).__name__}")
with TestClient(app, raise_server_exceptions=False) as client:
    print("\n=== 1. async def + await session.execute(...)")
    send(client, "GET", "/notes")
    print("\n=== 2. Забули await у ендпоінті")
    send(client, "GET", "/notes/first-forgot-await")
