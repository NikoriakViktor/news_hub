"""Дві «повільні» сторінки по 0.3 с: gather проти черги. Розділ «Фейк замість моку» кроку 5.

    cd steps/05_api_testing
    PYTHONPATH=. python ../../examples/testing/step05/gather_vs_queue.py
"""
import asyncio
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub import scraper

DELAY = 0.3
FEED = (Path(__file__).parent / "rbc_newsline_item.html").read_text(encoding="utf-8")


async def slow(request: web.Request) -> web.Response:
    await asyncio.sleep(DELAY)
    return web.Response(text=FEED, content_type="text/html")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/slow-1/", slow)
    app.router.add_get("/slow-2/", slow)
    async with TestServer(app) as server:
        urls = [str(server.make_url(p)) for p in ("/slow-1/", "/slow-2/")]
        together = await scraper.scrape_all_async(urls)
        one_by_one = await scraper.scrape_sequential(urls)
    print(f"gather: {together.total_time:.2f} с, по черзі: {one_by_one.total_time:.2f} с, "
          f"новин: {sum(p.count for p in together.pages)} і {sum(p.count for p in one_by_one.pages)}")

asyncio.run(main())
