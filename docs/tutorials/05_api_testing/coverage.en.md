---
title: "pytest-cov Report: Missing Lines, Branches, SQLAlchemy"
description: "How to read a pytest-cov report: uncovered lines and branches, .coveragerc settings, low coverage with async SQLAlchemy, and a bug the report found."
---

# pytest-cov Report: Missing Lines, Branches, SQLAlchemy

**In short.** Run `pytest --cov=package --cov-report=term-missing`: the Missing column lists the lines that no test executed. Turn on `branch = true` to see missed `if` branches too. If coverage is too low with async SQLAlchemy, add the line `concurrency = thread,greenlet` to `.coveragerc`.

> Step 5 · chapter 6 of 7. Code: [`.coveragerc`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/.coveragerc), [`tests/integration/test_db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_db.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/models.py), [`tests/integration/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_api.py).
> Theory: [Test quality: coverage, mutations, properties](../../07_testing/quality.md); coverage.py: [branch coverage](https://coverage.readthedocs.io/en/latest/branch.html), [concurrency](https://coverage.readthedocs.io/en/latest/config.html#run-concurrency); [pytest-cov](https://pytest-cov.readthedocs.io/).
> Examples for this chapter: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_branches.py`, `rbc_host.py`).

> **What you will take away from this chapter.** You will learn to read a coverage report: which lines and **branches** of the code no test has run. You will see that the "out of the box" report is wrong for async SQLAlchemy, and you will fix it with one line in `.coveragerc`. Most importantly, you will learn to treat a red line not as a task "cover it" but as the question "and what should happen here?". One such question will find the third bug of the step: the address check let `fakerbc.ua` through.

## The task { #task }

Three chapters, three findings: [the model rejected news with `<time datetime>`](html_fixtures.md), [a broken byte brought down the scrape](fake_server.md), and the [rate limit](async_client.md) is now checked with concurrent requests. Every time the bug was found by a test that we **thought of** writing.

And if we did not think of it? Is there code in `news_hub` that no test runs, and we simply do not know about it?

??? question "Think: how can you find out which lines of code ran during a test run without reading every test?"
    Ask Python to record every executed line. Python has the hook `sys.settrace`: a function that the interpreter calls on every line of code. Record the line numbers during the tests, compare them with all the lines of the file, and you have a list of the ones that never ran. This is how **coverage.py** works: a tool that measures **coverage**, the share of the code that the tests have run.

## The idea: footprints in the snow { #idea }

Imagine a park after a snowfall. You want to check whether the guard has walked all the paths. Asking them is useless: they will say "yes". But footprints in the snow do not lie: you can see which paths were walked and which stayed white.

But footprints have a trap. The guard could walk **every** path and never once turn right at a fork. All the paths are trodden, but the turn "to the right of the fountain" is not. To see this, you have to look not only at the paths but also at the **transitions** between them.

| Park | Coverage |
|---|---|
| a trodden path | a line that at least one test ran |
| a white path | an uncovered line: no test ran it |
| a turn at a fork that was never taken | an uncovered **branch**: an `if` always went one way |
| a white path is a reason to go and look | a red line is the question "what should happen here?" |

## First, plain Python { #plain-python }

Let us write our own mini coverage with `sys.settrace` and check with it a simplified copy of the validator from `ScrapeRequest` of step 4. It lets through only rbc.ua addresses and rejects the rest (`examples/testing/step05/plain_branches.py`):

```python
def only_rbc(hosts: list[str]) -> list[str]:
    for host in hosts:
        if not host.endswith("rbc.ua"):
            raise ValueError(host)
    return hosts
```

The tracer records the executed lines (numbered from `for` = 1) and the **transitions** between them. "Test" 1 checks a rejection: `only_rbc(["evil.com"])`. "Test" 2 is an empty list: `only_rbc([])`.

```text
== тест 1: only_rbc(['evil.com'])
  ✓ рядок 1: for host in hosts:
  ✓ рядок 2: if not host.endswith(...):
  ✓ рядок 3: raise ValueError(host)
  ✗ рядок 4: return hosts
  рядків: 3 з 4;  перехід 2 → 1 («адреса пройшла, беремо наступну»): НЕ БУВ
== тести 1 + 2: ще й only_rbc([])
  ✓ рядок 1: for host in hosts:
  ✓ рядок 2: if not host.endswith(...):
  ✓ рядок 3: raise ValueError(host)
  ✓ рядок 4: return hosts
  рядків: 4 з 4;  перехід 2 → 1 («адреса пройшла, беремо наступну»): НЕ БУВ
```

In the output `рядок` means "line", `рядків: 3 з 4` "lines: 3 of 4", `перехід 2 → 1` "transition 2 → 1" («the address passed, take the next one»), `НЕ БУВ` "never happened".

??? question "Think: after two “tests” 4 of 4 lines are covered, 100%. What in this function has still not been checked even once?"
    **Not a single address has passed the check.** The transition 2 → 1 means "the `if` did not fire, the address is rbc.ua, take the next one". It never happened: test 1 rejected at once, test 2 had no addresses at all. So we never checked **which** addresses the function lets through. And this is exactly where the question hides: does `endswith("rbc.ua")` really let through only rbc.ua?

    100% of the lines, and half of the logic completely unchecked. That is why you have to count not only lines but branches too.

Our own tracer showed the idea, but it is no good for a real project: it watches one function, cannot make reports, does not see threads and greenlets, and slows down every line with a Python call. coverage.py can do all of that, and pytest-cov connects it to pytest with one flag, `--cov`.

## The "out of the box" report { #default-report }

How much code do the tests of step 4 run? The standard `pytest-cov` report (from the folder `steps/04_middleware_redis`, `pip install pytest-cov`):

```text
$ pytest -q -p no:cacheprovider --cov=news_hub --cov-report=term:skip-covered tests
Name                     Stmts   Miss  Cover
--------------------------------------------
news_hub/api.py            197     15    92%
news_hub/cache.py           60      1    98%
news_hub/db.py              26      8    69%
news_hub/jobs.py            58      1    98%
news_hub/parser.py          82     10    88%
news_hub/repository.py      58      6    90%
news_hub/scraper.py         49     28    43%
news_hub/tables.py          16      1    94%
--------------------------------------------
TOTAL                      670     70    90%

4 files skipped due to complete coverage.
47 passed in 1.82s
```

| Column | What it means |
|---|---|
| `Stmts` | how many statement lines are in the file (empty lines and comments do not count) |
| `Miss` | how many of them no test has run |
| `Cover` | `(Stmts − Miss) / Stmts` |
| `term:skip-covered` | do not show files with 100% |

90% looks not bad. But this number is inaccurate, and it does not show **which** lines did not run.

## Change 1: `.coveragerc` { #coveragerc }

The coverage.py settings live in the `.coveragerc` file in the step folder:

```ini title=".coveragerc"
# Крок 5: pytest --cov=news_hub --cov-report=term-missing
[run]
source = news_hub
branch = true
# Без greenlet coverage не бачить рядків, які async SQLAlchemy виконує в greenlet
# (сесія, flush, commit) — і показує занижене покриття.
concurrency = thread,greenlet

[report]
show_missing = true
skip_covered = false
exclude_also =
    if TYPE_CHECKING:
```

The comments in the file say: "Step 5", then "without greenlet, coverage does not see the lines that async SQLAlchemy runs in a greenlet (session, flush, commit) and shows lower coverage than there is".

| Line | What it changes |
|---|---|
| `source = news_hub` | measure only the application code, not the tests or libraries |
| `concurrency = thread,greenlet` | async SQLAlchemy does the database work in a greenlet ([step 3](../03_sqlalchemy_alembic/index.md)); by default coverage watches only threads and does not see these lines |
| `branch = true` | counts **branches** too: whether both exits of every `if` and `for` ran, what our tracer called transitions |
| `show_missing = true` | the `Missing` column: numbers of uncovered lines and branches (`197->196`) |
| `exclude_also = if TYPE_CHECKING:` | a block only for mypy does not count as uncovered |

A **greenlet** is a "lightweight thread" from the package of the same name. Under the hood async SQLAlchemy runs the synchronous database code inside a greenlet, so that it can be called with `await`. The coverage tracer is tied to a thread and does not notice switching between greenlets: the lines executed there stay "white", although they were walked on.

??? question "Think: how will the number of uncovered lines change if you turn on only `concurrency = thread,greenlet`? Grow, shrink, or stay the same?"
    It will shrink: these lines ran before too, the report just did not see them. pytest-cov finds the `.coveragerc` in the folder where it is run by itself, and another file can be given with `--cov-config`. The same tests of step 4 with the settings of step 5:

    ```text
    $ pytest -q -p no:cacheprovider --cov=news_hub --cov-config=../05_api_testing/.coveragerc --cov-report=term:skip-covered tests
    Name                     Stmts   Miss Branch BrPart  Cover   Missing
    --------------------------------------------------------------------
    news_hub/api.py            197      3     20      2    98%   124, 137, 197->196, 199
    news_hub/cache.py           60      1      6      1    97%   38
    news_hub/db.py              26      8      2      1    68%   26, 54-60
    news_hub/parser.py          82     10     32     10    82%   59, 79, 83, 87, 90, 101, 120, 123, 128, 132
    news_hub/repository.py      58      3     10      3    91%   57, 71, 73
    news_hub/scraper.py         49     28      6      0    38%   50-61, 65-72, 78-81, 86-89
    news_hub/tables.py          16      1      0      0    94%   28
    --------------------------------------------------------------------
    TOTAL                      670     54     92     17    90%

    5 files skipped due to complete coverage.
    47 passed in 2.33s
    ```

What changed, setting by setting:

| Setting | Uncovered lines | Total |
|---|---|---|
| default | 70 | 90% |
| only `concurrency = thread,greenlet` | 54 | 92% |
| `greenlet` + `branch = true` | 54 | 90% |

There are now 54 uncovered lines instead of 70: these 16 lines ran before too, the report just did not see them (in `api.py` 15 → 3, in `repository.py` 6 → 3). The total then goes down to 90% again, because branches are counted too now: 17 of 92 were taken only one way.

The new columns:

| Column | What it means |
|---|---|
| `Branch` | how many branches (exits from `if`, `for`, `while`) are in the file |
| `BrPart` | how many of them were taken only partly, one way |
| `197->196` in `Missing` | a transition from line 197 to line 196 that never happened |

??? question "Think: in `api.py` of step 4 line 196 is `for url in pages or []:`, 197 is `if not (url.host or "").endswith("rbc.ua"):`, 199 is `return pages`. What does `197->196, 199` mean? Compare with the plain Python."
    This is the same `ScrapeRequest.only_rbc` validator as in our tracer, and the same picture. The transition 197 → 196, "the address passed the check, take the next one", never happened, and `return pages` did not run at all. So in the tests the validator only **rejected**: nobody passed a correct list of `pages`. (Without `pages` in the body the validator is not called at all: Pydantic does not validate a default value.)

    The report does not say there is a bug here. It says: **"nobody checked what gets through here"**. Keep this question in mind: we will come back to it in the [third finding](#fakerbc).

## Change 2: red lines → questions → tests { #red-lines }

The easiest thing is to look at `Missing` and write tests that "paint over" those lines. That is a mistake.

??? question "Think: why can a test written “to cover line 199” be worse than no test?"
    Because it is easy to write it so that it **runs** the line but **checks** nothing: you called `only_rbc(["https://www.rbc.ua/"])`, line 199 is green, there is no `assert`. Coverage grows, confidence does not. Even worse: the green line in the report now says "everything here is checked", and the next person will not look there.

    Coverage shows where the tests **did not go**. It does not say whether they checked anything where they did go.

So a red line is not a task "cover it" but the question "and what should happen here?". Five such questions became tests of step 5:

| Uncovered (step 4) | Question | New test | Found |
|---|---|---|---|
| `scraper.py` 38%: `fetch_one`, `scrape_*` | what happens on a 403, a timeout, a broken page? | `unit/test_scraper.py` ([mock](mock_network.md)), `integration/test_scraper_server.py` ([fake](fake_server.md)) | a broken byte brings down the whole scrape |
| `db.py` 54–60: the real `get_db`; 26: the PostgreSQL branch | does the real `get_db` do commit and rollback? | `integration/test_db.py` | nothing (it works; now that is proven) |
| `api.py` 124, 137: bodies of `get_scrapers`, `get_session_factory` | what do they return without a replacement? | `test_real_dependencies_point_at_real_objects` | nothing |
| `api.py` 197→196, 199: a correct list of `pages` | what happens with a correct list? with an address that looks like rbc.ua? | `test_custom_pages_reach_scraper_as_strings`, `test_is_rbc_host` | `fakerbc.ua` passes the check |
| `repository.py` 71, 73: the `category`, `source` filters | do the filters work together? | `test_filters_combine` | nothing |
| `parser.py`: `continue` branches | what does the parser skip? | `test_what_parser_skips` | nothing |

The path from a red line to a finding:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. the report"]
        direction LR
        A1["api.py Missing:<br>197->196, 199"]
    end
    subgraph S2 ["2. the question"]
        direction LR
        B1["what happens with a correct<br>list of pages?"] ~~~ B2["what happens with an address<br>that looks like rbc.ua?"]
    end
    subgraph S3 ["3. the test"]
        direction LR
        C1["test_custom_pages_<br>reach_scraper_as_strings"] ~~~ C2["test_is_rbc_host<br>boundary values"]
    end
    subgraph S4 ["4. the result"]
        direction LR
        D1["the lines are covered"] ~~~ D2["fakerbc.ua passes:<br>a bug in the code"]
    end
    S1 --> S2 --> S3 --> S4

    class A1 warning
    class B1,B2 decision
    class C1,C2 step
    class D1 success
    class D2 error
```

### Filters and custom `pages` { #api-tests }

```python title="tests/integration/test_api.py (фрагменти)"
@pytest.mark.parametrize(("params", "expected"), [
    ({"source": "auto.rbc.ua"}, 1),
    ({"category": "Новини", "source": "rbc.ua"}, 167),
    ({"category": "Спорт"}, 0),
    ({"source": "auto.rbc.ua", "lang": "uk"}, 0),                  # filters are combined with AND
])
def test_filters_combine(client: TestClient, params: dict[str, str], expected: int) -> None:
    """Step 5: no test checked the category and source filters (coverage: repository.py, lines 71, 73)."""
    client.post("/api/scrape", json={"source": "snapshot"})
    assert len(client.get("/api/news", params={**params, "limit": 1000}).json()) == expected


def test_custom_pages_reach_scraper_as_strings(client: TestClient) -> None:
    """An uncovered branch (coverage): a correct list of pages reached the scraper as strings, not HttpUrl."""
    received: list[list[str] | None] = []

    async def spy(pages: list[str] | None) -> ScrapeOutcome:
        received.append(pages)
        return ScrapeOutcome(pages=[], news=[], total_time=0.0)

    app.dependency_overrides[get_scrapers] = lambda: {"async": spy, "sequential": spy}
    pages = ["https://www.rbc.ua/ukr/news/", "https://auto.rbc.ua/"]
    assert client.post("/api/scrape", json={"pages": pages}).status_code == 200
    assert received == [pages]
```

(`Новини` is the category "News", `Спорт` is "Sport".) A `spy` is a stub that remembers what it was called with. The test checks not only `200` but also **what** reached the scraper: strings, not `HttpUrl` objects. This is the answer to the question "what should happen here?", not just "paint over line 199".

### The real `get_db` { #real-get-db }

The API tests replace `get_db` with a copy from `conftest.py` (`TestDatabase.get_db`), so the original is never run (`db.py` 54–60).

??? question "Think: the copy and the original are identical. Why test the original if the copy is checked by 47 integration tests?"
    Because "identical" is true only today. Tomorrow somebody will change the original, say, lose the `rollback()` in the `except` branch, and forget about the copy. All 47 tests will stay green: they go through the copy. And on the server a failed request will leave the session in a broken state. A test that runs **exactly** the code that works on the server is the only way to notice this.

`test_db.py` calls the **original** the way FastAPI does, and patches only the session factory that `get_db` looks up in the `db` module:

```python title="tests/integration/test_db.py (фрагменти)"
@pytest_asyncio.fixture
async def factory(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = db.make_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    test_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionFactory", test_factory)      # patch where used
    yield test_factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_success_commits(factory: async_sessionmaker[AsyncSession]) -> None:
    dependency = db.get_db()                       # this is how FastAPI calls it: up to yield …
    session = await anext(dependency)
    session.add(row(1))
    with pytest.raises(StopAsyncIteration):        # … and after the endpoint's response, the code after yield
        await anext(dependency)
    assert await count(factory) == 1


@pytest.mark.asyncio
async def test_exception_rolls_back_and_propagates(factory: async_sessionmaker[AsyncSession]) -> None:
    dependency = db.get_db()
    session = await anext(dependency)
    session.add(row(1))
    await session.flush()                          # the INSERT is already in the database, but in an unfinished transaction
    with pytest.raises(RuntimeError, match="ендпоінт упав"):
        await dependency.athrow(RuntimeError("ендпоінт упав"))    # this is how FastAPI passes an exception into a dependency
    assert await count(factory) == 0
```

`get_db` is an asynchronous generator: the code before `yield` opens a session, the code after it does `commit` or `rollback`. FastAPI goes through it in two steps, and the test does the same by hand (`ендпоінт упав` means "the endpoint failed"):

| What FastAPI does | What the test does |
|---|---|
| before the endpoint: take a value from the generator | `await anext(dependency)` → a session |
| the endpoint finished successfully: resume the generator | `anext` once more → the code after `yield` (`commit`) → `StopAsyncIteration` |
| the endpoint failed: throw the exception into the generator | `dependency.athrow(RuntimeError(...))` → `except` → `rollback` → `raise` |

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. anext(dependency): the code up to yield"]
        direction LR
        A1["SessionFactory()<br>the test one, from monkeypatch"] --> A2["yield session"]
    end
    subgraph S2 ["2. the 'endpoint'"]
        direction LR
        B1["session.add(row(1))<br>flush → INSERT"]
    end
    subgraph S3 ["3a. success: anext once more"]
        direction LR
        C1["commit()"] --> C2["StopAsyncIteration<br>1 row in the database"]
    end
    subgraph S4 ["3b. exception: athrow"]
        direction LR
        D1["except Exception"] --> D2["rollback()"] --> D3["raise<br>0 rows in the database"]
    end
    S1 --> S2
    S2 --> S3
    S2 --> S4

    class A1,A2,B1 step
    class C1 decision
    class C2 success
    class D1 warning
    class D2,D3 error
```

Two more tests need no database at all: `make_engine` with a PostgreSQL address creates an engine with `pool_size=10` (no connection is opened, no server is needed; this covers the branch `db.py:26`), and `get_session_factory()` and `get_scrapers()` without a replacement return the real objects (`api.py` 124, 137). What the tests always replace is run at least once without a replacement.

### The third finding: `fakerbc.ua` { #fakerbc }

Let us return to the branch `197->196`. No test passed a **correct** list of `pages`, so nobody asked which addresses the validator lets through. Let us check boundary values: what must pass and what is "almost" rbc.ua.

??? question "Think: `"fakerbc.ua".endswith("rbc.ua")`, is it `True` or `False`? And `"rbc.ua.evil.com"`?"
    `"fakerbc.ua".endswith("rbc.ua")` is **`True`**: the string really does end with `rbc.ua`. `endswith` does not know what a domain is, it compares characters. `"rbc.ua.evil.com"` gives `False`. A comparison with a real domain check (`examples/testing/step05/rbc_host.py`):

    ```python
    from news_hub.models import is_rbc_host

    for host in ("rbc.ua", "www.rbc.ua", "auto.rbc.ua", "fakerbc.ua", "rbc.ua.evil.com"):
        print(f"{host:16} endswith('rbc.ua'): {host.endswith('rbc.ua')!s:5}  is_rbc_host: {is_rbc_host(host)}")
    ```

    ```text
    rbc.ua           endswith('rbc.ua'): True   is_rbc_host: True
    www.rbc.ua       endswith('rbc.ua'): True   is_rbc_host: True
    auto.rbc.ua      endswith('rbc.ua'): True   is_rbc_host: True
    fakerbc.ua       endswith('rbc.ua'): True   is_rbc_host: False
    rbc.ua.evil.com  endswith('rbc.ua'): False  is_rbc_host: False
    ```

So `POST /api/scrape` with `{"pages": ["https://fakerbc.ua/"]}` made the server download somebody else's site at anyone's request. This is the **SSRF** vulnerability (*server-side request forgery*): the server goes wherever the attacker tells it, from its own network and in its own name. More in [step 8](../08_security/index.md). And the same address was let through by the `NewsItem` model: it had the same check.

The right way: the domain either equals `rbc.ua` or ends with `.rbc.ua` (with a dot). And one function for both places, so that the checks do not diverge:

```diff title="news_hub/models.py і news_hub/api.py"
+def is_rbc_host(host: str | None) -> bool:
+    """rbc.ua or its subdomain (www., auto.). Not endswith("rbc.ua"): then fakerbc.ua would pass too."""
+    return host == "rbc.ua" or (host or "").endswith(".rbc.ua")
 ...
-        if not (url.host or "").endswith("rbc.ua"):
+        if not is_rbc_host(url.host):
```

```python title="tests/unit/test_models.py (fragment)"
@pytest.mark.parametrize(("host", "allowed"), [
    ("rbc.ua", True), ("www.rbc.ua", True), ("auto.rbc.ua", True),
    ("fakerbc.ua", False), ("rbc.ua.evil.com", False), ("", False), (None, False),
])
def test_is_rbc_host(host: str | None, allowed: bool) -> None:
    """Boundary values: both what must pass and what is "almost" rbc.ua."""
    assert is_rbc_host(host) is allowed
```

On the code of step 4 the new case in `test_bad_input_is_422` fails: the server accepted `fakerbc.ua`:

```text
E       assert 200 == 422
FAILED tests/integration/test_api.py::test_bad_input_is_422[post-/api/scrape-kwargs4-pages]
```

Notice: the coverage report did not find this bug by itself. It showed a place where no test had gone. The bug was found by the **question** we asked about that place.

## The result { #result }

```text
$ pytest -q -p no:cacheprovider --cov=news_hub --cov-report=term:skip-covered
Name                 Stmts   Miss Branch BrPart  Cover   Missing
----------------------------------------------------------------
news_hub/cache.py       60      1      6      1    97%   38
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
----------------------------------------------------------------
TOTAL                  681      3     94      2    99%

9 files skipped due to complete coverage.
92 passed in 4.89s
```

Coverage makes the run longer (here 2.96 s without it → 4.89 s with it): the tracer works on every line. So in daily work `--cov` is not required: you turn it on before a commit and in CI.

Three lines remain, and they are left uncovered on purpose:

| Line | What is there | Why it is not covered |
|---|---|---|
| `cache.py:38` | `Redis.from_url(...)`, a real Redis | in the usual run Redis is fakeredis; a run with `TEST_REDIS_URL` covers the line |
| `parser.py:123` | `if not isinstance(a, Tag): continue` | a type check for mypy: `find_all("a", href=True)` gives only `Tag` |
| `tables.py:28` | `NewsRow.__repr__` | only for debugging |

??? question "Think: is it worth adding a test that covers `parser.py:123` to get a round 100%?"
    No. To run this line, the test would have to slip `find_all` something that is not a `Tag`, and the real beautifulsoup4 returns nothing like that. So the test would check a situation that does not happen, and would mock a library for the sake of it. The line exists for mypy: it narrows the type. 100% is not the goal. The goal is that every uncovered line is a **decision with a reason**, as in the table above, and not an accident.

With `TEST_DATABASE_URL` and `TEST_REDIS_URL` (PostgreSQL 16, Redis 7) the picture is mirrored: `cache.py:38` is covered, and lines 36–37, the fakeredis branch, become uncovered:

```text
news_hub/cache.py       60      2      6      1    95%   36-37
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
TOTAL                  681      4     94      2    99%
92 passed in 8.36s
```

Two runs can be added up into one report: the second run with `--cov-append` adds its data to the `.coverage` of the first:

```text
$ pytest -q --cov=news_hub --cov-report=
$ TEST_REDIS_URL=redis://localhost:6379/15 pytest -q --cov=news_hub --cov-append --cov-report=term:skip-covered
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
TOTAL                  681      2     94      1    99%
10 files skipped due to complete coverage.
```

The `.coverage` file appears in the folder where you run; it does not get into git (`.gitignore`). An HTML report, where every line is highlighted green, red or yellow (a partly taken branch), is `pytest --cov=news_hub --cov-report=html` → `htmlcov/index.html`.

## The rule { #rule }

!!! tip "The rule"
    For async SQLAlchemy turn on `concurrency = thread,greenlet`, otherwise the report is too low; count branches (`branch = true`). Every red line is the question "what should happen here?", and the answer is a test with an `assert`, not just an executed line. 100% is not the goal: the goal is that every uncovered line is a decision and not an accident.

## Summary { #summary }

1. **Coverage is the footprints of tests in the code:** coverage.py records executed lines through tracing, pytest-cov turns it on with the `--cov` flag.
2. **The "out of the box" report for async SQLAlchemy is too low:** lines in a greenlet are invisible. The cure is `concurrency = thread,greenlet`.
3. **Lines are not enough, you need branches:** you can have 100% of lines with half of the logic unchecked. `branch = true` shows the transitions that did not happen (`197->196`).
4. **A red line is a question, not a task.** A question about the validator branch found the third bug: `endswith("rbc.ua")` let `fakerbc.ua` through (SSRF). The fix is `is_rbc_host`.
5. **The real `get_db` has to be run too:** tests that go through a copy will not notice if the original breaks.

## Check yourself { #check }

1. What does `concurrency = thread,greenlet` change in the coverage report, and why does it concern async SQLAlchemy in particular?
2. A function has 100% line coverage. Does that mean all its branches are checked? Give an example from this chapter.
3. What does `197->196` in the `Missing` column mean?
4. Why is `endswith(".rbc.ua")` with a dot correct, and without the dot not?
5. Why test the real `get_db` if the API tests work?
6. Why is `parser.py:123` not covered, and should this be fixed?

??? success "Answers"

    1. coverage starts to see the lines executed in a greenlet, and that is where async SQLAlchemy works with the database. Without it the report is too low: on the tests of step 4 there are 70 uncovered lines instead of 54.
    2. No. `only_rbc` in the plain Python had 4 of 4 lines after two "tests", but the transition "the address passed, take the next one" never happened, and that is where the `fakerbc.ua` bug was hiding.
    3. A transition from line 197 to line 196 that never happened: the `if` on line 197 never went the way "the condition is false, back to the `for`".
    4. With a dot the domain boundary is checked: `auto.rbc.ua` ends with `.rbc.ua`, and `fakerbc.ua` does not. Without a dot `endswith` compares characters and lets through any domain that ends with the letters `rbc.ua`.
    5. The API tests replace `get_db` with a copy from `conftest.py`, so the original is never run. The copy can diverge from the original (for example, lose the `rollback`), and the tests will stay green.
    6. It is `if not isinstance(a, Tag): continue`, a check for mypy: `find_all("a", href=True)` returns only `Tag`, so on real data the branch is not taken. It does not need fixing: the line is uncovered on purpose, and the reason is known.

**Next:** [Python requirements.txt Minimum Versions: Test with uv](min_versions.md): what `requirements.txt` promises. Coverage is 99%, all 92 tests are green. But they are green on **your** versions of the libraries. And `requirements.txt` promises that the project works on older ones too. Has anyone checked that?

**Official documentation:** [coverage.py](https://coverage.readthedocs.io/en/latest/), line and branch coverage.
