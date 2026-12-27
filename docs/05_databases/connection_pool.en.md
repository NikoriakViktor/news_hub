---
title: "SQLAlchemy Connection Pool: pool_size and max_overflow"
description: "A SQLAlchemy connection pool with PostgreSQL: pool_size, max_overflow, pool_pre_ping, TimeoutError, too many connections, and the math for many workers."
---

# SQLAlchemy Connection Pool: pool_size and max_overflow

**In short.** A pool keeps database connections open so that a new one is not created for every request. By default there are 5 permanent ones (`pool_size`) and 10 more at peak (`max_overflow`). Every process has its own pool, so multiply their sum by the number of processes: the total must be below `max_connections` in PostgreSQL.

## The problem { #problem }

Opening a connection to PostgreSQL means a TCP handshake, authentication and a new server process. Doing that for every request is expensive, so the `engine` keeps a **pool** of already open connections. But the pool has limits, and they show up only under load: with the default settings the sixteenth simultaneous request waits for a free connection and fails after 30 seconds with `TimeoutError`; after PostgreSQL restarts, the first request gets `connection is closed`; four uvicorn workers with default settings together open more connections than the server allows; an endpoint that holds a session while it waits for an LLM answer uses up the pool for everyone. This page explains how the pool works, what each parameter is responsible for and how to calculate how many connections you need.

The examples are [`examples/databases/pool_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/pool_demo.py) and [`asyncpg_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/asyncpg_app.py), PostgreSQL 16 only (SQLite has a different connection model: it is a file, not a server), SQLAlchemy 2.1.8 and asyncpg 0.32.

## Mental model { #mental-model }

A pool with `pool_size=2`, `max_overflow=0`, three requests at the same time:

```mermaid
sequenceDiagram
    participant A as Request A
    participant B as Request B
    participant C as Request C
    participant P as Pool (size=2)
    participant DB as PostgreSQL

    A->>P: checkout
    P-->>A: connection #1
    B->>P: checkout
    P-->>B: connection #2
    C->>P: checkout
    Note over C,P: none free — C waits up to pool_timeout
    A->>DB: await SELECT …
    B->>DB: await SELECT …
    Note over A,B: both wait for the database, the event loop is free
    DB-->>A: rows
    A->>P: commit / close — connection #1 back
    P-->>C: connection #1
    C->>DB: await SELECT …
    DB-->>B: rows
    B->>P: connection #2 back
    DB-->>C: rows
    C->>P: connection #1 back
```

What happens on every `checkout` (`AsyncAdaptedQueuePool`, the default pool for `asyncpg` and file-based SQLite):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. a free one in the pool?"]
        direction LR
        a0{"a free connection"} -- yes --> a1["take it"]
    end
    subgraph S1 ["2. is overflow allowed?"]
        direction LR
        b0{"fewer open than<br>pool_size + max_overflow"} -- yes --> b1["open a new one<br>8–9 ms"]
    end
    subgraph S2 ["3. wait"]
        direction LR
        c0["wait for a return<br>up to pool_timeout"] --> c1["TimeoutError<br>QueuePool limit … reached"]
    end
    subgraph S3 ["4. pool_pre_ping"]
        direction LR
        d0{"SELECT 1<br>passed?"} -- no --> d1["open a new one<br>instead of the dead one"]
        d0 -- yes --> d2["give it to the session"]
    end
    subgraph S4 ["5. return"]
        direction LR
        e0["ROLLBACK what is left<br>of the transaction"] --> e1["back to the pool; extras above<br>pool_size are closed"]
    end
    S0 -- no --> S1
    S1 -- no --> S2
    S0 --> S3
    S1 --> S3
    S3 --> S4

    class a1,b1,d1 step
    class a0,b0,d0 decision
    class c0 warning
    class c1 error
    class d2,e1 success
    class e0 step
```

| `create_async_engine` parameter | Default | What it does |
|---|---|---|
| `pool_size` | 5 | how many connections the pool keeps open all the time |
| `max_overflow` | 10 | how many temporary ones above `pool_size` at a peak; they are closed after they are returned |
| `pool_timeout` | 30 s | how long to wait for a free connection before `TimeoutError` |
| `pool_pre_ping` | `False` | check the connection (`SELECT 1`) before every checkout |
| `pool_recycle` | `-1` (never) | close connections older than N seconds |
| `poolclass` | `AsyncAdaptedQueuePool`; `StaticPool` for in-memory SQLite | `NullPool`: no pool; `StaticPool`: one connection for everyone |

## The price of a connection { #cost }

The output is in Ukrainian: it compares "a new connection + SELECT 1" with "from the pool + SELECT 1", as an average of 50 runs.

```text
--- 0. скільки коштує з'єднання: нове чи з пулу (середнє з 50)
    нове з'єднання + SELECT 1:  8.73 мс | з пулу + SELECT 1:  0.81 мс
```

This is PostgreSQL in a container on the same computer: no network between machines, no TLS. Over a network and with TLS a new connection costs even more, while `SELECT 1` from the pool stays just as cheap. Besides time, every PostgreSQL connection is a separate server process with its own memory, and their number is limited by `max_connections` (100 by default).

## Queue and timeout { #queue }

```python title="pool_demo.py (fragment)"
engine = create_async_engine(URL, pool_size=2, max_overflow=1, pool_timeout=2)

async def request(n: int, seconds: float) -> str:
    async with engine.connect() as conn:
        got = time.perf_counter() - started
        await conn.execute(text("SELECT pg_sleep(:s)"), {"s": seconds})
        return f"запит {n}: з'єднання через {got:4.2f} с"
```

In the output, `запит N: з'єднання через` means "request N: got a connection after", and `стан пулу` means "pool status".

```text
--- 1. pool_size=2, max_overflow=1: 5 запитів по 0,5 с одночасно
    запит 1: з'єднання через 0.03 с
    запит 2: з'єднання через 0.03 с
    запит 3: з'єднання через 0.03 с
    запит 4: з'єднання через 0.53 с
    запит 5: з'єднання через 0.53 с
    стан пулу: Pool size: 2  Connections in pool: 2 Current Overflow: 0 Current Checked out connections: 0
--- 2. те саме, але запити по 3 с, pool_timeout=2
    запит 1: з'єднання через 0.00 с
    запит 2: з'єднання через 0.00 с
    запит 3: з'єднання через 0.01 с
    TimeoutError: QueuePool limit of size 2 overflow 1 reached, connection timed out, timeout 2.00 (Background on this error at:
    TimeoutError: QueuePool limit of size 2 overflow 1 reached, connection timed out, timeout 2.00 (Background on this error at:
```

- **Three requests got a connection at once** (2 from the pool + 1 overflow), two waited half a second until the first ones returned theirs. For the client it is only a slower response, and there is nothing in the error logs.
- **After the load** 2 connections stayed in the pool: the overflow was closed.
- **When requests take longer than `pool_timeout`**, the ones that were waiting got `TimeoutError`, which in FastAPI is a 500. The error does not say "the database went down" but "the pool is too small for this load" or "someone is holding a connection for too long".
- **The default `pool_timeout` is 30 s.** Under overload that is 30 seconds of waiting for every request before the 500. A shorter timeout (a few seconds) returns the error sooner, and the load balancer or the client can try again.

## A session must not hold a connection while it waits for someone else's API { #hold }

```python title="pool_demo.py (fragment)"
engine = create_async_engine(URL, pool_size=2, max_overflow=0, pool_timeout=1)

async def endpoint(n: int, release_first: bool) -> str:
    async with AsyncSession(engine) as session:
        title = await session.scalar(select(text("'новина'")))
        if release_first:
            await session.commit()                      # the connection goes back to the pool before the long await
        await asyncio.sleep(1.5)                        # an LLM call, an HTTP request to another service
        return f"{n}:{title}"
```

In the output, `commit до await` means "commit before await".

```text
--- 6. сесія тримає з'єднання, поки ендпоінт чекає чужий API
    commit до await=False ok: 2/4 TimeoutError: QueuePool limit of size 2 overflow 0 reached, connection timed out
    commit до await=True  ok: 4/4
```

After the first query the session has opened a transaction and holds the connection until `commit()`/`rollback()`/`close()`, even when for a second and a half it does nothing with the database. In PostgreSQL such a connection shows up as `idle in transaction`. Four requests on a pool of two: half of them got `TimeoutError`. A `commit()` (or `rollback()` for reads) **before** the long `await` returns the connection, and all four went through. In FastAPI with a session per request this means: make the external call before the first database query or after `commit()`, or use a background task with its own session.

## A dropped connection and `pool_pre_ping` { #pre-ping }

In the output, `запит` means "request" and `нове з'єднання` means "a new connection".

```text
--- 3. PostgreSQL обірвав з'єднання (перезапуск, тайм-аут простою)
    pool_pre_ping=False запит 1: InterfaceError: connection is closed
    pool_pre_ping=False запит 2: ok, нове з'єднання True
    pool_pre_ping=True  запит 1: ok, нове з'єднання True
    pool_pre_ping=True  запит 2: ok, нове з'єднання True
```

The demo drops the pool's connections with `pg_terminate_backend`. A PostgreSQL restart, or a firewall or load balancer that closed an idle connection, looks exactly the same.

- **Without `pool_pre_ping`** the pool hands out a dead connection, and the first request after the drop is a 500. SQLAlchemy marks the connection as invalid, so the next request already gets a new one.
- **With `pool_pre_ping=True`** a light ping runs before the checkout; a dead connection is quietly replaced. The price is one round trip to the database on every checkout.
- **`pool_recycle=N`** is a different protection: do not hand out connections older than N seconds. It is useful when the network in between closes connections after a known idle timeout; it does not save you from a database restart.

## Timeouts { #timeouts }

```python title="pool_demo.py (fragment)"
engine = create_async_engine(URL, connect_args={"server_settings": {"statement_timeout": "500"}})
```

In the output, `тайм-аут запиту` means "query timeout".

```text
--- 4. тайм-аут запиту: statement_timeout у PostgreSQL
    DBAPIError: canceling statement due to statement timeout
```

| Timeout | Where | What it protects from |
|---|---|---|
| `pool_timeout` | SQLAlchemy pool | waiting for a free connection forever |
| `statement_timeout` | PostgreSQL, per connection (`server_settings`) | a query that runs for minutes (no index, `LIKE '%…%'` over a large table) |
| `lock_timeout` | PostgreSQL | waiting for a lock (`FOR UPDATE`, a migration with `ALTER TABLE`) |
| `idle_in_transaction_session_timeout` | PostgreSQL | a transaction that was opened and forgotten |
| `command_timeout` | asyncpg (`create_pool`, `connect`) | the same as `statement_timeout`, but on the client side |
| `timeout` in `connect_args` | asyncpg | opening the connection (the database is unreachable) |

`server_settings` passes PostgreSQL parameters at the moment of connecting, so every connection in the pool gets them without a separate `SET`.

## How many connections with N workers { #workers }

The pool is **per process**. Every uvicorn worker (`--workers 4`, `WEB_CONCURRENCY=4`), every container, every separate process (a bot, a scheduler) creates its own `engine` and its own pool.

In the output, `з'єднань` means "connections", `після навантаження в пулах лишилось` means "left in the pools after the load".

```text
--- 5. з'єднань на сервері: 3 процеси-«воркери» × (pool_size=4 + max_overflow=2)
    з'єднань під навантаженням: 18 (3 × 6 = 18)
    max_connections сервера: 100
    після навантаження в пулах лишилось: [4, 4, 4] (pool_size, не 6)
    після dispose() усіх пулів: [0, 0, 0] | на сервері: 0
```

The worst case is the sum of `pool_size + max_overflow` over all processes (the formula reads: max connections = processes × (pool_size + max_overflow) ≤ max_connections − reserve):

```text
з'єднань_максимум = процеси × (pool_size + max_overflow)  ≤  max_connections − резерв
```

The reserve covers `superuser_reserved_connections` (3 by default), migrations, the administrator's `psql`, backups, monitoring. Example: the News Hub settings (`pool_size=10, max_overflow=20` = 30 per process):

| API processes | + bot | Maximum | With `max_connections=100` |
|---|---|---|---|
| 1 | — | 30 | ok |
| 1 | 1 | 60 | ok |
| 3 | — | 90 | almost at the limit: 10 are left for a migration and `psql`, 3 of them are the superuser reserve |
| 4 | — | 120 | **over the limit**: `FATAL: sorry, too many clients already` at a peak |

**How many you really need.** Not "how many HTTP requests at the same time", but how many of them are **in the database at the same time**. An estimate by Little's law: connections ≈ requests per second × average time in the database per request. 200 requests/s × 20 ms = 4 connections on average; a pool of 10 leaves room for peaks. A bigger pool does not make the database faster: PostgreSQL with hundreds of active queries runs each of them more slowly. When there are many processes, use a pool on the server side (PgBouncer) between the application and the database.

!!! warning "The pool and `fork`"
    The `engine` is created when the module is imported. Connections opened before `fork` (gunicorn with `preload_app`) must not be shared between processes. uvicorn `--workers` imports the application in each worker separately, so each one has its own pool. If `fork` does happen after the import, call `engine.dispose(close=False)` in every child process.

## asyncpg directly or SQLAlchemy { #asyncpg }

asyncpg has its own pool. FastAPI without SQLAlchemy: the pool lives in `lifespan`, a connection per request comes through a dependency with `yield`:

```python title="asyncpg_app.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.pool = await asyncpg.create_pool(DSN, min_size=2, max_size=10, command_timeout=30)
    yield
    await app.state.pool.close()                     # close all connections of the pool


async def get_conn(request: Request) -> AsyncIterator[asyncpg.Connection]:
    async with request.app.state.pool.acquire() as conn:     # goes back to the pool after the request
        yield conn


@app.get("/news/{news_id}")
async def get_news(news_id: int, conn: ConnDep) -> dict[str, object]:
    row = await conn.fetchrow("SELECT id, title FROM pg_news WHERE id = $1", news_id)   # $1 is a parameter
    if row is None:
        raise HTTPException(404, "news not found")
    return dict(row)
```

The news title `Гривня зміцнилася` in the output means "The hryvnia got stronger".

```text
GET /news/1   → 200 {'id': 1, 'title': 'Гривня зміцнилася'}
GET /news/99  → 404 {'detail': 'news not found'}
GET /pool     → 200 {'size': 2, 'idle': 2, 'max': 10}
```

The pool is in `app.state`, not in a global variable: `lifespan` creates and closes it in the application's event loop, and tests get their own. Speed on the simplest query (the output says "2000 queries of one row each", and `останній результат` means "last result"):

```text
--- 7. asyncpg напряму і SQLAlchemy: 2000 запитів по одному рядку
    asyncpg pool      0.17 с, останній результат '1999'
    SQLAlchemy Core   0.58 с, останній результат '1999'
```

Over three runs it was 0.17–0.69 s for asyncpg and 0.58–1.35 s for SQLAlchemy Core: the SQLAlchemy overhead is 2–3 times on a query where the database does almost nothing. On real queries (indexes, `JOIN`, hundreds of rows) the time goes into the database, and the difference becomes a small part.

| | asyncpg directly | SQLAlchemy async (on top of asyncpg) |
|---|---|---|
| SQL | strings with `$1, $2` | `select()`, `insert()`, dialects |
| result | `Record` (like a `dict`) | `Row` or ORM objects |
| transaction | `async with conn.transaction()` | session, Unit of Work |
| SQLite in tests | no | yes, the same code |
| Alembic migrations, autogenerate | no models, so by hand | from `Base.metadata` |
| overhead | minimal | noticeable only on the simplest queries |

Use asyncpg directly for bottlenecks (bulk loading with `copy_records_to_table`, a hot endpoint) or for a service with a few queries. For an application with models, migrations and tests on SQLite, use SQLAlchemy.

asyncpg transactions have a quirk of their own (the output is about "rollback() after commit()"):

```text
--- 8. транзакція asyncpg: rollback() після commit()
    InterfaceError: cannot rollback; the transaction is already committed
    async with conn.transaction(): ok
```

`AsyncSession.rollback()` after `commit()` does nothing, but `Transaction.rollback()` in asyncpg is an error. A Unit of Work over asyncpg that "always does a rollback in `__aexit__`" will fail on every successful operation; `async with conn.transaction()` is more reliable, because it chooses between `COMMIT` and `ROLLBACK` itself.

## In News Hub { #news-hub }

```python title="steps/12_ci_cd/news_hub/db.py (fragment)"
def make_engine(url: str = DATABASE_URL, echo: bool = False, **options: Any) -> AsyncEngine:
    if url.startswith("postgresql"):
        return create_async_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True, echo=echo, **options)
    sqlite_engine = create_async_engine(url, echo=echo, **options)
```

What these three parameters mean is explained in [step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md#pool). This is how they work in the stack:

| Process | Pool | Where it comes from |
|---|---|---|
| `api` | up to 30 connections (`10 + 20`), `pool_pre_ping` | `engine = make_engine()` when `news_hub.db` is imported |
| `bot` (profile `polling`) | up to 30 more: a separate process means a separate `engine` | `python -m news_hub.bot` imports the same `db.py` |
| `migrate` | 1 connection, `poolclass=pool.NullPool` | `migrations/env.py`: a migration is a one-off action ([step 3](../tutorials/03_sqlalchemy_alembic/alembic.md#env)) |
| tests | `StaticPool` for in-memory SQLite | one connection keeps the database alive ([step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#test-db)) |

- **One API process per container.** The Dockerfile runs uvicorn without `--workers` (its comment says "in a container we scale by the number of containers (step 11), not by --workers inside"), and `WEB_CONCURRENCY` is 1 by default. Every added `api` container means up to 30 more connections: with `max_connections=100` the limit is three.
- **`pool_pre_ping=True`**: PostgreSQL in Compose restarts (`restart: unless-stopped`), and the first request after that must not be a 500.
- **`statement_timeout` and `pool_timeout` are not set**, so the defaults apply (no limit on query time and a 30 s wait for a connection).
- **Long external calls** are in background tasks with their own session. `run_analyze_job` does a `commit()` after every news item, so between LLM calls the connection goes back to the pool; only during the first call is the transaction after `find_unanalyzed` still open ([`jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/jobs.py)).

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| `create_async_engine` in every request | a new pool and a new connection every time, connections are not closed | one `engine` per process |
| the session is open during an LLM/HTTP call | `idle in transaction`, the pool is used up, `TimeoutError` | `commit()` before the long `await`, or a background task |
| `pool_size` × workers × containers > `max_connections` | `too many clients already` at a peak | calculate the maximum; PgBouncer |
| a huge pool "just in case" | the database is overloaded with parallel queries | size the pool for the real number of queries in the database at the same time |
| no `pool_pre_ping` after a database restart | the first request gets `connection is closed` → 500 | `pool_pre_ping=True` |
| the default 30 s `pool_timeout` under overload | requests hang for half a minute before the 500 | a few seconds |
| no `statement_timeout` | one slow query holds a connection for minutes | `server_settings={"statement_timeout": "…"}` |
| `engine.dispose()` not called on shutdown | the server closes the connections by timeout | `await engine.dispose()` in `lifespan` |
| in-memory SQLite with the default pool in tests | every connection is its own empty database | `StaticPool` |
| `NullPool` in the application | a new connection for every request (8–9 ms + a process on the server) | `NullPool` only for one-off scripts and migrations |
| a UoW over asyncpg with `rollback()` after `commit()` | `InterfaceError` on every successful operation | `async with conn.transaction()` |

## Debugging { #debugging }

- **Pool status**: `engine.pool.status()` shows the size, free, overflow and checked-out connections. Useful in a diagnostics endpoint or in the log under load.
- **Connections on the server**: `SELECT application_name, state, count(*) FROM pg_stat_activity GROUP BY 1, 2`. You set `application_name` in `connect_args={"server_settings": {"application_name": "news_hub-api"}}`, and then you can see how many each process holds. Many `idle in transaction` rows are sessions that did not close their transaction.
- **`TimeoutError: QueuePool limit … reached`**: first find out who is holding the connections (long queries, external calls inside a session, a session leak without `async with`), and only then make the pool bigger.
- **Pool events**: `event.listen(engine.sync_engine, "checkout", ...)` and `"checkin"`; the time between them shows how long an endpoint held a connection.
- **Pool logs**: `create_async_engine(url, echo_pool="debug")` prints every checkout, checkin, pre-ping and invalidate.

## Security { #security }

- **Using up the pool is a denial of service.** An endpoint that holds a connection during a slow external call lets a few requests stop the whole API. Timeouts (`pool_timeout`, `statement_timeout`), short transactions, a rate limit on expensive endpoints ([Part VIII](../08_security/README.md)).
- **The password in `DATABASE_URL`**: an address with a password must not get into the log, the error text or the `/health` response. SQLAlchemy's `str(engine.url)` masks the password (`postgresql+asyncpg://news:***@db/news_hub`), but `engine.url.render_as_string(hide_password=False)` and the `DATABASE_URL` string itself do not.
- **TLS to the database outside a local network**: for asyncpg, `connect_args={"ssl": ...}` (`ssl.SSLContext` or `"require"`). Inside the Compose network the database is not exposed to the outside.
- **Separate database users** for the API and for migrations: the API pool has no rights for `DROP TABLE`.

## Questions { #questions }

1. What does the pool do when all `pool_size` connections are checked out? And when all `max_overflow` ones are checked out too?
2. Why does `TimeoutError: QueuePool limit … reached` most often mean something other than "the pool is too small"?
3. What does `pool_pre_ping` give you, and what does it cost? How is it different from `pool_recycle`?
4. How many connections at most will 4 API containers with the News Hub settings open? What happens with `max_connections=100`?
5. How do you estimate the pool size you need?
6. Why do you need `statement_timeout` if there is `pool_timeout`?
7. When should you use asyncpg directly, and when SQLAlchemy?
8. Why do the Alembic migrations in News Hub work with `NullPool`?

??? success "Answers"

    1. It opens temporary connections above `pool_size` until it reaches `pool_size + max_overflow`. After that a request waits up to `pool_timeout` for one to be returned, then gets `TimeoutError`.
    2. More often connections are held for too long: a session open during an external call, a slow query without an index, a session without `async with`. A bigger pool only postpones the problem.
    3. It checks the connection before the checkout and replaces a dead one, so the first request after a database restart does not fail. The price is one round trip to the database per checkout. `pool_recycle` closes connections by age and does not help if the database was restarted earlier than that.
    4. 4 × (10 + 20) = 120 at a peak, which is more than 100: some connections will get `too many clients already`. Plus the bot, migrations and the superuser reserve.
    5. How many requests are in the database at the same time: requests per second × average time in the database per request, with room for peaks. Not the number of HTTP requests at the same time.
    6. `pool_timeout` limits the wait for a free connection, and `statement_timeout` limits the run of the query itself. Without it a slow query holds a connection as long as it likes, and that is exactly why others wait in the queue.
    7. asyncpg for bottlenecks and small services without models; SQLAlchemy when you need models, migrations with autogenerate, the same code for PostgreSQL and SQLite in tests. On real queries the difference in speed is small.
    8. A migration is a one-off action with one connection; it does not need a pool of permanent connections, and `NullPool` closes the connection right after the work.

## What's next { #next }

[Alembic migrations](migrations.md): how to change the schema of a production database without losing data and without stopping the API.

**Sources:** SQLAlchemy 2.0: [Connection Pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html) (the sections "Dealing with Disconnects" and "Using Connection Pools with Multiprocessing or os.fork()"), [Engine Configuration](https://docs.sqlalchemy.org/en/20/core/engines.html), [asyncpg dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#module-sqlalchemy.dialects.postgresql.asyncpg); asyncpg: [Connection Pools](https://magicstack.github.io/asyncpg/current/api/index.html#connection-pools), [Transactions](https://magicstack.github.io/asyncpg/current/api/index.html#transactions); PostgreSQL: [Connections and Authentication](https://www.postgresql.org/docs/current/runtime-config-connection.html), [Client Connection Defaults](https://www.postgresql.org/docs/current/runtime-config-client.html) (`statement_timeout`, `lock_timeout`, `idle_in_transaction_session_timeout`), [Monitoring — pg_stat_activity](https://www.postgresql.org/docs/current/monitoring-stats.html); [PgBouncer](https://www.pgbouncer.org/).
