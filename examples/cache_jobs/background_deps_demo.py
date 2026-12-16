"""Фонова задача і залежності з yield: що вона застане, коли нарешті запуститься.

    python background_deps_demo.py

«Сесія бази» тут — простий об'єкт із прапорцем closed, щоб без бази побачити, коли саме її закривають.
1. Ендпоінт передає в задачу сесію із залежності з yield: scope="request" (за замовчуванням) і scope="function".
2. Так, як у News Hub: задача отримує фабрику сесій і відкриває власну сесію.
"""
import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, status

events: list[str] = []


class Session:
    """Імітація сесії бази: пам'ятає, чи її закрито, і що в неї записали."""

    opened = 0

    def __init__(self) -> None:
        Session.opened += 1
        self.name = f"сесія №{Session.opened}"
        self.closed = False
        self.saved: list[str] = []

    def add(self, item: str) -> None:
        if self.closed:
            raise RuntimeError(f"{self.name} вже закрита")
        self.saved.append(item)

    def close(self) -> None:
        self.closed = True


async def get_session() -> AsyncIterator[Session]:
    session = Session()
    events.append(f"залежність: відкрито {session.name}")
    yield session
    session.close()
    events.append(f"залежність: закрито {session.name}")


app = FastAPI()
RequestSessionDep = Annotated[Session, Depends(get_session)]                     # scope="request"
FunctionSessionDep = Annotated[Session, Depends(get_session, scope="function")]


def save_news(session: Session) -> None:
    events.append(f"задача: старт, {session.name} closed={session.closed}")
    try:
        session.add("новина")
        events.append("задача: новину записано")
    except RuntimeError as error:
        events.append(f"задача: {error}")


@app.post("/jobs/request-scope", status_code=status.HTTP_202_ACCEPTED)
async def job_request_scope(session: RequestSessionDep, background: BackgroundTasks) -> dict[str, str]:
    background.add_task(save_news, session)
    events.append("ендпоінт: повертає 202")
    return {"status": "queued"}


@app.post("/jobs/function-scope", status_code=status.HTTP_202_ACCEPTED)
async def job_function_scope(session: FunctionSessionDep, background: BackgroundTasks) -> dict[str, str]:
    background.add_task(save_news, session)
    events.append("ендпоінт: повертає 202")
    return {"status": "queued"}


def save_news_own_session(factory: type[Session]) -> None:
    session = factory()                                  # своя сесія: живе стільки, скільки задача
    events.append(f"задача: відкрила власну {session.name}")
    session.add("новина")
    session.close()
    events.append(f"задача: записала й закрила {session.name}")


@app.post("/jobs/own-session", status_code=status.HTTP_202_ACCEPTED)
async def job_own_session(background: BackgroundTasks) -> dict[str, str]:
    background.add_task(save_news_own_session, Session)
    events.append("ендпоінт: повертає 202")
    return {"status": "queued"}


async def call(path: str) -> None:
    events.clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://demo") as client:
        response = await client.post(path)
    events.append(f"клієнт: {response.status_code}")
    for line in events:
        print(f"  {line}")


async def main() -> None:
    print("--- 1a. сесія запиту в задачі, scope=\"request\" (за замовчуванням)")
    await call("/jobs/request-scope")
    print("--- 1b. сесія запиту в задачі, scope=\"function\"")
    await call("/jobs/function-scope")
    print("--- 2. задача відкриває власну сесію (як run_scrape_job у News Hub)")
    await call("/jobs/own-session")


if __name__ == "__main__":
    asyncio.run(main())
