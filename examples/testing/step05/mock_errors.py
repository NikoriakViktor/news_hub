"""Три помилки мережі під моком — поза pytest. Розділ «Мок мережі» кроку 5.

    cd steps/05_api_testing
    PYTHONPATH=. python ../../examples/testing/step05/mock_errors.py
"""
import asyncio

import aiohttp

from news_hub import scraper
from tests.unit.test_scraper import URL, fake_session, http_error

for error in (http_error(403), asyncio.TimeoutError(), aiohttp.ClientConnectionError("Connection reset by peer")):
    page, items = asyncio.run(scraper.fetch_one(fake_session(error=error), URL, t0=0.0))
    print(f"{page.count} новин, error = {page.error!r}")

page, items = asyncio.run(scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0))
print(f"200 з порожньою сторінкою: {page.count} новин, error = {page.error!r}")
