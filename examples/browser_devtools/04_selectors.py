"""Скопійований селектор (позиція в дереві) проти змістовного (класи й атрибути).

Дві зміни, які трапляються щодня: прийшла нова новина і верстальник обгорнув стрічку в <main>.
Запуск: python 04_selectors.py
"""

from playwright.sync_api import sync_playwright

from demo_server import serve

COPIED = "body > ul > li:nth-child(2) > a"            # позиція в дереві: так часто виглядає «Copy selector»
SEMANTIC = "li.news-item > a.news-item__title"         # написаний руками: що це, а не де воно

NEW_ITEM = """
const li = document.createElement("li");
li.className = "news-item";
li.innerHTML = '<a class="news-item__title" href="/news/105-novyna.html">'
  + '<time datetime="2026-12-19T09:10:00+02:00">09:10</time> Демо: нова новина згори</a>';
document.getElementById("feed").prepend(li);
"""

WRAP_IN_MAIN = """
const main = document.createElement("main");
const feed = document.getElementById("feed");
feed.before(main);
main.append(feed);
"""


def show(page, label: str) -> None:
    copied = page.locator(COPIED)
    print(f"--- {label}")
    print(f"  {COPIED!r}: {copied.count()} →",
          repr(copied.first.inner_text()) if copied.count() else "нічого")
    print(f"  {SEMANTIC!r}: {page.locator(SEMANTIC).count()} новин,",
          "перша:", repr(page.locator(SEMANTIC).first.inner_text()))


with serve() as base, sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page()
    page.goto(base)
    page.wait_for_selector(SEMANTIC)
    show(page, "1. сторінка як є")
    page.evaluate(NEW_ITEM)
    show(page, "2. згори з'явилась нова новина")
    page.evaluate(WRAP_IN_MAIN)
    show(page, "3. стрічку обгорнули в <main>")
    browser.close()
