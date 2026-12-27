---
title: "Redis Practice Exercises: a Cache and a Sliding Window"
description: "FastAPI and Redis practice: checks on fakeredis and a real Redis, common errors, caching one news item, your own sliding window and a background bug hunt."
---

# Redis Practice Exercises: a Cache and a Sliding Window

**In short.** To practise Redis, run the tests on `fakeredis` and a real server, study the cache of one news item, and then write a sliding window for the rate limit yourself. In the last exercise you explain why a background task "saved" news that is not in the database.

> **What you will take away from this section.** You will check that the step works both with `fakeredis` and with a real Redis, repeat the experiment from the [step overview](index.md#problem) and see how many trips to the database the cache saved. You will go through a checklist and a table of typical mistakes, study a cache for a news card as a worked example and write a sliding window for the rate limit yourself. And in the "Find the bug" exercise you first explain yourself why a background task "saved" news that is not in the database, and only then read the analysis.

## Check that the step works { #check }

Let's start with the simplest thing: does everything collected in the step really work. By default the tests run on SQLite in memory and `fakeredis`, a Redis that lives in the memory of the test process. They do not need a Redis server.

From the folder `steps/04_middleware_redis`:

```text
$ pytest -q -p no:cacheprovider
...............................................                          [100%]
47 passed in 1.29s
$ mypy --strict news_hub
Success: no issues found in 12 source files
```

The time depends on the machine: a repeated run gave `47 passed in 1.16s`.

Compared with step 3 (32 tests), 15 tests were added in `tests/test_redis.py`:

| Test | What it checks |
|---|---|
| `test_cache_miss_then_hit` | `MISS`, then `HIT` with the same JSON; other parameters give `MISS` |
| `test_write_invalidates_cache` | after `POST /api/news` the statistics are a `MISS` and `total == 169` |
| `test_failed_write_keeps_cache` | a `409` does not drop the cache, next comes a `HIT` |
| `test_request_id_and_timing_headers` | your own `X-Request-ID` comes back, without one an 8-character one is generated; `X-Process-Time` ends with `ms` |
| `test_rate_limit_429_with_retry_after` | 5 × `200`, then `429`; `0 < Retry-After <= 60`; `GET` is not limited |
| `test_rate_limit_key_without_ttl_heals` | a limit key without a TTL gets a TTL (with the old logic "`EXPIRE` when `count == 1`" the test fails) |
| `test_background_job_done` | `202` + `queued`, then `done`, 168 found and saved |
| `test_background_job_failure_is_recorded` | the scraper fails → `failed` with the text of the error |
| `test_job_invalidates_cache_and_unknown_job_404` | after a background collection the statistics are not outdated; an unknown task gives `404` |
| `test_redis_down_feed_comes_from_db` | Redis unavailable: collection `200`, feed `200` from the database (`X-Cache: MISS`), a warning in the log |
| `test_redis_down_write_succeeds` | Redis unavailable: `POST /api/news` → `201`, the row is in the database |
| `test_redis_down_rate_limit_fails_open` | Redis unavailable: collections go through without a limit and without `X-RateLimit-*` |
| `test_cache_works_again_when_redis_is_back` | Redis is back: `MISS` → `HIT` again |
| `test_news_cache_each_call_degrades_to_miss` | every method of `NewsCache` without Redis is a miss, not an exception |
| `test_unhandled_error_is_500_with_request_id` | an uncaught exception → `500` with `X-Request-ID` |

Every test checks one promise of the step. The first three are about the cache: it works, it is dropped after a successful write and it is **not** dropped after a failed one. The fourth is the middleware from the [first section](middleware.md). The next two are the rate limit. Three more are the background collection, including its errors. The last six are about what happens when Redis is unavailable (the cache and the limit are skipped, the database serves the request), and that even a `500` has `X-Request-ID`.

Redis in the tests is `fakeredis`. On a real Redis 7 (`TEST_REDIS_URL=redis://localhost:6379/15 pytest`) it is also `47 passed`.

??? question "Think: why run the same tests on a real Redis too, if they already pass on `fakeredis`?"
    `fakeredis` is an imitation. It is very much like Redis, but other people wrote it, and in the details it may behave differently. For example, it may not support all the parameters of the commands. Tests on a real server check that the code works with the Redis that will stand in the working environment. A repeated run on Redis 7 in Docker: `47 passed in 1.26s`.

## The answer to the story { #solution }

It is time to return to the experiment from the [step overview](index.md#problem). There the code of step 3 ran a hundred `SELECT` queries for a hundred identical `GET /api/news`. Let's run the same `count_sql.py` from the folder of step 4 (`DATABASE_URL` is an SQLite file after `alembic upgrade head`, `REDIS_URL=fakeredis://`).

??? question "Think: how many `SELECT` queries now? Zero, one or a hundred?"
    (The output line means "SELECT queries to the database".)

    ```text
    100 × GET /api/news → SELECT до бази: 1
    ```

    One. The first request is a miss (`X-Cache: MISS`): there is no cache yet, so the response is built from the database and put into Redis. The other 99 are hits (`HIT`): the ready JSON is taken from Redis, and the database is not needed at all. Not zero, because somebody has to read the database the first time.

    There was no write between the requests. If somebody had added a news item, `invalidate_cache` would have increased the cache version, and the next request would have gone to the database again, exactly once.

## Checklist { #checklist }

Each item is something you should be able to do or explain yourself, without hints. If an item does not work out, go back to the matching section of the step.

- [ ] `docker compose up -d redis` and `fastapi dev` start; the console has lines `INFO news_hub: <id> GET … → 200 … ms`.
- [ ] Every response has `X-Request-ID` and `X-Process-Time`; your own `X-Request-ID` comes back unchanged.
- [ ] `GET /api/news?lang=uk&limit=3` twice in a row: `X-Cache: MISS`, then `HIT`.
- [ ] `POST /api/news` (`201`) drops the cache, a repeat with the same `url` (`409`) does not.
- [ ] The sixth `POST /api/scrape` in a minute → `429` with `Retry-After` and `X-RateLimit-Remaining: 0`.
- [ ] `POST /api/scrape/jobs` → `202` with a `job_id`; `GET /api/scrape/jobs/{job_id}` → `done`; `GET /api/scrape/jobs/nope` → `404`.
- [ ] The Postman collection passes: 16 requests, 25 checks.
- [ ] You can explain why the cache version is increased by a middleware and not by an endpoint.

## Typical mistakes { #mistakes }

Each row is a symptom that happens in this step. Read the table like a detective story: symptom → cause → what to do. The most frequent cause is a forgotten Redis: either it is not running, or it holds old data that you do not remember.

| Symptom | Cause | What to do |
|---|---|---|
| everything is `200`, but `X-Cache` is always `MISS`, the collection limit does not work; the console has `WARNING … Redis недоступний … Error 111 connecting to localhost:6379` | Redis is not running: the client connects only with the first command, and without Redis the cache and the limit are skipped, the database serves the requests | `docker compose up -d redis` or `REDIS_URL=fakeredis://` for a trial run |
| `429` in Swagger after several experiments | the 5 collections per 60 s from your address are used up | wait `Retry-After` seconds or delete the key: `redis-cli DEL rate:scrape:127.0.0.1` |
| you changed a news item directly in the database (an SQL client), and the API still shows the old one for a minute | the cache does not know about writes that bypass the API | wait for the TTL (60 s) or run `redis-cli INCR news:version` |
| there is no `X-Cache` in the response | the response is an error (`422`) or another endpoint: only `GET /api/news` and `/api/news/stats` are cached | look at the status and the path |
| in tests the task status is `done` at once, on the server it is `queued`/`running` | `TestClient` waits for background tasks, a server does not | on a server poll the status while it is `queued`/`running` |
| there are no `news_hub` lines in the log | the log handler is added by `setup_logging()` in `lifespan`; without `lifespan` (your own script without `with TestClient`) there is none | `with TestClient(app)` or `logging.basicConfig(level=logging.INFO)` |

The first row was checked live: with `REDIS_URL` pointing to a port where nothing is listening, `/health` answered `200`, `GET /api/news` answered `200` with `X-Cache: MISS`, and in the uvicorn log every request to the feed had `WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to localhost:6397. Connection refused.` (port `6397` is the one set for the experiment).

## Practice { #practice }

### Worked example: a cache for `GET /api/news/{news_id}` { #worked-example }

The task: a news card is opened more often than the feed. Cache it too.

??? question "Think: the feed is already cached. What new things have to be decided for the card of one news item? In particular: what do you do when there is no news item with that `id`?"
    Three things. Which **key** (it must contain the `id`, otherwise all cards get one response). How to drop the card's cache when the news item is changed. And whether to cache a `404`. The answers are in the plan below.

1. **The key**: `await cache.key("item", {"id": news_id})`. The version is shared with the whole news cache, so any write (including a `PATCH` of this item) drops the cards too.
2. **Hit**: `cached_json(cached, "HIT")`.
3. **Miss**: read from the repository; **if it is missing, `404`, and do not cache the `404`**: otherwise a news item created a second later would look missing for 60 seconds.
4. **Writing**: `NewsOut.model_validate(row).model_dump_json()` → `cache.set`.

```python title="news_hub/api.py (розв'язок)"
@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина")
async def get_news(news_id: int, repo: RepoDep, cache: CacheDep) -> Response:
    key = await cache.key("item", {"id": news_id})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(404, detail=f"новини {news_id} немає")
    payload = NewsOut.model_validate(row).model_dump_json()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")
```

(The title says "solution"; the summary is "One news item" and the error text "there is no news item {news_id}".)

`RowDep` (the `get_news_or_404` dependency from step 3) does not fit here: it reads the database **before** the cache is checked, and the cache would save nothing.

A check through `TestClient` (a news item is created, then its category is changed with `PATCH`, then a missing id):

```python
with TestClient(app) as client:
    news_id = client.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                             "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"}).json()["id"]
    for _ in range(2):
        r = client.get(f"/api/news/{news_id}")
        print(r.status_code, r.headers.get("X-Cache"), r.json()["category"])
    client.patch(f"/api/news/{news_id}", json={"category": "Економіка"})
    r = client.get(f"/api/news/{news_id}")
    print("після PATCH:", r.status_code, r.headers.get("X-Cache"), r.json()["category"])
    for _ in range(2):
        r = client.get(f"/api/news/{news_id + 1}")
        print(r.status_code, r.headers.get("X-Cache"), r.json())
```

??? question "Think: what will each line print? In particular: will there be a `HIT` with the old category after the `PATCH`? And what about `X-Cache` on the two `404` in a row?"
    In the output `після PATCH` means "after PATCH", `Новини` is the category "News", `Економіка` "Economy":

    ```text
    200 MISS Новини
    200 HIT Новини
    після PATCH: 200 MISS Економіка
    404 None {'detail': 'новини 2 немає'}
    404 None {'detail': 'новини 2 немає'}
    ```

    After the `PATCH` it is a `MISS` and the new category: the old copy is no longer valid. And both `404` have no `X-Cache`: they were not cached, so each one went to the database.

The `PATCH` went through `invalidate_cache` (the path `/api/news/…`, status `200`), so the card is read again from the database. The `404` has no `X-Cache`: it was not cached.

The solution was checked in a copy of the step: the output matches the one given, all 47 tests pass, `mypy --strict` is clean.

### Change the example { #modify }

1. Make the TTL configurable: `NEWS_CACHE_TTL` from an environment variable, 60 by default. Check with `redis-cli TTL <key>` that the value was applied.
2. Add a limit for `POST /api/news`: 30 per minute, the action `"create"`, a counter separate from `"scrape"`. The test: the 31st request is a `429`, while `POST /api/scrape` still goes through.

### Try it yourself: a sliding window { #try-yourself }

Remember the problem. A fixed window resets the counter together with the key. So at the end of one window and the start of the next a client manages to make almost twice the number of requests. A **sliding window** counts the requests in the last N seconds from **the current moment**, not from the start of the window.

Write `SlidingRateLimiter.hit(client, action)` on a Redis **sorted set** (a set where every element has a numeric score and they can be selected by a range of scores):

- the key is `rate:sliding:<action>:<client>`, an element is a unique request id, the score is the time in milliseconds;
- in one transaction: `ZREMRANGEBYSCORE` (remove the ones older than `now - window`), `ZADD` (add the current one), `ZCARD` (how many are in the window), `PEXPIRE` (the key disappears when everything is outdated);
- allowed if `ZCARD <= limit`.

**Acceptance criteria:** the [window edge](rate_limit.md#fixed-window) demonstration lets through no more than 3 requests in any 2 seconds; a test with `fakeredis`; `mypy --strict` is clean.

Think: a rejected request also stays in the set. Is that what you want? What happens to a client that sends requests without a break?

### Find the bug { #find-bug }

A colleague decided that a separate `session_factory` for the background is an unnecessary complication and passed the **request's repository** into the task:

```python
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from news_hub.api import JobStore, RedisDep, RepoDep, app
from news_hub.models import validate_news
from news_hub.repository import NewsRepository
from news_hub.snapshot import load_snapshot


async def scrape_in_background(repo: NewsRepository, jobs: JobStore, job_id: str) -> None:
    valid, _ = validate_news(load_snapshot())
    saved = await repo.add_many(valid)
    await jobs.update(job_id, status="done", news_saved=saved)


@app.post("/api/scrape/jobs-buggy", status_code=202)
async def start_buggy(background: BackgroundTasks, repo: RepoDep, redis: RedisDep) -> dict[str, str]:
    job = await JobStore(redis).create("snapshot", "async")
    background.add_task(scrape_in_background, repo, JobStore(redis), job.job_id)
    return {"job_id": job.job_id}


with TestClient(app) as client:
    client.delete("/api/news")
    job_id = client.post("/api/scrape/jobs-buggy").json()["job_id"]
    job = client.get(f"/api/scrape/jobs/{job_id}").json()
    print("задача:", {key: job[key] for key in ("status", "news_saved")})
    print("у базі:", client.get("/api/news/count").json())
```

In the output `задача` means "task", `у базі` "in the database":

```text
задача: {'status': 'done', 'news_saved': 168}
у базі: {'count': 0}
```

And among the messages in the console there is a SQLAlchemy warning:

```text
/usr/lib/python3.12/weakref.py:590: SAWarning: The garbage collector is trying to clean up non-checked-in connection <AdaptedConnection <aiosqlite.core.Connection object at 0x732f1b0ef2c0>>, which will be terminated.  Please ensure that SQLAlchemy pooled connections are returned to the pool explicitly, either by calling ``close()`` or by using appropriate context managers to manage their lifecycle.
```

A repeated run gave the same: `done`, `168` and `count: 0`, and the same warning (only the object address `0x…` differs).

The task reports "168 saved", and the database is empty. Why, and why is this the worst kind of bug? Hint: remember **when** a background task runs and what `get_db` has managed to do by then.

??? success "Answer"

    A background task runs **after** the response. By that moment `get_db` has already done the COMMIT of its transaction and closed the session. But an `AsyncSession` can be used again after closing: it quietly takes a connection from the pool and opens a **new** transaction. The `INSERT` runs, `RETURNING` returns 168 ids… and nobody does the COMMIT of this new transaction: `get_db` has already finished. The connection hangs with an open transaction until the garbage collector removes the session (hence the `SAWarning`), and then the transaction is rolled back. While it hangs, in PostgreSQL it is "idle in transaction" with row locks, in SQLite it is a write lock of the database.

    The worst kind of bug: **not a single exception**, the status is `done`, `news_saved: 168`, and there is no data. Only users will see the error, when the feed stays empty.

    The fix is as in `run_scrape_job`: the task creates **its own** session (`async with session_factory() as session`) and does `await session.commit()` itself. The rule: a background task takes nothing from the request that has the lifetime of the request (the database session, open files, the `Request` object). Unchanging data (ids, parameters, JSON) may be passed.

## Summary { #summary }

Everything you put together in the step, in one table. Each row is a concept and what to remember about it.

| Concept | What to remember |
|---|---|
| Middleware | code before and after every request; `call_next` means further along the chain; you may not call it and answer yourself |
| Order of middleware | the last one registered is the outer one; the request goes inward, the response outward |
| `X-Request-ID`, `X-Process-Time` | the mark of a request and the processing time, for the log and for finding problems |
| Cache-aside in an API | a key from the request parameters; ready JSON in the cache; a TTL; `X-Cache: HIT/MISS` |
| Cache version | `INCR news:version` instead of deleting keys by pattern; increase it **after the COMMIT** of a successful write |
| `KEYS` | walks through the whole database and blocks Redis: not for application code |
| Rate limit | `INCR` + `EXPIRE … NX` in one transaction; `429`, `Retry-After`, `X-RateLimit-*` |
| Fixed vs sliding window | the fixed one is simpler and lets through up to 2× the limit on the border; the sliding one is more precise, a sorted set |
| `202 Accepted` + `BackgroundTasks` | answer at once, work after the response; the status by polling |
| Background task | its own database session and its own COMMIT; an error goes into the status; it disappears with a restart of the process |
| Redis vs database | Redis holds what can be lost (cache, limits, statuses); the data is in the database |

**Polling** means that the client asks for the task status every few seconds until the task is finished.

## Self-check { #self-check }

1. In what order do the three middleware from `api.py` run for the request and for the response?
2. Why do we store ready JSON in the cache and not `NewsRow` objects?
3. Why is the cache version increased by a middleware and not by an endpoint?
4. Why does a `POST /api/news` answered with `409` not drop the cache, and why is that right?
5. What happens to the rate limit if `INCR` and `EXPIRE` are separate commands and the process crashes between them?
6. How many requests can a fixed window "3 per 2 s" let through in half a second on the border of windows?
7. Why `202` and not `200`, and where does the client see the result?
8. Why can a background task not use the database session of the request?

??? success "Answers"

    1. The request: `request_context` → `rate_limit` → `invalidate_cache` → endpoint. The response goes the other way: `invalidate_cache` → `rate_limit` → `request_context`. The last one registered is the outer one.
    2. Redis stores strings; SQLAlchemy objects are tied to a session and are not serialized. On a hit we return the ready JSON as it is: no database, no Pydantic.
    3. COMMIT is done by `get_db` after the endpoint. A version increased before COMMIT lets a parallel `GET` cache old data under the new version for 60 s. A middleware sees the response after COMMIT.
    4. `invalidate_cache` drops the cache only when `status_code < 400`. `409` means that there was no write: the data in the database is the same, and dropping the cache would mean needless queries to the database.
    5. The key stays without a TTL (`TTL = -1`), `count == 1` never happens again, and the client is blocked forever. `EXPIRE … NX` in the same transaction sets a TTL even on such a "leftover".
    6. Up to 5: what is left of the old window (2) + the new window (3). That is exactly what was measured.
    7. `202 Accepted` means "taken into work", not "done": there is no result yet. The client gets a `job_id` and polls `GET /api/scrape/jobs/{job_id}` until the status becomes `done` or `failed`.
    8. The task runs after the response, when `get_db` has already done COMMIT and closed the session. Nobody will commit the writes in a "resurrected" session: the data is quietly lost, and the status will be `done`.

## What next { #next }

**Growth point.** Now News Hub is fast and protected from too frequent collections. But with every step it gets more complex, and checking everything by hand is already slow. The next question is how to make sure that a new change has broken nothing, and to do it without the network and without the real rbc.ua.

[Step 5. Testing the API](../05_api_testing/index.md): the tests will be split into unit and integration tests, the network will be replaced by a mock and a fake HTTP server, the API will be checked asynchronously through `httpx`, and coverage will show what the tests did not touch.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request; [Redis: Commands](https://redis.io/docs/latest/commands/) — the command reference.
