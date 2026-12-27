---
title: "Is Web Scraping Legal? robots.txt and Polite Scraping"
description: "Is web scraping legal and how to do it politely: terms of use, reading robots.txt in Python, request rate, an honest User-Agent, caching and personal data."
---

# Is Web Scraping Legal? robots.txt and Polite Scraping

**In short.** First look for an API or RSS: often no scraping is needed. If there is none, read `robots.txt` and the terms of use, send requests rarely, name your bot in `User-Agent`, and do not collect personal data or full texts. Whether it is legal in your case depends on the site and the country.

> **What you will take away from this chapter.** You already know how to get news out of HTML. Now the question is not "how" but "are you allowed to, how often, and is there a better way". You will learn to read `robots.txt` and check it from Python, to keep a pace for your requests, to identify yourself honestly, not to download the same thing twice and not to collect more than you need. And you will understand when you do not need HTML at all (there is RSS or an API), and when BeautifulSoup will not cope (the page is drawn by JavaScript).
>
> The output is real: Python 3.12, aiohttp 3.14.5. The `robots.txt` and the headers of rbc.ua were obtained on 19.12.2026; the other examples work with a local server on `127.0.0.1`.

## Story: "We have been blocked" { #problem }

Dmytro added twenty more rbc.ua pages to News Hub and ran the collection every minute: "the news must be fresh". A week later the site began to answer `403 Forbidden` to all requests from the server's address. Another week later a letter from the editors arrived at the project's email: "Your bot downloads our pages 30 times a minute and copies texts. Who are you?"

Each of Dmytro's decisions on its own seemed reasonable: more pages, fresher news, `asyncio.gather` for speed. But from the site's side it looked like load with no name and no purpose.

??? question "Think: what should Dmytro have done before the first request so that this would not happen?"
    Roughly this:

    1. Look whether the site offers the data itself: RSS, an API, a sitemap.
    2. Read `robots.txt` and the site's terms of use.
    3. Decide how often the data really changes, and not visit more often.
    4. Limit the number of simultaneous requests.
    5. Identify himself: a `User-Agent` with the bot's name and a contact.
    6. Not download what has not changed.
    7. Take only what is needed: the headline and the link, not the whole text of the article.

    Below is each point with examples.

## Idea: a guest in someone else's library { #mental-model }

A scraper is a guest in someone else's library. The library is open to everyone, but:

- there is a **sign with rules** at the entrance ("do not go into the archive"): this is `robots.txt`;
- there are **rules of use**: the site's terms of use and copyright;
- if you carry out all the books at once, nothing is left for other readers: this is the **request rate**;
- a guest **names themselves** at the door: `User-Agent`;
- a book you have already read is not borrowed a second time: **caching**;
- if there is a **catalog** (RSS or an API), you use it instead of walking the shelves.

## First look for RSS, an API or a sitemap { #api-first }

HTML is the most fragile source: it is written for people, and it changes with every redesign ([HTML parsing → fallback strategy](html_parsing.md#fallback)). Many sites offer data for programs themselves:

| Source | What it is | Why it is better than HTML |
|---|---|---|
| RSS / Atom | an XML feed of the latest publications | a stable format, the date in machine form, the site itself allows you to read it |
| public API | JSON at documented addresses | a contract, versions, limits are described |
| sitemap | an XML list of the site's addresses, often with a modification date | new pages without walking all the sections |
| the JSON from which the page draws itself | what the browser downloads in the Network tab | ready data, but without a contract: it can change at any time |

This is how News Hub does it: from [step 6](../tutorials/06_ai_dev_tools/index.md) on, the second source is the RSS feed of "Ukrainska Pravda" ([`rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py)). It is parsed by `xml.etree` from the standard library, and BeautifulSoup only cleans the HTML out of the news description. You will add another feed source, Atom, yourself in [Lab 1](../labs/lab_01_new_source.md).

Where to look: `<link rel="alternate" type="application/rss+xml">` in the `<head>` of a page, the `Sitemap:` line in `robots.txt`, a "for developers" section on the site.

## `robots.txt`: the sign at the entrance { #robots }

`robots.txt` sits at the root of a site and tells robots where not to go. The format is described in RFC 9309. Here is what rbc.ua returned on 19.12.2026:

```text title="https://www.rbc.ua/robots.txt"
User-Agent: *
Disallow: /?/
Disallow: /*?sver=*
Disallow: /promo/*
Disallow: /*/test/*
Disallow: /*/print/*
Disallow: /links.html
Disallow: /rus/top/new/*
Disallow: /ukr/top/new/*
Disallow: /rus/top/new/economic
Disallow: /hits/
Disallow: /cdn-cgi/

Sitemap: https://www.rbc.ua/static/sitemap/sitemap.index.xml
```

- `User-Agent: *`: rules for all robots.
- `Disallow: /hits/`: do not visit addresses that start with `/hits/`.
- `*` in a path means "any characters": `/*/print/*` closes the print versions in all sections.
- `Sitemap:`: where the list of the site's addresses is.

The standard library has `urllib.robotparser` for this. Let's check the pages of the News Hub scraper:

```python
import sys
from pathlib import Path
from urllib.robotparser import RobotFileParser

from news_hub.scraper import HEADERS, PAGES

robots = RobotFileParser()
robots.parse(Path(sys.argv[1]).read_text(encoding="utf-8").splitlines())   # what https://www.rbc.ua/robots.txt returned
agent = HEADERS["User-Agent"]

for url in PAGES:
    print(f"{url:36} can_fetch: {robots.can_fetch(agent, url)}")
for url in ("https://www.rbc.ua/hits/today", "https://www.rbc.ua/promo/x", "https://www.rbc.ua/ukr/print/news-1.html"):
    print(f"{url:42} can_fetch: {robots.can_fetch(agent, url)}")
print("crawl_delay:", robots.crawl_delay(agent), "| request_rate:", robots.request_rate(agent))
print("site_maps:", robots.site_maps())
```

??? question "Think: `/promo/x` and `/ukr/print/news-1.html` are closed by the rules. What will `can_fetch` say?"
    ```text
    https://www.rbc.ua/                  can_fetch: True
    https://www.rbc.ua/rus/news/         can_fetch: True
    https://www.rbc.ua/rus/economic/     can_fetch: True
    https://www.rbc.ua/rus/politics/     can_fetch: True
    https://www.rbc.ua/rus/society/      can_fetch: True
    https://www.rbc.ua/ukr/news/         can_fetch: True
    https://www.rbc.ua/ukr/economic/     can_fetch: True
    https://www.rbc.ua/hits/today              can_fetch: False
    https://www.rbc.ua/promo/x                 can_fetch: True
    https://www.rbc.ua/ukr/print/news-1.html   can_fetch: True
    crawl_delay: None | request_rate: None
    site_maps: ['https://www.rbc.ua/static/sitemap/sitemap.index.xml']
    ```

    All seven pages of the scraper are allowed, and `/hits/today` is correctly closed. But `urllib.robotparser` **allowed** `/promo/x` and `/ukr/print/…`: it compares the path with a rule as a prefix and does not understand `*` in a path. To it `/promo/*` is literally an address that starts with `/promo/*`.

The conclusion: `urllib.robotparser` is good for simple prefix rules, and it does not support rules with `*` and `$` (RFC 9309). If a site's `robots.txt` uses them, check such addresses by eye or take a library that implements RFC 9309. And also:

- `robots.txt` is downloaded **once** per collection run (or cached for a day), not before every page;
- `Crawl-delay` and `Request-rate` are non-standard, but if a site has specified them, respect them; rbc.ua does not have them (`None`);
- `robots.txt` is not protection and not permission for everything: it says where **not** to go, and what you may do with the data is said by the terms of use.

## Terms of use and copyright { #terms }

That a page is visible without a password does not mean that its content may be copied anywhere. Before collecting, read the site's terms of use: many news sites allow quoting a headline with a link but forbid reprinting texts.

News Hub takes exactly what an aggregator needs: **the headline, the link, the category and the time**. The text of the article stays on the site, and the reader goes there by the link. That way the aggregator brings readers to the source instead of taking them away.

If a site directly forbids automated collection, asks you to stop or closes access (a login, a captcha, `403`), that is the answer. Getting around such restrictions is no longer scraping but breaking the site's rules.

!!! note "This is not legal advice"
    The rules on copyright and automated data collection differ between countries and change. For a commercial project, a lawyer checks the terms of use of the sources.

## Pace and concurrency { #rate }

`asyncio.gather` over a hundred addresses of one site is a hundred simultaneous requests. For the site it cannot be told apart from an attack. Concurrency is limited with `asyncio.Semaphore` (or `limit_per_host` in `aiohttp.TCPConnector`):

```python
async def polite_fetch(urls: list[str], limit: int) -> list[str]:
    semaphore = asyncio.Semaphore(limit)
    headers = {"User-Agent": "NewsHubBot/1.0 (+https://github.com/NikoriakViktor/news_hub)"}

    async def one(session: aiohttp.ClientSession, url: str) -> str:
        async with semaphore:                      # no more than limit requests at once
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                resp.raise_for_status()
                return await resp.text(errors="replace")

    async with aiohttp.ClientSession() as session:
        return await asyncio.gather(*(one(session, url) for url in urls))
```

A local server answers in 0.2 s and counts how many requests it is processing at once:

```text
--- 1. одночасність
Semaphore(6): 6 сторінок за 0.2 с, одночасно на сервері максимум 6
Semaphore(2): 6 сторінок за 0.6 с, одночасно на сервері максимум 2
```

(The output is about concurrency: "6 pages in 0.2 s, at most 6 at once on the server", then "6 pages in 0.6 s, at most 2".)

Three times slower, but the site never sees more than two requests from you. For a collection run once every few minutes, 0.6 s is no problem.

Other rules of pace:

- **The collection frequency follows how often the data changes.** The feed updates once every few minutes, so there is no point collecting every second. rbc.ua itself on 19.12.2026 sent the header `cache-control: public, max-age 120` for `/ukr/news`: the page is considered fresh for two minutes.
- **`429 Too Many Requests` and `503` are a signal to slow down**, not to retry immediately. Respect `Retry-After`, pause with backoff ([HTTP clients → retries](http_clients.md#retries)).
- **Redirects are requests too.** On 19.12.2026 the address `https://www.rbc.ua/ukr/news/` (this is how it is written in `PAGES`) answered `301` to `http://www.rbc.ua/ukr/news`, and that one with another `301` to `https://www.rbc.ua/ukr/news`. One page, three requests. Write addresses in the form the site considers canonical.

## An honest `User-Agent` { #user-agent }

The `User-Agent` header tells the server who has come. Some advice from the internet (and some reference guides for AI agents) suggests putting in the string of a real browser, "so as not to be blocked". This is disguise: the site cannot tell you from a person, cannot write to you and cannot give the bot a separate limit. If you are noticed anyway, the whole address will be blocked.

An honest `User-Agent` contains **the bot's name, version and a contact**, a project page or an email:

```text
NewsHubBot/1.0 (+https://github.com/NikoriakViktor/news_hub)
```

In News Hub the scraper's headers are these ([`scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/scraper.py)):

```python
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; EduScraper/1.0; +educational)",
    "Accept-Language": "uk,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}
```

`Mozilla/5.0 (compatible; …)` is a historical form that search robots (`Googlebot`) use too. The bot does not pretend to be a browser: it names itself `EduScraper/1.0` and its purpose (`+educational`). What is missing is a contact: by convention, in place of `+educational` there is the address of a page where the site owner can learn who you are and how to reach you. For your own project, put its URL there.

## Caching: do not download the same thing twice { #caching }

The most polite request is the one that never happened. Three levels:

1. **Do not go while the data is fresh.** `Cache-Control: max-age=…` in a response says how many seconds the page can be considered fresh.
2. **A conditional request.** The server marks the version of a page with the `ETag` or `Last-Modified` header. Next time the client sends `If-None-Match: <ETag>` (or `If-Modified-Since`), and if nothing has changed, the server answers `304 Not Modified` with no body.
3. **Save the result.** A snapshot of the page or of the collected news lets you work without the site at all.

A conditional request on a local server:

```text
--- 2. умовний запит: ETag → If-None-Match
перший: 200 | ETag: "feed-v1" | байтів: 43
повтор: 304 | байтів: 0
```

(`умовний запит` is "conditional request", `перший` is "first", `повтор` is "repeat", `байтів` is "bytes".)

rbc.ua on 19.12.2026 returned for `/ukr/news` both `etag: W/"a07d…"` and `last-modified`. A repeated request with this `If-None-Match` a little later got a `200` with the full page: the feed had managed to update (or the server does not answer `304` to such requests; from outside you cannot tell which). A news feed changes too often for a conditional request to save anything here. For pages that change rarely (an archive, a page of a news item), a conditional request saves both your traffic and the site's server.

In News Hub:

- `data/rbc_news_snapshot.json` is a snapshot of 168 news items: step 1 works without a network ([`POST /api/scrape` from the snapshot](../tutorials/01_fastapi_basics/scrape_endpoint.md));
- saved pages in `tests/fixtures/`: the tests do not visit the site ([step 5](../tutorials/05_api_testing/html_fixtures.md));
- from step 3 on the news lives in a database with a unique `url`, and a repeated collection does not duplicate it;
- the Redis cache from step 4 caches **our API's responses**, not rbc.ua pages ([step 4](../tutorials/04_middleware_redis/cache.md)).

## Personal data { #personal-data }

A news item is about an event, but there are people on a page too: authors' names, readers' comments, profiles, photos. A name, an email, a social media profile are personal data, and their processing is regulated by law (in the EU by GDPR, in Ukraine by the Law "On Protection of Personal Data"), even if the data is public.

A simple rule: **do not collect what is not needed for your purpose.** News Hub takes the headline, the link, the category and the time. It does not take comments, authors or profiles, and so it does not have to decide how to store them, how long to keep them and how to delete them on request.

## When BeautifulSoup is not enough: JavaScript pages { #javascript }

BeautifulSoup parses **the HTML that came over the network**. Many modern sites send an almost empty page with `<div id="root"></div>` and a script that loads the data with a separate request and draws it in the browser. Such HTML simply has no news in it.

How to check this: compare "view page source" (`Ctrl+U`, what the scraper will get) with the inspector (F12 → Elements, the tree after the scripts). If the news is only in the inspector, the page is drawn by JavaScript. Step by step, with a demo feed in JavaScript and real output: [A Page Through the Browser's Eyes](browser_devtools.md#view-source).

What to do, in order of preference:

1. **Find the JSON from which the page draws itself.** DevTools → Network → Fetch/XHR filter, reload the page. Often you can see a request like `/api/news?page=1` with ready JSON there. You can get it with the same HTTP client, without HTML. But it is an internal interface of the site with no promises: it can change without warning, and the same rules apply to it: terms of use, pace, `User-Agent`.
2. **Look for the data in the HTML itself.** Sometimes a page arrives with the data inside `<script type="application/ld+json">` or `<script id="__NEXT_DATA__">`. This is JSON in a `script` tag: BeautifulSoup finds the tag, `json.loads` parses the contents.
3. **A real browser without a window**, Playwright or Selenium: it runs JavaScript, and you get the finished tree. This is tens of times slower and heavier (a separate browser process on the server), so only when the first two options are not there.

On rbc.ua the news is in the HTML that comes over the network: the real `/ukr/news` page on 19.12.2026 gave `parse_rbc_news` 32 news items without any browser.

## How to choose: API, RSS, HTML or a browser { #choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0{"do the terms and robots.txt<br>allow it?"} -- no --> STOP["do not collect<br>or make an agreement"]
    Q0 -- yes --> Q1{"is there a public API?"}
    Q1 -- yes --> API["HTTP client + JSON<br>+ Pydantic model"]
    Q1 -- no --> Q2{"is there RSS / Atom?"}
    Q2 -- yes --> RSS["xml.etree<br>like rss.py"]
    Q2 -- no --> Q3{"is the data in the HTML<br>from the network?"}
    Q3 -- yes --> Q4{"does the condition fit<br>into CSS?"}
    Q4 -- yes --> SEL["BeautifulSoup<br>select / select_one"]
    Q4 -- no --> FIND["BeautifulSoup<br>find with a function"]
    Q3 -- no --> Q5{"does the page take<br>data from JSON?"}
    Q5 -- yes --> XHR["the same JSON<br>with an HTTP client"]
    Q5 -- no --> BR["Playwright<br>a browser without a window"]

    class Q0,Q1,Q2,Q3,Q4,Q5 decision
    class STOP error
    class API,RSS success
    class SEL,FIND,XHR step
    class BR warning
```

The higher up the diagram you stopped, the more stable the source and the less code. A browser is the last option, not the first.

## Typical mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| parsing HTML right away | a fragile parser that breaks with a redesign | first RSS, API, sitemap |
| not reading `robots.txt` | collecting closed sections, blocking | read it once per collection run, respect `Disallow` |
| trusting `urllib.robotparser` on rules with `*` | closed addresses are "allowed" | check such rules separately or take an RFC 9309 parser |
| `gather` over hundreds of addresses of one site | load like an attack, `429`, `403` | `Semaphore`, `limit_per_host`, a pause between runs |
| retrying right after `429` / `503` | a wave of requests, blocking | `Retry-After`, backoff |
| the `User-Agent` of a real browser | disguise; the whole address gets blocked | the bot's name, version, contact |
| collecting every second data that changes once every few minutes | wasted traffic for both sides | frequency by `max-age` and the real update rate |
| copying the full texts of articles | breaking copyright and the site's terms | headline + link; the text stays on the site |
| collecting names, comments, profiles "just in case" | obligations concerning personal data | take only what the purpose needs |
| Playwright for every site | slow, heavy, fragile | first the JSON from the Network tab or the data in `<script>` |

## In News Hub { #news-hub }

| What | Where | State |
|---|---|---|
| RSS instead of HTML, where it exists | `rss.py` ([step 6](../tutorials/06_ai_dev_tools/index.md)); Atom: [Lab 1](../labs/lab_01_new_source.md) | done |
| `robots.txt` | the seven `PAGES` pages are allowed (as of 19.12.2026); there is no check in the code | by hand |
| concurrency | seven pages through `gather`: one request per page, the aiohttp limit (100) is not reached | enough for 7 pages |
| timeout and status | `ClientTimeout(total=15)`, `raise_for_status()` ([HTTP Clients](http_clients.md#news-hub)) | done |
| `User-Agent` | `EduScraper/1.0; +educational`: there is a name, no contact | partly |
| cache and snapshots | a snapshot of 168 news items, test fixtures, a database with a unique `url` | done |
| what we collect | headline, link, category, time; no article texts and no personal data | done |
| addresses from the admin | RSS by URL through `safe_fetch` with SSRF protection ([step 8](../tutorials/08_security/ssrf.md)) | done |

## Summary { #summary }

1. **First the API, RSS, sitemap.** HTML is for when there is nothing else.
2. **`robots.txt` and the terms of use** are read before the first request. `urllib.robotparser` does not understand `*` in paths.
3. **Pace:** limited concurrency, a frequency that follows the real update rate, `Retry-After` on `429`/`503`.
4. **An honest `User-Agent`:** the bot's name, version, contact. Do not disguise yourself as a browser.
5. **Caching:** do not go while it is fresh; conditional requests; snapshots for development and tests.
6. **Take only what you need:** the headline and the link, without article texts and personal data.
7. **Is the page drawn by JavaScript?** First the JSON from Network, then the data in `<script>`, and only then a browser.

## Check yourself { #questions }

1. Why look for RSS or an API if the HTML parser already works?
2. `robots.txt` contains `Disallow: /*/print/*`. What will `urllib.robotparser` say for `/ukr/print/1.html`? Why?
3. 50 pages of one site, each 0.2 s. How long will a collection with `Semaphore(5)` take? How many simultaneous requests will the site see?
4. What is wrong with `User-Agent: Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120.0`?
5. How is `If-None-Match` better than downloading again? When will it not help?
6. There is no news in the page source (`Ctrl+U`), but there is in the inspector. What do you do, and in what order?

??? success "Answers"

    1. RSS and APIs are made for programs: a stable format, the date in machine form, explicit permission from the site. HTML will change with the next redesign, and the parser will degrade quietly.
    2. `True`, "allowed". `urllib.robotparser` compares a prefix and does not understand `*` in a path; by RFC 9309 this address is closed.
    3. About 2 s (10 waves of 5 requests of 0.2 s each). At once, no more than 5.
    4. It is disguise as a browser: the site does not know it is a bot, cannot contact the owner and cannot give a separate limit. The honest one is `NewsHubBot/1.0 (+https://…)`.
    5. If the page has not changed, the server answers `304` with no body: less traffic and work for both. It will not help if the page changes more often than it is requested (a news feed), or if the server does not support `ETag`/`Last-Modified`.
    6. Find in the Network tab the JSON from which the page draws itself; look for the data in `<script type="application/ld+json">` or something similar; only then Playwright.

## What's next { #next }

You know how to get news out of HTML and how to do it politely. See how it works in the project line by line: [Step 1 → The parser: from HTML to news](../tutorials/01_fastapi_basics/parser.md). The main part ends here. Next in the menu are the deeper dives: first [What Kinds of API There Are](api_styles.md), when instead of request and response you need WebSocket, SSE or a webhook; then [REST API Refactoring Example: Migrating from v1 to v2](legacy_case.md), an API from the side of the one whom clients call. You can also go straight to [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](../03_fastapi_core/README.md).

**Sources:** [RFC 9309 — Robots Exclusion Protocol](https://www.rfc-editor.org/rfc/rfc9309); Python — [`urllib.robotparser`](https://docs.python.org/3/library/urllib.robotparser.html), [`asyncio.Semaphore`](https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore); [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110) (§8.8.3 `ETag`, §13.1.2 `If-None-Match`, §15.4.5 `304`, §10.1.5 `User-Agent`); [RFC 9111 — HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111) (§5.2.2.1 `max-age`); [RFC 6585 §4 — 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585#section-4); [aiohttp — Client Reference: `TCPConnector`](https://docs.aiohttp.org/en/stable/client_reference.html#aiohttp.TCPConnector); [Playwright for Python](https://playwright.dev/python/).
