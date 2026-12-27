---
title: "Unit Test vs Integration Test in Python with pytest"
description: "Unit test vs integration test in Python and how to separate them in pytest: two folders, their own conftest.py, automatic markers and pytest -m unit."
---

# Unit Test vs Integration Test in Python with pytest

**In short.** A unit test checks one function without a database, network or Redis, so it takes milliseconds. An integration test checks several parts together, such as an API with its database. Put them into the folders `tests/unit/` and `tests/integration/`: run the fast ones after every change with `pytest -m unit`, and all of them before a commit.

> Step 5 · chapter 1 of 7. Code: [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/conftest.py), [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/pytest.ini), [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/conftest.py).
> Theory: [Part VII. Testing an API](../../07_testing/README.md), [pytest basics](../../07_testing/pytest_basics.md); [the test pyramid](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/testing_foundations_full/) and [pytest markers](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/pytest_basics_full/) in the Django book.

> **What you will take away from this chapter.** You will split the tests into two folders: fast tests of a single function go in one, tests of the whole application with a database and Redis go in another. You will see how pytest itself puts a mark on every test according to the folder name, and you will learn to run only the fast tests with one command, `pytest -m unit`. You will also understand why a unit test physically cannot start the database by accident.

## The task { #task }

In step 4 the tests lie side by side in one folder:

```text
tests/
├── conftest.py          ← тестова база, Redis, TestClient
├── test_models.py
├── test_parser.py
├── test_api.py
├── test_crud.py
└── test_redis.py
```

(The comment next to `conftest.py` says "test database, Redis, TestClient".)

The shared `conftest.py` sets up the test database and Redis. To check one parser function, pytest still collects the tests that start the application, the database and Redis, and the database fixtures are available to all of them.

Imagine you are working on the parser. You changed one line and want to know whether you broke anything. You run `pytest` and wait while the tests of CRUD, the cache and the rate limit pass, tests that have nothing at all to do with the parser.

??? question "Think: you change the parser twenty times an hour. What happens to your habit of running the tests if every run takes two or three times longer than it should?"
    You will start running them less often. First "after every three changes", then "before a commit", then "oh well, CI will check". And the less often you run the tests, the more changes there are between runs, and the harder it is to understand which one broke the test.

    Tests that are run rarely catch bugs late. So the fast checks must be **really** fast and run separately.

We need two modes:

- **after every change**: only the fast tests of a single function or class, in a second;
- **before a commit and in CI**: everything, with the application, the database, Redis and HTTP.

**CI** (*continuous integration*) is a server that runs all the tests by itself on every push to the repository. We will set it up in [step 12](../12_ci_cd/index.md).

## The idea: two shelves in a workshop { #idea }

Imagine a watch repair workshop. On the workbench, within reach, there is a magnifying glass and a small screwdriver: with them the watchmaker checks every little wheel as soon as it is in place. That takes seconds. And in the corner stands a big test rig: the watch runs on it for a whole day in different positions and at different temperatures. A watch is put there once, when it is already assembled.

Nobody carries the watch to the rig after every wheel. And nobody hands a watch to a customer after checking it only with the magnifying glass.

| Workshop | News Hub tests |
|---|---|
| the magnifying glass on the workbench: one part, seconds | **unit test**: one function or class, without a database, Redis or network |
| the rig: the whole watch, a long time | **integration test**: several parts together, the application, the database, Redis, HTTP |
| two different shelves for tools | two folders: `tests/unit/` and `tests/integration/` |

The idea of the chapter: **put the tests on shelves** so that one command takes only the magnifying glass and another takes everything.

## Change 1: two folders { #folders }

```text title="tests/: крок 4 → крок 5"
tests/                              tests/
├── conftest.py                     ├── conftest.py        ← фікстура html(), маркер за папкою
├── test_models.py                  ├── factories.py       ← make_raw(**зміни)
├── test_parser.py                  ├── fixtures/          ← збережені сторінки *.html
├── test_api.py                     ├── unit/              ← без бази, Redis і мережі
├── test_crud.py                    │   ├── test_parser.py, test_models.py
└── test_redis.py                   │   ├── test_pipeline.py    ← парсер → модель
                                    │   └── test_scraper.py     ← мережа під моком
                                    └── integration/       ← застосунок цілком
                                        ├── conftest.py    ← client, aclient, тестова база
                                        ├── test_api.py, test_crud.py, test_redis.py
                                        ├── test_async_api.py       ← httpx.AsyncClient
                                        ├── test_db.py              ← справжній get_db
                                        └── test_scraper_server.py  ← локальний HTTP-сервер
```

The title reads "tests/: step 4 → step 5". The comments, from top to bottom: "the html() fixture, a marker from the folder"; "make_raw(**changes)"; "saved *.html pages"; "without a database, Redis or network"; "parser → model"; "the network mocked"; "the whole application"; "client, aclient, the test database"; "httpx.AsyncClient"; "the real get_db"; "a local HTTP server".

Let us read the tree from left to right:

- the old tests did not disappear, they **moved**: `test_parser.py` and `test_models.py` went into `unit/`; `test_api.py`, `test_crud.py`, `test_redis.py` went into `integration/`;
- new files appeared (each has its own chapter in this step): `factories.py`, `fixtures/`, `test_pipeline.py`, `test_scraper.py`, `test_async_api.py`, `test_db.py`, `test_scraper_server.py`;
- there are now **two** `conftest.py` files: the root one and one in `integration/`.

Why a second `conftest.py`? **`conftest.py`** is the file pytest takes fixtures from. It applies to its own folder and everything nested in it. So everything about the database, Redis and `TestClient` moved to `tests/integration/conftest.py`: unit tests do not see these fixtures and cannot start the application by accident. Only the shared things stayed in the root `tests/conftest.py`: the HTML fixtures and the markers.

??? question "Think: what happens if you write a test in `tests/unit/` that asks for the `client` fixture?"
    pytest will not find it: `client` is declared in `tests/integration/conftest.py`, and that file does not apply to the `unit/` folder. A run in a copy of the step with a temporary test `tests/unit/test_tmp.py`:

    ```python
    def test_unit_wants_app(client) -> None:
        assert client.get("/health").status_code == 200
    ```

    ```text
    E       fixture 'client' not found
    1 error in 0.01s
    ```

    This is not an inconvenience but a protection. A unit test that suddenly needs the database is a signal that it is really an integration test and is lying on the wrong shelf.

| Layer | What it checks | What is real | Examples |
|---|---|---|---|
| unit | one function or class | only the code under test; the network is a mock | `test_parser.py`, `test_models.py`, `test_pipeline.py`, `test_scraper.py` |
| integration | several parts together | the application, SQLite/PostgreSQL, fakeredis/Redis, aiohttp | `test_api.py`, `test_crud.py`, `test_db.py`, `test_scraper_server.py` |

A **mock** is an imitation that pretends to be the real object and answers the way the test tells it to. More in the chapter [Mocking aiohttp](mock_network.md).

## Change 2: the folder sets the marker { #marker-hook }

Folders sort the tests for a person. But how do you tell pytest "run only unit"? That is what **markers** are for: labels on tests. `pytest -m unit` runs only the tests labeled `unit`.

You could write `@pytest.mark.unit` above every test. But it is easy to forget, and a test without a marker quietly drops out of `pytest -m unit`.

??? question "Think: a colleague added a new test to `tests/unit/` and forgot to write `@pytest.mark.unit`. The test contains a mistake. When will it be found?"
    Not after the next change. `pytest -m unit` will not select this test: there is no label, and pytest will skip it silently, without any warning. Only a full run will find the mistake, before a commit or in CI. That is, later than it could have.

    A rule that rests on human memory will sooner or later be broken. It is better for code to put the label.

So a hook sets the marker:

```python title="tests/conftest.py (fragment)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A marker from the folder name: no need to remember @pytest.mark.unit in every file."""
    for item in items:
        for layer in ("unit", "integration"):
            if f"{Path('tests') / layer}" in str(item.path):
                item.add_marker(getattr(pytest.mark, layer))
```

Let us read it line by line:

- `pytest_collection_modifyitems` is a pytest **hook**. A hook is a function with a special name: you do not call it, pytest calls it itself. This one is called when pytest has collected all the tests but has not run any yet.
- `items` is the list of all collected tests. Each `item` knows its file: `item.path`.
- `for layer in ("unit", "integration")` checks both shelves.
- `Path('tests') / layer` gives `tests/unit` on Linux and `tests\unit` on Windows, so the check works on both systems.
- `getattr(pytest.mark, layer)` is the same as `pytest.mark.unit` or `pytest.mark.integration`, only the name is taken from a variable.
- `item.add_marker(...)` sticks the label onto the test.

The path of one test from collection to a run with `-m unit`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. collection: pytest finds the tests"]
        direction LR
        C1["tests/unit/test_parser.py<br>test_containers_strategy"] ~~~ C2["tests/integration/test_api.py<br>test_health"]
    end
    subgraph S2 ["2. the hook pytest_collection_modifyitems"]
        direction LR
        H1["'tests/unit' in the path?"] -- yes --> H2["add_marker(unit)"]
        H3["'tests/integration' in the path?"] -- yes --> H4["add_marker(integration)"]
    end
    subgraph S3 ["3. the filter -m unit"]
        direction LR
        F1["test_containers_strategy<br>has unit"] ~~~ F2["test_health<br>no unit"]
    end
    subgraph S4 ["4. the run"]
        direction LR
        R1["executed"] ~~~ R2["deselected"]
    end
    S1 --> S2 --> S3 --> S4

    class C1,C2 step
    class H1,H3 decision
    class H2,H4,F1 success
    class F2 warning
    class R1 success
    class R2 warning
```

Notice: block `S2` knows no test by name. It looks only at the path. A new file in `tests/unit/` gets the label by itself.

## Change 3: the markers are declared in `pytest.ini` { #pytest-ini }

The last piece is to tell pytest that the `unit` and `integration` labels exist. That is the job of `pytest.ini`, the pytest settings file in the root of the step:

```ini title="pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі
    integration: API разом з базою й Redis
asyncio_default_fixture_loop_scope = function
```

The marker descriptions mean "fast tests of one function or class, without a database, Redis or network" and "the API together with the database and Redis".

| Line | What it does |
|---|---|
| `markers = …` | registers the markers; `pytest --markers` will show them with descriptions |
| `asyncio_default_fixture_loop_scope = function` | each async fixture (the `pytest-asyncio` package) gets its own event loop per test, so tests do not share loop state |
| `pythonpath = .` | `from tests.factories import make_raw` works from whatever folder you run it |

`testpaths = tests` is where to look for tests if you run just `pytest`. The **event loop** is the `asyncio` mechanism that runs coroutines in turn; see [Part IV](../../04_async/README.md).

What `pytest --markers` shows (the first lines):

```text
@pytest.mark.unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі

@pytest.mark.integration: API разом з базою й Redis
```

??? question "Think: the hook already sets the labels. What changes if you remove the `markers` lines from `pytest.ini`?"
    pytest will not fail, it will warn. Here is the same run with the `markers` lines removed:

    ```text
    tests/conftest.py:19: PytestUnknownMarkWarning: Unknown pytest.mark.unit - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    tests/conftest.py:19: PytestUnknownMarkWarning: Unknown pytest.mark.integration - is this a typo?  ...
    39 passed, 53 deselected, 2 warnings in 0.73s
    ```

    pytest does not know whether `unit` is an intended label or a typo like `@pytest.mark.unti`. Registering it in `markers` settles the question and gives a description for `pytest --markers`.

A typo in the command itself, however, pytest will not notice:

```text
$ pytest -q -p no:cacheprovider -m unitt
92 deselected in 0.61s
```

Not a single test ran, and there is not a single error. pytest does not check the expression after `-m`: there are simply no tests labeled `unitt`. So look at the summary line: if it has no `passed` in it, something is wrong with the command.

## The result { #result }

```text
$ pytest -q -p no:cacheprovider -m unit
.......................................                                  [100%]
39 passed, 53 deselected in 0.74s
$ pytest -q -p no:cacheprovider -m integration
.....................................................                    [100%]
53 passed, 39 deselected in 3.24s
$ pytest -q -p no:cacheprovider
........................................................................ [ 78%]
....................                                                     [100%]
92 passed in 3.08s
```

**deselected** means "not selected": tests that pytest collected but skipped because of the `-m` filter.

The time depends on the machine: a second run gave `92 passed in 3.15s` and `39 passed, 53 deselected in 0.70s`. The ratio stays: unit takes a second, integration several times longer, because every test starts the application, the database and Redis.

| File | Tests | Layer |
|---|---|---|
| `unit/test_models.py` | 22 | unit |
| `unit/test_parser.py` | 9 | unit |
| `unit/test_pipeline.py` | 2 | unit |
| `unit/test_scraper.py` | 6 | unit |
| `integration/test_api.py` | 17 | integration |
| `integration/test_crud.py` | 9 | integration |
| `integration/test_redis.py` | 15 | integration |
| `integration/test_async_api.py` | 3 | integration |
| `integration/test_db.py` | 4 | integration |
| `integration/test_scraper_server.py` | 5 | integration |
| **total** | **92** | 39 + 53 |

`-m` accepts an expression: `-m "unit and not asyncio"` selects only the synchronous unit tests (33 passed, 59 deselected), and `-m "not integration"` is the same as `-m unit`.

## What is real and what is replaced { #what-is-real }

Each layer answers its own question. The difference between them is what in a test is real and what is replaced:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U ["unit: 39 tests"]
        UP["parser, models<br>on fixtures/*.html"]
        US["fetch_one"] --> UM["Mock<br>ClientSession"]
    end
    subgraph I ["integration: 53 tests"]
        TC["TestClient /<br>httpx.AsyncClient"] --> APP["FastAPI app<br>middleware, Depends"]
        APP --> DB["SQLite in memory<br>or PostgreSQL"]
        APP --> RD["fakeredis<br>or Redis"]
        APP --> FS["a stub scraper<br>dependency_overrides"]
        SC["scrape_all_async"] --> TS["TestServer<br>127.0.0.1"]
        GD["the real get_db"] --> DB
    end

    class UP,US,TC,APP,SC,GD success
    class UM,FS warning
    class DB,RD,TS decision
```

- **green** is real application code that the test runs;
- **yellow** is a mock or a stub: the test decides what it will answer;
- **blue** is a fake or a real server: it behaves like the real one (SQL, Redis commands, HTTP), only locally.

A **fake** is a real but simplified implementation of a dependency that works locally: SQLite in memory instead of PostgreSQL, fakeredis instead of a Redis server. How it differs from a mock is explained in the chapter [Local HTTP Server](fake_server.md).

??? question "Think: in the diagram `test_scraper_server.py` is integration, although it does not start FastAPI. Why is it not unit?"
    Because it uses a real external resource: an HTTP server on `127.0.0.1` and a real connection through aiohttp. "Unit" in this project means "without a database, Redis or network", not "does not start FastAPI". A test that opens a network connection is already an integration test, even if the connection is local.

For how to choose a replacement for a particular dependency, see the diagram in the chapter [Local HTTP Server](fake_server.md#choose).

## The rule { #rule }

!!! tip "The rule"
    The layer of a test is visible from where it lives: `tests/unit/` is without a database, Redis and network, `tests/integration/` is with them. The folder sets the marker, not the memory of the author of the test. Run the unit tests after every change, and the full suite before a commit and in CI.

## Summary { #summary }

1. **Two layers, two folders.** `tests/unit/` is one function without external resources, `tests/integration/` is the application with a database, Redis and HTTP.
2. **A `conftest.py` applies to its own folder.** The database fixtures live in `integration/conftest.py`, so a unit test simply does not see them.
3. **The hook** `pytest_collection_modifyitems` **sets the marker** from the file path, so it cannot be forgotten.
4. **Markers are registered in `pytest.ini`**, otherwise you get `PytestUnknownMarkWarning`. pytest does not catch a typo in `-m`: look at the summary line.
5. **`pytest -m unit` takes a second, a full run several times longer.** That is why the first one is run after every change.

## Check yourself { #check }

1. You created `tests/unit/test_cache.py`. Do you need to write `@pytest.mark.unit` in it? Why?
2. A unit test fails with `fixture 'client' not found`. What does that mean, and what should you move: the fixture or the test?
3. `pytest -m integraton` prints `92 deselected`. What happened?
4. Why `Path('tests') / layer` and not just the string `"tests/unit"`?

??? success "Answers"

    1. No. The `pytest_collection_modifyitems` hook sees `tests/unit` in the path and sets the label itself.
    2. The test asks for a fixture from `integration/conftest.py`, so it needs the application with a database. That means it is an integration test: move the test to `tests/integration/`, not the fixture to the root.
    3. A typo in the marker name. pytest does not check the `-m` expression, it just finds no tests labeled `integraton`.
    4. On Windows the path looks like `tests\unit`, and the string `"tests/unit"` will not be found in it. `Path` builds the path with the right separator for the current system.

**Next:** [How to Test a Web Scraper in Python with Saved HTML Pages](html_fixtures.md): HTML in files and a pipeline test. The shelves are ready; now let us see what **data** the parser tests work on, and why strings invented by the author of a test missed a real bug.

**Official documentation:** [Working with custom markers](https://docs.pytest.org/en/stable/example/markers.html), labels and the `-m` expression; [Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html), where tests look for `conftest.py`.
