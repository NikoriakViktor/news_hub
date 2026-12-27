---
title: "Parse an Atom Feed in Python: Why RSS Code Finds Nothing"
description: "How to parse an Atom feed in Python: the XML namespace, a link in an attribute, relative URLs, time zones and why an RSS parser silently returns an empty list."
---

# Parse an Atom Feed in Python: Why RSS Code Finds Nothing { #lab-01 }

**In short.** An RSS parser returns an empty list for Atom because the format is different: the tags are in the `http://www.w3.org/2005/Atom` namespace, and the link is written in an attribute. Write a separate function for Atom and choose the parser by the root of the document. An unknown root must give an error, not an empty result.

| | |
|---|---|
| Starting point | [step 6](../tutorials/06_ai_dev_tools/index.md) — `steps/06_ai_dev_tools` |
| What it trains | parsing XML with namespaces, relative URLs, time with a time zone, a fixture instead of the network, the "raw data → model" boundary, collecting several feeds without failing because of one bad feed |
| Difficulty | ★★☆ |
| Estimated time | 3–4 hours |

## Story { #story }

Monday morning. Olena is scrolling the News Hub feed and asks Dmytro: "Why are there only rbc.ua and
Ukrainska Pravda here? Ukrinform is the first to publish half of the official news". He passes the question on to you. You open the Ukrinform site and find
the `atom.xml` feed. "Well, that is the same as RSS," you think. "I will pass it to `parse_pravda_rss`, and that's it."

You pass it in. There is no error. There is no news either: the function silently returns `[]`. Nobody would even have noticed if Olena had not been
waiting for exactly this news.

In this lab you will find out why "one more XML feed" is a separate format, write a parser for it, and make sure
that the next feed which returns the wrong thing does not disappear silently but gives a visible error.

## Goal { #goal }

**Problem.** News Hub has two sources: the HTML feed of rbc.ua (`parser.py`) and the RSS of Ukrainska Pravda (`rss.py`). The third source, Ukrinform, serves its feed in the **Atom** format. This is not "one more RSS": all the tags are in the `http://www.w3.org/2005/Atom` namespace, the link is written in the `href` attribute of the `<link rel="alternate">` tag and can be relative, the date is in RFC 3339 (`2026-11-10T08:00:00Z`), and the category is in the `term` attribute. The RSS parser will not help here, and `root.iter("entry")` will find nothing, because the tag is really called `{http://www.w3.org/2005/Atom}entry`.

**Change.** Three parts:

1. `news_hub/atom.py` — `parse_atom(feed, feed_url) -> list[RawNews]`;
2. the `ukrinform.ua` domain goes into `ALLOWED_DOMAINS` (`models.py`);
3. `news_hub/feeds.py` — one entry point for feeds: `parse_feed` chooses a parser by the document's root, `scrape_feeds` collects several feeds at the same time, the way `scrape_all_async` collects pages.

**Result.** RSS and Atom are collected with one call. A captcha page with code `200` or `404` gives an error in `PageResult.error` and does not break the collection. Every Ukrinform news item passes the same `NewsItem` check as the news from rbc.ua.

**Rule.** A new source starts with **a fixture and tests for the edge cases**, the parser comes after that. The parser returns raw `RawNews` and drops nothing silently: the model rejects bad news, and you can see them in `rejected`.

The lab differs from the task ["the third source through a skill"](../tutorials/06_ai_dev_tools/checkpoint.md#third-source): there it is one more RSS, while here it is another format, your own fixture with deliberate traps, and collection over HTTP.

## Where we start { #start }

```bash
cp -r steps/06_ai_dev_tools lab_01 && cd lab_01
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

```text
113 passed in 3.19s
```

Worth rereading: [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py) (the same approach for RSS), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/scraper.py) (`fetch_one`, `_outcome`), [`tests/integration/test_scraper_server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/integration/test_scraper_server.py) (a fake site on `TestServer`).

## Requirements { #requirements }

**The fixture** `tests/fixtures/ukrinform_atom.xml` is a practice snapshot, marked as such in a comment (the headlines are made up). Each entry in it checks a separate case:

| Entry | What it checks |
|---|---|
| Ministry of Finance bonds | an ordinary entry; it has both `published` and `updated`, and `published` is taken; `summary type="html"` with `&lt;p&gt;` |
| resilience point (a warm shelter with power) | a **relative** link `/rubric-society/…`; a date with `Z` (UTC) |
| "Ministry of Finance… (updated)" | a **duplicate** of the first entry's link — it is skipped |
| additional trains | **no date** — the news item stays, `datetime == ""` |
| "Photo of the day" | two `<link>` tags: first `rel="enclosure"` (a picture), then `alternate`; the title is too short, so the model will reject the news item |
| without a link | there is no `<link>` — the entry is skipped |
| a reprint from another site | a link to `evil.example.com` — the parser returns it, the model rejects it |
| black ice | the date is `вчора ввечері` ("yesterday evening") — it does not break the feed, `datetime == ""` |

The titles in the fixture are Ukrainian data and stay as they are; the table above tells you which entry is which.

```xml title="tests/fixtures/ukrinform_atom.xml"
<?xml version="1.0" encoding="UTF-8"?>
<!-- Навчальний знімок стрічки у форматі Atom 1.0. Заголовки вигадані для лаби:
     справжня стрічка щодня інша, а тестам потрібні сталі дані. -->
<feed xmlns="http://www.w3.org/2005/Atom" xml:base="https://www.ukrinform.ua/">
  <title>Укрінформ</title>
  <id>https://www.ukrinform.ua/</id>
  <updated>2026-11-10T11:00:00+02:00</updated>
  <link rel="self" href="https://www.ukrinform.ua/atom.xml"/>
  <entry>
    <title>Мінфін розмістив облігації на 12 мільярдів</title>
    <link rel="alternate" href="https://www.ukrinform.ua/rubric-economy/4012001-minfin-rozmistyv-oblihatsii.html"/>
    <id>urn:ukrinform:4012001</id>
    <published>2026-11-10T09:15:00+02:00</published>
    <updated>2026-11-10T11:00:00+02:00</updated>
    <category term="Економіка"/>
    <summary type="html">&lt;p&gt;Попит перевищив пропозицію.&lt;/p&gt;</summary>
  </entry>
  <entry>
    <title>У Києві відкрили ще один пункт незламності</title>
    <link href="/rubric-society/4012002-u-kyievi-vidkryly-punkt.html"/>
    <id>urn:ukrinform:4012002</id>
    <updated>2026-11-10T08:00:00Z</updated>
    <category term="Суспільство"/>
    <summary>Пункт працюватиме цілодобово.</summary>
  </entry>
  <entry>
    <title>Мінфін розмістив облігації (оновлено)</title>
    <link rel="alternate" href="https://www.ukrinform.ua/rubric-economy/4012001-minfin-rozmistyv-oblihatsii.html"/>
    <id>urn:ukrinform:4012001-2</id>
    <updated>2026-11-10T10:30:00+02:00</updated>
  </entry>
  <entry>
    <title>Укрзалізниця призначила додаткові поїзди на свята</title>
    <link rel="alternate" href="https://www.ukrinform.ua/rubric-society/4012003-dodatkovi-poizdy.html"/>
    <id>urn:ukrinform:4012003</id>
    <category term="Суспільство"/>
  </entry>
  <entry>
    <title>Фото дня</title>
    <link rel="enclosure" type="image/jpeg" href="https://static.ukrinform.ua/photos/4012004.jpg"/>
    <link rel="alternate" href="https://www.ukrinform.ua/rubric-society/4012004-foto-dnia.html"/>
    <id>urn:ukrinform:4012004</id>
    <updated>2026-11-10T07:30:00+02:00</updated>
  </entry>
  <entry>
    <title>Новина без посилання не потрапить у стрічку</title>
    <id>urn:ukrinform:4012005</id>
    <updated>2026-11-10T07:00:00+02:00</updated>
  </entry>
  <entry>
    <title>Передрук з чужого сайту про погоду на вихідні</title>
    <link rel="alternate" href="https://evil.example.com/news/4012006.html"/>
    <id>urn:ukrinform:4012006</id>
    <updated>2026-11-10T06:45:00+02:00</updated>
  </entry>
  <entry>
    <title>Синоптики попередили про ожеледицю на дорогах</title>
    <link rel="alternate" href="https://www.ukrinform.ua/rubric-society/4012007-ozheledytsia.html"/>
    <id>urn:ukrinform:4012007</id>
    <updated>вчора ввечері</updated>
    <category term="Суспільство"/>
  </entry>
</feed>
```

**`parse_atom(feed: str, feed_url: str) -> list[RawNews]`** (`news_hub/atom.py`):

- `xml.etree.ElementTree` from the standard library, as in `rss.py` (no `feedparser`);
- broken XML → `ValueError`; the root is not an Atom `<feed>` (an HTML page, RSS) → `ValueError`, not `[]`; an empty `<feed>` → `[]`;
- the link: the first `<link>` with `rel="alternate"` or without `rel` (in Atom these mean the same); a relative one is resolved against the root's `xml:base`, and without it against `feed_url`;
- an entry without a link and a repeated link are skipped; the order is the same as in the feed;
- `datetime` is `published`, and if it is missing, then `updated`; converted to Kyiv time without a zone (`"2026-11-10T10:00:00"`), as in `rss.py`; no date or a date that cannot be parsed → `""`;
- `category` is the `term` attribute; `description` is the text of `summary` without HTML tags.

**`news_hub/feeds.py`:**

- `parse_feed(text, feed_url)`: root `rss` → `parse_pravda_rss`, Atom `feed` → `parse_atom`, otherwise `ValueError("невідомий формат стрічки: <html>")` (the message means "unknown feed format"; the root tag is in the angle brackets);
- `fetch_feed(session, url, t0)` returns the same as `scraper.fetch_one`: `(PageResult, list[RawNews])`. `ClientError`, a timeout and `ValueError` are written into `PageResult.error` as `"ValueError: …"`;
- `scrape_feeds(feeds)` — `asyncio.gather` over all the feeds, the result goes through `_outcome` (without duplicates by url).

**Do not change:** `POST /api/scrape` still accepts only rbc.ua pages (`is_rbc_host`), and no existing test is edited.

## Acceptance criteria { #acceptance }

Two test files. Put them into the project before you write code.

```python title="tests/unit/test_atom.py"
"""Lab 1: an Atom feed as the third source. The specification comes before the code; fixture tests/fixtures/ukrinform_atom.xml."""
from pathlib import Path

import pytest

from news_hub.atom import parse_atom
from news_hub.models import is_allowed_host, validate_news

FIXTURES = Path(__file__).parent.parent / "fixtures"
FEED = (FIXTURES / "ukrinform_atom.xml").read_text(encoding="utf-8")
FEED_URL = "https://www.ukrinform.ua/atom.xml"


def test_entries_in_feed_order_without_duplicates_and_without_links() -> None:
    assert [n["url"] for n in parse_atom(FEED, FEED_URL)] == [
        "https://www.ukrinform.ua/rubric-economy/4012001-minfin-rozmistyv-oblihatsii.html",
        "https://www.ukrinform.ua/rubric-society/4012002-u-kyievi-vidkryly-punkt.html",   # was relative
        "https://www.ukrinform.ua/rubric-society/4012003-dodatkovi-poizdy.html",
        "https://www.ukrinform.ua/rubric-society/4012004-foto-dnia.html",                  # alternate, not enclosure
        "https://evil.example.com/news/4012006.html",
        "https://www.ukrinform.ua/rubric-society/4012007-ozheledytsia.html",
    ]


def test_fields_are_clean_text() -> None:
    first = parse_atom(FEED, FEED_URL)[0]
    assert first == {"title": "Мінфін розмістив облігації на 12 мільярдів",
                     "url": "https://www.ukrinform.ua/rubric-economy/4012001-minfin-rozmistyv-oblihatsii.html",
                     "category": "Економіка",
                     "description": "Попит перевищив пропозицію.",             # summary type="html" without <p>
                     "datetime": "2026-11-10T09:15:00"}                       # published, not updated


def test_time_is_kyiv_local_and_never_breaks_the_feed() -> None:
    """+02:00 and Z → Kyiv time without a zone; no date or «вчора ввечері» ("yesterday evening") → "" (the news item stays)."""
    assert [n["datetime"] for n in parse_atom(FEED, FEED_URL)] == [
        "2026-11-10T09:15:00", "2026-11-10T10:00:00", "", "2026-11-10T07:30:00", "2026-11-10T06:45:00", ""]


def test_relative_link_without_xml_base_uses_feed_url() -> None:
    feed = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Заголовок відносної новини</title>'
            '<link href="news/1.html"/></entry></feed>')
    assert parse_atom(feed, "https://www.ukrinform.ua/ukr/atom.xml")[0]["url"] == \
        "https://www.ukrinform.ua/ukr/news/1.html"


@pytest.mark.parametrize("text", [
    "<html><body><h1>403 Forbidden</h1></body></html>",       # an error page with code 200
    "<rss><channel></channel></rss>",                         # another format, not Atom
    "<feed><entry>",                                           # broken XML
])
def test_not_atom_raises_value_error(text: str) -> None:
    with pytest.raises(ValueError):
        parse_atom(text, FEED_URL)


def test_empty_feed_is_empty_list() -> None:
    assert parse_atom('<feed xmlns="http://www.w3.org/2005/Atom"></feed>', FEED_URL) == []


def test_pipeline_atom_to_model() -> None:
    valid, rejected = validate_news(parse_atom(FEED, FEED_URL))
    assert [(n.source, n.lang, n.category) for n in valid] == [
        ("ukrinform.ua", "uk", "Економіка"), ("ukrinform.ua", "uk", "Суспільство"),
        ("ukrinform.ua", "uk", "Суспільство"), ("ukrinform.ua", "uk", "Суспільство"),
    ]
    assert [r.raw["title"] for r in rejected] == ["Фото дня", "Передрук з чужого сайту про погоду на вихідні"]


@pytest.mark.parametrize(("host", "allowed"), [
    ("ukrinform.ua", True), ("www.ukrinform.ua", True),
    ("fakeukrinform.ua", False), ("ukrinform.ua.evil.com", False),
])
def test_ukrinform_is_allowed_host(host: str, allowed: bool) -> None:
    assert is_allowed_host(host) is allowed
```

```python title="tests/integration/test_feeds_server.py"
"""Lab 1: collecting feeds (RSS and Atom) with real aiohttp against a local server, without the internet."""
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub.feeds import parse_feed, scrape_feeds

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest_asyncio.fixture
async def feeds_site() -> AsyncIterator[TestServer]:
    def xml(name: str) -> web.Response:
        return web.Response(text=(FIXTURES / name).read_text(encoding="utf-8"), content_type="application/xml")

    async def atom(request: web.Request) -> web.Response:
        return xml("ukrinform_atom.xml")

    async def rss(request: web.Request) -> web.Response:
        return xml("pravda_rss.xml")

    async def captcha(request: web.Request) -> web.Response:        # 200, but not a feed
        return web.Response(text="<html><body>Підтвердіть, що ви не робот</body></html>", content_type="text/html")

    app = web.Application()
    app.router.add_get("/atom.xml", atom)
    app.router.add_get("/rss.xml", rss)
    app.router.add_get("/captcha/", captcha)
    async with TestServer(app) as server:
        yield server


def test_parse_feed_dispatches_by_root() -> None:
    atom = (FIXTURES / "ukrinform_atom.xml").read_text(encoding="utf-8")
    rss = (FIXTURES / "pravda_rss.xml").read_text(encoding="utf-8")
    assert len(parse_feed(atom, "https://www.ukrinform.ua/atom.xml")) == 6
    assert len(parse_feed(rss, "https://www.pravda.com.ua/rss/")) == 4
    with pytest.raises(ValueError, match="невідомий формат стрічки: <html>"):
        parse_feed("<html></html>", "https://www.ukrinform.ua/")


@pytest.mark.asyncio
async def test_rss_and_atom_in_one_scrape_and_bad_feeds_do_not_break_it(feeds_site: TestServer) -> None:
    urls = [str(feeds_site.make_url(path)) for path in ("/atom.xml", "/rss.xml", "/captcha/", "/missing/")]
    outcome = await scrape_feeds(urls)

    assert [page.count for page in outcome.pages] == [6, 4, 0, 0]
    assert outcome.pages[0].error is None and outcome.pages[1].error is None
    assert outcome.pages[2].error == "ValueError: невідомий формат стрічки: <html>"
    assert (outcome.pages[3].error or "").startswith("ClientResponseError")
    sources = {item["url"].split("/")[2] for item in outcome.news}
    assert sources == {"www.ukrinform.ua", "evil.example.com", "www.pravda.com.ua", "www.epravda.com.ua"}
    assert len(outcome.news) == 10
```

Pay attention to the integration test. The feed is served by `127.0.0.1:<port>`, and still the relative link becomes `https://www.ukrinform.ua/…`, because the fixture has `xml:base`. Without `xml:base` the news would get the address of the test server, and the model would reject them.

**Before the change** the modules do not exist, so the tests cannot be collected:

```text
E   ModuleNotFoundError: No module named 'news_hub.atom'
=========================== short test summary info ============================
ERROR tests/integration/test_feeds_server.py
ERROR tests/unit/test_atom.py
!!!!!!!!!!!!!!!!!!! Interrupted: 2 errors during collection !!!!!!!!!!!!!!!!!!!!
2 errors in 0.73s
```

**After** the reference solution:

```text
$ pytest -q
128 passed in 4.09s
$ mypy --strict news_hub
Success: no issues found in 15 source files
```

**The lab is done when:**

- [ ] both test files are in the project unchanged and are green together with all 113 tests of the step;
- [ ] `mypy --strict news_hub` is clean;
- [ ] you can explain where in your code each of the eight fixture entries is dropped or rejected, and why exactly there.

## Think before you write code { #think }

??? question "Think: why does `parse_pravda_rss` not fail on the Ukrinform feed, but return an empty list?"
    The RSS parser looks for `item` tags. In Atom the entries are called `entry`, and on top of that they live in a namespace. Here is what
    `ElementTree` sees in the lab's fixture (run in a copy of step 6):

    ```python
    root = ET.fromstring(feed)
    print(root.tag)
    print(len(list(root.iter("entry"))), len(list(root.iter("{http://www.w3.org/2005/Atom}entry"))))
    print(parse_pravda_rss(feed))
    ```

    ```text
    {http://www.w3.org/2005/Atom}feed
    0 8
    []
    ```

    The root tag is not `feed` but `{http://www.w3.org/2005/Atom}feed`. A search by the short name finds zero entries, and
    by the full name all eight. The RSS parser finds no `item` at all and honestly returns "there is no news". That is why the format
    is determined by the root of the document, not by the fact that "it is XML too".

??? question "Think: the site returned a captcha page with code `200`. What is better for the parser to return: `[]` or an error?"
    An empty list means "the feed is there, there is just no new news". A captcha means "we did not get the feed". If you
    return `[]`, the collection will look successful, and Ukrinform will quietly disappear from News Hub for several days. Compare the two
    parsers on the same captcha page:

    ```text
    rss: []
    atom: ValueError очікуємо Atom (<feed>), а отримали <html>
    ```

    The Ukrainian words in the second line mean "expected Atom (`<feed>`) but got `<html>`". `parse_pravda_rss` is silent. `parse_atom` from the reference solution raises `ValueError`, and `fetch_feed` writes it into
    `PageResult.error`. You can see it in the collection report, and it does not break the other feeds.

??? question "Think: the link in the entry, `/rubric-society/…`, is relative. What should it be resolved against?"
    Against the address that the feed itself gives: the root's `xml:base` attribute, and without it the feed's address. Look at what
    `urljoin` gives with two different bases:

    ```text
    urljoin("https://www.ukrinform.ua/", "/rubric-society/4012002-….html")
    → https://www.ukrinform.ua/rubric-society/4012002-u-kyievi-vidkryly-punkt.html
    urljoin("http://127.0.0.1:41235/atom.xml", "/rubric-society/4012002-….html")
    → http://127.0.0.1:41235/rubric-society/4012002-u-kyievi-vidkryly-punkt.html
    ```

    In the integration test the feed is served by a local server. If the base were taken only from the request address, the news item would have the address
    `127.0.0.1`, and `NewsItem` would reject it as a foreign domain. The `xml:base` in the fixture makes the result the same no matter
    where the feed was downloaded from.

??? question "Think: the parser returns the "Photo of the day" entry, although its title is too short. Why not drop it right in the parser?"
    Then News Hub would have two places that decide what a "bad news item" is: the parser and the `NewsItem` model. Sooner or later
    the rules would drift apart. The parser only translates a format into `RawNews` and drops nothing silently. The model does the rejecting, and
    every rejected news item is visible in `rejected` together with the reason (this is what `test_pipeline_atom_to_model` checks).

## Hints { #hints }

??? tip "Namespaces in ElementTree"

    `ET.fromstring` writes a tag with a namespace as `{uri}local`. Create a constant `ATOM = "{http://www.w3.org/2005/Atom}"` and search with `entry.find(ATOM + "title")`, `root.iter(ATOM + "entry")`. The `xml:base` attribute is `root.get("{http://www.w3.org/XML/1998/namespace}base")`.

??? tip "Relative links"

    `urllib.parse.urljoin(base, href)`: an absolute `href` comes back as it is, `"/a.html"` is taken from the site root, `"news/1.html"` from the "folder" of the base. The base itself also has to be resolved against the feed address: `urljoin(feed_url, xml_base or "")`.

??? tip "RFC 3339 and `Z`"

    `datetime.fromisoformat` in Python 3.11+ understands `Z`, but in 3.10 it does not. To make the code work on both versions, do `value.replace("Z", "+00:00")`. An empty string and `вчора ввечері` give `ValueError`; in that case return `""`.

??? tip "Why `ValueError` in `fetch_feed`"

    `asyncio.gather` without `return_exceptions` fails on the first exception, and the news from the other feeds is lost. That is why `fetch_one` catches errors inside and writes them into `PageResult.error`. For feeds, the parser's `ValueError` is added to the network errors.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    `news_hub/models.py` — one change:

    ```python
    ALLOWED_DOMAINS: tuple[str, ...] = ("rbc.ua", "pravda.com.ua", "epravda.com.ua", "ukrinform.ua")
    ```

    `news_hub/atom.py`:

    ```python
    import xml.etree.ElementTree as ET
    from datetime import datetime, timezone
    from urllib.parse import urljoin
    from zoneinfo import ZoneInfo

    from bs4 import BeautifulSoup

    from .parser import RawNews

    ATOM = "{http://www.w3.org/2005/Atom}"
    XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
    KYIV = ZoneInfo("Europe/Kyiv")


    def _text(entry: ET.Element, tag: str) -> str:
        found = entry.find(ATOM + tag)
        return (found.text or "").strip() if found is not None else ""


    def _alternate_href(entry: ET.Element) -> str:
        for link in entry.findall(ATOM + "link"):
            if link.get("rel", "alternate") == "alternate" and link.get("href"):
                return link.get("href", "").strip()
        return ""


    def _kyiv_datetime(value: str) -> str:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return ""
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(KYIV).replace(tzinfo=None).isoformat()


    def parse_atom(feed: str, feed_url: str) -> list[RawNews]:
        try:
            root = ET.fromstring(feed)
        except ET.ParseError as error:
            raise ValueError(f"пошкоджений Atom: {error}") from error
        if root.tag != ATOM + "feed":
            raise ValueError(f"очікуємо Atom (<feed>), а отримали <{root.tag}>")

        base = urljoin(feed_url, root.get(XML_BASE, ""))
        news_list: list[RawNews] = []
        seen_urls: set[str] = set()
        for entry in root.iter(ATOM + "entry"):
            href = _alternate_href(entry)
            url = urljoin(base, href) if href else ""
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            category = entry.find(ATOM + "category")
            news_list.append({
                "title": _text(entry, "title"),
                "url": url,
                "category": (category.get("term", "") if category is not None else "").strip(),
                "description": BeautifulSoup(_text(entry, "summary"), "html.parser").get_text().strip(),
                "datetime": _kyiv_datetime(_text(entry, "published") or _text(entry, "updated")),
            })
        return news_list
    ```

    `news_hub/feeds.py` uses `HEADERS`, `PageResult`, `ScrapeOutcome` and `_outcome` from `scraper.py`. There is no new result model:

    ```python
    def parse_feed(text: str, feed_url: str) -> list[RawNews]:
        try:
            root = ET.fromstring(text)
        except ET.ParseError as error:
            raise ValueError(f"пошкоджена стрічка: {error}") from error
        if root.tag == "rss":
            return parse_pravda_rss(text)
        if root.tag == ATOM + "feed":
            return parse_atom(text, feed_url)
        raise ValueError(f"невідомий формат стрічки: <{root.tag}>")


    async def fetch_feed(session: aiohttp.ClientSession, url: str, t0: float) -> tuple[PageResult, list[RawNews]]:
        start = time.perf_counter() - t0
        error = None
        items: list[RawNews] = []
        try:
            async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                resp.raise_for_status()
                text = await resp.text(errors="replace")
            items = parse_feed(text, url)
        except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
            error = f"{type(e).__name__}: {e}"
        end = time.perf_counter() - t0
        return PageResult(url=url, start=round(start, 3), end=round(end, 3), count=len(items), error=error), items


    async def scrape_feeds(feeds: list[str]) -> ScrapeOutcome:
        t0 = time.perf_counter()
        async with aiohttp.ClientSession() as session:
            results = await asyncio.gather(*(fetch_feed(session, url, t0) for url in feeds))
        return _outcome(list(results), t0)
    ```

    It is worth updating the error for a foreign domain in `NewsItem.only_allowed` to «очікуємо новину з rbc.ua, pravda.com.ua, epravda.com.ua або ukrinform.ua» ("expected news from rbc.ua, pravda.com.ua, epravda.com.ua or ukrinform.ua"). The tests do not check its text, but a reader of the API sees it.

## Check it yourself { #self-check }

- Remove `xml:base` from the fixture. The unit tests stay green, because there `feed_url` is already on the Ukrinform domain, but the integration test fails: `127.0.0.1:<port>` appears among the sources. What address does the "resilience point" news item have now, and what would the model do with it?
- In `_alternate_href`, change the condition to "the first `<link>` there is". Which test catches this?
- Why does `parse_feed` determine the format by the document root, and not by `Content-Type` or by the `.xml` ending of the address?
- Nobody calls `scrape_feeds` from the API yet. What is needed for `POST /api/scrape` to collect feeds as well? Pay attention to `ScrapeRequest.only_rbc`, and to the fact that arbitrary user URLs mean SSRF ([step 8](../tutorials/08_security/ssrf.md)).
- Is `mypy --strict news_hub` clean? `_text` and `_kyiv_datetime` have the same names in `rss.py` and `atom.py`. Is it worth merging them, and what would then become a shared dependency?

**Official documentation:** [Beautiful Soup](https://www.crummy.com/software/BeautifulSoup/bs4/doc/) — searching HTML; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — validation and serialization.
