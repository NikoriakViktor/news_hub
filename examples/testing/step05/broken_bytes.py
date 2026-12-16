"""Сторінка з одним невалідним байтом UTF-8 проти scrape_all_async. Розділ «Фейк замість моку» кроку 5.

    cd steps/05_api_testing            # або steps/04_middleware_redis — побачиш помилку кроку 4
    PYTHONPATH=. python ../../examples/testing/step05/broken_bytes.py
"""
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub import scraper

HERE = Path(__file__).parent
FEED = (HERE / "rbc_newsline_item.html").read_bytes()


async def good(request: web.Request) -> web.Response:
    return web.Response(body=FEED, content_type="text/html", charset="utf-8")


async def broken(request: web.Request) -> web.Response:
    return web.Response(body=FEED + b"<p>\xff</p>", content_type="text/html", charset="utf-8")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/good/", good)
    app.router.add_get("/broken/", broken)
    async with TestServer(app) as server:
        async with aiohttp.ClientSession() as session, session.get(server.make_url("/broken/")) as resp:
            try:
                await resp.text()                                   # так було до кроку 5
            except UnicodeDecodeError as error:
                print(f"resp.text(): {type(error).__name__}; це aiohttp.ClientError? "
                      f"{isinstance(error, aiohttp.ClientError)}")
        try:
            outcome = await scraper.scrape_all_async([str(server.make_url(p)) for p in ("/broken/", "/good/")])
            print("scrape_all_async:", [(urlsplit(p.url).path, p.count, p.error) for p in outcome.pages])
        except Exception as error:
            print("scrape_all_async:", type(error).__name__)

asyncio.run(main())
