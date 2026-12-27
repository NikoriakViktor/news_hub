---
title: "How to Mock aiohttp in pytest: AsyncMock and patch"
description: "How to test network code without the internet: MagicMock for async with, AsyncMock for await, side_effect for timeouts and 403, and why patch may not work."
---

# How to Mock aiohttp in pytest: AsyncMock and patch

**In short.** To test network code without the internet, give the function a fake session: `MagicMock` for `async with` and `AsyncMock` for `await`. A network error is created by `side_effect`. If `patch` has no effect, it was put on the wrong module: replace the name where the function is called.

> Step 5 · chapter 3 of 7. Code: [`tests/unit/test_scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_scraper.py), [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/scraper.py).
> Theory: [Mock, Stub and Fake](../../07_testing/test_doubles.md); [Mock and patch](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/mocking_and_patching_full/) in the Django book; Python: [where to patch](https://docs.python.org/3/library/unittest.mock.html#where-to-patch), [`AsyncMock`](https://docs.python.org/3/library/unittest.mock.html#unittest.mock.AsyncMock).
> Examples for this chapter: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_patch.py`, `mock_errors.py`, `patch_where_used.py`).

> **What you will take away from this chapter.** You will check code that goes to the internet without the internet: instead of the real `aiohttp.ClientSession` the test will put in a mock that "answers" with a 403, a timeout or a dropped connection on command. You will understand why a mock has to be put on the name where the function is **looked up**, not where it is **defined**, and you will see how a wrong patch quietly does nothing. At the end you will know where the limit of a mock is: what it sees and what it does not.

## The task { #task }

In the [previous chapter](html_fixtures.md) the parser and the model began to be checked together, on a real page. But there is a piece of code that no test touches. It is `fetch_one`, the function that downloads one page from rbc.ua:

```python title="news_hub/scraper.py (fragment)"
async def fetch_one(session: aiohttp.ClientSession, url: str, t0: float) -> tuple[PageResult, list[RawNews]]:
    start = time.perf_counter() - t0
    error = None
    items: list[RawNews] = []
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            resp.raise_for_status()
            html = await resp.text(errors="replace")   # one broken byte ≠ a lost page
        items = parse_rbc_news(html)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        error = f"{type(e).__name__}: {e}"
    end = time.perf_counter() - t0
    return PageResult(url=url, start=round(start, 3), end=round(end, 3), count=len(items), error=error), items
```

In step 4 the API tests replace the whole scraper with a stub (`dependency_overrides[get_scrapers]`), so `fetch_one` is never run. And this is exactly where the promise we made in step 2 lives: **a page with an error (403, a timeout, a dropped connection) becomes a `PageResult` row with `error`, not an exception for the whole scrape.** There are seven pages in the list, one answered 403: the user must get the news from the other six.

Why not check this against the real rbc.ua?

??? question "Think: a test calls `fetch_one` with a real `aiohttp.ClientSession` on `https://www.rbc.ua/ukr/news/`. Name three reasons why such a test is bad."
    1. **Without the internet it is red.** On a train, in CI without a network, on a colleague's machine behind a proxy, the test fails although the code is correct.
    2. **It depends on somebody else's server.** Today rbc.ua answers 200, tomorrow 403 for bots or 503 under load. The result of the test changes without any change in the code: such a test is called **flaky**.
    3. **It does not check what is needed.** What matters to us is what happens on a 403 and on a timeout. But you cannot ask rbc.ua "answer me with a 403 now": a real server shows the error branches only by chance.

    A test that depends on the weather stops being run. We need a way to tell the code "the network answered 403", and to have it happen exactly and every time.

## The idea: an actor instead of a guest { #idea }

Imagine a wedding rehearsal. A real guest comes when they like, says what they like, and may not come at all. You cannot rehearse the scene "a guest faints" with them: you can hardly ask them to. So at the rehearsal the guest is played by an actor with a script: "on the third line you fall down". The actor does exactly what is written, as many times as needed.

| Rehearsal | The `fetch_one` test |
|---|---|
| a real guest: unpredictable | rbc.ua: 200, 403, a timeout, as luck has it |
| an actor with a script | a **mock** `ClientSession`: answers the way the test said |
| "on the third line you fall down" | `side_effect = ClientResponseError(403)` |
| after the rehearsal the actor goes home | after the test the mock disappears and the code works with the real network |

A **mock** is an object that pretends to be the real one and answers the way the test tells it to. The kinds of test doubles (mock, stub, fake, spy) are covered in detail in the [theory](../../07_testing/test_doubles.md).

But there is one subtlety without which the actor will not get onto the stage. It is described in [Change 3](#patch-where-used). First let us look at it without any libraries.

## First, plain Python { #plain-python }

Replacing a function in Python is simply assigning a new value to a name. A module is an object, and its functions are attributes. You can write `parser.parse_rbc_news = something_else`, and from that moment the name points to something else.

`scraper.py` imports the parser like this:

```python title="news_hub/scraper.py (fragment)"
from .parser import RawNews, parse_rbc_news
```

Let us try to "replace" the parser by assignment in two different places (`examples/testing/step05/plain_patch.py`, from the step folder: `PYTHONPATH=. python ../../examples/testing/step05/plain_patch.py`):

```python
from news_hub import parser, scraper

calls: list[str] = []


def fake_parse(html: str) -> list[dict[str, str]]:
    calls.append(html)
    return [{"title": "фейкова новина"}]


real = parser.parse_rbc_news
print("одна функція, два імені:", scraper.parse_rbc_news is parser.parse_rbc_news)

parser.parse_rbc_news = fake_parse          # "replaced" where the function is DEFINED
print("після parser.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
parser.parse_rbc_news = real                # you have to clean up after yourself by hand

scraper.parse_rbc_news = fake_parse         # replaced where the function is LOOKED UP
print("після scraper.parse_rbc_news = fake → scraper бачить fake:", scraper.parse_rbc_news is fake_parse)
scraper.parse_rbc_news = real               # forget this line and the fake stays for all the following tests
print("повернули справжню:", scraper.parse_rbc_news is real)
```

??? question "Think: before running it, what will the second line print? Will a replacement in `parser` affect `scraper`?"
    It will not. The output:

    ```text
    одна функція, два імені: True
    після parser.parse_rbc_news = fake → scraper бачить fake: False
    після scraper.parse_rbc_news = fake → scraper бачить fake: True
    повернули справжню: True
    ```

    (The lines say: "one function, two names"; "after `parser.parse_rbc_news = fake` → scraper sees the fake"; the same for `scraper`; "the real one is back".)

    `from .parser import parse_rbc_news` does not create "a link to a name in another module". It takes the function **object** and writes it into a **new** name in the `scraper` module. Now there are two names, `parser.parse_rbc_news` and `scraper.parse_rbc_news`, pointing to one function. An assignment in `parser` moves only the first label; the second one still points to the real function.

This simple experiment shows two troubles of replacing by hand:

- **it is easy to replace the wrong name**, and the code under test will not see the replacement;
- **it is easy to forget to restore** the real function: if the test fails between the replacement and the restoring, the `= real` line does not run, and the replacement "leaks" into all the following tests.

Besides, the homemade `fake_parse` can do only one thing: return a news item and record the call. To "raise an exception", "return something else on the second call" or "check the arguments", you would have to add code every time. All of this `unittest.mock` from the standard library can already do.

## Change 1: a mock `ClientSession` { #mock-session }

`fetch_one` receives the session as a parameter. That is convenient: the test does not need to patch anything, it is enough to pass a mock instead of the real session.

But `fetch_one` does not use the session in a simple way: `async with session.get(...) as resp`, then `resp.raise_for_status()`, then `await resp.text(...)`. The mock has to survive all three steps. Here is a factory of such a mock:

```python title="tests/unit/test_scraper.py (fragment)"
def fake_session(html: str = "", error: BaseException | None = None) -> mock.MagicMock:
    """Instead of aiohttp.ClientSession: session.get(...) is an async context that gives a response with html.

    error is the exception that "the network throws": from raise_for_status (a 4xx/5xx status) or from the request itself.
    """
    response = mock.MagicMock()
    response.text = mock.AsyncMock(return_value=html)
    session = mock.MagicMock()
    if isinstance(error, aiohttp.ClientResponseError):
        response.raise_for_status.side_effect = error
    elif error is not None:
        session.get.side_effect = error
    session.get.return_value.__aenter__.return_value = response
    return session


def http_error(status: int) -> aiohttp.ClientResponseError:
    return aiohttp.ClientResponseError(request_info=mock.MagicMock(real_url=URL), history=(), status=status,
                                      message="Forbidden")
```

Let us look at the bricks it is built from:

| Code | What it means |
|---|---|
| `MagicMock()` | any attribute and any call returns a new mock; supports `async with`: its `__aenter__` / `__aexit__` are `AsyncMock` |
| `AsyncMock(return_value=html)` | `await response.text()` will return `html` |
| `session.get.return_value.__aenter__.return_value = response` | `async with session.get(...) as resp` → `resp is response` |
| `side_effect = error` | instead of returning, raise the exception |

The most confusing line is the third one. Let us read it the way Python executes it:

1. `session.get(url, ...)`: calling the mock returns `session.get.return_value` (one more mock).
2. `async with <that mock> as resp`: Python calls `await <that mock>.__aenter__()`, and the result becomes `resp`.
3. We said that `__aenter__` returns `response`, so `resp is response`.

??? question "Think: why is `side_effect` for a 403 put on `response.raise_for_status`, and for a dropped connection on `session.get`?"
    Because that is how the real network behaves. A server that answered 403 **answered**: there was a connection, a status arrived, and the error is raised by `raise_for_status()` already inside `async with`. With a dropped connection or a timeout there is no response at all: the exception comes straight out of `session.get(...)`. A mock that threw a 403 "out of thin air" on `session.get` would check a different path of the code from the one a real 403 takes.

The path of `fetch_one` with a mock when the server "answered" 403:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. session.get(url, headers, timeout)"]
        direction LR
        A1["MagicMock<br>no request goes to the network"] --> A2["__aenter__ → response"]
    end
    subgraph S2 ["2. resp.raise_for_status()"]
        direction LR
        B1["side_effect"] --> B2["ClientResponseError<br>403"]
    end
    subgraph S3 ["3. except ClientError"]
        direction LR
        C1["error = 'ClientResponseError: 403, …'"]
    end
    subgraph S4 ["4. the result"]
        direction LR
        D1["PageResult(count=0, error=…)<br>items = []"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,B1 warning
    class B2 error
    class C1 step
    class D1 success
```

The first test is the happy path: the mock "gives" a small page with one news item.

```python title="tests/unit/test_scraper.py (fragment)"
@pytest.mark.asyncio
async def test_ok_page_is_parsed() -> None:
    session = fake_session('<a href="/ukr/news/a-1.html">14:19 Уряд затвердив новий бюджет</a>')
    page, items = await scraper.fetch_one(session, URL, t0=0.0)
    assert (page.count, page.error) == (1, None)
    assert items[0]["title"] == "Уряд затвердив новий бюджет"
    session.get.assert_called_once_with(URL, headers=scraper.HEADERS, timeout=mock.ANY)   # with User-Agent
```

The last line shows a skill that the homemade `fake_parse` does not have. A mock remembers every call, and `assert_called_once_with` checks that there was exactly one call and with these arguments. `mock.ANY` is equal to anything: the `ClientTimeout` object does not matter here, but `headers` does (without `User-Agent` rbc.ua answers bots with a 403).

## Change 2: three network errors in one test { #network-errors }

Now that the mock can "fail" on command, one parametrized test checks all three breakages:

```python title="tests/unit/test_scraper.py (fragment)"
@pytest.mark.asyncio
@pytest.mark.parametrize(("error", "expected"), [
    (http_error(403), "ClientResponseError: 403"),
    (asyncio.TimeoutError(), "TimeoutError"),
    (aiohttp.ClientConnectionError("Connection reset by peer"), "ClientConnectionError: Connection reset"),
], ids=["403", "timeout", "connection-reset"])
async def test_network_errors_become_page_error(error: BaseException, expected: str) -> None:
    """A page with an error is not an exception for the whole scrape but a PageResult with error and zero news."""
    page, items = await scraper.fetch_one(fake_session(error=error), URL, t0=0.0)
    assert (page.count, items) == (0, [])
    assert page.error is not None and page.error.startswith(expected)
```

`ids=[...]` gives the cases readable names: the report will say `test_network_errors_become_page_error[timeout]`, not `[error1-TimeoutError]`.

`@pytest.mark.asyncio` (the `pytest-asyncio` package) runs a coroutine test in an event loop. pytest on its own cannot execute `async def`.

??? question "Think: what will pytest do with `async def test_...` if you forget `@pytest.mark.asyncio`? Skip the test, run it, or fail?"
    It will fail, and that is good. A real run of a temporary test without the marker:

    ```text
    async def functions are not natively supported.
    You need to install a suitable plugin for your async framework, for example:
      - anyio
      - pytest-asyncio
    FAILED tests/unit/test_tmp.py::test_forgot_marker - Failed: async def functio...
    ```

    Older versions of pytest only warned and marked such a test as passed, although it did not run. Now it is an error: a test that checked nothing cannot be green.

The same three breakages outside pytest, to see **what exactly** ends up in `error` (`examples/testing/step05/mock_errors.py`):

```python
import asyncio

import aiohttp

from news_hub import scraper
from tests.unit.test_scraper import URL, fake_session, http_error

for error in (http_error(403), asyncio.TimeoutError(), aiohttp.ClientConnectionError("Connection reset by peer")):
    page, items = asyncio.run(scraper.fetch_one(fake_session(error=error), URL, t0=0.0))
    print(f"{page.count} новин, error = {page.error!r}")

page, items = asyncio.run(scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0))
print(f"200 з порожньою сторінкою: {page.count} новин, error = {page.error!r}")
```

```text
0 новин, error = "ClientResponseError: 403, message='Forbidden', url='https://www.rbc.ua/ukr/news/'"
0 новин, error = 'TimeoutError: '
0 новин, error = 'ClientConnectionError: Connection reset by peer'
200 з порожньою сторінкою: 0 новин, error = None
```

(`новин` means "news items"; the last line is "200 with an empty page".)

Notice the last line: "0 news items" can happen without an error too, when the page is simply empty. That is why `PageResult` has a separate `error` field: it shows **why** there are zero news items.

## Change 3: patch where used { #patch-where-used }

We passed the session as a parameter. But `fetch_one` also calls `parse_rbc_news`, and that one cannot be passed as a parameter. To check that `fetch_one` hands the parser exactly the HTML that came from the network, the parser has to be replaced **from outside**.

For this there is `mock.patch`: it temporarily replaces a name in a module with a mock and restores the real value **by itself** after `with`, even if the test failed. The second trouble from [plain Python](#plain-python) disappears. The first one stays: patch also changes only **one** name in **one** module.

??? question "Think: after `from .parser import parse_rbc_news` in `scraper.py`, which string is right for `mock.patch`: `"news_hub.parser.parse_rbc_news"` or `"news_hub.scraper.parse_rbc_news"`?"
    `"news_hub.scraper.parse_rbc_news"`. The check (`examples/testing/step05/patch_where_used.py`):

    ```python
    from unittest import mock

    from news_hub import parser, scraper

    print("одна функція, два імена:", scraper.parse_rbc_news is parser.parse_rbc_news)
    with mock.patch("news_hub.parser.parse_rbc_news") as fake:
        print("patch news_hub.parser  → scraper бачить мок:", scraper.parse_rbc_news is fake)
    with mock.patch("news_hub.scraper.parse_rbc_news") as fake:
        print("patch news_hub.scraper → scraper бачить мок:", scraper.parse_rbc_news is fake)
    print("після with — знову справжня:", scraper.parse_rbc_news is parser.parse_rbc_news)
    ```

    ```text
    одна функція, два імена: True
    patch news_hub.parser  → scraper бачить мок: False
    patch news_hub.scraper → scraper бачить мок: True
    після with — знову справжня: True
    ```

    (The lines say: "one function, two names"; "scraper sees the mock"; "after `with` the real one again".)

    `fetch_one` looks up `parse_rbc_news` among the global names of **its own** module, that is, in `scraper`. Hence the rule from the Python documentation: *patch where it is used*, not where it is defined.

Here is what both names look like before the patch and after each of the two variants:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["import: from .parser import parse_rbc_news"]
        direction LR
        P1["news_hub.parser<br>parse_rbc_news"] --> F1["function<br>parse_rbc_news"]
        C1["news_hub.scraper<br>parse_rbc_news"] --> F1
    end
    subgraph S2 ["patch('news_hub.parser.parse_rbc_news')"]
        direction LR
        P2["news_hub.parser<br>parse_rbc_news"] --> M2["Mock"]
        C2["news_hub.scraper<br>parse_rbc_news"] --> F2["the real function"]
        FO2["fetch_one looks it up<br>in scraper"] --> C2
    end
    subgraph S3 ["patch('news_hub.scraper.parse_rbc_news')"]
        direction LR
        P3["news_hub.parser<br>parse_rbc_news"] --> F3["the real function"]
        C3["news_hub.scraper<br>parse_rbc_news"] --> M3["Mock"]
        FO3["fetch_one looks it up<br>in scraper"] --> C3
    end
    S1 --> S2 --> S3

    class P1,C1,F1,P3,F3 step
    class P2,M2 warning
    class C2,F2,FO2 error
    class C3,M3,FO3 success
```

The test `test_patch_where_used` pins down both cases:

```python title="tests/unit/test_scraper.py (fragment)"
@pytest.mark.asyncio
async def test_patch_where_used() -> None:
    """One function, two names: news_hub.parser.parse_rbc_news and news_hub.scraper.parse_rbc_news."""
    fake = [make_raw()]
    with mock.patch("news_hub.parser.parse_rbc_news", return_value=fake) as where_defined:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    assert (where_defined.called, items) == (False, [])          # scraper did not see this replacement

    with mock.patch("news_hub.scraper.parse_rbc_news", return_value=fake) as where_used:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    where_used.assert_called_once_with("<html></html>")
    assert items == fake
```

After patching `news_hub.parser` the mock was not called even once, and `fetch_one` parsed the page with the real parser (an empty `<html></html>` → `[]`). `make_raw()` is the factory from the [previous chapter](html_fixtures.md#factory).

??? question "Think: the first half of the test does not check whether the mock was called, it only looks at `items`. What error will you get if you write it the “naive” way, with `assert_called_once_with`?"
    A real run:

    ```python
    with mock.patch("news_hub.parser.parse_rbc_news", return_value=[make_raw()]) as fake:
        _, items = await scraper.fetch_one(fake_session("<html></html>"), URL, t0=0.0)
    fake.assert_called_once_with("<html></html>")
    ```

    ```text
    E           AssertionError: Expected 'parse_rbc_news' to be called once. Called 0 times.
    ```

    "Called 0 times" is the main sign of a patch in the wrong place. It is much worse when the test does **not** check the call of the mock: then the code quietly works with the real function, the test is green, and you think you have checked the logic with a replacement.

## Change 4: mocking another function of the same module { #mock-fetch-one }

The same rule applies when a test checks `scrape_all_async`, which joins the results of several pages without duplicates. No network is needed here at all, so we replace the whole `fetch_one` where `scrape_all_async` looks it up, in the `scraper` module:

```python title="tests/unit/test_scraper.py (fragment)"
same = make_raw(url="https://www.rbc.ua/ukr/news/same.html")
other = make_raw(url="https://www.rbc.ua/ukr/news/other.html")

async def fake_fetch(session: object, url: str, t0: float) -> tuple[scraper.PageResult, list[scraper.RawNews]]:
    items = [same] if url.endswith("/a/") else [same, other]
    ...

with mock.patch("news_hub.scraper.fetch_one", side_effect=fake_fetch):
    outcome = await scraper.scrape_all_async(["https://x/a/", "https://x/b/"])
assert [p.count for p in outcome.pages] == [1, 2]
assert [n["url"] for n in outcome.news] == [same["url"], other["url"]]     # "same" appears once
```

`side_effect` here is not an exception but a **function**: the mock calls it with the same arguments and returns its result. So the "answer of a page" depends on the `url`: page `a` gives one news item, page `b` gives two, and one of them is the same as on page `a`.

??? question "Think: `fetch_one` and `scrape_all_async` are in the same file. Then why `mock.patch("news_hub.scraper.fetch_one")`, can you not simply write `scraper.fetch_one = fake_fetch`?"
    You can: it is the same replacement as in plain Python, and the name is right, since `scrape_all_async` looks up `fetch_one` among the global names of the `scraper` module. But you would have to clean up by hand. `mock.patch` restores the real function even if the test failed halfway, so the replacement will not leak into the following tests.

## The result { #result }

```text
$ pytest -q -p no:cacheprovider tests/unit/test_scraper.py
......                                                                   [100%]
6 passed in 0.33s
$ pytest -q -p no:cacheprovider --cov=news_hub tests/unit/test_scraper.py | grep scraper.py
news_hub/scraper.py         49      4      6      0    93%   91-94
```

Six tests: the happy path, three network errors, "patch where used" and the joining of pages. In step 4 `scraper.py` was 43% covered; the six mock tests give 93%. Lines 91–94 remain, `scrape_sequential`: the [fake server](fake_server.md) tests run it. What the columns of the report mean is explained in the chapter [pytest-cov Report](coverage.md).

## The limit of a mock { #limits }

A mock checks **your logic around** a dependency: what you do with the response, with the error, with what arguments you call it. But everything the dependency itself does is not run under a mock.

??? question "Think: in our mock `response.text` is `AsyncMock(return_value=html)`. What does the real `resp.text()` do that the mock does not?"
    The real `resp.text()` receives **bytes** from the network and **decodes** them into a string using the encoding from the `Content-Type` header. The mock hands over a ready string at once: there is no decoding. And under a mock there is also no connection, no headers received by the server, no real status and no real timeout. If a bug hides in one of these places, a mock cannot see it in principle, however many tests you write. In the [next chapter](fake_server.md) exactly this will happen.

## The rule { #rule }

!!! tip "The rule"
    Mock only an external boundary (network, mail, payments, time), not your own code. A patch is put on the name where the code under test **looks it up**: after `from .parser import parse_rbc_news` in `scraper.py` that is `news_hub.scraper.parse_rbc_news`, not `news_hub.parser.parse_rbc_news`. Check that the mock was called: "Called 0 times" is the sign of a patch in the wrong place.

## Summary { #summary }

1. **A network in a test is a bad idea:** the test depends on the internet and somebody else's server, and the error branches (403, timeout) cannot be reproduced on demand.
2. **A mock plays its part by a script:** `MagicMock` for `async with`, `AsyncMock` for `await`, `side_effect` to raise an exception or answer with a function; `assert_called_once_with` to check the arguments.
3. **A dependency passed as a parameter is the easiest to mock:** `fetch_one(session, ...)` gets a mock session without any patch.
4. **`from X import f` creates a new name.** `mock.patch` changes one name in one module, so patch where the name is looked up. And it restores the real value by itself, even if the test failed.
5. **A mock does not see what the dependency itself does:** decoding, headers, status, timeout.

## Check yourself { #check }

1. Why is the exception for a 403 raised by `raise_for_status`, and for a timeout by `session.get`?
2. A test patches `news_hub.parser.parse_rbc_news` and checks `fake.assert_called_once()`. What will you see and what should you fix?
3. Imagine a module `news_hub/digest.py` that does `from news_hub import scraper` and calls `scraper.scrape_all_async(...)`. What should you patch in the `digest` test: `news_hub.digest.scrape_all_async` or `news_hub.scraper.scrape_all_async`?
4. Why is `mock.patch` in a `with` better than the assignment `scraper.fetch_one = fake`?
5. Name two things that a mock `ClientSession` does not check.

??? success "Answers"

    1. Because that is how the real network behaves: with a 403 a response arrived, and the error is raised by the status check; with a timeout there is no response, and the exception comes from the request itself.
    2. `AssertionError: Expected 'parse_rbc_news' to be called once. Called 0 times.` `scraper.py` has its own name `parse_rbc_news`; you need to patch `news_hub.scraper.parse_rbc_news`.
    3. `news_hub.scraper.scrape_all_async`. The `digest` module has no name `scrape_all_async` of its own: every time it takes the attribute from the `scraper` module object. So the name is looked up in `news_hub.scraper`. The rule is the same, "where it is looked up", only here it is looked up in another module.
    4. `mock.patch` restores the real value even when the test failed between the replacement and the restoring. With a manual assignment it is easy to "forget" to restore it, and the replacement leaks into the following tests.
    5. Any two of: decoding bytes into a string, a real connection, the headers the server received, a real status, a real timeout.

**Next:** [Python Mock HTTP Server for Tests with aiohttp TestServer](fake_server.md): what lies between the request and the HTML string. The mock gave `scraper.py` 93% coverage, and all six tests are green. But one real page with one "broken" byte still brings down the whole scrape, and no mock will show it.
