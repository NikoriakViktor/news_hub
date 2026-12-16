"""Крок 6: що робить parse_pravda_rss і чому так (усі виводи сторінок кроку 6).

З папки кроку:
    cd steps/06_ai_dev_tools
    PYTHONPATH=. python ../../examples/ai_dev_tools/rss_demo.py
"""
from email.utils import parsedate_to_datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from news_hub.models import is_allowed_host, is_rbc_host, validate_news
from news_hub.rss import parse_pravda_rss

print("== 1. GMT: відкинути пояс чи перевести в київський")
gmt = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 GMT")
print("як у рядку:   ", gmt.replace(tzinfo=None).time())
print("київський час:", gmt.astimezone(ZoneInfo("Europe/Kyiv")).time())

print("== 2. домени")
for host in ["www.pravda.com.ua", "epravda.com.ua", "fakepravda.com.ua", "pravda.com.ua.evil.com"]:
    print(f"{host:24} endswith: {host.endswith('pravda.com.ua')!s:5}  "
          f"is_allowed_host: {is_allowed_host(host)!s:5}  is_rbc_host: {is_rbc_host(host)}")

print("== 3. стрічка → модель")
feed = Path("tests/fixtures/pravda_rss.xml").read_text(encoding="utf-8")
raw = parse_pravda_rss(feed)
print("сирих новин:", len(raw))
valid, rejected = validate_news(raw)
for item in valid:
    print(item.source, item.lang, item.category, item.published_time, "|", item.title)
print("відхилено:", [(r.raw["title"], r.errors) for r in rejected])

print("== 4. pubDate: -0000, битий, порожній")
no_tz = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 -0000")
print("-0000 → tzinfo:", no_tz.tzinfo)
for value in ["garbage", ""]:
    try:
        parsedate_to_datetime(value)
    except ValueError as error:
        print(repr(value), "→", type(error).__name__, error)

print("== 5. HTML-сторінка замість RSS і порожня стрічка")
print(parse_pravda_rss("<html><body><h1>403 Forbidden</h1></body></html>"))
print(parse_pravda_rss("<rss><channel></channel></rss>"))
try:
    parse_pravda_rss("<rss><channel><item>")
except ValueError as error:
    print("обрізаний XML →", error)
