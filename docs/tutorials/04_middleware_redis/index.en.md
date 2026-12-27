---
title: "FastAPI Redis Example: Cache, Rate Limit and Job Status"
description: "How to add Redis to a FastAPI project: response cache, rate limiting, background job status and logging middleware. Step 4 of the news aggregator."
---

# FastAPI Redis Example: Cache, Rate Limit and Job Status

**In short.** In a FastAPI project Redis takes what you can afford to lose: the response cache, request counters and job statuses. The data itself stays in the database. Reset the cache after `COMMIT`, stop too frequent requests with code `429`, and do long work in the background after answering `202`.

> **Code of this step:** [`steps/04_middleware_redis`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/04_middleware_redis).
>
> **Before you start:** [Step 3. The Database: SQLAlchemy and Alembic](../03_sqlalchemy_alembic/index.md) — the news is in a database, there is a `NewsRepository`, and `get_db` does COMMIT before the response.

> **What you will take away from this step.** You will learn to write code that wraps **every** request: it marks the request, measures its time and writes it to the log. You will put a Redis cache in front of the database and understand why it may be cleared only after COMMIT. You will limit how often one client can start a news collection, and you will move the long collection into the background: the client gets an answer at once and picks up the result later.
>
> **How to read.** Every section has "Think" questions. First answer on your own, even if it is a guess, and only then open the hint.

## Where we are { #where }

After step 3 the aggregator stores the news in a database: `NewsRepository` runs all the SQL, the database guarantees a unique `url`, `GET/POST/PATCH/DELETE /api/news…` is a full CRUD, and `Depends(get_db, scope="function")` does COMMIT **before** the client gets the response.

This is already a real service. And a live service gets problems that you do not see while you are its only user.

## Story: a hundred identical requests { #problem }

Two o'clock at night. Dmytro opens the News Hub feed, scrolls, closes it, and a minute later opens it again. Then he presses "refresh" (`POST /api/scrape`), as if a new collection would change something. There is no new news, but his hand reaches for the button again. This is doomscrolling, only now in the form of HTTP requests to his own server.

Dmytro looks at it as an engineer. The feed is opened not only from his phone: Taras's bot asks for it every minute, and so does the app. But the news changes only when somebody starts a collection. The server does not have to search the database every time for something it already knew, and the collection does not have to run more often than makes sense. A limit on collection is a limit not only for other people's scripts, but also for Dmytro himself.

Let's run an experiment with the code of step 3. We collect a news snapshot, and then ask for the same page of the feed **a hundred times in a row**. We count how many times the application sent a `SELECT` to the database. To count, we subscribe to the SQLAlchemy event `before_cursor_execute`: it fires before every SQL query.

```python title="count_sql.py"
from fastapi.testclient import TestClient
from sqlalchemy import event

from news_hub.api import app
from news_hub.db import engine

selects = 0


@event.listens_for(engine.sync_engine, "before_cursor_execute")
def count(conn, cursor, statement, parameters, context, executemany):
    global selects
    if statement.lstrip().upper().startswith("SELECT"):
        selects += 1


with TestClient(app) as client:
    client.post("/api/scrape", json={"source": "snapshot"})
    selects = 0
    for _ in range(100):
        client.get("/api/news", params={"lang": "uk", "limit": 10})
    print("100 × GET /api/news → SELECT до бази:", selects)
```

??? question "Think: the news did not change between the requests. How many `SELECT` queries will step 3 run for a hundred identical requests?"
    A run of step 3 (the database is an SQLite file after `alembic upgrade head`; the output line means "SELECT queries to the database"):

    ```text
    100 × GET /api/news → SELECT до бази: 100
    ```

    A hundred. Every time the server goes to the database for an answer it already knew a second ago. With hundreds of clients these are hundreds of identical queries every minute, and the database is busy repeating the same thing.

At the end of the step the same script will show a completely different number. How we get there is told in the section [FastAPI Cache Invalidation in Redis: Version Keys and INCR](cache.md), and the repeated experiment itself is in the [checkpoint](checkpoint.md#solution).

This is not the only problem of a live service. Here are all four that this step solves:

- **Every `GET /api/news` is a database query**, even if the feed has not changed for an hour. The feed and the statistics are read hundreds of times, but they change only during a collection.
- **`POST /api/scrape` can be called without any limit.** Every live collection is seven pages of rbc.ua (step 2). A script in a loop will load both our server and somebody else's site.
- **A collection takes seconds, and the client waits all that time.** Seven pages with a timeout of 15 s each: the client may give up on a timeout, a proxy may cut the connection.
- **There is nothing in the log to hold on to.** When something goes wrong, you cannot see which request it was and how long it took.

## Idea: the reception desk of a newsroom { #idea }

Picture the newsroom from [step 3](../03_sqlalchemy_alembic/index.md#idea), with hundreds of visitors coming every day. So far each of them goes straight to the archive and looks for the right card. The archivist is busy with one and the same thing. Somebody comes for the twentieth time in a minute. And the person who ordered a big report stands at the desk for an hour and waits.

??? question "Think: what has to appear in the newsroom so that the archive does not choke and the visitors do not stand in a queue?"
    It needs a **reception desk** at the entrance, which every visitor passes through:

    1. **The guard on duty at the door** writes everyone down: hands out a numbered pass, notes the time of arrival and departure. The departments inside know nothing about the guard. This is **middleware** with `X-Request-ID` and `X-Process-Time`.
    2. **A board by the entrance** with a copy of today's feed. Whoever asks for the feed reads it from the board and does not need to go to the archive. When the archive changes, the old copy is taken down. This is the **Redis cache**.
    3. **A queue rule:** no more than five big orders per minute from one person. The guard tells the twentieth visitor "come back in a minute". This is the **rate limit** and the `429` code.
    4. **A ticket with a number** for long orders: "your report will be ready, number 17, check back". The visitor goes about their business. This is a **background task**, the `202` code and a status by `job_id`.

    The archive itself (the database) stays the same. The reception desk stands **in front of** it, not instead of it.

This gives us the plan of the step. Put a guard at the door. Hang up a board with a copy of the feed. Limit the orders. Hand out tickets for long work.

## What we add { #what }

| What | Where | Section |
|---|---|---|
| code around every request: `X-Request-ID`, `X-Process-Time`, a log line; the order of layers | `news_hub/middleware.py`, `api.py` | [Request Log and Request ID](middleware.md) |
| a cache of `GET /api/news` and `/api/news/stats` in Redis (cache-aside), `X-Cache: HIT/MISS`, a cache version | `news_hub/cache.py`, `api.py`, `middleware.py` | [FastAPI Cache Invalidation in Redis: Version Keys and INCR](cache.md) |
| no more than 5 `POST /api/scrape*` per 60 s from one address: `429`, `Retry-After`, `X-RateLimit-*` | `news_hub/middleware.py` | [FastAPI Rate Limiting Middleware with Redis INCR, EXPIRE](rate_limit.md) |
| `POST /api/scrape/jobs` → `202` + `job_id`, the status is at `GET /api/scrape/jobs/{job_id}` | `news_hub/jobs.py`, `api.py` | [FastAPI Long Running Task: Background Status with 202](background_jobs.md) |

Redis is a new service next to the database: a server that keeps keys with values in memory and deletes a key itself when its time to live (TTL) runs out. For development use `docker compose up -d redis`, for tests use `fakeredis` in the memory of the process.

??? question "Think: why a separate Redis server? Why not simply keep the cache in a Python dictionary inside the process?"
    Remember the story of [step 3](../03_sqlalchemy_alembic/index.md#problem): a dictionary in the memory of a process is visible only to that process and loses everything on restart. A cache in a dictionary would have the same flaw: every uvicorn worker would keep its own copy, and nobody could clear the cache in all of them at once. Redis is a separate process that **all** workers talk to. That is why they share the cache, the limit counters and the task statuses.

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 3: database"]
        direction LR
        C0["client"] --> A0["endpoint"] --> R0["NewsRepository"] --> D0[("database<br>SQLite / PostgreSQL")]
        A0 -.-> S0["collecting 7 pages<br>the client waits"]
    end
    subgraph NEW ["step 4: middleware and Redis"]
        direction LR
        C1["client"] --> MW["middleware<br>id, time, 429, cache version"]
        MW --> A1["endpoint"]
        A1 -- "hit" --> K[("Redis<br>cache, limits, tasks")]
        A1 -- "miss" --> R1["NewsRepository"] --> D1[("database")]
        A1 -- "202" --> BG["BackgroundTasks<br>run_scrape_job"]
        BG --> R1
        BG --> K
    end
    OLD --> NEW

    class C0,A0,R0,C1,A1,R1 step
    class S0 error
    class D0,D1 success
    class MW,BG warning
    class K decision
```

Let's read the new diagram from left to right. Every request first goes through the middleware: this is the guard at the door. Then the endpoint looks into Redis. If it finds a ready answer (a **hit**), it returns it, and the database is not needed. If it does not (a **miss**), it goes through the repository to the database, as in step 3. The endpoint does not run a long collection itself: it answers `202` and hands the work to a background task.

??? question "Think: in the diagram the cache, the limits and the task statuses live in Redis, and the news lives only in the database. What happens if Redis restarts and loses all its data?"
    Nothing terrible. The cache is rebuilt from the database on the first miss. The limit counters start from zero, so a client gets a few extra attempts. The statuses of old tasks disappear, but the news itself is already saved in the database. Redis holds only what can be **lost without harm**.

Four ideas this step stands on:

- **Middleware is cross-cutting.** The log, the timing, the limit and the cache invalidation concern all endpoints, so they are not copied into each one.
- **Redis is not the main storage.** The cache, the limit counters and the task statuses can be lost without harm: the cache is rebuilt, the limit starts from zero, a task status is only for convenience. The news lives only in the database.
- **The order of events matters.** Cache invalidation comes after COMMIT; a background task runs after the response and with its own database session.
- **The client's address.** The limit is counted by `request.client.host`, the address of whoever connected. Behind a proxy this is the address of the proxy, and all clients will share one limit. How nginx passes on the real address and whom you may trust is told in [step 11](../11_compose_deploy/index.md).

**Cache invalidation** means "making the cache invalid": after the data changes, the old copy must not be served any more. A **proxy** is an intermediate server between the client and the application; it takes requests and passes them on.

## Files of the step { #files }

Now the same thing file by file: what appears, what changes, what stays as it was.

| File | What is in it | New? |
|---|---|---|
| [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/cache.py) | `make_redis` (`REDIS_URL`, `fakeredis://`), `get_redis`, `NewsCache` — cache-aside with a version | new |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py) | `request_context`, `RateLimiter` + `rate_limit`, `invalidate_cache` | new |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/jobs.py) | `JobStatus`, `JobStore` (hash `job:<id>` in Redis), `run_scrape_job` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py) | Redis in `lifespan`, registration of middleware, the cache in `list_news` and `news_stats`, `collect`, `POST /api/scrape/jobs`, `GET /api/scrape/jobs/{job_id}`, the log | changed |
| [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py) | 15 tests: cache, invalidation, headers, `429`, background collection, working without Redis, `500` with `X-Request-ID` | new |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/conftest.py) | `REDIS_URL` → `fakeredis://` (or `TEST_REDIS_URL`), a clean Redis for every test, the test database for background tasks too | changed |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/docker-compose.yml) | + the `redis` service (`redis:7-alpine`, port 6379) | changed |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/requirements.txt) | + `redis>=5.0.1`, `fakeredis>=2.26` | changed |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/postman/news_hub.postman_collection.json) | 16 requests, 25 checks (there were 13 and 20): cache, headers, background collection with status polling | changed |
| `news_hub/db.py`, `tables.py`, `repository.py`, `models.py`, `parser.py`, `scraper.py`, `snapshot.py`, `migrations/` | from step 3 | unchanged |

## Reading order { #reading-order }

1. [FastAPI Logging Middleware: Request ID and Process Time](middleware.md) — `call_next`, the order of layers, `X-Request-ID`.
2. [FastAPI Cache Invalidation in Redis: Version Keys and INCR](cache.md) — cache-aside, a key built from the parameters, the cache version and why it is increased after COMMIT.
3. [FastAPI Rate Limiting Middleware with Redis INCR, EXPIRE](rate_limit.md) — `INCR` + `EXPIRE … NX` in one transaction, the edge of a fixed window.
4. [FastAPI Long Running Task: Background Status with 202](background_jobs.md) — `BackgroundTasks`, the status in Redis, its own database session.
5. [Checkpoint](checkpoint.md) — tests, practice, self-check.

The theory for this step is [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md); one more standard middleware is [FastAPI CORS Error: What It Means and How to Fix It](../../06_middleware_cache_jobs/cors.md).

## Running it { #run }

From the step folder `steps/04_middleware_redis`:

```bash
pip install -r requirements.txt
pytest -q                           # 47 passed: SQLite in memory + fakeredis
mypy --strict news_hub              # Success: no issues found in 12 source files

docker compose up -d redis          # Redis 7 on localhost:6379 (db is the PostgreSQL of step 3, if you need it)
export REDIS_URL=redis://localhost:6379/0     # Windows: set REDIS_URL=...; without a server: REDIS_URL=fakeredis://
alembic upgrade head
fastapi dev                          # → http://127.0.0.1:8000/docs
```

Without `REDIS_URL` the application connects to `redis://localhost:6379/0`. `fakeredis://` keeps the data in the memory of the process: the cache and the limits work, but they disappear on restart and are not shared between processes. It is for tests and trial runs, not for a server.

??? question "Think: what happens if you forget `docker compose up -d redis` and start uvicorn right away without `REDIS_URL`?"
    The server starts, and `/health` answers `200`: the Redis client connects only with the first command. `GET /api/news` also answers `200`: a cache without Redis is a miss, so the data comes from the database (`X-Cache: MISS` every time). You can notice it only in the uvicorn log, on every request to the feed (the warning says "cache: Redis is unavailable (version), working without the cache"):

    ```text
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to localhost:6397. Connection refused.
    INFO news_hub: 68670e9b GET /api/news → 200 6.8 ms
    ```

    (For the experiment `REDIS_URL` pointed to port `6397`, where nothing is listening; without `REDIS_URL` the message will show `6379`.) The status codes are green, but there is no cache and no limit on collections. That is why you read the log, not only the status codes. Why it is designed this way is told in the [cache section](cache.md#redis-down); what to do about it is in [typical mistakes](checkpoint.md#mistakes).

The same tests on real servers (Redis database 15 is cleared before every test; create the `news_hub_test` database in advance):

```bash
TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
TEST_REDIS_URL=redis://localhost:6379/15 pytest
```

On a real Redis 7 (`TEST_REDIS_URL`, the database is SQLite in memory) the result is the same: `47 passed`.

## Comparison with step 3 { #diff }

```bash
git diff --no-index --stat steps/03_sqlalchemy_alembic steps/04_middleware_redis
git diff --no-index steps/03_sqlalchemy_alembic/news_hub steps/04_middleware_redis/news_hub
```

Three new modules (`cache.py`, `jobs.py`, `middleware.py`) and changes in `api.py`. The repository, the tables and the migrations did not change: Redis appeared **next to** the database, not instead of it.

The experiment from the story was run like this: `count_sql.py` from the step folder, `DATABASE_URL` is an SQLite file after `alembic upgrade head`; for step 4 also `REDIS_URL=fakeredis://` (FastAPI 0.166, SQLAlchemy 2.1.10).

## Summary { #summary }

1. What concerns every request (the mark, the timing, the log, the limit, clearing the cache) lives in middleware, not in the endpoints.
2. The Redis cache stands in front of the database: identical requests do not go to the database every time. It is cleared only after COMMIT.
3. The rate limit cuts off requests that come too often with the code `429`, before the endpoint and the database.
4. Long work is moved into the background: the client gets `202` and a `job_id` at once, and checks the status separately.
5. Redis holds only what can be lost without harm. The news lives only in the database.

## What next { #next }

Start with the [Request Log and Request ID](middleware.md) section and follow the [reading order](#reading-order); the step ends with the [checkpoint](checkpoint.md). And after the step, here is what comes next.

[Step 5. Testing the API](../05_api_testing/index.md): the tests will be split into unit and integration tests, the network will be replaced by a mock and a fake server, and the API will be checked asynchronously through `httpx`, including 10 concurrent `POST /api/scrape` requests that must run into the limit exactly.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request; [redis-py](https://redis.io/docs/latest/develop/clients/redis-py/) — the Python client.
