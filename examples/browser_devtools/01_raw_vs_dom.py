"""Три погляди на ту саму сторінку: що прийшло мережею, що в DOM після JavaScript, що в JSON.

Запуск: python 01_raw_vs_dom.py   (сервер на 127.0.0.1 піднімається сам, інтернет не потрібен)
"""

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from demo_server import serve

SELECTOR = "li.news-item > a.news-item__title"

with serve() as base:
    print("--- 1. Що бачить скрапер: requests + BeautifulSoup (як Ctrl+U)")
    resp = requests.get(base, timeout=5)
    print("статус:", resp.status_code, "| Content-Type:", resp.headers["Content-Type"])
    print("resp.encoding:", resp.encoding, "| resp.text:", resp.text.split("<h1>")[1][:30])
    soup = BeautifulSoup(resp.content, "html.parser")         # байти: кодування з <meta charset>
    print("soup.original_encoding:", soup.original_encoding)
    print(f"soup.select({SELECTOR!r}):", len(soup.select(SELECTOR)))
    print("#feed у сирому HTML:", soup.select_one("#feed").get_text(strip=True))

    print("--- 2. Що бачить браузер: DOM після JavaScript (як F12 → Elements)")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(base)
        page.wait_for_selector(SELECTOR)
        print(f"document.querySelectorAll({SELECTOR!r}).length:",
              page.evaluate(f"document.querySelectorAll({SELECTOR!r}).length"))
        dom = BeautifulSoup(page.content(), "html.parser")      # page.content() — DOM, перетворений назад у HTML
        print(f"BeautifulSoup(page.content()).select(...):", len(dom.select(SELECTOR)))
        browser.close()

    print("--- 3. Звідки DOM узяв новини: JSON (як Network → Fetch/XHR)")
    data = requests.get(base + "api/news.json", timeout=5).json()
    print("items:", len(data["items"]))
    for item in data["items"]:
        print(f"  {item['time']} {item['title']} → {item['url']}")
