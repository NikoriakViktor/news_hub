---
title: "API Testing Exercises in Python: Write Your Own pytest Test"
description: "API testing practice in Python: checking the project, common errors by symptom, your own test and code broken on purpose to be sure the test catches it."
---

# API Testing Exercises in Python: Write Your Own pytest Test

**In short.** To learn to write useful tests, start with the question "what must be true here?", write a test, and then break the code on purpose. If the test stays green, it checks nothing. Here you will find a checklist, common errors explained and exercises to do on your own.

> Code of this step: [`steps/05_api_testing`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing). Examples: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05).

> **What you will take away from this page.** You will check that step 5 works for you the same way as in the book, go through the checklist, analyze typical mistakes by their symptoms and write your own test, the way the tests of this step were written: first the question "what should be true here?", then the test, then code broken on purpose to make sure that the test really catches the bug.

## Check that the step works { #check }

From the folder `steps/05_api_testing`:

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 78%]
....................                                                     [100%]
92 passed in 3.08s
$ pytest -q -p no:cacheprovider -m unit
.......................................                                  [100%]
39 passed, 53 deselected in 0.74s
$ pytest -q -p no:cacheprovider --cov=news_hub --cov-report=term:skip-covered
...
TOTAL                  681      3     94      2    99%
92 passed in 4.89s
$ mypy --strict news_hub
Success: no issues found in 12 source files
```

The time depends on the machine; what matters is the number of tests and the coverage.

Compared with step 4: there were 47 tests in five files, now there are 92 in ten; coverage went from 90% (lines only, without greenlet) to 99% (lines and branches, with greenlet).

??? question "Think: `pytest -m unit` passed in a second, and you started neither Redis nor PostgreSQL. Does that mean the integration tests need no servers either?"
    Yes, but for a different reason. Unit tests need no servers **by definition**: they do not touch the database, Redis or the network. Integration tests work with a database and Redis, but by default these are **fakes**: SQLite in memory and fakeredis. Real servers are switched on with the variables `TEST_DATABASE_URL` and `TEST_REDIS_URL`, and only they prove what fakes cannot ([races](fake_server.md#fakeredis-limit), the SQL of a specific database).

## Checklist { #checklist }

- [ ] `pytest -m unit` passes in seconds and needs no database, Redis or network.
- [ ] You can show where in `tests/` the `unit` / `integration` marker is set, and what happens if you remove `markers` from `pytest.ini`.
- [ ] `tests/unit/test_pipeline.py` takes a page from `tests/fixtures/` and checks that the model accepts everything the parser gave.
- [ ] You can explain why `mock.patch("news_hub.parser.parse_rbc_news")` has no effect on `fetch_one`.
- [ ] You can name what the fake server runs and the mock does not (decoding, headers, status, timeout).
- [ ] `test_concurrent_requests_hit_rate_limit_exactly` gives `[422]*5 + [429]*5`, and you know why on fakeredis it does not prove atomicity.
- [ ] You can explain why the Redis client lives in `app.state`, and why the `aclient` fixture runs `lifespan` itself.
- [ ] The coverage report shows three uncovered lines, and there is an explanation for each.
- [ ] You know how to run the tests on the minimum versions from `requirements.txt`.

## The four findings of the step { #findings }

Every chapter of the step found a bug that the tests of step 4 missed. Together they are a map of **which** test catches what:

| Finding | Which test found it | Why the earlier tests were silent |
|---|---|---|
| the model rejected news with `<time datetime="…">` | [the pipeline test](html_fixtures.md) | the parser and the model were checked separately, each on its own data |
| one broken byte brought down the whole scrape | [the fake server](fake_server.md) | a mock has no byte decoding |
| `fakerbc.ua` passed the address check | [a question about an uncovered branch](coverage.md#fakerbc) | in the tests the validator only rejected, it never saw correct addresses |
| the parser failed on beautifulsoup4 4.12 | [a run on the minimum versions](min_versions.md) | the tests ran only on the newest versions |

??? question "Think: what do all four reasons for “why they were silent” have in common?"
    Every time the tests checked not what really happens but a simplified version: data invented by the author of the test instead of the output data of the neighboring part; a string instead of bytes; only rejections instead of all the cases; one combination of versions instead of a range. A test sees exactly what it was shown. So the useful question about every green suite is not "is everything green?" but "**what** do these tests not see?".

## Typical mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| `async def functions are not natively supported` | an async test without `@pytest.mark.asyncio` (or `pytest-asyncio` is not installed) | add the marker (or `pytestmark = pytest.mark.asyncio` for the module); `pip install -r requirements.txt` |
| `Expected 'parse_rbc_news' to be called once. Called 0 times.` | the patch is where the function is defined (`news_hub.parser`), not where it is looked up | `mock.patch("news_hub.scraper.parse_rbc_news")` |
| `AttributeError: 'State' object has no attribute 'redis'` in an async test | `httpx.AsyncClient(transport=ASGITransport(app))` does not run `lifespan` | `async with app.router.lifespan_context(app):` around the client, as in the `aclient` fixture |
| `fixture 'client' not found` in a test from `tests/unit/` | the application fixtures are in `tests/integration/conftest.py` | the test needs the application, so it is an integration test: move it to `tests/integration/` |
| `PytestUnknownMarkWarning: Unknown pytest.mark.unit` | the marker is not declared in `pytest.ini` | the lines `markers = unit: … integration: …` |
| `pytest -m unitt` → `92 deselected`, not a single test | a typo in the marker name: pytest does not check the `-m` expression, it just selects nothing | look at the line `… deselected`; the list of markers is `pytest --markers` |
| the coverage report is too low: the lines with the session, `flush`, `commit` are red although the database tests are green | coverage does not watch greenlets, in which async SQLAlchemy works with the database | `concurrency = thread,greenlet` in `.coveragerc` |
| the rate limit test is green, but on the server under load the limit lets more requests through | races do not happen on fakeredis | a run with `TEST_REDIS_URL=redis://localhost:6379/15` |
| `FileNotFoundError: … tests/fixtures/demo_newsline.html.html` | the `html` fixture adds `.html` itself: `html("demo_newsline.html")` | without the extension: `html("demo_newsline")` |

## Practice { #practice }

### Worked example: a test of the cache key { #worked-example }

`NewsCache.key` ([step 4](../04_middleware_redis/cache.md)) builds a key from the query parameters. Before writing a test, let us ask: what should be true here?

??? question "Think: name three properties that the cache key for `GET /api/news?lang=uk&limit=5` should have."
    1. The same set of parameters in a **different order** gives the same key: `?lang=uk&limit=5` and `?limit=5&lang=uk` are one query, and there must be one cache.
    2. Different parameters give a different key: `lang=ru` cannot get the cache of `lang=uk`.
    3. After `invalidate()` the key changes, and the old cache is no longer read (the version in the key, step 4).

The layer is unit: only Redis is needed, and fakeredis is enough here (there are no races in the test). The test does not touch the database or the application, so it goes into `tests/unit/`.

```python title="tests/unit/test_cache.py (розв'язок)"
import fakeredis
import pytest

from news_hub.cache import NewsCache


@pytest.mark.asyncio
async def test_key_depends_on_params_not_order_and_changes_after_invalidate() -> None:
    cache = NewsCache(fakeredis.FakeAsyncRedis(decode_responses=True))
    first = await cache.key("list", {"lang": "uk", "limit": 5})
    assert first == await cache.key("list", {"limit": 5, "lang": "uk"})
    assert first != await cache.key("list", {"lang": "ru", "limit": 5})
    await cache.invalidate()
    assert first != await cache.key("list", {"lang": "uk", "limit": 5})
```

(This is the solution.)

```text
$ pytest -q -p no:cacheprovider tests/unit/test_cache.py
.                                                                        [100%]
1 passed in 0.39s
```

A green test is not yet a proof. Check that it really catches a bug.

??? question "Think: what happens to the first `assert` if you remove `sort_keys=True` from `json.dumps` in `NewsCache.key`?"
    The key will start to depend on the order of the parameters: `json.dumps({"lang": "uk", "limit": 5})` and `json.dumps({"limit": 5, "lang": "uk"})` are different strings, so the hashes are different. A real run with such a "breakage":

    ```text
    >       assert first == await cache.key("list", {"limit": 5, "lang": "uk"})
    E       AssertionError: assert 'news:v0:list:ec0101d00111' == 'news:v0:list:48061f7f2b99'
    ```

    A test that does not fail on broken code checks nothing. That is why "break the code and see the test fail" is part of writing a test. Do not forget to put `sort_keys=True` back.

### Change the example { #modify }

1. Add to the test a case with Cyrillic text in the parameters (`{"category": "Економіка"}`, the category "Economy"): the key must consist of ASCII only, because it holds a hash, not the parameters themselves.
2. Rewrite the test with `parametrize`: pairs of parameters and the expectation "keys equal / different".

### Try it yourself: a background scrape against a fake site { #fake-site-job }

Write an integration test in which `POST /api/scrape/jobs` scrapes news from a `TestServer`, not from a stub:

- replace `get_scrapers` so that `"async"` calls the real `scrape_all_async` with the addresses of the fake server;
- but `ScrapeRequest` lets through only rbc.ua, so set the addresses in the replacement itself, not in the request body;
- write the test with `aclient` (then `TestServer` and the application are in one event loop); poll the task status with `GET /api/scrape/jobs/{job_id}`.

**Acceptance criteria:** the task status is `done`, `news_saved == 1`, the database holds the news item «США хочуть підкупити кубинців безплатним інтернетом, - AP»; the test passes without the internet; `pytest -m integration` is green.

??? success "Hint: a skeleton"

    ```python
    async with TestServer(site) as server:
        async def from_fake_site(pages: list[str] | None) -> ScrapeOutcome:
            return await scrape_all_async([str(server.make_url("/ukr/news/"))])

        app.dependency_overrides[get_scrapers] = lambda: {"async": from_fake_site, "sequential": from_fake_site}
        job = (await aclient.post("/api/scrape/jobs", json={})).json()
        ...   # poll the status until it is "done" or "failed"
    ```

    Set the replacement **after** the `aclient` fixture has set its own: `install()` writes a stub into the same key `get_scrapers`. `app.dependency_overrides.clear()` at the end of the fixture removes everything.

### Find the bug { #find-bug }

Here are two tests from steps 1–4 (shortened) and the model of those steps (only the time field). The script is `examples/testing/step05/find_bug_contract.py`, from the step folder: `PYTHONPATH=. python ../../examples/testing/step05/find_bug_contract.py`.

```python
from datetime import time
from pathlib import Path

from pydantic import BaseModel, ValidationError

from news_hub.parser import parse_rbc_news


class NewsTimeOld(BaseModel):                 # the published_time field of the model of steps 1–4
    published_time: time | None = None


def test_parser_reads_time_attribute() -> None:
    page = ('<div class="newsline__item"><a class="title" href="/ukr/news/1/">Уряд затвердив новий бюджет</a>'
            '<time datetime="2024-05-08T10:30:00">10:30</time></div>')
    assert parse_rbc_news(page)[0]["datetime"] == "2024-05-08T10:30:00"


def test_model_parses_time() -> None:
    assert NewsTimeOld(published_time="14:19").published_time == time(14, 19)


test_parser_reads_time_attribute()
test_model_parses_time()
print("обидва тести зелені")

raw = parse_rbc_news(Path("tests/fixtures/demo_newsline.html").read_text(encoding="utf-8"))
for item in raw:
    try:
        NewsTimeOld(published_time=item["datetime"])
    except ValidationError as error:
        print(f"{item['datetime']!r} → {error.errors()[0]['msg']}")
```

```text
обидва тести зелені
'2024-05-08T10:30:00' → Input should be in a valid time format, invalid time separator, expected `:`
'2024-05-08T09:15:00' → Input should be in a valid time format, invalid time separator, expected `:`
```

(The first line says "both tests are green".) Each test is correct. Why did they miss the bug together, and which test catches it?

??? success "Answer"

    Each test checks its own half **on its own data**: the parser test that it gives an ISO string, the model test that it accepts "14:19". Nobody checked the **contract between them**: whether the model accepts what the parser gives. The parser gives `"2024-05-08T10:30:00"`, and Pydantic accepts only a time for a `time` field: "Input should be in a valid time format". On a site with `newsline__item` containers the model would reject **every** news item with a `<time datetime>` attribute. `validate_news` does not silently lose them, it puts them into `rejected`, but the report of `POST /api/scrape` would show "N found, 0 saved".

    The **pipeline test** (`tests/unit/test_pipeline.py`) catches it: the parser output on a saved page → the model, `rejected == []`. The rule: when two parts are connected by data, you need at least one test in which the data from one really goes into the other. A shared fixture (`demo_newsline.html`) for both separate tests would give the same.

    The right fix is `field_validator("published_time", mode="before")` in `NewsItem`: the time is taken from the ISO string ([analysis](html_fixtures.md#fix)).

## Summary { #summary }

| Concept | What to remember |
|---|---|
| unit / integration | folders + markers from `conftest.py`; `pytest -m unit` takes seconds, after every change |
| `pytest_collection_modifyitems` | a hook: changes the collected tests before the run (here it adds a marker from the folder) |
| Saved pages | `tests/fixtures/*.html`: real markup, shared by several tests |
| Factory | `make_raw(**overrides)`: correct default values, only the important thing is visible in the test |
| Pipeline test | data from one part really goes into the other; catches contract errors |
| Mock | only an external boundary; patch **where used**; does not see the code between the request and the string |
| Fake | real behavior locally: `TestServer`, SQLite, fakeredis; has its limits (races) |
| `httpx.AsyncClient` + `ASGITransport` | the test and the application in one loop; you run `lifespan` yourself; `await` Redis directly; `asyncio.gather` |
| `app.state` for shared resources | middleware needs the Redis client, and middleware has no `Depends` |
| Coverage | `concurrency = thread,greenlet` for async SQLAlchemy; `branch = true`; red is a question, not a goal |
| Minimum versions | what `requirements.txt` promises has to be checked too: `uv pip install --resolution lowest-direct` |

## Self-check { #self-check }

1. How does a unit test differ from an integration test in this project? Give one example of each.
2. Why does a hook in `conftest.py` set the marker, instead of `@pytest.mark.unit` above every test?
3. Why does patching `news_hub.parser.parse_rbc_news` not affect `fetch_one`?
4. What bug did the fake server find, and why did the mock not see it?
5. Why does a test of concurrent requests on fakeredis not prove the atomicity of the rate limit?
6. Why are the responses in `test_concurrent_requests_hit_rate_limit_exactly` `422` and not `200`?
7. Why does `aclient` run `lifespan` itself and `client` does not?
8. What does `concurrency = thread,greenlet` change in the coverage report?
9. Why test the real `get_db` if the API tests work?
10. Why is `parser.py:123` not covered, and should this be fixed?

??? success "Answers"

    1. A unit test is one function or class without a database, Redis or network: `test_parser.py`, `test_scraper.py` (the network is mocked). An integration test is the whole application or a real resource: `test_crud.py` (API + database), `test_scraper_server.py` (a real aiohttp + a local server).
    2. A marker from the folder cannot be forgotten: a test in `tests/unit/` always has `unit`. A manual marker is easy to miss, and the test quietly drops out of `pytest -m unit`.
    3. `scraper.py` imported the function into itself (`from .parser import …`), and `fetch_one` looks up the name in the `scraper` module. The patch replaced the name only in the `parser` module.
    4. A page with an invalid UTF-8 byte: `resp.text()` raised `UnicodeDecodeError`, which `fetch_one` did not catch (it is not an `aiohttp.ClientError`), and `gather` lost all the pages. In a mock `text()` returns a ready string, no decoding happens.
    5. fakeredis does not give up control to the event loop between commands, so concurrent coroutines do not interleave and there is no race. A "naive" counter passes on it too. Only a run with a real Redis proves it: there the naive counter let all 10 requests through (`At index 5 diff: 422 != 429`).
    6. The body `{"source": "ftp"}` is wrong on purpose. `422` shows that the request reached the body check, so the rate limit has already counted it. The limit counts faulty requests too, otherwise the server could be flooded with them.
    7. `with TestClient(app)` runs `lifespan` itself. `httpx.ASGITransport` only passes requests into the application, so the fixture runs `lifespan` (and `app.state.redis`) with `app.router.lifespan_context(app)`.
    8. coverage starts to see the lines executed in a greenlet, and that is how async SQLAlchemy works with the database. Without it the report is too low: on the tests of step 4 there are 70 uncovered lines instead of 54 (90% instead of 92%).
    9. The API tests replace `get_db` with a copy from `conftest.py`, so the original is never run. The copy can diverge from the original (for example, lose the `rollback`), and the tests will stay green.
    10. It is `if not isinstance(a, Tag): continue`, a check for mypy: `find_all("a", href=True)` returns only `Tag`, so on real data the branch is not taken. It does not need fixing: the line is uncovered on purpose, and the reason is known.

## What comes next { #next }

**Growth point.** 92 tests guard the filter, but there is still one news source, rbc.ua: the same view and the same emphasis. Dmytro needs a second one and has little time after work. Can he give the code to a helper whose word he does not trust?

[Step 6. AI Developer Tools](../06_ai_dev_tools/index.md): an AI agent adds a second news source to the project, and we check the code it wrote, even when all its tests are green. The tests of this step are the first tool for such a check.

**Official documentation:** [Testing](https://fastapi.tiangolo.com/tutorial/testing/), `TestClient`; [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/), `dependency_overrides`.
