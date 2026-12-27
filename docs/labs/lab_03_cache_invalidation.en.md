---
title: "Redis Search Cache: Invalidate Only When Data Changed"
description: "How to cache search in FastAPI with Redis and not reset the cache for nothing: key normalisation, a flag in request.state, a background job and tests."
---

# Redis Search Cache: Invalidate Only When Data Changed { #lab-03 }

**In short.** Reset the cache when the data really changed, not after every write request. An endpoint that changed nothing says so through `request.state`, and the middleware leaves the cache alone. Cache search by the text in lower case so that the same queries get into one key.

| | |
|---|---|
| Starting point | [step 4](../tutorials/04_middleware_redis/index.md) — `steps/04_middleware_redis` |
| What it trains | cache-aside for a new endpoint, key normalization, the endpoint → middleware link through `request.state`, invalidation in a background task, cache tests through the version in Redis |
| Difficulty | ★★☆ |
| Estimated time | 2–3 hours |

## Story { #story }

Every fifteen minutes Dmytro presses "Collect news", just "in case". Almost
always the collection ends with one line: `нових: 0` ("new: 0"). And in the database monitoring he sees something strange: as soon as somebody presses the button,
the statistics and the feed for **all** readers are computed in the database again, although not a single row of data has changed.

Meanwhile the most expensive query, the `LIKE '%…%'` search, is not cached at all. Everyone who searches for «Зеленськ» ("Zelensk", the start of the surname Zelensky) makes the database
go through all the titles, even if somebody searched for the same thing a second ago.

In this lab you will teach the cache to tell "a write request arrived" from "the data really changed", and you will cache the search so
that «Зеленськ» and «ЗЕЛЕНСЬК» land in one key.

## Goal { #goal }

**Problem.** In step 4 the cache is reset by a **version**: any successful write to the news does `INCR news:version`,
and all cache keys become useless ([Invalidation: the cache version](../tutorials/04_middleware_redis/cache.md#invalidation)).
The rule is simple and safe, but it does not ask whether the write **really changed anything**. A check on a copy of step 4
(SQLite in memory + fakeredis, as in the step's tests):

```text
scrape 1: 168 version 1                    ← зібрали 168 новин — кеш скинуто, правильно
scrape 2: 0 version 2                      ← той самий знімок, нових 0 — кеш однаково скинуто
stats after GET: HIT
stats after 3rd scrape (0 saved): MISS     ← нічого не змінилось, а статистику рахуємо заново
search X-Cache: None 11                    ← пошук не кешується взагалі
delete on empty: {'deleted': 0} version 4 -> 5
job: 168 version 6
job: 0 version 7                           ← фоновий збір без нових новин — теж скидає
```

This output comes from a temporary test in a copy of step 4: it makes these requests one by one and prints `news:version` from Redis.

The notes in the output say: line 1, 168 news items collected and the cache was reset, which is correct; line 2, the same snapshot, 0 new, and the cache was reset anyway; the third collection changed nothing, yet the statistics are computed again; search is not cached at all; the last line is a background collection with no new news, which resets the cache too.

A scheduled collection (or the "Collect" button pressed every minute) mostly finds nothing new. Each such
collection zeroes the cache for **all** readers: the next feed and statistics requests go to the database. A cache that is reset
more often than it manages to help is only an extra request to Redis.

The second half of the problem is search. In step 4 `/api/news/search` was deliberately not cached: an arbitrary `q` means as many keys
as there are queries ([What to cache and what not](../tutorials/04_middleware_redis/cache.md#what-to-cache)). Now the feed is
stable, and search is the most expensive query (`LIKE '%…%'` without an index). Reconsider that decision: the keys live only for `TTL`
seconds, so there are no more of them in Redis than there are different searches in 60 seconds; and a normalized key (`q.lower()`) makes
«Зеленськ», «зеленськ» and «ЗЕЛЕНСЬК» one key, since the search does not distinguish case anyway.

**Change.**

1. `GET /api/news/search` — cache-aside with the key `("search", {"q": q.lower(), "limit": limit})` and the `X-Cache` header.
2. An endpoint that knows it changed nothing tells the middleware: `request.state.news_changed = False`.
   `invalidate_cache` skips `INCR` if the flag is `False`. An endpoint that said nothing still
   resets the cache, which is the safe default.
3. The background collection `run_scrape_job` resets the cache only when `saved > 0`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. the POST /api/scrape endpoint"]
        direction LR
        A1["add_many → saved = 0"] --> A2["request.state<br>news_changed = False"]
    end
    subgraph S2["2. get_db"]
        direction LR
        B1["COMMIT"]
    end
    subgraph S3["3. invalidate_cache"]
        direction LR
        C1{"a write, status < 400<br>and news_changed?"}
        C1 -->|yes| C2["INCR news:version"]
        C1 -->|no| C3["same version:<br>the cache is alive"]
    end
    S1 --> S2 --> S3

    class A1,B1 step
    class A2 warning
    class C1 decision
    class C2 step
    class C3 success
```

**Result.** A collection without new news, `DELETE /api/news` on an empty table, and a background collection without new news do not
touch the cache version — the next `GET` gives `HIT`. A real write resets the cache as before. A repeated search does not go to
the database.

**Rule.** Invalidate when the **data** has changed, not when a request with a write method has arrived. Only the endpoint knows
"whether it changed", and only the middleware has the moment "after COMMIT": pass the first to the second through `request.state`, and
keep "changed" as the safe default.

## Where we start { #start }

```bash
cp -r steps/04_middleware_redis lab_03 && cd lab_03
pip install -r requirements.txt
pytest -q
```

```text
47 passed in 1.16s
```

The tests of step 4 need neither PostgreSQL nor Redis: SQLite in memory and fakeredis
([`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/conftest.py)).
The code you will change:
[`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py),
[`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py)
(`invalidate_cache`),
[`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/jobs.py)
(`run_scrape_job`).

## Requirements { #requirements }

1. **Search cache.** `GET /api/news/search` returns `X-Cache: MISS`, and the same request repeated returns `X-Cache: HIT`
   with the same body. The key:
    - does not depend on the case of `q` (`"Зеленськ"` and `"ЗЕЛЕНСЬК"` are one key);
    - depends on `limit` (`limit=5` and `limit=6` are different keys);
    - contains the cache version — a new write to the news makes the search `MISS` again, and the result already has the new item.
2. The checks on `q` (2–60 characters) stay: `?q=а` → `422`. Errors are not cached.
3. **`POST /api/scrape`** that saved 0 news items does not change `news:version`.
4. **`DELETE /api/news`** that deleted 0 news items does not change `news:version`.
5. A **background collection** (`POST /api/scrape/jobs`) that saved 0 news items does not change `news:version`.
6. Everything that changes data resets the cache as before: a collection with new news, `POST`, `PATCH`, `DELETE` of one news item.
   The existing tests of the step are green without changes.
7. Invalidation stays **after COMMIT**: do not move `INCR` into the endpoint.
8. `mypy --strict news_hub` — no errors.

## Acceptance criteria { #acceptance }

Put the file into `tests/test_cache_lab.py`. The tests look at two things: the `X-Cache` header (what the client saw) and
the `news:version` key in Redis itself (whether there was a reset).

```python title="tests/test_cache_lab.py"
"""Lab 3: a search cache and invalidation only when the data has really changed."""
from fastapi.testclient import TestClient

from news_hub.api import app

NEW = {"title": "Зеленський провів нараду з енергетиками", "url": "https://www.rbc.ua/ukr/news/lab-3.html"}


def version(client: TestClient) -> str | None:
    """The current cache version: every INCR makes all cache keys useless."""
    value: str | None = client.portal.call(app.state.redis.get, "news:version")
    return value


def fill(client: TestClient) -> None:
    assert client.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"] == 168


# --- 1. The search cache ------------------------------------------------------

def test_search_miss_then_hit(client: TestClient) -> None:
    fill(client)
    first = client.get("/api/news/search", params={"q": "зеленськ"})
    second = client.get("/api/news/search", params={"q": "зеленськ"})
    assert (first.headers.get("X-Cache"), second.headers.get("X-Cache")) == ("MISS", "HIT")
    assert first.json() == second.json() and len(first.json()) == 11


def test_search_key_ignores_case(client: TestClient) -> None:
    fill(client)
    client.get("/api/news/search", params={"q": "Зеленськ"})
    again = client.get("/api/news/search", params={"q": "ЗЕЛЕНСЬК"})
    assert again.headers["X-Cache"] == "HIT"                 # a case-insensitive search → one key


def test_search_other_limit_is_other_key(client: TestClient) -> None:
    fill(client)
    client.get("/api/news/search", params={"q": "зеленськ", "limit": 5})
    other = client.get("/api/news/search", params={"q": "зеленськ", "limit": 6})
    assert (other.headers["X-Cache"], len(other.json())) == ("MISS", 6)


def test_new_news_appears_in_cached_search(client: TestClient) -> None:
    fill(client)
    client.get("/api/news/search", params={"q": "зеленськ", "limit": 100})
    assert client.post("/api/news", json=NEW).status_code == 201
    after = client.get("/api/news/search", params={"q": "зеленськ", "limit": 100})
    assert (after.headers["X-Cache"], len(after.json())) == ("MISS", 12)


def test_search_validation_still_422(client: TestClient) -> None:
    assert client.get("/api/news/search", params={"q": "а"}).status_code == 422


# --- 2. Invalidation only after a real change --------------------------------

def test_scrape_without_new_news_keeps_cache(client: TestClient) -> None:
    fill(client)
    before = version(client)
    client.get("/api/news/stats")
    assert client.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"] == 0
    assert version(client) == before
    assert client.get("/api/news/stats").headers["X-Cache"] == "HIT"


def test_scrape_with_new_news_still_invalidates(client: TestClient) -> None:
    client.get("/api/news/stats")
    before = version(client)
    fill(client)
    assert version(client) != before
    stats = client.get("/api/news/stats")
    assert (stats.headers["X-Cache"], stats.json()["total"]) == ("MISS", 168)


def test_delete_all_on_empty_table_keeps_cache(client: TestClient) -> None:
    client.get("/api/news/stats")
    before = version(client)
    assert client.delete("/api/news").json() == {"deleted": 0}
    assert version(client) == before
    assert client.get("/api/news/stats").headers["X-Cache"] == "HIT"


def test_delete_all_with_news_invalidates(client: TestClient) -> None:
    fill(client)
    client.get("/api/news/stats")
    assert client.delete("/api/news").json() == {"deleted": 168}
    assert client.get("/api/news/stats").json()["total"] == 0


def test_background_job_without_new_news_keeps_cache(client: TestClient) -> None:
    fill(client)
    client.get("/api/news/stats")
    before = version(client)
    job_id = client.post("/api/scrape/jobs", json={"source": "snapshot"}).json()["job_id"]
    assert client.get(f"/api/scrape/jobs/{job_id}").json()["news_saved"] == 0
    assert version(client) == before
    assert client.get("/api/news/stats").headers["X-Cache"] == "HIT"
```

Three tests — `test_search_validation_still_422`, `test_scrape_with_new_news_still_invalidates`,
`test_delete_all_with_news_invalidates` — are green already before the change. This is on purpose: they make sure that "fewer resets" does not
turn into "a stale cache".

**Before the change:**

```text
$ pytest -q tests/test_cache_lab.py
FAILED tests/test_cache_lab.py::test_search_miss_then_hit - AssertionError: a...
FAILED tests/test_cache_lab.py::test_search_key_ignores_case - KeyError: 'X-C...
FAILED tests/test_cache_lab.py::test_search_other_limit_is_other_key - KeyErr...
FAILED tests/test_cache_lab.py::test_new_news_appears_in_cached_search - KeyE...
FAILED tests/test_cache_lab.py::test_scrape_without_new_news_keeps_cache - As...
FAILED tests/test_cache_lab.py::test_delete_all_on_empty_table_keeps_cache - ...
FAILED tests/test_cache_lab.py::test_background_job_without_new_news_keeps_cache
7 failed, 3 passed in 0.48s
```

**After** — the whole set of the step together with the new tests, and the types:

```text
$ pytest -q
57 passed in 2.22s
$ mypy --strict news_hub
Success: no issues found in 12 source files
```

The same tests on real PostgreSQL 16 and Redis 7 (the `postgres:16-alpine` and `redis:7-alpine` containers):

```text
$ TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5589/news_hub_test \
  TEST_REDIS_URL=redis://localhost:6393/15 pytest -q
57 passed in 6.73s
```

**The lab is done when:**

- [ ] `tests/test_cache_lab.py` is in the project unchanged, and all 57 tests are green; no old test is changed;
- [ ] `INCR news:version` is still done only by the middleware (after COMMIT) and by `run_scrape_job` (after its own COMMIT);
- [ ] `mypy --strict news_hub` is clean;
- [ ] you can explain why the flag means "changed" by default.

## Think before you write code { #think }

??? question "Think: Dmytro pressed "Collect" a second time, 0 new news. Why was the cache reset anyway?"
    The `invalidate_cache` middleware sees only the **request**: the `POST` method, the `/api/scrape` path, the status `200`. It does not know
    how many news items the endpoint saved. That is why in the run from the [Goal](#goal) section `scrape 2: 0` still gives
    `version 2`. Only the endpoint knows "whether the data changed", and only the middleware has the moment "after COMMIT". The lab is
    about how to join these two pieces of knowledge.

??? question "Think: why not simply do `INCR` in the endpoint when `saved > 0`?"
    The endpoint runs **before** COMMIT: the session is committed and closed by `get_db` only after it. Between `INCR` and COMMIT a parallel
    `GET /api/news/stats` has time to read the old data and put it into the cache under the **new** version. After that
    nothing will reset the stale statistics until the `TTL` ends. That is why the endpoint only **says** whether it changed the data
    (`request.state.news_changed`), and `INCR` stays in the middleware, after COMMIT. The details are in
    [step 4](../tutorials/04_middleware_redis/cache.md#commit).

??? question "Think: an endpoint forgot to set the flag. What is safer to assume: "changed" or "not changed"?"
    Check it yourself: in the solution, replace `getattr(request.state, "news_changed", True)` with `False`. In a run of the step's copy
    two tests fail:

    ```text
    FAILED tests/test_cache_lab.py::test_new_news_appears_in_cached_search - Asse...
    FAILED tests/test_redis.py::test_write_invalidates_cache - AssertionError: as...
    2 failed, 55 passed in 2.18s
    ```

    `POST /api/news` does not set the flag, so with `False` as the default a new news item does not appear in the cached
    search and statistics. An extra reset costs one database query, a missed one costs stale data for all readers.
    That is why the default is "changed".

??? question "Think: are «Зеленськ» and «ЗЕЛЕНСЬК» one cache key or two?"
    The database search does not distinguish case, so their results are the same. If you build the key from `q` as it is, you get two keys
    with the same content, and the second request goes to the database again. A key with `q.lower()` makes them one key: this is exactly what
    `test_search_key_ignores_case` checks. But `limit` is needed in the key: `limit=5` and `limit=6` are different answers.

## Hints { #hints }

??? tip "Search uses the same template as `list_news`"
    `cache.key(...)` → `cache.get(key)` → `HIT` or the repository → `NEWS_LIST.dump_json(...)` → `cache.set` →
    `cached_json(payload, "MISS")`. The endpoint now returns a `Response`, so keep `response_model=list[NewsOut]`
    in the decorator, otherwise `/docs` will lose the response schema.

??? tip "Why `q.lower()` and not `q.casefold()`"
    The key must be the same exactly when the result is the same. The database search is `lower(title) LIKE lower(…)`
    (in the SQLite of step 3 `lower()` is replaced with the Python version `str.lower`). `casefold()` turns `"ß"` into `"ss"`,
    and two requests with different results would get one key.

??? tip "How an endpoint passes something to the middleware"
    `request.state` is a dictionary from the request's `scope`, shared by the middleware and the endpoint. Add a parameter
    of type `Request` to the endpoint (in `scrape` the name `request` is already taken by the `ScrapeRequest` body, so name it differently, for example
    `http: Request`). In the middleware: `getattr(request.state, "news_changed", True)`.

??? tip "The background task does not go through the middleware"
    `POST /api/scrape/jobs` answers `202` before the collection even starts, and the middleware does not reset the cache for the path `/api/scrape/jobs` at all.
    After a background collection the cache is reset by `run_scrape_job` itself, after its own COMMIT. That is where the `saved > 0` condition belongs.

## Approach to the solution { #solution }

??? success "Approach to the solution"
    **Search with a cache** (`news_hub/api.py`):

    ```python
    @app.get("/api/news/search", response_model=list[NewsOut], tags=["news"], summary="Пошук у заголовках",
             description=SEARCH_NEWS_DOC)
    async def search_news(
        repo: RepoDep,
        cache: CacheDep,
        q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
        limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
    ) -> Response:
        """Declared BEFORE `/api/news/{news_id}`: otherwise "search" would go into news_id and get 422.

        The key is built from q.lower(): the search ignores case, so «Зеленськ» and «ЗЕЛЕНСЬК» give the same result.
        """
        key = await cache.key("search", {"q": q.lower(), "limit": limit})
        if (cached := await cache.get(key)) is not None:
            return cached_json(cached, "HIT")
        rows = await repo.search(q, limit)
        payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
        await cache.set(key, payload)
        return cached_json(payload, "MISS")
    ```

    In the `/docs` description (`SEARCH_NEWS_DOC`) the last line «Відповідь не кешується» ("The response is not cached") is now untrue: replace it,
    for example, with «Відповідь кешується (`X-Cache`), ключ не залежить від регістру `q`» ("The response is cached (`X-Cache`), the key does not depend on the case of `q`").

    **The endpoints say whether they changed the data** (`news_hub/api.py`, add `Request` to `from fastapi import …`):

    ```python
    async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep, http: Request) -> ScrapeReport:
        ...
        saved = await repo.add_many(valid)
        http.state.news_changed = saved > 0          # nothing new — do not reset the cache (invalidate_cache)
        ...

    async def delete_all_news(repo: RepoDep, http: Request) -> dict[str, int]:
        deleted = await repo.clear()
        http.state.news_changed = deleted > 0
        return {"deleted": deleted}
    ```

    **The middleware reads the flag** (`news_hub/middleware.py`):

    ```python
    response = await call_next(request)
    path = request.url.path
    changed = getattr(request.state, "news_changed", True)     # the endpoint did not say — assume it changed
    if (request.method in WRITE_METHODS and response.status_code < 400 and changed
            and (path.startswith("/api/news") or path == "/api/scrape")):
        await NewsCache(get_redis(request)).invalidate()
    return response
    ```

    **The background collection** (`news_hub/jobs.py`, `run_scrape_job`):

    ```python
    async with session_factory() as session:          # its own session: the request session is already closed
        saved = await NewsRepository(session).add_many(valid)
        await session.commit()
    if saved:
        await NewsCache(redis).invalidate()            # after COMMIT and only if there are new news items
    ```

    Why not "invalidate in the endpoint when `saved > 0`": `get_db` commits only **after** the endpoint, and
    a parallel `GET` would have time to cache the old data under the new version; see the analysis in
    [step 4](../tutorials/04_middleware_redis/cache.md#commit). The flag carries only the **decision**, and `INCR` itself
    stays after COMMIT.

## Check it yourself { #self-check }

- [ ] Remove `and changed` from the condition in `invalidate_cache`: exactly
      `test_scrape_without_new_news_keeps_cache` and `test_delete_all_on_empty_table_keeps_cache` should fail, and the background collection one
      should not (`2 failed, 55 passed`). Why?
- [ ] Repeat the experiment from ["Think"](#think): `getattr(..., False)`. Find in the step's code all the write endpoints that do not
      set the flag. What would happen to them?
- [ ] Start the server with `REDIS_URL=redis://…`, make several searches and look at `redis-cli --scan --pattern 'news:*:search:*'`
      and the `TTL` of one key. How many search keys can be in Redis at the same time?
- [ ] `PATCH /api/news/{id}` with the same values that are already there also resets the cache. Is it worth fixing? What does
      the "did it change" check cost, and what does an extra reset cost?
- [ ] Harder: **cache stampede**. After `INCR` all parallel readers get `MISS` at the same time and go to the database.
      How would `SET key … NX EX 5` ("the first one computes", the others wait a little or get the stale version) reduce
      the load? How would you test it?
- [ ] You can explain why the endpoint sets the flag and the middleware does `INCR`, and what breaks if you
      swap them.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request; [Redis: EXPIRE](https://redis.io/docs/latest/commands/expire/) — the lifetime of a key.
