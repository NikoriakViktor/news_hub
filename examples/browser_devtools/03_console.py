"""Консоль DevTools без DevTools: ті самі вирази JavaScript у сторінці, потім ті самі селектори в BeautifulSoup.

Фікстури — збережені фрагменти з steps/05_api_testing/tests/fixtures/ (відкриваються як file://).
Запуск: python 03_console.py
"""

from pathlib import Path

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from demo_server import serve

FIXTURES = Path(__file__).resolve().parents[2] / "steps" / "05_api_testing" / "tests" / "fixtures"

CONSOLE = {
    "rbc_newsline_item.html": [
        'document.querySelectorAll("#app > div > div.left-col > div.newsline > div > div.nano-content > div.item").length',
        'document.querySelectorAll("#app > div.left-col > div.newsline > div > div.nano-content > div.item").length',
        'document.querySelectorAll("div.item > a[href]").length',
        'document.querySelector("div.item span.time").textContent',
        'document.querySelector("div.item > a").getAttribute("href")',
        'JSON.stringify(document.querySelector("div.item > a").textContent.slice(0, 75))',
        'document.querySelector("div.item > a").textContent.length',
        'JSON.stringify(document.querySelector("div.item > a").innerText)',
        'document.querySelector("div.item > a").innerText.length',
        "typeof $$",
    ],
    "demo_newsline.html": [
        'document.querySelectorAll("div.newsline__item").length',
        'document.querySelector("time").getAttribute("datetime")',
        'document.querySelector("a.newsline__item-title").getAttribute("href")',
        'document.querySelector("a.newsline__item-title").href',
    ],
}

DEMO_PAGE = [
    'document.querySelector(".news-item__source").textContent',
    'document.querySelector(".news-item__source").innerText',
    'JSON.stringify(document.querySelector("li.news-item").textContent)',
    'JSON.stringify(document.querySelector("li.news-item").innerText)',
]

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    for name, expressions in CONSOLE.items():
        page.goto((FIXTURES / name).as_uri())
        print(f"--- консоль: {name}")
        for js in expressions:
            print(f"> {js}\n  {page.evaluate(js)!r}")
    with serve() as base:
        page.goto(base)
        page.wait_for_selector("li.news-item")
        print("--- консоль: демо-стрічка (CSS: text-transform: uppercase, display: none)")
        for js in DEMO_PAGE:
            print(f"> {js}\n  {page.evaluate(js)!r}")
    browser.close()

print("--- BeautifulSoup: ті самі селектори на тих самих файлах")
soup = BeautifulSoup((FIXTURES / "rbc_newsline_item.html").read_text(encoding="utf-8"), "html.parser")
link = soup.select_one("div.item > a")
print('len(soup.select("div.item > a[href]")):', len(soup.select("div.item > a[href]")))
print('soup.select_one("div.item span.time").get_text():', repr(soup.select_one("div.item span.time").get_text()))
print('link.get("href"):', repr(link.get("href")))
print('len(link.get_text()):', len(link.get_text()))
print('link.get_text(" ", strip=True):', repr(link.get_text(" ", strip=True)))
demo = BeautifulSoup((FIXTURES / "demo_newsline.html").read_text(encoding="utf-8"), "html.parser")
print('len(demo.select("div.newsline__item")):', len(demo.select("div.newsline__item")))
print('demo.select_one("time").get("datetime"):', repr(demo.select_one("time").get("datetime")))
print('demo.select_one("a.newsline__item-title").get("href"):', repr(demo.select_one("a.newsline__item-title").get("href")))
