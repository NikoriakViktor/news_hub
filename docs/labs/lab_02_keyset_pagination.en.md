---
title: "FastAPI Cursor Pagination with SQLAlchemy, No OFFSET"
description: "Why OFFSET is slow and loses records, and how to build cursor pagination in FastAPI and SQLAlchemy: WHERE id, next_after, route order and tests."
---

# FastAPI Cursor Pagination with SQLAlchemy, No OFFSET { #lab-02 }

**In short.** Instead of "skip 300,000 rows" the client says "give me the next ones after this `id`": `WHERE id > … ORDER BY id LIMIT …`. The database goes straight through the index, so a far page took 0.03 ms instead of 22 in a test. Besides, records are not lost or repeated when the table changes between requests.

| | |
|---|---|
| Starting point | [step 3](../tutorials/03_sqlalchemy_alembic/index.md) — `steps/03_sqlalchemy_alembic` |
| What it trains | a repository method with `WHERE … ORDER BY … LIMIT`, a response model, route order, `Query` checks, tests that walk through pages |
| Difficulty | ★★☆ |
| Estimated time | 2–3 hours |

## Story { #story }

Taras is building an endless feed for News Hub in the mobile app: a person scrolls down, and the app loads
the next 20 news items. He takes what already exists: `GET /api/news?skip=0&limit=20`, then `skip=20`, `skip=40`… On the test
database everything is fine.

A week later the complaints arrive. Some users see the same news item twice in a row. Others swear that a news item
about the key interest rate was on the site in the morning, but it was not in the feed. And the feed also "lags" when you scroll far down.
Taras changed nothing: only the data changed between requests.

In this lab you will find out why `skip` loses and repeats news, measure what a far page costs, and build
a feed with a cursor that does not care what happens to the table between requests.

## Goal { #goal }

**Problem.** `GET /api/news?skip=…&limit=…` from step 3 is offset pagination: `ORDER BY id OFFSET skip LIMIT limit`.
It has two problems, and both show up not in tests but with live data.

1. **Cost.** To return a page from the end, the database reads and throws away all the rows before it. A measurement on PostgreSQL 16, a table
   with 300,000 rows and the primary key `id`:

    ```text
    EXPLAIN (ANALYZE, COSTS OFF) SELECT id, title FROM demo_news ORDER BY id OFFSET 299950 LIMIT 50;
     Limit (actual time=21.773..21.778 rows=50 loops=1)
       ->  Index Scan using demo_news_pkey on demo_news (actual time=0.021..16.708 rows=300000 loops=1)
     Execution Time: 21.800 ms

    EXPLAIN (ANALYZE, COSTS OFF) SELECT id, title FROM demo_news WHERE id > 299950 ORDER BY id LIMIT 50;
     Limit (actual time=0.008..0.013 rows=50 loops=1)
       ->  Index Scan using demo_news_pkey on demo_news (actual time=0.007..0.010 rows=50 loops=1)
             Index Cond: (id > 299950)
     Execution Time: 0.031 ms
    ```

    The table for the measurement was created like this: `CREATE TABLE demo_news (id serial PRIMARY KEY, title text NOT NULL)`,
    `INSERT … SELECT 'Новина ' || i FROM generate_series(1, 300000) i` (`Новина` means "News item"), `VACUUM ANALYZE demo_news`.
    The first plan read `rows=300000` to show 50. The second went straight along the index to `id > 299950`.
    The cost of `OFFSET` grows with the page number, the cost of `WHERE id > …` does not.

2. **Stability.** The client has read page 1 (`skip=0`), and meanwhile two news items from it were deleted. Now
   `skip=5` counts off five rows from the **new** start of the table, and the client will never see two news items.
   In a feed with the newest first, adding rows does the opposite: a fresh news item moves the rest down by one row,
   and one of those already shown appears twice.

**Change.** A feed with a cursor (**keyset pagination**). The client does not say "skip N", it says "give me the next ones after
`id = X`", where `X` is the `id` of the last news item it has already shown. The server returns a page and the cursor
of the next one: `next_after`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph P1["request 1: after_id = 0, limit = 3"]
        direction LR
        P1a["WHERE id > 0<br>LIMIT 4"] --> P1b["id 1, 2, 3, 4<br>4 > 3: there is more"] --> P1c["items 1, 2, 3<br>next_after = 3"]
    end
    subgraph P2["request 2: after_id = 3"]
        direction LR
        P2a["WHERE id > 3<br>LIMIT 4"] --> P2b["id 4, 5, 7, 8<br>(6 deleted)"] --> P2c["items 4, 5, 7<br>next_after = 7"]
    end
    subgraph P3["request 3: after_id = 7"]
        direction LR
        P3a["WHERE id > 7<br>LIMIT 4"] --> P3b["id 8<br>1 ≤ 3: the end"] --> P3c["items 8<br>next_after = null"]
    end
    P1 --> P2 --> P3

    class P1a,P2a,P3a step
    class P1b,P2b,P3b decision
    class P1c,P2c warning
    class P3c success
```

**Result.** Every page is one query along the primary key index; deleting or adding between requests does not
shift the feed; the last page itself says that it is the last one (`next_after: null`), without an extra empty request.

**Rule.** For a feed and endless scrolling use a cursor on a unique ordered key, not `OFFSET`.
The price: you cannot jump straight to page 6001, and a news feed does not need that anyway.

## Where we start { #start }

```bash
cp -r steps/03_sqlalchemy_alembic lab_02 && cd lab_02
pip install -r requirements.txt
pytest -q
```

```text
32 passed in 0.44s
```

The code you will change:
[`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/repository.py)
(the `find` method, offset pagination) and
[`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py)
(the `/api/news…` endpoints).

## Requirements { #requirements }

1. **Repository.** The method `NewsRepository.feed(*, after_id: int = 0, limit: int = 50, lang: str = "")` —
   `WHERE id > :after_id ORDER BY id LIMIT :limit`, with an optional language filter. No `offset()`.
2. **Response model.** `FeedPage`: `items: list[NewsOut]`, `next_after: int | None`.
3. **Endpoint.** `GET /api/news/feed`:
    - `after_id: int` — `≥ 0`, default `0` (from the start);
    - `limit: int` — `1…100`, default `20`;
    - `lang: Literal["uk", "ru"] | None` — the same filter as in `GET /api/news`;
    - `next_after` — the `id` of the last news item on the page, if there are more news after it; `null` if the page is the last one.
      There must be no empty page "at the end": if there are exactly `2 × limit` news items, the second request already returns `null`.
4. **Route order.** `/api/news/feed` is declared **before** `/api/news/{news_id}` — otherwise `"feed"` goes into
   `news_id: int` and the client gets `422` about `news_id`.
5. The existing test `test_openapi_lists_endpoints` in `tests/test_api.py` lists all the API paths: add
   `"/api/news/feed"` to it. A new endpoint is a deliberate change of the contract, and the test must know about it.
6. `GET /api/news?skip=…` stays as it is — do not break existing clients.
7. `mypy --strict news_hub` — no errors.

## Acceptance criteria { #acceptance }

Put the file into `tests/test_feed.py` (the `client` fixture comes from the existing `tests/conftest.py`: SQLite in memory,
a separate database for every test).

```python title="tests/test_feed.py"
"""Lab 2: a feed with keyset pagination — GET /api/news/feed?after_id=&limit=."""
from typing import Any

import pytest
from fastapi.testclient import TestClient


def fill(client: TestClient) -> list[int]:
    """Put the rbc.ua snapshot into the database; return the ids of all news in ascending order."""
    assert client.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"] == 168
    return [news["id"] for news in client.get("/api/news", params={"limit": 1000}).json()]


def walk(client: TestClient, limit: int, **params: Any) -> tuple[list[int], int]:
    """Walk the feed from start to end; return the ids and the number of requests."""
    ids: list[int] = []
    after_id, requests = 0, 0
    while True:
        response = client.get("/api/news/feed", params={"after_id": after_id, "limit": limit, **params})
        assert response.status_code == 200, response.text
        page = response.json()
        requests += 1
        assert len(page["items"]) <= limit
        ids += [news["id"] for news in page["items"]]
        if page["next_after"] is None:
            return ids, requests
        assert page["next_after"] == page["items"][-1]["id"]       # the cursor is the id of the last news item on the page
        assert page["next_after"] > after_id, "курсор не рухається — стрічка зациклилась"
        after_id = page["next_after"]


def test_empty_feed(client: TestClient) -> None:
    assert client.get("/api/news/feed").json() == {"items": [], "next_after": None}


@pytest.mark.parametrize("limit", [1, 7, 50])
def test_walk_returns_every_news_once(client: TestClient, limit: int) -> None:
    all_ids = fill(client)
    ids, _ = walk(client, limit)
    assert len(ids) == len(set(ids)), "є повтори"
    assert ids == all_ids


def test_no_empty_page_at_the_end(client: TestClient) -> None:
    fill(client)                                    # 168 = 21 × 8
    ids, requests = walk(client, 8)
    assert (len(ids), requests) == (168, 21)       # the 21st page already says next_after = null


def test_items_have_news_fields(client: TestClient) -> None:
    fill(client)
    first = client.get("/api/news/feed", params={"limit": 1}).json()["items"][0]
    assert first == client.get(f"/api/news/{first['id']}").json()


def test_deleting_between_pages_does_not_shift_feed(client: TestClient) -> None:
    all_ids = fill(client)
    page1 = client.get("/api/news/feed", params={"limit": 5}).json()
    assert [n["id"] for n in page1["items"]] == all_ids[:5]
    # while the client reads the first page, two of its news items are deleted
    for news_id in all_ids[:2]:
        assert client.delete(f"/api/news/{news_id}").status_code == 204
    page2 = client.get("/api/news/feed", params={"after_id": page1["next_after"], "limit": 5}).json()
    assert [n["id"] for n in page2["items"]] == all_ids[5:10]     # not a single news item is skipped

    # the same scenario with skip/limit would skip two news items:
    offset_page2 = client.get("/api/news", params={"skip": 5, "limit": 5}).json()
    assert [n["id"] for n in offset_page2] == all_ids[7:12]


def test_lang_filter_is_kept_across_pages(client: TestClient) -> None:
    fill(client)
    ru_total = client.get("/api/news/stats").json()["lang"]["ru"]
    ids, _ = walk(client, 2, lang="ru")
    assert len(ids) == ru_total
    assert {client.get(f"/api/news/{i}").json()["lang"] for i in ids} == {"ru"}


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"after_id": -1}, {"lang": "en"}])
def test_bad_params_are_422(client: TestClient, params: dict[str, Any]) -> None:
    response = client.get("/api/news/feed", params=params)
    assert response.status_code == 422
    # the error is in this parameter, not in news_id: the /feed route is declared before /{news_id}
    assert [error["loc"] for error in response.json()["detail"]] == [["query", *params]]


def test_feed_is_in_openapi(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert "/api/news/feed" in paths
```

The last `assert` in `test_deleting_between_pages_does_not_shift_feed` checks not your code but the old pagination:
it records in a test the very problem that this lab exists for.

**Before the change** all 13 tests are red. Even the `422` ones are not "accidentally green": right now `/api/news/feed` goes into
`/api/news/{news_id}`, and the error there is about `news_id`, not about `limit`:

```text
$ pytest -q tests/test_feed.py
FAILED tests/test_feed.py::test_empty_feed - AssertionError: assert {'detail'...
FAILED tests/test_feed.py::test_walk_returns_every_news_once[1] - AssertionEr...
FAILED tests/test_feed.py::test_walk_returns_every_news_once[7] - AssertionEr...
FAILED tests/test_feed.py::test_walk_returns_every_news_once[50] - AssertionE...
FAILED tests/test_feed.py::test_no_empty_page_at_the_end - AssertionError: {"...
FAILED tests/test_feed.py::test_items_have_news_fields - KeyError: 'items'
FAILED tests/test_feed.py::test_deleting_between_pages_does_not_shift_feed - ...
FAILED tests/test_feed.py::test_lang_filter_is_kept_across_pages - AssertionE...
FAILED tests/test_feed.py::test_bad_params_are_422[params0] - AssertionError:...
FAILED tests/test_feed.py::test_bad_params_are_422[params1] - AssertionError:...
FAILED tests/test_feed.py::test_bad_params_are_422[params2] - AssertionError:...
FAILED tests/test_feed.py::test_bad_params_are_422[params3] - AssertionError:...
FAILED tests/test_feed.py::test_feed_is_in_openapi - assert '/api/news/feed' ...
13 failed in 0.46s
```

**After** — the whole set of the step together with the new tests, and the types:

```text
$ pytest -q
45 passed in 1.81s
$ mypy --strict news_hub
Success: no issues found in 9 source files
```

The same tests on PostgreSQL 16 (`docker compose up -d db` from step 3 or your own container; here it is a
`postgres:16-alpine` container on port 5589):

```text
$ TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5589/news_hub_test pytest -q
45 passed in 4.48s
```

**The lab is done when:**

- [ ] `tests/test_feed.py` is in the project unchanged and green; only one line in `test_openapi_lists_endpoints` is changed;
- [ ] all 45 tests are green on SQLite, and if you have Docker, on PostgreSQL too;
- [ ] `mypy --strict news_hub` is clean;
- [ ] you can explain, without the test, why `OFFSET` loses news after a deletion and a cursor does not.

## Think before you write code { #think }

??? question "Think: the client has shown news 1–5 (`skip=0&limit=5`). While it was reading, two of them were deleted. What will `skip=5` return?"
    `OFFSET 5` counts five rows from the **current** start of the table. News 1 and 2 are gone, so the first five
    rows are now 3, 4, 5, 6, 7, and page 2 starts with the eighth. The client will never see news 6 and 7. This is exactly what
    the last `assert` in `test_deleting_between_pages_does_not_shift_feed` records: the old pagination returns
    `all_ids[7:12]`, and this `assert` is green both before and after the change.

    A cursor asks differently: "give me the news with `id > 5`". Deleting 1 and 2 does not change this condition, and the second page is exactly
    `all_ids[5:10]`.

??? question "Think: why is `OFFSET 299950` slow if there is an index on `id`?"
    An index can quickly find a row by its **value** (`id > 299950`), but not by its **number** in a sorted list.
    To skip 299,950 rows, the database has to walk through them one by one. You can see it in the plan in the [Goal](#goal) section:
    `Index Scan … rows=300000` against `rows=50` for `WHERE id > 299950`, 21.8 ms against 0.03 ms.

??? question "Think: what happens if you declare `/api/news/feed` after `/api/news/{news_id}`?"
    FastAPI checks routes in the order they are declared. The template `/api/news/{news_id}` also matches
    `/api/news/feed`, so the request goes to `get_news`, and `"feed"` tries to become `news_id: int`. This is how step 3 answers
    without your endpoint (a real request in a copy of the step):

    ```text
    422 {'detail': [{'type': 'int_parsing', 'loc': ['path', 'news_id'], 'msg': 'Input should be a valid integer, unable to parse string as an integer', 'input': 'feed'}]}
    ```

    The error is about `news_id`, although the client never asked about it. That is why `test_bad_params_are_422` checks not only the code `422`,
    but also that the error is in `limit`, `after_id` or `lang`.

??? question "Think: why is the cursor `id`, and not the collection time `scraped_at`?"
    A cursor must point to a place in the feed unambiguously. `id` is unique and grows. Several news items of one collection can
    have the same `scraped_at`, and then `WHERE scraped_at > :t` will skip those of them that stayed beyond the page boundary.
    If the feed has to be ordered by time, the cursor becomes the pair `(scraped_at, id)`: the last exercise in
    ["Check it yourself"](#self-check) is about that.

## Hints { #hints }

??? tip "How to know that the page is the last one without an extra request"
    Ask the database for **one** row more than `limit`. If `limit + 1` rows came back, the next page exists: return
    the first `limit`, and `next_after` is the `id` of the last of them. If `≤ limit` came back, this is the end, `next_after = None`.
    The variant "`next_after` = id of the last one if `len(items) == limit`" also works, but with `168 = 21 × 8` it gives
    a 22nd empty request, and `test_no_empty_page_at_the_end` will not let it through.

??? tip "The endpoint returns a model, not rows"
    `response_model=FeedPage` and `FeedPage(items=[NewsOut.model_validate(row) for row in page], ...)`:
    `NewsOut` already has `from_attributes=True`, so it is built from a `NewsRow`.

??? tip "Why `>` and not `>=`"
    `after_id` is the id of a news item that the client **has already shown**. With `>=` every page starts with a repeat, and with
    `limit=1` the client is stuck on one news item forever. `walk` in the tests catches this with the message
    «курсор не рухається» ("the cursor is not moving").

## Approach to the solution { #solution }

??? success "Approach to the solution"
    The repository: the same `select` as in `find`, but with a condition on the key instead of `offset`:

    ```python title="news_hub/repository.py"
    async def feed(self, *, after_id: int = 0, limit: int = 50, lang: str = "") -> list[NewsRow]:
        """Keyset pagination: WHERE id > :after_id ORDER BY id LIMIT :limit — no OFFSET.

        The database goes straight along the primary key index to after_id instead of reading and throwing away skip rows.
        """
        stmt = select(NewsRow).where(NewsRow.id > after_id).order_by(NewsRow.id).limit(limit)
        if lang:
            stmt = stmt.where(NewsRow.lang == lang)
        return list((await self._session.scalars(stmt)).all())
    ```

    The model and the endpoint are in `api.py`; the endpoint sits next to `/api/news/search`, that is, before `/api/news/{news_id}`:

    ```python title="news_hub/api.py"
    class FeedPage(BaseModel):
        """A page of the feed: the news and the cursor of the next page (null means this is the last one)."""
        items: list[NewsOut]
        next_after: int | None


    @app.get("/api/news/feed", response_model=FeedPage, tags=["news"], summary="Стрічка з курсором")
    async def news_feed(
        repo: RepoDep,
        after_id: Annotated[int, Query(ge=0, description="id останньої новини попередньої сторінки")] = 0,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        lang: Annotated[Literal["uk", "ru"] | None, Query()] = None,
    ) -> FeedPage:
        """Declared BEFORE `/api/news/{news_id}`. We take limit + 1 rows: the extra one means "there is another page"."""
        rows = await repo.feed(after_id=after_id, limit=limit + 1, lang=lang or "")
        page = rows[:limit]
        next_after = page[-1].id if len(rows) > limit else None
        return FeedPage(items=[NewsOut.model_validate(row) for row in page], next_after=next_after)
    ```

    And one change in an existing test:

    ```diff title="tests/test_api.py"
         assert set(paths) == {"/health", "/api/news", "/api/news/count", "/api/news/stats", "/api/scrape",
    -                          "/api/news/{news_id}", "/api/news/search"}
    +                          "/api/news/{news_id}", "/api/news/search", "/api/news/feed"}
    ```

    No migration is needed: `id` is the primary key, and there is already an index on it.

## Check it yourself { #self-check }

- [ ] Replace `>` with `>=` in `feed` and run `pytest -q tests/test_feed.py`: 6 tests should fail, among them
      `test_walk_returns_every_news_once[1]` with «курсор не рухається» (`6 failed, 7 passed`). Put `>` back.
- [ ] Look at the SQL of `GET /api/news/feed?after_id=100&limit=5` on PostgreSQL (`echo=True` in `make_engine`):
      `WHERE news.id > … ORDER BY news.id LIMIT …`, without `OFFSET`. On SQLite the text will contain `LIMIT ? OFFSET ?`:
      it is the SQLite dialect that always adds `OFFSET` to `LIMIT` (with the value `0`), not your code. Then run
      `EXPLAIN ANALYZE` of this query in `psql` and compare it with the `OFFSET` plan from the [Goal](#goal) section.
- [ ] Move the endpoint **after** `/api/news/{news_id}` — which tests fail, and with what error in `detail`?
- [ ] Open `/docs`: does the description of `after_id` show where the client takes its value from?
- [ ] Harder: a feed "from new to old" (`ORDER BY id DESC`, `WHERE id < :before_id`). And if you sort
      by `scraped_at`, the cursor becomes the pair `(scraped_at, id)`: `WHERE (scraped_at, id) < (:t, :id)` — `scraped_at` is not
      unique, and a cursor has to be. Which index is needed then?
- [ ] You can explain why `OFFSET` skips news on deletion and a cursor does not, without looking at the test.

**Official documentation:** [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/) — `Annotated` and the `Query` rules; [PostgreSQL: LIMIT and OFFSET](https://www.postgresql.org/docs/current/queries-limit.html) — the cost of a large `OFFSET`.
