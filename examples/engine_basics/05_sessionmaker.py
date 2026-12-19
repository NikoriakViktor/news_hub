"""sessionmaker і async_sessionmaker: фабрика сесій з налаштуваннями, заданими один раз.

    Session(engine)                  одна сесія, налаштування — щоразу вручну
    SessionLocal = sessionmaker(engine, expire_on_commit=False)
    SessionLocal()                   нова сесія з тими самими налаштуваннями
    async_sessionmaker(async_engine) те саме для async: async with … / await

Запуск:  python 05_sessionmaker.py
"""
import asyncio

from sqlalchemy import create_engine, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import Session, sessionmaker

sync_engine = create_engine("sqlite:///:memory:", echo=True)
async_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=True)

SessionLocal = sessionmaker(sync_engine, expire_on_commit=False)        # фабрика: створюється один раз
AsyncSessionLocal = async_sessionmaker(async_engine, expire_on_commit=False)

print("--- 1. Session(engine) і SessionLocal() — однакові сесії")
print("Session(engine):", type(Session(sync_engine)).__name__, "| SessionLocal():", type(SessionLocal()).__name__)
print("expire_on_commit:", Session(sync_engine).expire_on_commit, "проти", SessionLocal().expire_on_commit)

print("--- 2. with SessionLocal() as session")
with SessionLocal() as session:
    res = session.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
    print(f"{res.all()=}")

print("--- 3. Пастка: те саме ім'я для фабрики і сесії")
session = sessionmaker(sync_engine)
with session() as session:              # після цього рядка session — вже сесія, а не фабрика
    pass
try:
    session()
except TypeError as e:
    print("TypeError:", e)


async def main():
    print("--- 4. async with AsyncSessionLocal() as session")
    async with AsyncSessionLocal() as session:
        res = await session.execute(text("SELECT 1, 2, 3 UNION SELECT 4, 5, 6"))
        print(f"{res.all()=}")
    await async_engine.dispose()


asyncio.run(main())
