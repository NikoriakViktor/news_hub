---
title: "SQLAlchemy Transactions: Rollback and Unit of Work"
description: "SQLAlchemy transactions in FastAPI: one transaction per request, rollback after an error, PendingRollbackError, SAVEPOINT, row locks and Unit of Work."
---

# SQLAlchemy Transactions: Rollback and Unit of Work

**In short.** A transaction joins several changes: either all of them are saved after `commit()`, or none after `rollback()`. In FastAPI it is convenient to open one session per request with a `yield` dependency. Unit of Work is the same principle for a whole scenario: the service sets the save boundary, not every function.

## Plain Python first { #plain-python }

Publishing a news item takes two writes: the item itself and a row in the log. Between them there is a check. With `sqlite3`, where every query is committed right away:

```python title="plain_tx.py"
import sqlite3

conn = sqlite3.connect(":memory:", isolation_level=None)   # every query is a separate COMMIT
conn.execute("CREATE TABLE news (id INTEGER PRIMARY KEY, title TEXT)")
conn.execute("CREATE TABLE log (news_id INTEGER, action TEXT)")


def publish(title: str) -> None:
    cur = conn.execute("INSERT INTO news (title) VALUES (?)", (title,))
    if "реклама" in title:                                   # a check between two writes
        raise ValueError("рекламу не публікуємо")
    conn.execute("INSERT INTO log VALUES (?, 'published')", (cur.lastrowid,))


try:
    publish("Купуйте! реклама")
except ValueError as e:
    print("помилка:", e)
print("news:", conn.execute("SELECT * FROM news").fetchall(), "| log:", conn.execute("SELECT * FROM log").fetchall())


def publish_safe(title: str) -> None:                        # fixed by hand
    conn.execute("BEGIN")
    try:
        publish(title)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


conn.execute("DELETE FROM news")
try:
    publish_safe("Купуйте! реклама")
except ValueError as e:
    print("помилка:", e)
print("news:", conn.execute("SELECT * FROM news").fetchall(), "| log:", conn.execute("SELECT * FROM log").fetchall())
```

In the output, `реклама` means "advertising", `помилка` means "error", `рекламу не публікуємо` means "we don't publish advertising", and `Купуйте!` is "Buy now!".

```text
помилка: рекламу не публікуємо
news: [(1, 'Купуйте! реклама')] | log: []
помилка: рекламу не публікуємо
news: [] | log: []
```

The first time the check failed, but the news item **stayed** in the database, without a log entry. The data went out of step. The second version fixes it with `BEGIN`, `COMMIT`, `ROLLBACK` by hand. But now you must not forget this wrapper in **every** function that writes to the database.

## How SQLAlchemy solves it { #solution }

The session is such a wrapper. `session.begin()` opens a transaction and does a `COMMIT` itself if the block passed without an exception, or a `ROLLBACK` if not:

```python title="sa_tx.py (fragment)"
async with Session() as session, session.begin():   # COMMIT or ROLLBACK by itself
    news = News(title=title)
    session.add(news)
    await session.flush()                             # INSERT, the id is already there
    if "реклама" in title:
        raise ValueError("рекламу не публікуємо")
    session.add(Log(news_id=news.id, action="published"))
```

```text
помилка: рекламу не публікуємо
news: 0 | log: 0
```

And in FastAPI you write this wrapper once, in the `get_db` dependency, and every request gets its own transaction automatically ([a session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md)).

## The problem { #problem }

An endpoint adds a news item and a log entry, and between them a check rejects the item. What is left in the database: nothing, a news item without a log entry, or both? After an `IntegrityError` the next query in the same session fails with a puzzling `PendingRollbackError`. Ten "+1 view" requests at the same time give +1, and not a single error. `SELECT … FOR UPDATE`, which was supposed to fix that, silently does not work on SQLite. You have to set transaction boundaries on purpose: where it starts, what goes into it, who does the `COMMIT` and what happens when two requests change the same row at the same time.

The examples are [`examples/databases/transactions_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/transactions_demo.py) and [`uow_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/uow_demo.py), SQLAlchemy 2.1.8, SQLite (aiosqlite) and PostgreSQL 16 (asyncpg). The SQL basics of transactions (`BEGIN`/`COMMIT`/`ROLLBACK`, ACID) are in [SQL Queries for an API](sql_for_api.md#transactions).

## Mental model { #mental-model }

A **Unit of Work**: all changes of one business operation are collected and committed together, with one `COMMIT`, or cancelled together. Step by step, for the operation "publish a news item and write it to the log":

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. async with uow"]
        direction LR
        a0["a session from the factory"] --> a1["news and audit<br>repositories on it"]
    end
    subgraph S1 ["2. work"]
        direction LR
        b0["news.add → INSERT news"] --> b1["audit.record<br>→ INSERT audit"]
    end
    subgraph S2 ["3. the service decides"]
        direction LR
        c0{"rule<br>satisfied?"} -- yes --> c1["uow.commit()<br>COMMIT"]
        c0 -- no --> c2["a Rejected exception<br>commit not called"]
    end
    subgraph S3 ["4. leaving async with"]
        direction LR
        d0["rollback()<br>after commit: nothing"] --> d1["close()<br>connection to the pool"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1,b0,b1 step
    class c0 decision
    class c1,d1 success
    class c2 error
    class d0 warning
```

The main rule is **safe by default**: leaving without an explicit `commit()` cancels everything. A forgotten `commit()` gives "nothing was saved" (you see it at once), not "half was saved" (you see it a month later).

`AsyncSession` itself already is a Unit of Work: it collects new and changed objects, `flush()` sends them to the database, `commit()` confirms them. The only question is **who** sets its boundaries: a FastAPI dependency for each request, or an explicit UoW class in the service.

## A transaction per request { #per-request }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../interactive/db_session_flow.html){ target=_blank }

In FastAPI the simplest thing is to tie the boundary to the HTTP request: a dependency with `yield` opens a session, the endpoint works, then `commit()` or `rollback()`. How this is done in News Hub, why the `COMMIT` must happen **before** the response (`Depends(get_db, scope="function")`) and why there is `flush()` in the endpoint is explained in step 3: [FastAPI get_db Dependency: SQLAlchemy Session per Request](../tutorials/03_sqlalchemy_alembic/session_per_request.md). When exactly the code after `yield` runs is in [Dependencies](../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

The same "all or nothing" without FastAPI is `session.begin()`:

```python title="transactions_demo.py (fragment)"
async with sessions() as session, session.begin():      # begin(): COMMIT at the end, ROLLBACK on an exception
    session.add(Source(name="lb.ua"))
    (await session.get(News, 1)).views = -5                # CHECK (views >= 0) will be violated on flush
```

The output is in Ukrainian: `у базі` means "in the database", `views новини 1` "views of news item 1".

```text
--- 1. все або нічого                                              (PostgreSQL)
    IntegrityError: new row for relation "news" violates check constraint "views_not_negative"
    lb.ua у базі: 0 | views новини 1: 540
```

The new source was not saved either: both changes are one transaction.

## A broken session: `PendingRollbackError` { #broken-session }

```python title="transactions_demo.py (fragment)"
session.add(Source(name="rbc.ua"))                          # a UNIQUE duplicate
try:
    await session.flush()
except IntegrityError as exc: ...
await session.get(News, 2)                                  # the same session, without rollback()
```

```text
--- 2. помилка flush ламає сесію до rollback()                     (PostgreSQL)
    flush:           IntegrityError: duplicate key value violates unique constraint "sources_name_key"
    наступний запит: PendingRollbackError: This Session's transaction has been rolled back due to a previous exception during flush. To begin a new 
    після rollback(): News(id=2, views=320)
```

After a `flush` error SQLAlchemy rolled back the transaction in the database, but the session "remembers" it: every next operation gives `PendingRollbackError` until you call `await session.rollback()`. It mirrors the behaviour of PostgreSQL (`current transaction is aborted`): you cannot go on working in a broken transaction.

The consequence for endpoints: you caught an `IntegrityError` → return a response (`409`) and **make no more queries in this session**. The `get_db` dependency will do a `rollback()` after the exception anyway. If after the error you do need to go on (skip a bad row and insert the rest), use a `SAVEPOINT`.

## `SAVEPOINT`: roll back a part { #savepoint }

```python title="transactions_demo.py (fragment)"
async with sessions() as session, session.begin():
    for name in ("lb.ua", "rbc.ua", "nv.ua"):                 # rbc.ua already exists
        try:
            async with session.begin_nested():                 # SAVEPOINT
                session.add(Source(name=name))
            saved += 1
        except IntegrityError:
            skipped += 1                                       # ROLLBACK TO SAVEPOINT: only this row
```

In the output, `додано 2, пропущено 1` means "2 added, 1 skipped", and `джерела` means "sources".

```text
--- 4. SAVEPOINT: зберегти добрі рядки, пропустити погані
    додано 2, пропущено 1
    джерела: ['rbc.ua', 'ukrinform', 'pravda', 'suspilne', 'lb.ua', 'nv.ua']
```

`begin_nested()` sets a savepoint inside the transaction; an error rolls back only to it, and the transaction and the session stay usable. The price is two extra statements (`SAVEPOINT`, `RELEASE`) per row; for a bulk insert `INSERT … ON CONFLICT DO NOTHING` is cheaper ([below](#on-conflict)).

!!! danger "SQLite: an outer `SAVEPOINT` does a `COMMIT`"
    The `sqlite3` driver (and `aiosqlite` on top of it) decides by itself when to send `BEGIN`, and it **does not send it before `SAVEPOINT`**. Then `SAVEPOINT` becomes the outer transaction, and its `RELEASE` is a `COMMIT`. In `uow_demo.py`: `begin_nested()` without an outer transaction, then one more `add` and a `rollback()`:

    ```text
    --- 3. SAVEPOINT без зовнішньої транзакції                     (SQLite)
        без виправлення            після rollback: news=1, audit=0
        з fix_sqlite_transactions  після rollback: news=0, audit=0
    ```

    (The output says "SQLite without BEGIN" and "after rollback()".) On PostgreSQL both show `news=0, audit=0`. We found this when the contract test "a rejected news item is not saved" failed only on SQLite. The fix is a recipe from the SQLAlchemy documentation: turn off transaction control in the driver and send `BEGIN` yourself ([`news_app/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/news_app/tables.py)):

    ```python
    @event.listens_for(engine.sync_engine, "connect")
    def _no_driver_transactions(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine.sync_engine, "begin")
    def _begin(conn):
        conn.exec_driver_sql("BEGIN")
    ```

## `expire_on_commit` { #expire-on-commit }

In the output, `у базі` again means "in the database".

```text
--- 3. expire_on_commit                                            (PostgreSQL)
    expire_on_commit=True  після commit item.views → MissingGreenlet: greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place? (B
    expire_on_commit=False після commit item.views = 982
    expire_on_commit=False, рядок змінили після commit: item.views = 982 | у базі: 0
```

- **`expire_on_commit=True` (the default)** marks all attributes of all objects of the session as expired after `commit()`: the next read loads them from the database again. In async, reading an attribute is not an `await`, so this is a `MissingGreenlet` (on SQLite, a `StatementError` with it inside). The typical case: an endpoint did a `commit()` and returns an object, and the `response_model` reads its fields.
- **`expire_on_commit=False`**: after `commit()` the object keeps the values that were in memory. That is why in async it is almost always set, and News Hub does so too ([step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md#db)).
- **The price of `False` is stale data.** Another request changed the row to 0, and the object shows 982. For a response "here is what we have just written" that is right. For the decision "may we withdraw more money" it is not: such a value is read from the database in the same transaction that writes it (`FOR UPDATE` or an atomic `UPDATE`, [below](#lost-update)), or with `await session.refresh(obj)`.

## Unit of Work as a class { #uow }

The `get_db` dependency is a good enough boundary while a transaction equals an HTTP request. You need an explicit UoW when the **service** sets the boundary: the same operation is called from an endpoint, a background task and a bot; one operation is several transactions; or the service is tested without a database. [`examples/databases/news_app/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/news_app/uow.py):

```python title="news_app/uow.py (fragment)"
class SqlUnitOfWork:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = session_factory

    async def __aenter__(self) -> Self:
        self._session = self._factory()
        self.news = SqlNewsRepository(self._session)
        self.audit = SqlAuditLog(self._session)
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        await self._session.rollback()          # after commit() it cancels nothing; without commit() it is a ROLLBACK
        await self._session.close()             # the connection goes back to the pool

    async def commit(self) -> None:
        await self._session.commit()
```

```python title="news_app/services.py (fragment)"
async def publish(uow: UnitOfWork, url: str, title: str) -> News:
    """Add a news item and a log entry: both or neither."""
    async with uow:
        item = await uow.news.add(url, title)
        await uow.audit.record("publish", item.id)
        if any(word in title.lower() for word in BANNED_WORDS):
            raise Rejected(title)              # after add and record: both must be cancelled
        await uow.commit()
        return item
```

- **The service knows neither SQL nor the session**, only `uow.news`, `uow.audit`, `uow.commit()`.
- **Two repositories, one session, one transaction.** This is exactly what a UoW does: repositories do not create sessions of their own.
- **`__aexit__` always does a `rollback()`.** In SQLAlchemy a `rollback()` after `commit()` does nothing. With asyncpg directly this is not so: `pool_demo.py` shows `InterfaceError: cannot rollback; the transaction is already committed`, so a UoW over `asyncpg` has to check whether there was a `commit`, or use `async with conn.transaction()`.
- **The endpoint** gets the UoW through `Depends(get_uow)`, and tests replace it with a fake ([`news_app/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/news_app/api.py)).

### A fake UoW must behave like a transaction { #fake-uow }

For service tests the UoW is replaced with an in-memory fake. A common fake: `commit()` sets a flag, `rollback` does nothing. `uow_demo.py` compares it with a fake that restores the state without `commit()`, and with the real `SqlUnitOfWork`:

In the output, `забув commit()` means "forgot commit()", `наївний фейк` "naive fake", `справжній` "real", `новин` "news items", `відхилена новина` "rejected news item".

```text
--- 1. сервіс забув commit(): скільки новин видно після
    NaiveFakeUnitOfWork  1
    FakeUnitOfWork       0
    SqlUnitOfWork        0
--- 2. модерація відхилила новину після add і record
    NaiveFakeUnitOfWork  новин: 1
    FakeUnitOfWork       новин: 0
    SqlUnitOfWork        новин: 0
```

The result is the same on SQLite and PostgreSQL. **The naive fake lies in both directions:** a service that forgot `commit()` "saves" the item with it (the test is green, in production there is no data), and a rejected item "stays" (the test is red, although the database would have rolled everything back). The `FakeUnitOfWork` in the example takes a snapshot of the state on entry and restores it if `commit()` was not called. How to check that a fake and the real implementation behave the same is in [The Repository pattern: contract tests](repository_pattern.md#contract-tests).

## Concurrent updates { #lost-update }

Ten "+1 view" requests at the same time. Three ways:

```python title="transactions_demo.py (fragment)"
async def read_modify_write(lock: bool) -> None:
    async with sessions() as session, session.begin():
        stmt = select(News).where(News.id == 1)
        item = await session.scalar(stmt.with_for_update() if lock else stmt)
        await asyncio.sleep(0.05)                              # the endpoint is still doing something
        item.views = item.views + 1

async def atomic() -> None:
    async with sessions() as session, session.begin():
        await session.execute(update(News).where(News.id == 1).values(views=News.views + 1))
```

In the outputs, `очікували +10, отримали` means "expected +10, got", `прочитати → +1 → записати` "read → +1 → write", and `було … стало` "was … became".

```text
--- 6. десять запитів одночасно: +1 перегляд кожен                 (PostgreSQL)
    прочитати → +1 → записати      було 540, 10 запитів → стало 541 (+1)
    SELECT … FOR UPDATE            було 541, 10 запитів → стало 551 (+10)
    UPDATE SET views = views + 1   було 551, 10 запитів → стало 561 (+10)
    SQL з with_for_update(): SELECT news.id  FROM news  WHERE news.id = $1::INTEGER FOR UPDATE
```

```text
--- 6. десять запитів одночасно: +1 перегляд кожен                 (SQLite)
    прочитати → +1 → записати      було 540, 10 запитів → стало 541 (+1)
    SELECT … FOR UPDATE            було 541, 10 запитів → стало 542 (+1)
    UPDATE SET views = views + 1   було 542, 10 запитів → стало 552 (+10)
    SQL з with_for_update(): SELECT news.id  FROM news  WHERE news.id = ?
```

```mermaid
sequenceDiagram
    participant A as request A
    participant B as request B
    participant DB as PostgreSQL

    A->>DB: SELECT views → 540
    B->>DB: SELECT views → 540
    A->>DB: UPDATE views = 541, COMMIT
    B->>DB: UPDATE views = 541, COMMIT
    Note over A,DB: two +1s, the database has 541: one update is lost
```

- **A lost update.** All ten read 540, each wrote 541. Not a single error: each transaction on its own is correct, and `READ COMMITTED` does not forbid this.
- **An atomic `UPDATE … SET views = views + 1`** is the best when the new value can be calculated in SQL: the database locks the row while updating and counts from the current value. One statement, no reading in Python.
- **`SELECT … FOR UPDATE`** (`with_for_update()`) locks the row until the end of the transaction: the second request **waits** at its `SELECT` until the first does a `COMMIT`, and then reads 541. It is needed when Python makes the decision: "withdraw if there is enough money", "assign if it is still free". A transaction with a lock must be short, with no external HTTP requests inside.
- **SQLite silently ignores `FOR UPDATE`**: SQLAlchemy does not even generate it (see the SQL above). A test on SQLite will show `+1` for the "fixed" code too. Concurrency is checked only on PostgreSQL.

### Check, then insert → `ON CONFLICT` { #on-conflict }

A variety of the same race is check-then-act: "check whether the `url` exists, and only then insert". Two requests at the same time both see "no", and the second fails on `UNIQUE`. A walk through with the output on both databases is in [step 3: "check, then insert"](../tutorials/03_sqlalchemy_alembic/checkpoint.md#find-bug-race). The solution is to give the check to the database in one statement:

```python title="transactions_demo.py (fragment)"
nothing = insert(News).values(rows).on_conflict_do_nothing(index_elements=["url"]).returning(News.id)
stmt = insert(News).values(...)
upsert = stmt.on_conflict_do_update(index_elements=["url"], set_={"title": stmt.excluded.title}) \
    .returning(News.id, News.title)
```

In the output, `вставлено` means "inserted"; the title `Нова новина` means "New news item", and `(оновлено)` means "(updated)".

```text
--- 5. ON CONFLICT: вставити або оновити одним оператором          (PostgreSQL)
    DO NOTHING  → вставлено id: [11]
    DO UPDATE   →  [(1, 'Гривня зміцнилася (оновлено)'), (13, 'Нова новина')]
```

- **`DO NOTHING`**: the duplicate is skipped; `RETURNING` returns the `id`s of inserted rows only. This is how `add_many` works in News Hub ([step 3](../tutorials/03_sqlalchemy_alembic/repository.md#add-many)).
- **`DO UPDATE` (upsert)**: the duplicate is updated; `excluded` holds the values we tried to insert. `RETURNING` returns both updated and inserted rows.
- On SQLite the same code (through `sqlite.insert`) gave `[10]` and `[(1, …), (11, 'Нова новина')]`: PostgreSQL takes a number from the `id` counter even for a row that then turns out to be a duplicate, so there you get 11 and 13.
- **For a single row from an endpoint** use `UNIQUE` + `IntegrityError` → `409`: the client has to know that their news item was not created.

## Isolation levels { #isolation }

In the output, `перше читання … друге` means "first read … second", and `чужий UPDATE того самого рядка` "another transaction's UPDATE of the same row".

```python title="transactions_demo.py (fragment)"
reader_engine = engine.execution_options(isolation_level=level)
async with AsyncSession(reader_engine) as reader, reader.begin():
    first = await reader.scalar(select(News.views).where(News.id == 2))
    await set_views(engine, 2, first + 100)                # another transaction changed the row and did a COMMIT
    second = await reader.scalar(select(News.views).where(News.id == 2))
```

```text
--- 7. рівні ізоляції                                              (PostgreSQL)
    READ COMMITTED   перше читання 320, друге 420
    REPEATABLE READ  перше читання 420, друге 420
    REPEATABLE READ + чужий UPDATE того самого рядка: DBAPIError: could not serialize access due to concurrent update
```

| Level (PostgreSQL) | What a transaction sees | The price |
|---|---|---|
| `READ COMMITTED` (default) | every statement sees the latest committed data; two `SELECT`s can give different results | lost updates are possible; the protection is an atomic `UPDATE` or `FOR UPDATE` |
| `REPEATABLE READ` | a snapshot at the moment of the first statement: a repeated read gives the same | on a write conflict, `could not serialize access`; the transaction has to be **repeated** |
| `SERIALIZABLE` | as if the transactions ran one after another | more serialization errors; repeating is mandatory |

`READ UNCOMMITTED` in PostgreSQL behaves like `READ COMMITTED`: PostgreSQL never shows other people's uncommitted changes. A report that reads several tables and must be consistent needs `REPEATABLE READ`. A higher level does not make the code correct by itself: it turns a silent race into an error that you have to handle by repeating the whole transaction (with a new session).

## In News Hub { #news-hub }

| Transaction boundary | Where | What is in it |
|---|---|---|
| HTTP request | `get_db` + `Depends(get_db, scope="function")` | all changes of the endpoint; `COMMIT` before the response ([step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md)) |
| background collection task | `run_scrape_job`: `async with session_factory() as session` | `insert_new` and `commit()`; the cache is cleared **after** the `COMMIT` |
| background LLM analysis | `run_analyze_job` | a `commit()` after **every** news item: a failure on the 30th does not cancel 29 analyses that are already paid for |
| a Telegram update | the bot's `InjectMiddleware` | a session and a `commit()` for every update, a UoW at middleware level |

The code is in [`steps/12_ci_cd/news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/jobs.py) and [`bot/middlewares.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/bot/middlewares.py). News Hub has no separate UoW class: the boundary is set by the place where the session is opened, and the repositories (`NewsRepository`, `SubscriptionRepository`) all get one session.

- **A background task opens its own session** (the request's session is already closed): `BackgroundTasks` run after the response, when `get_db` has already done the `COMMIT` and closed the session ([step 4](../tutorials/04_middleware_redis/background_jobs.md#endpoint)).
- **`expire_on_commit=False`**, which is why `run_analyze_job` reads `row.title` of the next news item after `commit()` without a `MissingGreenlet`.
- **Concurrency through the database**: duplicate news are filtered out by `ON CONFLICT (url) DO NOTHING`, duplicate subscriptions by `ON CONFLICT (chat_id, keyword)`; a single `POST /api/news` gets `IntegrityError` → `409`. News Hub needs neither `FOR UPDATE` nor `SAVEPOINT`: it has no "read, decide in Python, write" operations.

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| queries in a session after an `IntegrityError` | `PendingRollbackError` | `rollback()`, or a response without new queries; `SAVEPOINT` if you need to go on |
| `commit()` in every repository method | two changes of an operation become two transactions; half is saved | `commit()` at the operation boundary (dependency, UoW), the repository only does `flush()` |
| `expire_on_commit=True` in async and reading after `commit()` | `MissingGreenlet` | `expire_on_commit=False` or `refresh()` |
| a decision based on a value read before another request's `commit()` | a decision on stale data | `FOR UPDATE` or an atomic `UPDATE` in the same transaction |
| read → change in Python → write | a lost update, without errors | `UPDATE … SET x = x + 1`; `FOR UPDATE` |
| `with_for_update()` and tests only on SQLite | tests are green, there is no lock | concurrency tests on PostgreSQL |
| `SAVEPOINT` on SQLite without the driver fix | `RELEASE` does a `COMMIT`, `rollback()` does not cancel | the recipe with `isolation_level = None` and `BEGIN` in an event |
| "check whether it exists, then insert" | `IntegrityError` under parallel requests | `UNIQUE` + `ON CONFLICT`, or `IntegrityError` → `409` |
| an external HTTP call inside a transaction with `FOR UPDATE` | the row is locked for seconds, requests queue up | first the external call, then a short transaction |
| a fake UoW without rollback semantics | tests do not catch a forgotten `commit()` | a fake that restores the state without `commit()`; contract tests |
| `REPEATABLE READ` without repeating the transaction | the user sees a 500 on a conflict | repeat the operation with a new session (a few attempts) |

## Debugging { #debugging }

- **`echo=True`** shows `BEGIN (implicit)`, `SAVEPOINT`, `COMMIT`, `ROLLBACK`: where SQLAlchemy thinks the transaction boundaries are. That is its view, not the driver's: in the `SAVEPOINT` scenario on SQLite the log showed `BEGIN (implicit)` → `SAVEPOINT sa_savepoint_1` → `INSERT` → `RELEASE SAVEPOINT` → `ROLLBACK`, although the row was already saved. Check what is really in the database with a separate session after the operation.
- **Who is holding a transaction open**: in PostgreSQL `SELECT pid, state, xact_start, query FROM pg_stat_activity WHERE state LIKE 'idle in transaction%'`. A session that did a `SELECT` and is waiting for an external API is `idle in transaction`: it holds a connection from the pool and, with `FOR UPDATE`, a lock.
- **Who is blocking whom**: `SELECT pid, pg_blocking_pids(pid), query FROM pg_stat_activity WHERE cardinality(pg_blocking_pids(pid)) > 0`.
- **Protection from stuck transactions** is `idle_in_transaction_session_timeout` and `lock_timeout` in the PostgreSQL settings or in `connect_args={"server_settings": {...}}` ([SQLAlchemy Connection Pool: pool_size and max_overflow](connection_pool.md#timeouts)).
- **Reproduce races** with `asyncio.gather` over several separate sessions and `asyncio.sleep` between the read and the write, as in `transactions_demo.py`. A single user in tests will not show them.

## Security { #security }

- **Integrity is security.** A double charge, two registrations with one email, a subscription that "disappeared" are results of races. Invariants that must always hold belong in the schema (`UNIQUE`, `CHECK`), not only in a Python check before the write.
- **Long transactions are a road to denial of service.** An endpoint that holds a `FOR UPDATE` on a row while it waits for a slow external service lets a few requests block the work of all the others. Use timeouts (`lock_timeout`, `statement_timeout`) and short transactions.
- **A conflict message without internal details.** Don't give the client `could not serialize access` or the text of an `IntegrityError`: send `409` with your own text, and put the details in the log.

## Questions { #questions }

1. What is a Unit of Work, and why is `AsyncSession` already one? When do you need a separate UoW class?
2. Why does the next query in the same session give `PendingRollbackError` after an `IntegrityError`, and what do you do about it?
3. What does `begin_nested()` do, and what is the trap on SQLite?
4. Why is `expire_on_commit=False` almost always used in async, and what is its price?
5. Ten "+1"s at the same time gave +1. Why is there no error, and which two ways fix it?
6. Why does a test of `with_for_update()` on SQLite not prove that the lock works?
7. How does `READ COMMITTED` differ from `REPEATABLE READ`, and what must you do with `could not serialize access`?
8. Why is a fake UoW whose `commit()` only sets a flag a bad fake?

??? success "Answers"

    1. All changes of one operation are committed together or cancelled together. `AsyncSession` collects changes and commits them with one `commit()`. A separate class is needed when the service sets the transaction boundary, not the HTTP request: the same operation from an endpoint, a task and a bot, or service tests without a database.
    2. After a `flush` error the transaction in the database is rolled back, and the session requires an explicit `rollback()` before doing anything else (like `current transaction is aborted` in PostgreSQL). Return a response without new queries (the dependency will do the `rollback()`), or wrap the risky operation in a `SAVEPOINT`.
    3. It sets a `SAVEPOINT`: an error rolls back only to it, and the transaction goes on. On SQLite the driver does not send `BEGIN` before `SAVEPOINT`, and the `RELEASE` of an outer `SAVEPOINT` becomes a `COMMIT`: a later `rollback()` will not cancel it. The fix is `isolation_level = None` and `BEGIN` in the `begin` event.
    4. With `True`, reading an attribute after `commit()` needs SQL, and in async that is a `MissingGreenlet`. The price of `False` is that the object may show stale values if someone else changed the row.
    5. Each transaction read 540 and wrote 541: each is correct on its own, and `READ COMMITTED` allows it. An atomic `UPDATE … SET views = views + 1`, or `SELECT … FOR UPDATE` before the change.
    6. SQLite does not support `FOR UPDATE`, and SQLAlchemy does not generate it: the query runs without a lock, so the "fixed" code gives the same +1.
    7. `READ COMMITTED` sees the latest committed data at every statement; `REPEATABLE READ` sees a snapshot from the start of the transaction. On a write conflict `REPEATABLE READ` raises a serialization error: the whole operation has to be repeated with a new transaction.
    8. It does not cancel changes without `commit()`: a service that forgot `commit()` passes the test although nothing will be saved in the database, and the test does not "see" the rollback after an error.

## What's next { #next }

[Django ORM and SQLAlchemy](orm_architecture.md): run two inserts in both ORMs and check under which conditions a rejected news item stays in the database.

**Sources:** SQLAlchemy 2.0: [Transactions and Connection Management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html) (the section "Using SAVEPOINT"), [Session Basics — Committing / Rolling Back](https://docs.sqlalchemy.org/en/20/orm/session_basics.html), [SQLite — Serializable isolation / Savepoints / Transactional DDL](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#serializable-isolation-savepoints-transactional-ddl), [PostgreSQL — INSERT…ON CONFLICT (Upsert)](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html#insert-on-conflict-upsert); PostgreSQL: [Transaction Isolation](https://www.postgresql.org/docs/current/transaction-iso.html), [Explicit Locking](https://www.postgresql.org/docs/current/explicit-locking.html), [SELECT — The Locking Clause](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE); Martin Fowler: [Unit of Work](https://martinfowler.com/eaaCatalog/unitOfWork.html).
