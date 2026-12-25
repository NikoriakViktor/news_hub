"""Експорт 100 000 новин: список одним JSON проти потоку JSON Lines. Скільки чекати і скільки пам'яті.

    python examples/export_memory.py            # база — тимчасовий файл SQLite; Linux або macOS

Кожен спосіб — в окремому процесі сервера: пік пам'яті одного не псує вимір другого.
"""
import os
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COUNT = int(os.getenv("COUNT", "100000"))
PORT = int(os.getenv("PORT", "8765"))


def serve(mode: str) -> None:
    sys.path.insert(0, str(ROOT))
    import uvicorn
    from news_hub.api import NewsOut, SessionDep, app
    from news_hub.repository import NewsRepository
    from news_hub.security import require_reader
    app.dependency_overrides[require_reader] = lambda: None

    @app.get("/naive", summary="Наївний експорт: уся таблиця одним списком")
    async def naive(session: SessionDep) -> list[NewsOut]:
        return await NewsRepository(session).find(limit=1_000_000)          # type: ignore[return-value]

    @app.get("/peak", summary="Пік пам'яті процесу")
    async def peak() -> dict[str, float]:
        return {"mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1024 if sys.platform == "linux" else 1024 ** 2)}

    uvicorn.run(app, port=PORT, log_level="error")


def fill() -> None:
    sys.path.insert(0, str(ROOT))
    import asyncio
    from sqlalchemy import insert
    from news_hub.db import engine
    from news_hub.tables import Base, NewsRow

    async def run() -> None:
        async with engine.begin() as db:
            await db.run_sync(Base.metadata.create_all)
            for start in range(0, COUNT, 5000):
                await db.execute(insert(NewsRow), [
                    {"url": f"https://www.rbc.ua/ukr/news/n-{n}.html", "title": f"Новина номер {n}: уряд затвердив бюджет",
                     "source": "rbc.ua", "lang": "uk", "category": "Новини", "lead": "Опис зі стрічки сайту. " * 5,
                     "search_text": ""} for n in range(start, start + 5000)])
        await engine.dispose()
    asyncio.run(run())


def measure(mode: str, path: str) -> None:
    import httpx
    server = subprocess.Popen([sys.executable, __file__, "serve", mode])
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{PORT}", timeout=300) as http:
            while True:
                try:
                    before = http.get("/peak").json()["mb"]
                    break
                except httpx.TransportError:
                    time.sleep(0.2)
            began, first, size = time.perf_counter(), 0.0, 0
            with http.stream("GET", path) as answer:
                for chunk in answer.iter_raw():
                    first = first or time.perf_counter() - began
                    size += len(chunk)
            total = time.perf_counter() - began
            after = http.get("/peak").json()["mb"]
        print(f"{mode:7} перший байт {first:6.2f} с · усе {total:6.2f} с · {size / 1e6:5.1f} МБ · "
              f"пік пам'яті {before:.0f} → {after:.0f} МБ", flush=True)
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    if sys.argv[1:2] == ["serve"]:
        serve(sys.argv[2])
    elif sys.argv[1:2] == ["fill"]:
        fill()
    else:
        with tempfile.TemporaryDirectory() as folder:
            os.environ.update(DATABASE_URL=f"sqlite+aiosqlite:///{folder}/big.db", REDIS_URL="fakeredis://")
            subprocess.run([sys.executable, __file__, "fill"], check=True)
            measure("список", "/naive")
            measure("потік", "/api/news/export")
