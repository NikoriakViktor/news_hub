"""Демо працює без інтернету: сервер на 127.0.0.1, фікстури з диска.

Тести з браузером пропускаються, якщо Playwright або Chromium не встановлено (`playwright install chromium`).
"""

import json
from pathlib import Path

import pytest
import requests
from bs4 import BeautifulSoup

from demo_server import serve

HERE = Path(__file__).parent
SELECTOR = "li.news-item > a.news-item__title"


@pytest.fixture(scope="module")
def base():
    with serve(0) as url:
        yield url


def test_raw_html_has_no_news(base):
    resp = requests.get(base, timeout=5)
    assert resp.status_code == 200
    soup = BeautifulSoup(resp.content, "html.parser")
    assert soup.select(SELECTOR) == []
    assert soup.select_one("#feed").get_text(strip=True) == "Завантаження…"


def test_json_endpoint_has_news(base):
    resp = requests.get(base + "api/news.json", timeout=5)
    assert resp.headers["Content-Type"] == "application/json"
    assert resp.headers["Cache-Control"] == "max-age=60"
    titles = [item["title"] for item in resp.json()["items"]]
    assert len(titles) == 4
    assert all(t.startswith("Демо: ") for t in titles)


def test_page_sets_demo_session_cookie(base):
    resp = requests.get(base, timeout=5)
    assert "demo_session=" in resp.headers["Set-Cookie"]


def test_saved_fixture_matches_json():
    soup = BeautifulSoup((HERE / "fixtures" / "demo_feed.html").read_text(encoding="utf-8"), "html.parser")
    links = soup.select(SELECTOR)
    data = json.loads((HERE / "site" / "api" / "news.json").read_text(encoding="utf-8"))
    assert [a["href"] for a in links] == [item["url"] for item in data["items"]]
    assert [a.time["datetime"] for a in links] == [item["published"] for item in data["items"]]


def test_rendered_dom_has_news(base):
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:  # браузер не встановлено
            pytest.skip(f"Chromium недоступний: {exc.__class__.__name__}")
        page = browser.new_page()
        page.goto(base)
        page.wait_for_selector(SELECTOR)
        assert page.evaluate(f"document.querySelectorAll({SELECTOR!r}).length") == 4
        assert page.locator(".news-item__source").first.inner_text() == "DEMO.LOCAL"
        browser.close()
