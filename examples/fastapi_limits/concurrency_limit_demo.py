"""Depends(..., max_concurrency=N) (FastAPI 0.163+): не більше N одночасних викликів залежності.

Задача: у пулі бази 2 з'єднання, а запитів приходить 6 одночасно. Без ліміту 6 сесій спробують
взяти з'єднання разом; з лімітом зайві запити чекають (не займаючи потік), поки сесія закриється.

Запуск:  python concurrency_limit_demo.py
"""
import asyncio
import time
from collections.abc import AsyncIterator
from typing import Annotated

import httpx2
from fastapi import Depends, FastAPI

open_now = peak = 0


async def get_session() -> AsyncIterator[str]:
    global open_now, peak
    open_now += 1
    peak = max(peak, open_now)
    try:
        await asyncio.sleep(0.2)                         # «запит у базу»
        yield "session"
    finally:
        open_now -= 1                                    # сесія рахується в ліміт, доки не виконано код після yield


LimitedSession = Annotated[str, Depends(get_session, max_concurrency=2)]   # ОДИН об'єкт Depends — один ліміт

app = FastAPI()


@app.get("/no-limit")
async def no_limit(session: Annotated[str, Depends(get_session)]) -> str:
    return session


@app.get("/a")
async def route_a(session: LimitedSession) -> str:
    return session


@app.get("/b")
async def route_b(session: LimitedSession) -> str:
    return session


@app.get("/c")
async def route_c(session: Annotated[str, Depends(get_session, max_concurrency=2)]) -> str:   # новий Depends —
    return session                                                                          # власний ліміт


async def burst(paths: list[str]) -> None:
    global peak
    peak = 0
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
        start = time.perf_counter()
        answers = await asyncio.gather(*(client.get(p) for p in paths))
        took = time.perf_counter() - start
    codes = {r.status_code for r in answers}
    print(f"  {len(paths)} запитів {sorted(set(paths))}: коди {codes}, одночасно сесій ≤ {peak}, {took:.1f} с")


async def main() -> None:
    print("Без ліміту:")
    await burst(["/no-limit"] * 6)
    print("max_concurrency=2, один SessionDep на /a і /b — ліміт спільний:")
    await burst(["/a"] * 3 + ["/b"] * 3)
    print("/a через SessionDep і /c з власним Depends(..., max_concurrency=2) — ліміти окремі:")
    await burst(["/a"] * 3 + ["/c"] * 3)


asyncio.run(main())
