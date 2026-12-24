"""Пастки потоків — кожна окремим маленьким ендпоінтом. Запуск: uvicorn examples.streams_traps:app --port 8010

    curl -i localhost:8010/broken            # третя новина не проходить перевірку: 200, а потім обрив
    curl -i localhost:8010/late-error        # HTTPException усередині генератора
    curl -i localhost:8010/early-error       # та сама помилка в залежності
    curl -sN localhost:8010/quiet            # 40 секунд тиші: що шле сервер
    curl -s  localhost:8010/session/function # скільки з'єднань зайнято, поки потік іде
    curl -s  localhost:8010/session/request
"""
import asyncio
from collections.abc import AsyncIterable, AsyncIterator
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.middleware.gzip import GZipMiddleware

app = FastAPI(title="Пастки потоків")


class News(BaseModel):
    id: int
    title: str


@app.get("/broken", summary="Помилка в третьому рядку")
async def broken() -> AsyncIterable[News]:
    rows: list[Any] = [{"id": 1, "title": "Бюджет", "secret": "чернетка"}, {"id": 2, "title": "Курс"},
                       {"id": 3, "title": None}, {"id": 4, "title": "Погода"}]
    for row in rows:
        yield row
        await asyncio.sleep(0.1)


@app.get("/late-error", response_class=EventSourceResponse, summary="HTTPException у генераторі")
async def late_error() -> AsyncIterable[ServerSentEvent]:
    await asyncio.sleep(0.1)
    if True:
        raise HTTPException(503, "модель вимкнено")
    yield ServerSentEvent(data="ніколи")


def model_is_on() -> None:
    raise HTTPException(503, "модель вимкнено")


@app.get("/early-error", response_class=EventSourceResponse, dependencies=[Depends(model_is_on)],
         summary="HTTPException у залежності")
async def early_error() -> AsyncIterable[ServerSentEvent]:
    yield ServerSentEvent(data="ніколи")


@app.get("/quiet", response_class=EventSourceResponse, summary="Довга тиша")
async def quiet() -> AsyncIterable[ServerSentEvent]:
    yield ServerSentEvent(data="почали", event="start")
    await asyncio.sleep(40)
    yield ServerSentEvent(data="готово", event="done")


@app.get("/slow-lines", summary="П'ять рядків, по одному на секунду")
async def slow_lines() -> AsyncIterable[News]:
    for number in range(1, 6):
        yield News(id=number, title="новина " * 20)
        await asyncio.sleep(1)


@app.get("/slow-events", response_class=EventSourceResponse, summary="П'ять подій, по одній на секунду")
async def slow_events() -> AsyncIterable[News]:
    for number in range(1, 6):
        yield News(id=number, title="новина " * 20)
        await asyncio.sleep(1)


# --- сесія бази і потік: хто й коли повертає з'єднання в пул -------------------------------------------------

engine = create_async_engine("sqlite+aiosqlite:///traps.db")
Session = async_sessionmaker(engine)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with Session() as session:
        yield session
        print("get_db: сесію закрито", flush=True)


async def rows(session: AsyncSession) -> AsyncIterable[dict[str, int]]:
    for number in range(3):
        await session.execute(text("SELECT 1"))
        print(f"рядок {number}: зайнято з'єднань {engine.pool.checkedout()}", flush=True)  # type: ignore[attr-defined]
        yield {"row": number, "busy": engine.pool.checkedout()}                            # type: ignore[attr-defined]
        await asyncio.sleep(0.2)


@app.get("/session/function", summary="Сесія зі scope=function")
async def session_function(session: Annotated[AsyncSession, Depends(get_db, scope="function")]
                           ) -> AsyncIterable[dict[str, int]]:
    async for row in rows(session):
        yield row


@app.get("/session/request", summary="Сесія зі scope=request")
async def session_request(session: Annotated[AsyncSession, Depends(get_db, scope="request")]
                          ) -> AsyncIterable[dict[str, int]]:
    async for row in rows(session):
        yield row


@app.get("/busy", summary="Скільки з'єднань зайнято зараз")
async def busy() -> dict[str, int]:
    return {"busy": engine.pool.checkedout()}                                              # type: ignore[attr-defined]


gzip_app = FastAPI(title="Те саме за GZip")
gzip_app.add_middleware(GZipMiddleware, minimum_size=500)
gzip_app.mount("/", app)
