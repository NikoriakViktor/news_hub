---
title: "FastAPI Integration Tests: Find Bugs Green Tests Miss"
description: "How to strengthen FastAPI tests: unit and integration, a mock and a local server, parallel requests, coverage and minimum versions. Step 5 of the project."
---

# FastAPI Integration Tests: Find Bugs Green Tests Miss

**In short.** Green tests only mean that what was checked works. To find the remaining bugs, test real data instead of invented data, run the code against a local server, send requests at the same time, look at uncovered branches and run the tests on the oldest allowed library versions. Here this finds four real bugs.

> **Code of this step:** [`steps/05_api_testing`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing). Examples for the chapters: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05).
>
> **Prerequisites:** [Step 4. Middleware, Cache and Redis](../04_middleware_redis/index.md): a cache and a rate limit on Redis, background scraping, 47 tests (`TestClient`, SQLite in memory, fakeredis).

> **What you will take away from this step.** You will learn to ask not "are all the tests green?" but "**what** do my tests not see?". You will split the tests into fast and slow ones, check network code without the internet (first with a mock, then with a real local server), send ten requests at the same time, read a coverage report as a list of questions, and run the tests on the oldest allowed versions of the libraries. Each of these techniques will find one real bug in `news_hub` that the 47 green tests of step 4 missed.

## Where we are { #where }

After step 4 the aggregator has 47 green tests in five files: `test_models.py`, `test_parser.py`, `test_api.py`, `test_crud.py`, `test_redis.py`. It seems that everything has been checked: the model, the parser, every endpoint, the cache, the rate limit.

??? question "Think: 47 tests are green. What exactly does this sentence guarantee about the code, and what does it not?"
    It guarantees only one thing: **what the tests check** works **on the data** the tests gave it. It says nothing about code the tests do not run, about data the author of the test did not think of, or about conditions that were not in the test (another library version, concurrent requests, a "dirty" page from the network). A green test suite is the answer to the question the author of the tests asked. If the question was incomplete, so is the answer.

Let us look at what the tests of step 4 do **not** do:

- the code that goes to the network (`scraper.fetch_one`) is never run: the API tests replace the scraper with a stub;
- the real `get_db` is not run either: the test version from `conftest.py` replaces it;
- the parser and the model are checked separately, each on its own data, and nobody has run them together;
- requests to the API go strictly one by one: the tests have never seen concurrent load;
- the coverage report shows 90%, and even that number is inaccurate.

## The problem { #problem }

Dmytro already reads the news only through his own filter. Now a bug in the code is not a red line in the terminal but a quiet feed: the filter can silently throw away an important story or, the other way round, bury him in the duplicates and junk he was running away from. A filter that is broken quietly is worse than no filter: people trust it. So the thing to check is not "are the tests green" but whether they would notice such a breakage.

Green tests do not yet mean working code. The tests of step 4 are silent about four bugs that are already in the code:

| Bug in the code of steps 1–4 | Who found it in step 5 |
|---|---|
| the model rejects every story with `<time datetime="2024-05-08T10:30:00">` | a "parser → model" pipeline test on a saved page |
| one invalid UTF-8 byte on a page brings down the **whole** scrape | the scraper against a local HTTP server |
| `POST /api/scrape` accepts `https://fakerbc.ua/`: `endswith("rbc.ua")` | an uncovered branch in the coverage report |
| the parser fails with `TypeError` on beautifulsoup4 4.12, which `requirements.txt` allows | a run on the minimum versions of the dependencies |

In this step `news_hub` hardly changes from the outside. What changes is its **tests**, and the fixes in the code are four answers to four findings.

Here is what happens if you run the tests of step 5 on the code of step 4 (`news_hub/` from step 4, `tests/` from step 5):

```text
$ pytest -q -p no:cacheprovider --continue-on-collection-errors
E   ImportError: cannot import name 'is_rbc_host' from 'news_hub.models'
E       assert 200 == 422
E       UnicodeDecodeError: 'utf-8' codec can't decode byte 0xff in position 1080: invalid start byte
E       AssertionError: assert [Rejected(raw...pected `:`'])] == []
FAILED tests/integration/test_api.py::test_bad_input_is_422[post-/api/scrape-kwargs4-pages]
FAILED tests/integration/test_scraper_server.py::test_undecodable_page_does_not_kill_scrape
FAILED tests/unit/test_pipeline.py::test_every_parsed_item_passes_the_model[demo_newsline-expected1]
ERROR tests/unit/test_models.py
3 failed, 67 passed, 1 error in 2.95s
```

The fourth bug (beautifulsoup4 4.12) does not show up on fresh versions at all. Only [a run on the minimum versions](min_versions.md) shows it.

## The idea: a full inspection instead of "it starts, so it drives" { #idea }

The car starts, drives and brakes, and the driver is happy. These are the tests of step 4: the main things work. But at a technical inspection the mechanic does not ask "does it drive?". They put the car on a lift and look where the driver never looks: under the body, into the brake hoses, at the wear of the tires. And each check has its own tool: a dipstick for the oil, a pressure gauge for the tires, a test rig for the brakes.

| Technical inspection | Step 5 |
|---|---|
| "it starts, so it drives" | the 47 green tests of step 4 |
| the lift: look from below | the coverage report: where the tests did not go |
| the brake test rig under load | concurrent requests against the rate limit |
| checking in different conditions (frost, heat) | a run on the minimum versions and on real PostgreSQL and Redis |
| separate tools for separate parts | a mock, a fake, fixtures, `AsyncClient`, each for its own job |

Each chapter of this step is one inspection tool. And each one finds its own fault.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| `unit/` and `integration/` folders, a marker from the folder name, `pytest -m unit` | `tests/conftest.py`, `pytest.ini` | [Unit Test vs Integration Test in Python with pytest](test_layers.md) |
| HTML fixtures, the `make_raw` factory, a pipeline test; the `published_time` fix | `tests/fixtures/`, `tests/factories.py`, `tests/unit/test_pipeline.py` | [How to Test a Web Scraper in Python with Saved HTML Pages](html_fixtures.md) |
| a mock of `aiohttp.ClientSession`, the "patch where used" rule | `tests/unit/test_scraper.py` | [How to Mock aiohttp in pytest: AsyncMock and patch](mock_network.md) |
| a local HTTP server with fixtures; `errors="replace"`; the limit of fakeredis | `tests/integration/test_scraper_server.py`, `news_hub/scraper.py` | [Python Mock HTTP Server for Tests with aiohttp TestServer](fake_server.md) |
| the `aclient` fixture, concurrent requests, the rate limit under load | `tests/integration/conftest.py`, `test_async_api.py` | [httpx AsyncClient in FastAPI Tests: Parallel Requests](async_client.md) |
| `.coveragerc`, branch coverage, the real `get_db`, `is_rbc_host` | `.coveragerc`, `tests/integration/test_db.py`, `news_hub/models.py` | [pytest-cov Report: Missing Lines, Branches, SQLAlchemy](coverage.md) |
| a run on the lowest versions from `requirements.txt`; the `_classes` fix | `requirements.txt`, `news_hub/parser.py` | [Python requirements.txt Minimum Versions: Test with uv](min_versions.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 4: 47 tests, 5 files side by side"]
        direction LR
        T0["test_models, test_parser<br>HTML as strings in the test"] ~~~ A0["test_api, test_crud, test_redis<br>TestClient"]
        A0 --> F0["a stub scraper<br>fetch_one is not run"]
        A0 --> G0["a copy of get_db<br>the original is not run"]
    end
    subgraph NEW ["step 5: 92 tests, 10 files in two layers"]
        direction LR
        U["unit: 39<br>parser, model, pipeline"] --> FX["fixtures/*.html"]
        US["unit: fetch_one"] --> MK["Mock ClientSession"]
        I["integration: 53<br>TestClient and AsyncClient"] --> APP["FastAPI + SQLite<br>+ fakeredis"]
        SV["integration: scrape_all_async"] --> TS["TestServer<br>127.0.0.1"]
        GD["integration: the real get_db"] --> APP
    end
    OLD --> NEW

    class T0,A0 step
    class F0,G0 error
    class U,US,I,SV,GD success
    class MK warning
    class FX,APP,TS decision
```

- **Two layers.** `tests/unit/` is one function or class without a database, Redis or network; `tests/integration/` is the whole application or a real HTTP client against a local server. The folder sets the marker, so `pytest -m unit` takes a second.
- **Real, replaced, fake.** Green is application code that the test really runs. Yellow is a mock: the test itself decides what it will answer. Blue is a fake: it behaves like the real resource (SQL, Redis commands, HTTP) but works locally.
- **Nothing is deleted.** The 47 tests of step 4 moved into `unit/` and `integration/`; not a single line changed in `test_crud.py` and `test_redis.py`.

??? question "Think: in the step 4 part of the diagram two nodes are red, “fetch_one is not run” and “the original is not run”. Why did the stubs that we ourselves put in during step 4 become a problem?"
    The stubs were the right decision for the **API tests**: an endpoint must not go to rbc.ua during a test. The problem is not the stub but the fact that there was nothing **besides** it. Code that is always replaced is never run, so it can be broken and the tests will not notice. Step 5 keeps the stubs in the API tests but adds separate tests for what they hide: `fetch_one` with a mock and against a fake server, and the real `get_db` against a test database.

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/pytest.ini) | the `unit` / `integration` markers, `asyncio_default_fixture_loop_scope` | changed |
| [`.coveragerc`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/.coveragerc) | `branch = true`, `concurrency = thread,greenlet` | new |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/requirements.txt) | `+ pytest-asyncio>=0.24`, `+ pytest-cov>=5` | changed |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/conftest.py) | the `html("…")` fixture, a marker from the folder | changed |
| [`tests/factories.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/factories.py) | `make_raw(**зміни)`, a raw news item for tests (`зміни` means "changes") | new |
| [`tests/fixtures/rbc_newsline_item.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/rbc_newsline_item.html), [`demo_newsline.html`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/fixtures/demo_newsline.html) | saved pages: a real fragment of rbc.ua and demo markup | new |
| [`tests/unit/test_models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_models.py), [`test_parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_parser.py) | 22 and 9 tests: the model and the parser on fixtures | moved and extended |
| [`tests/unit/test_pipeline.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_pipeline.py) | 2 tests: parser output → model | new |
| [`tests/unit/test_scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_scraper.py) | 6 tests: the network mocked, "patch where used" | new |
| [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/conftest.py) | `TestDatabase`, the `client` and `aclient` fixtures | new (from `tests/conftest.py` of step 4) |
| [`tests/integration/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_api.py) | 17 API tests (+ filters, `fakerbc.ua`, own `pages`) | moved and extended |
| [`tests/integration/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_async_api.py) | 3 tests through `httpx.AsyncClient` | new |
| [`tests/integration/test_db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_db.py) | 4 tests: the real `get_db`, the PostgreSQL branch | new |
| [`tests/integration/test_scraper_server.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_scraper_server.py) | 5 tests: aiohttp against `TestServer` | new |
| `tests/integration/test_crud.py`, `test_redis.py` | 9 and 15 tests | moved unchanged |
| [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/models.py) | `is_rbc_host`, the `time_from_iso_datetime` validator | changed |
| [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/scraper.py) | `resp.text(errors="replace")` | changed |
| [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/parser.py) | `_classes` skips `None` | changed |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/api.py) | `ScrapeRequest.only_rbc` → `is_rbc_host`, version `0.5.0` | changed |
| `news_hub/cache.py`, `db.py`, `jobs.py`, `middleware.py`, `repository.py`, `tables.py`, `snapshot.py` | from step 4 | unchanged |

## Reading order { #reading-order }

1. [Unit Test vs Integration Test in Python with pytest](test_layers.md): the new `tests/` structure and the markers.
2. [How to Test a Web Scraper in Python with Saved HTML Pages](html_fixtures.md): fixtures, a factory, a pipeline test and the first finding.
3. [How to Mock aiohttp in pytest: AsyncMock and patch](mock_network.md): `fetch_one` without the internet.
4. [Python Mock HTTP Server for Tests with aiohttp TestServer](fake_server.md): what a mock does not see, the second finding, the limit of fakeredis.
5. [httpx AsyncClient in FastAPI Tests: Parallel Requests](async_client.md): the test and the application in one event loop.
6. [pytest-cov Report: Missing Lines, Branches, SQLAlchemy](coverage.md): red lines as questions, the third finding.
7. [Python requirements.txt Minimum Versions: Test with uv](min_versions.md): the fourth finding.
8. [Checkpoint](checkpoint.md): verification, practice, self-check.

The theory behind this step is in [Part VII. Testing an API](../../07_testing/README.md). General testing theory (the pyramid, fixtures, mock and patch) is in part VIII of the [Django book](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/).

## Running it { #run }

From the step folder `steps/05_api_testing`:

```bash
pip install -r requirements.txt
pytest -q                           # 92 passed
pytest -q -m unit                   # 39 passed, 53 deselected
pytest -q -m integration            # 53 passed, 39 deselected
pytest -q --cov=news_hub            # TOTAL 681 3 94 2 99% (settings are in .coveragerc)
mypy --strict news_hub              # Success: no issues found in 12 source files
```

The same tests on real PostgreSQL 16 and Redis 7 (create the `news_hub_test` database beforehand; Redis database 15 is flushed before every test):

```bash
docker compose up -d db redis
TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
TEST_REDIS_URL=redis://localhost:6379/15 pytest -q          # 92 passed
```

This is the only way to catch the race in the rate limit: on fakeredis concurrent requests never happen ([why](fake_server.md#fakeredis-limit)).

??? question "Think: why Redis database 15 and not the usual 0?"
    The test fixture calls `flushdb()` before every test, which erases the **whole** current Redis database. If you accidentally run the tests against the Redis used by a locally running `news_hub` (database 0 by default), they will wipe its cache and counters. A separate database 15 keeps test data apart from working data even on the same server.

The server starts the same way as in step 4: `alembic upgrade head`, then `fastapi dev` → http://127.0.0.1:8000/docs.

## Comparison with step 4 { #diff }

```bash
git diff --no-index --stat steps/04_middleware_redis steps/05_api_testing
git diff --no-index steps/04_middleware_redis/news_hub steps/05_api_testing/news_hub
git diff --no-index steps/04_middleware_redis/tests steps/05_api_testing/tests
```

In the committed files that is 28 files, `727 insertions(+), 171 deletions(-)`. If `__pycache__/` folders were left in the step folders after a local run, `--no-index` will show them too: it compares files on disk, not in git.

## What comes next { #next }

Start with the chapter [Unit Test vs Integration Test in Python with pytest](test_layers.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 6. AI Developer Tools](../06_ai_dev_tools/index.md): an AI agent adds a second news source, and its code has to be checked the same way as your own, even when all its tests are green. The tests of this step are the first tool for such a check. And in step 7 one more external boundary appears, a call to an LLM API, and we will mock it by the rules of this step.

**Official documentation:** [Testing](https://fastapi.tiangolo.com/tutorial/testing/), `TestClient`; [pytest: Get Started](https://docs.pytest.org/en/stable/getting-started.html), your first test.
