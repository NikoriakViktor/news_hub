---
title: "Python Mock HTTP Server for Tests with aiohttp TestServer"
description: "How to start a local HTTP server in Python tests with aiohttp TestServer: real headers, 403 and timeouts, when it beats a mock and where its limits are."
---

# Python Mock HTTP Server for Tests with aiohttp TestServer

**In short.** A local server in a test returns real bytes, headers and codes, so it finds bugs that a mock does not see: a wrong encoding, a timeout, a `403` refusal. `aiohttp` has `TestServer` for this. Keep a mock for checking your own logic around the call.

> Step 5 · chapter 4 of 7. Code: [`tests/integration/test_scraper_server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_scraper_server.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/scraper.py), [`tests/integration/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_async_api.py).
> Theory: [Mock, Stub and Fake](../../07_testing/test_doubles.md); aiohttp: [Testing, `TestServer`](https://docs.aiohttp.org/en/stable/testing.html).
> Examples for this chapter: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_http_server.py`, `broken_bytes.py`, `gather_vs_queue.py`, `fakeredis_race.py`).

> **What you will take away from this chapter.** You will start a real HTTP server on `127.0.0.1` inside a test, have it serve saved pages, and run the scraper against it without any replacement. This test will find the second bug of the step: one page with one "broken" byte brought down the whole scrape, and the mock did not see it and could not. You will understand the difference between a mock and a fake, learn to choose between them, and see that a fake also has a limit: a race is invisible on fakeredis, only a real Redis shows it.

## The task { #task }

The [mock](mock_network.md) gave `scraper.py` 93% coverage, and all six tests are green. But remember how it is built: its `response.text` is `AsyncMock(return_value=html)`, that is, an **already finished string**. Everything that stands **between** the request and the HTML string is not run under the mock:

- the connection and the request headers;
- the response status and `raise_for_status`;
- **decoding the bytes** into a string;
- the timeout.

The mock checked what `fetch_one` does with a response. Whether it can **get** one, it did not.

??? question "Think: a real page arrives from the network as bytes. What can go wrong between “the bytes arrived” and “the HTML string is ready”?"
    The bytes have to be decoded with the encoding the server named in the header `Content-Type: text/html; charset=utf-8`. And the server can lie: announce UTF-8 and send a page that contains a byte impossible in UTF-8 (a cut-off banner, a fragment from an old cp1251 database, a CDN failure). Then `bytes.decode("utf-8")` raises `UnicodeDecodeError`. A mock will not show this: it has no bytes, and therefore no decoding.

We need to run the real `aiohttp` in full (connection, headers, bytes, decoding, timeouts), but without the internet and without depending on rbc.ua.

## The idea: a simulator instead of a mock-up { #idea }

A trainee pilot first learns on a cardboard mock-up of the cockpit: where each lever is, what to press when an engine catches fire. The mock-up is like a mock: you say "there is a fire now" yourself and check whether you react correctly. But how the plane **behaves** in response to your actions, the mock-up will not show.

So next the trainee sits down in a flight simulator. It has real instruments, real flight physics, real failures, but the plane does not take off and nobody is at risk. A mistake that the mock-up cannot show (you pulled the right lever, but too sharply) the simulator will show.

| Pilot training | Scraper tests |
|---|---|
| a cardboard mock-up: you say yourself what happened | a **mock** `ClientSession`: the test decides what "the network answered" |
| a simulator: real instruments, but on the ground | a **fake**: a real HTTP server, but on `127.0.0.1` |
| a real flight | rbc.ua on the internet |
| a simulator simplifies something too | a fake has limits: fakeredis does not show races ([below](#fakeredis-limit)) |

A **fake** is a real but simplified implementation of a dependency that works locally. It does not "answer by a script", it **behaves** like the real one: to an HTTP request it returns an HTTP response with bytes, headers and a status.

## First, plain Python { #plain-python }

You can start your own "site" with the standard library alone: `http.server` serves bytes, `urllib` fetches them. Let us make two pages, a correct one and one with the byte `0xff` at the end (`examples/testing/step05/plain_http_server.py`):

```python
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

PAGES = {"/good/": "<p>Новина</p>".encode(), "/broken/": "<p>Новина</p>".encode() + b"<p>\xff</p>"}


class Site(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = PAGES.get(self.path, b"")
        self.send_response(200 if body else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:      # no log line for every request
        pass


server = HTTPServer(("127.0.0.1", 0), Site)          # port 0 means any free one
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
print("сервер:", base)

for path in ("/good/", "/broken/"):
    raw = urllib.request.urlopen(base + path).read()
    print(f"{path:9} {len(raw)} байтів", end="  ")
    try:
        print("decode():", raw.decode("utf-8"))
    except UnicodeDecodeError as error:
        print(f"decode(): {type(error).__name__}; decode(errors='replace'): {raw.decode('utf-8', errors='replace')}")
server.shutdown()
```

```text
сервер: http://127.0.0.1:39115
/good/    19 байтів  decode(): <p>Новина</p>
/broken/  27 байтів  decode(): UnicodeDecodeError; decode(errors='replace'): <p>Новина</p><p>�</p>
```

(`сервер` means "server", `байтів` "bytes", `Новина` "A news item".) Your port number will be different: `0` asks the system for any free one.

??? question "Think: what in this homemade server is awkward to drag into every scraper test?"
    - **A thread and a manual stop:** `threading.Thread`, `serve_forever`, `shutdown`. Forget `shutdown`, and the port stays busy until the end of the run.
    - **A synchronous server:** `http.server` handles requests one by one, so you cannot check "two slow pages at once" on it, and that is exactly what `scrape_all_async` promises.
    - **Manual routes:** a `PAGES` dictionary and an `if` in `do_GET` instead of proper routing.

    The idea is right (real bytes over a real connection), but the wrapping is bulky. `aiohttp` has a ready `TestServer` for this: asynchronous, with routes, and it stops by itself at the end of `async with`.

And the second line of the output is already the answer to the "Think" from [the task](#task): `decode()` on a page with `0xff` raises `UnicodeDecodeError`, while `errors="replace"` puts the `�` character in place of the bad byte and keeps the rest of the text.

## The change: a server on `127.0.0.1` from fixtures { #test-server }

The `site` fixture starts a server from `aiohttp.test_utils` and serves pages from `tests/fixtures/` ([saved pages](html_fixtures.md)). `scrape_all_async` and `fetch_one` work against it **without any replacement**; only the address changes:

```python title="tests/integration/test_scraper_server.py (fragment)"
DELAY = 0.3          # a "slow" page, to see the difference between gather and a queue
SEEN_AGENTS = web.AppKey("seen_agents", list[str])     # which User-Agent the server saw


@pytest_asyncio.fixture
async def site(html: Callable[[str], str]) -> AsyncIterator[TestServer]:
    seen_agents: list[str] = []

    async def page(name: str, request: web.Request) -> web.Response:
        seen_agents.append(request.headers.get("User-Agent", ""))
        return web.Response(text=html(name), content_type="text/html")

    async def feed(request: web.Request) -> web.Response:
        return await page("rbc_newsline_item", request)

    async def slow(request: web.Request) -> web.Response:
        await asyncio.sleep(DELAY)
        return await page("demo_newsline", request)

    async def forbidden(request: web.Request) -> web.Response:
        return web.Response(status=403, text="<h1>403 Forbidden</h1>", content_type="text/html")

    async def broken_bytes(request: web.Request) -> web.Response:       # the server promises UTF-8, but the 0xff byte is not
        body = html("rbc_newsline_item").encode() + b"<p>\xff</p>"
        return web.Response(body=body, content_type="text/html", charset="utf-8")

    app = web.Application()
    app.router.add_get("/ukr/news/", feed)
    app.router.add_get("/slow-1/", slow)
    app.router.add_get("/slow-2/", slow)
    app.router.add_get("/forbidden/", forbidden)
    app.router.add_get("/broken/", broken_bytes)
    app[SEEN_AGENTS] = seen_agents
    async with TestServer(app) as server:       # a free port on 127.0.0.1
        yield server


def urls(server: TestServer, *paths: str) -> list[str]:
    return [str(server.make_url(path)) for path in paths]
```

Let us read it piece by piece:

| Code | What it means |
|---|---|
| `@pytest_asyncio.fixture` | an async fixture: the code before `yield` starts the server, the code after stops it |
| `TestServer(app)` | a real aiohttp HTTP server on a free port of `127.0.0.1` |
| `server.make_url("/ukr/news/")` | `http://127.0.0.1:<port>/ukr/news/` |
| `web.AppKey(...)` | a typed key for data in `web.Application`: here the server writes down what it saw |
| `html(name)` | the fixture from the root `conftest.py`: the content of `tests/fixtures/<name>.html` |

Five routes are five situations that the real rbc.ua would show only by chance: an ordinary page, two slow ones, a 403 and a page with a broken byte. Now they happen every time the test asks.

The mock and the fake side by side:

| | Mock (`unit/test_scraper.py`) | Fake (`integration/test_scraper_server.py`) |
|---|---|---|
| what is replaced | `session.get`, `resp.text` | only the address of the site |
| HTTP connection, headers | no | yes |
| status and `raise_for_status` | set by the test (`side_effect`) | a real 403 status |
| bytes → string | no: the string is ready | yes: `resp.text()` decodes |
| timeout | the exception is set by the test | a real `ClientTimeout` |
| layer | unit (0.22–0.33 s for 6 tests) | integration (1.05 s for 5 tests) |

??? question "Think: the fake server is on `127.0.0.1`, without the internet. Then why are these tests in `integration/` and not in `unit/`?"
    Because they have a real external resource: an HTTP server and a real connection through the network stack of the system. "Unit" in this project means "without a database, Redis or network", and a local network is a network too. Besides, these tests are slower: two of them deliberately wait 0.3 s.

## The result: the second finding { #finding }

The very first run found a bug that the mock did not see. Let us reproduce it with a separate script that starts a server with two pages itself (`examples/testing/step05/broken_bytes.py`, from the step folder: `PYTHONPATH=. python ../../examples/testing/step05/broken_bytes.py`):

```python
import asyncio
from pathlib import Path
from urllib.parse import urlsplit

import aiohttp
from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub import scraper

HERE = Path(__file__).parent
FEED = (HERE / "rbc_newsline_item.html").read_bytes()


async def good(request: web.Request) -> web.Response:
    return web.Response(body=FEED, content_type="text/html", charset="utf-8")


async def broken(request: web.Request) -> web.Response:
    return web.Response(body=FEED + b"<p>\xff</p>", content_type="text/html", charset="utf-8")


async def main() -> None:
    app = web.Application()
    app.router.add_get("/good/", good)
    app.router.add_get("/broken/", broken)
    async with TestServer(app) as server:
        async with aiohttp.ClientSession() as session, session.get(server.make_url("/broken/")) as resp:
            try:
                await resp.text()                                   # this is how it was before step 5
            except UnicodeDecodeError as error:
                print(f"resp.text(): {type(error).__name__}; це aiohttp.ClientError? "
                      f"{isinstance(error, aiohttp.ClientError)}")
        try:
            outcome = await scraper.scrape_all_async([str(server.make_url(p)) for p in ("/broken/", "/good/")])
            print("scrape_all_async:", [(urlsplit(p.url).path, p.count, p.error) for p in outcome.pages])
        except Exception as error:
            print("scrape_all_async:", type(error).__name__)

asyncio.run(main())
```

??? question "Think: `fetch_one` of step 4 catches `aiohttp.ClientError` and `asyncio.TimeoutError`. What happens to `/good/` if `/broken/` raises `UnicodeDecodeError`?"
    A run from the step 4 folder and from the step 5 folder:

    ```text title="news_hub of step 4"
    resp.text(): UnicodeDecodeError; це aiohttp.ClientError? False
    scrape_all_async: UnicodeDecodeError
    ```

    ```text title="news_hub of step 5"
    resp.text(): UnicodeDecodeError; це aiohttp.ClientError? False
    scrape_all_async: [('/broken/', 1, None), ('/good/', 1, None)]
    ```

    (`це aiohttp.ClientError?` means "is this an aiohttp.ClientError?".)

    `UnicodeDecodeError` is not an `aiohttp.ClientError`, so the `except` in `fetch_one` did not catch it. The exception flew out of the coroutine, `asyncio.gather` passed it up, and the **whole** `scrape_all_async` failed. The news item from the page `/good/`, which had loaded perfectly, was lost along with the rest. One page with one byte, and the user gets a 500 instead of the news from six healthy pages.

Step by step, what happened in step 4 and what happens now:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. gather: /broken/ and /good/ at once"]
        direction LR
        G1["fetch_one /broken/"] ~~~ G2["fetch_one /good/<br>1 news item"]
    end
    subgraph S2 ["2. step 4: resp.text()"]
        direction LR
        A1["byte 0xff"] --> A2["UnicodeDecodeError"] --> A3{"ClientError or<br>TimeoutError?"}
        A3 -- no --> A4["the exception flies<br>out of gather"]
    end
    subgraph S3 ["3. step 4: the result"]
        direction LR
        R1["scrape_all_async fails<br>the news of /good/ is lost"]
    end
    subgraph S4 ["2'. step 5: resp.text(errors='replace')"]
        direction LR
        B1["byte 0xff"] --> B2["a replacement character"] --> B3["parse_rbc_news<br>1 news item"]
    end
    subgraph S5 ["3'. step 5: the result"]
        direction LR
        R2["both pages<br>count=1, error=None"]
    end
    S1 --> S2 --> S3
    S1 --> S4 --> S5

    class G1,G2,A1,B1 step
    class A2 error
    class A3 decision
    class A4,R1 error
    class B2 warning
    class B3 step
    class R2 success
```

The fix is one argument:

```diff title="news_hub/scraper.py: fetch_one"
-            html = await resp.text()
+            html = await resp.text(errors="replace")   # one broken byte ≠ a lost page
```

`errors="replace"` is the same parameter as in `bytes.decode` from [plain Python](#plain-python): a bad byte becomes the `�` character, the rest of the page becomes ordinary text, and the parser finds the news item in it.

??? question "Think: would it not be better to add `UnicodeDecodeError` to the `except` and turn it into the page's `error`, as with a 403?"
    Then the page would not bring down the scrape, but it would **lose its news**: `count=0, error="UnicodeDecodeError: ..."`. And apart from one byte everything in it is correct, both titles and links. `errors="replace"` keeps the news, because the problem is in one character, not in the whole page. A page error should be what leaves nothing to read: a 403, a timeout, a dropped connection.

Under a mock this bug cannot be seen in principle: there is no decoding there. The tests of step 5 on the code of step 4 confirm it: all six mock tests are green, only the fake one fails:

```text
FAILED tests/integration/test_scraper_server.py::test_undecodable_page_does_not_kill_scrape
E       UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 1080: invalid start byte
```

## What else the fake checks { #more-tests }

Besides broken bytes, the fake checks four more things that under a mock the test sets itself:

| Test | What it proves |
|---|---|
| `test_real_http_round_trip` | the request really went through, and the server saw the `User-Agent` from `scraper.HEADERS` |
| `test_403_is_page_error_others_survive` | a real 403 → `error` for its own page, the second page kept its news item |
| `test_gather_is_concurrent_queue_is_not` | two "slow" pages: `gather` is faster than `2 × DELAY`, a queue is not |
| `test_timeout_is_page_error` | a real `ClientTimeout` fires and becomes the page's `error` |

```python title="tests/integration/test_scraper_server.py (fragment)"
@pytest.mark.asyncio
async def test_real_http_round_trip(site: TestServer) -> None:
    outcome = await scraper.scrape_all_async(urls(site, "/ukr/news/"))
    assert [(p.count, p.error) for p in outcome.pages] == [(1, None)]
    assert outcome.news[0]["datetime"] == "02:06"
    assert site.app[SEEN_AGENTS] == [scraper.HEADERS["User-Agent"]]        # the headers really went out
```

With the mock we checked that `session.get` was **called** with `headers=HEADERS`. Here we check that the server **received** these headers. The difference is subtle but real: between the call and the server stands `aiohttp`, and if it, say, did not pass a header on, the mock would be green and the fake red.

### Concurrency checked by a test { #gather }

In [step 1](../01_fastapi_basics/async_measurements.md) we measured `gather` against a queue by hand, on the real rbc.ua. Now a test checks it, not a person with a stopwatch:

```python title="tests/integration/test_scraper_server.py (fragment)"
@pytest.mark.asyncio
async def test_gather_is_concurrent_queue_is_not(site: TestServer) -> None:
    pages = urls(site, "/slow-1/", "/slow-2/")
    together = await scraper.scrape_all_async(pages)
    one_by_one = await scraper.scrape_sequential(pages)
    assert together.total_time < 2 * DELAY <= one_by_one.total_time
    assert len(together.news) == len(one_by_one.news) == 2          # both pages have the same 2 news items
```

??? question "Think: two pages, each answers after 0.3 s. How long will `gather` take, and how long the queue?"
    `gather` takes about 0.3 s: both requests wait at the same time. The queue takes about 0.6 s: the second request starts only when the first has finished. A run (`examples/testing/step05/gather_vs_queue.py`):

    ```text
    gather: 0.30 с, по черзі: 0.60 с, новин: 2 і 2
    ```

    (In English: "gather: 0.30 s, one by one: 0.60 s, news items: 2 and 2".)

    The test does not compare with exact numbers (on a slow machine it will be 0.31 and 0.62), only with the boundary `2 × DELAY`. So it is stable and at the same time catches the main thing: if someone "optimizes" `scrape_all_async` into a loop with `await`, the test will fail.

### A timeout without waiting { #timeout }

The timeout in `fetch_one` is 15 s, and waiting 15 s in a test will not do. The test replaces `ClientTimeout` where `fetch_one` looks it up (the same ["patch where used"](mock_network.md#patch-where-used)), with `monkeypatch`:

```python title="tests/integration/test_scraper_server.py (fragment)"
@pytest.mark.asyncio
async def test_timeout_is_page_error(site: TestServer, monkeypatch: pytest.MonkeyPatch) -> None:
    """We do not wait the 15 s timeout in a test: we replace ClientTimeout where fetch_one looks it up."""
    real_timeout = scraper.aiohttp.ClientTimeout
    monkeypatch.setattr(scraper.aiohttp, "ClientTimeout", lambda total: real_timeout(total=DELAY / 3))
    outcome = await scraper.scrape_all_async(urls(site, "/slow-1/"))
    assert outcome.pages[0].error is not None and outcome.pages[0].error.startswith("TimeoutError")
```

`fetch_one` writes `aiohttp.ClientTimeout(total=15)`: it looks up the name `ClientTimeout` in the `aiohttp` module object. The test replaces it with a function that returns a real `ClientTimeout`, but of 0.1 s instead of 15. The slow page answers after 0.3 s, and the real timeout mechanism of aiohttp fires.

`monkeypatch.setattr` is a built-in pytest fixture: like `mock.patch`, but it restores the old value by itself after the test. `scraper.aiohttp` is the very same `aiohttp` module object, so the replacement acts globally until the end of the test; it does not affect neighboring tests.

??? question "Think: this is a replacement too. Then why is this test better than a mock with `session.get.side_effect = asyncio.TimeoutError()`?"
    A mock **declares** a timeout: "imagine it happened". Here the timeout **happens**: aiohttp really waits for the response, really counts the time and really aborts the request. We changed only the number, 0.1 s instead of 15, and the whole mechanism is real. If, for example, `timeout` were by accident not passed to `session.get`, a mock would not notice, while this test would wait 0.3 s and get a response instead of a timeout.

## The limit of a fake: fakeredis and a race { #fakeredis-limit }

A simulator is not a flight. A fake simplifies something too, and you need to know what exactly.

The integration tests of the application run on **fakeredis**, a Redis in the memory of the process. It supports the same commands as the real one, but with one important difference: fakeredis executes a command at once and **does not give up control** to the event loop. A real Redis client sends a command over the network and, while it waits for the answer, gives control to other coroutines.

??? question "Think: a counter “read the value → add 1 → write” is called by 10 coroutines at once. What happens on fakeredis and what on a real Redis?"
    Let us check (`examples/testing/step05/fakeredis_race.py`): a "naive" counter made of two commands (`GET`, then `SET`) against one atomic `INCR`, 10 concurrent calls each.

    ```python
    import asyncio
    import sys

    import fakeredis
    from redis.asyncio import Redis


    async def naive_hit(redis: Redis, key: str) -> None:     # read → +1 → write
        count = int(await redis.get(key) or 0) + 1
        await redis.set(key, count)


    async def run(redis: Redis) -> tuple[str, str]:
        await redis.delete("naive", "atomic")
        await asyncio.gather(*(naive_hit(redis, "naive") for _ in range(10)))
        await asyncio.gather(*(redis.incr("atomic") for _ in range(10)))
        result = (await redis.get("naive"), await redis.get("atomic"))
        await redis.aclose()
        return result

    print("fakeredis:     naive, atomic =", asyncio.run(run(fakeredis.FakeAsyncRedis(decode_responses=True))))
    if len(sys.argv) > 1:
        print("Redis-сервер:  naive, atomic =", asyncio.run(run(Redis.from_url(sys.argv[1], decode_responses=True))))
    ```

    ```text
    $ python fakeredis_race.py redis://localhost:6379/15
    fakeredis:     naive, atomic = ('10', '10')
    Redis-сервер:  naive, atomic = ('3', '10')
    ```

    (`Redis-сервер` means "Redis server".) On fakeredis the "naive" counter counted up to 10: the race is invisible. On a real Redis 7 it got 3. Three runs in a row gave 3, 2 and 3: the number depends on the machine and on chance, but it is almost never 10.

Why so: while coroutine A waits for the answer to `GET`, coroutine B manages to send its own `GET` and read **the same** value. Both add 1 and write the same number, and one call "disappears":

```mermaid
sequenceDiagram
    participant A as coroutine A
    participant B as coroutine B
    participant R as Redis server
    A->>R: GET naive
    B->>R: GET naive
    R-->>A: 0
    R-->>B: 0
    A->>R: SET naive 1
    B->>R: SET naive 1
    Note over R: two calls, the counter is 1
    A->>R: INCR atomic
    B->>R: INCR atomic
    R-->>A: 1
    R-->>B: 2
    Note over R: one command, no race
```

This directly concerns the rate limit from step 4. Its test with concurrent requests ([`httpx.AsyncClient`](async_client.md#rate-limit)) is green on fakeredis, but it would be green with the "naive" counter too. We checked this by putting a counter made of `GET`, then `SET` into `RateLimiter.hit` and running the same test on both Redis:

```text
== fakeredis
1 passed in 0.08s
== TEST_REDIS_URL=redis://…/15
E       assert [422, 422, 42...422, 422, ...] == [422, 422, 42...422, 429, ...]
E         At index 5 diff: 422 != 429
1 failed in 0.17s
```

On a real Redis the "naive" limit let all 10 requests through instead of 5. So the atomicity of the rate limit is proven **only** by a run with `TEST_REDIS_URL`: the docstring of the test says so, and this is how CI runs these tests in [step 12](../12_ci_cd/index.md).

## How to choose a test double { #choose }

Now we have three tools: a mock, a fake and a real server. How to choose for a particular dependency:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"is the dependency your code?<br>parser, model, repository"}
    Q2{"is there a local counterpart?<br>SQLite, fakeredis, TestServer"}
    Q3{"are you checking races or<br>SQL of a specific database?"}
    R1["call the real one<br>do not mock"]
    R2["mock only at the external boundary<br>network, email, payments, time"]
    R3["a fake in the usual run"]
    R4["a real server<br>TEST_DATABASE_URL, TEST_REDIS_URL"]

    Q1 -- yes --> R1
    Q1 -- no --> Q2
    Q2 -- no --> R2
    Q2 -- yes --> Q3
    Q3 -- no --> R3
    Q3 -- yes --> R4

    class Q1,Q2,Q3 decision
    class R1,R3,R4 success
    class R2 warning
```

In `news_hub` it looks like this:

- the parser and the model are always real;
- `aiohttp` is a mock in unit tests, and in integration tests it runs against `TestServer`;
- the database is SQLite in memory, and for PostgreSQL SQL it is `TEST_DATABASE_URL`;
- Redis is fakeredis, and for races it is `TEST_REDIS_URL`.

A real run on PostgreSQL 16 and Redis 7 (both in Docker):

```text
$ TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
  TEST_REDIS_URL=redis://localhost:6379/15 pytest -q -p no:cacheprovider
92 passed in 9.84s
```

## The rule { #rule }

!!! tip "The rule"
    A mock checks your logic around a dependency, a fake checks that your code really works with it. When there is processing between the request and the result (decoding, headers, timeouts), you need a fake. And know the limit of the fake: what it cannot do (races on fakeredis) only a real server proves.

## Summary { #summary }

1. **A fake behaves, it does not answer by a script:** `TestServer` on `127.0.0.1` serves real bytes, headers and statuses.
2. **The second finding:** a page with one invalid UTF-8 byte brought down the whole scrape, because `UnicodeDecodeError` is not an `aiohttp.ClientError`. The fix is `resp.text(errors="replace")`.
3. **A fake checks what a mock only declares:** the headers the server received, a real 403, a real timeout, the real concurrency of `gather`.
4. **The limit of the fake:** fakeredis does not give up control to the event loop, so races do not happen on it. Only a real Redis proves atomicity.
5. **The choice:** your own code is real; there is a local counterpart, take a fake; races and SQL of a specific database, a real server; otherwise a mock at the external boundary.

## Check yourself { #check }

1. Name two things that the fake server checks and a mock `ClientSession` does not.
2. Why did `UnicodeDecodeError` lose the news of **all** the pages and not only of the broken one?
3. Why is the fix `errors="replace"` and not one more `except`?
4. The rate limit test with concurrent requests is green. Why is that not enough to say "the limit is atomic"?
5. Which test double would you choose for an SMTP server that sends emails, and why?

??? success "Answers"

    1. Any two of: decoding the bytes, the headers the server really received, a real 403 status, a real timeout, real concurrency of the requests.
    2. `fetch_one` did not catch it (it is not an `aiohttp.ClientError`), and `asyncio.gather` passed the exception up: the whole `scrape_all_async` failed, and the results of the other pages were lost with it.
    3. An `except` would turn the broken page into an `error` with zero news items. But only one byte in it is wrong: `errors="replace"` keeps all its news.
    4. On fakeredis a race cannot happen at all: the same test would pass with a "naive" counter too. Only a run with a real Redis (`TEST_REDIS_URL`) proves atomicity.
    5. There are local SMTP fakes (an in-memory server that collects emails), but most often a mock at the external boundary is enough: the "send an email" function is the boundary, and the test checks that it was called with the right recipient and text. A real SMTP is not needed in tests: the email would go to a real person.

**Next:** [httpx AsyncClient in FastAPI Tests: Parallel Requests](async_client.md): the test and the application in one event loop. We have just said that the rate limit test sends requests **at the same time**. But `TestClient`, with which we have been testing the API since step 2, cannot do that. It is time to meet the asynchronous client.

**Official documentation:** [http.server](https://docs.python.org/3/library/http.server.html), a simple server for tests; [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html), preparing data.
