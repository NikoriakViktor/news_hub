"""Вкладка Network без DevTools: які запити зробила сторінка, з якими заголовками, і що потрапить у «Copy as cURL».

Запуск: python 02_network.py
"""

import shlex
import time
from urllib.parse import urlsplit

import requests
from playwright.sync_api import sync_playwright

from demo_server import serve


def short(url: str) -> str:
    return urlsplit(url).path


with serve() as base:
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()

        print("--- 1. Усі відповіді, які отримала сторінка")
        responses = []
        page.on("response", responses.append)
        page.goto(base)
        page.wait_for_selector("li.news-item")
        print(f"{'тип':10} {'шлях':18} {'статус':6} {'Content-Type':32} Cache-Control")
        for r in responses:
            h = r.headers
            print(f"{r.request.resource_type:10} {short(r.url):18} {r.status:<6} "
                  f"{h.get('content-type', ''):32} {h.get('cache-control', '')}")

        print("--- 2. Документ: хто питав")
        doc = next(r for r in responses if r.request.resource_type == "document")
        print("User-Agent браузера:", doc.request.all_headers()["user-agent"])
        print("User-Agent requests:", requests.Session().headers["User-Agent"])
        print("Set-Cookie у відповіді:", doc.header_value("set-cookie"))

        print("--- 3. Запит JSON: що скопіює «Copy as cURL»")
        api = next(r for r in responses if short(r.url).endswith(".json"))
        headers = api.request.all_headers()
        curl = ["curl", api.url] + [x for k, v in sorted(headers.items()) for x in ("-H", f"{k}: {v}")]
        print(shlex.join(curl))
        print("cookie у запиті JSON:", headers.get("cookie"))
        safe = ["curl", api.url, "-H", "accept: */*"]
        print("без сесії:", shlex.join(safe))

        print("--- 4. Повільна мережа і вимкнений кеш (те, що роблять Throttling і Disable cache)")
        page2 = browser.new_page()
        cdp = page2.context.new_cdp_session(page2)
        cdp.send("Network.enable")
        cdp.send("Network.setCacheDisabled", {"cacheDisabled": True})
        cdp.send("Network.emulateNetworkConditions",
                 {"offline": False, "latency": 400, "downloadThroughput": -1, "uploadThroughput": -1})
        start = time.perf_counter()
        page2.goto(base, wait_until="domcontentloaded")
        print("після DOMContentLoaded: новин", page2.locator("li.news-item").count(),
              "| #feed:", page2.locator("#feed").inner_text())
        page2.wait_for_selector("li.news-item")
        print("після fetch: новин", page2.locator("li.news-item").count(),
              f"| минуло ≈{(time.perf_counter() - start) * 1000:.0f} мс")
        browser.close()
