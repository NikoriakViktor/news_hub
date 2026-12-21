"""Зберегти фрагмент DOM як фікстуру (те саме, що Elements → Copy → Copy outerHTML) і перевірити його BeautifulSoup.

Запуск: python 05_save_fixture.py   → fixtures/demo_feed.html
"""

from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from demo_server import serve

SELECTOR = "li.news-item > a.news-item__title"
OUT = Path(__file__).parent / "fixtures" / "demo_feed.html"

with serve() as base, sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(base)
    page.wait_for_selector(SELECTOR)
    in_browser = page.evaluate(f"document.querySelectorAll({SELECTOR!r}).length")
    outer_html = page.locator("#feed").evaluate("el => el.outerHTML")
    browser.close()

OUT.parent.mkdir(exist_ok=True)
OUT.write_text(
    "<!-- Фрагмент демо-стрічки: outerHTML елемента #feed після JavaScript.\n"
    f"     Шлях у DOM: body > ul#feed. Селектор новини: {SELECTOR} -->\n"
    + outer_html + "\n",
    encoding="utf-8",
)
print("збережено:", OUT.relative_to(Path(__file__).parent), f"({OUT.stat().st_size} байтів)")

soup = BeautifulSoup(OUT.read_text(encoding="utf-8"), "html.parser")
links = soup.select(SELECTOR)
print("у браузері:", in_browser, "| у BeautifulSoup:", len(links))
for a in links:
    print(f"  {a.time['datetime']} | {a.get_text(' ', strip=True)} | {a['href']}")
