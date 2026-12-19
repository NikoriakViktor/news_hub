"""Асинхронний engine: той самий SQL, але з'єднання й запити — через await.

Запуск:  python 02_async_engine.py
         DATABASE_URL=postgresql+asyncpg://postgres:postgres@127.0.0.1:55440/notes python 02_async_engine.py
"""
import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

url = os.environ.get("DATABASE_URL", "sqlite+aiosqlite:///:memory:")

async_engine = create_async_engine(url, echo=True)


async def get_123():
    async with async_engine.connect() as conn:                   # async with: з'єднання з пулу
        res = await conn.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
        print(f"{res.all()=}")


async def forgot_await():
    async with async_engine.connect() as conn:
        res = conn.execute(text("SELECT 1, 2, 3"))               # без await
        print("без await:", res)
        try:
            res.first()
        except AttributeError as e:
            print("AttributeError:", e)
        res.close()                                               # прибрати незапущену корутину


async def main():
    print("--- 1. async with + await")
    await get_123()
    print("--- 2. Забули await")
    await forgot_await()
    await async_engine.dispose()                                  # закрити пул: теж await


asyncio.run(main())
