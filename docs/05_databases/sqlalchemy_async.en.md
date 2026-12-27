---
title: "FastAPI SQLAlchemy Async: AsyncSession and selectinload"
description: "FastAPI with async SQLAlchemy: create_async_engine, AsyncSession, select, why lazy loading fails, N+1, selectinload vs joinedload and bulk inserts."
---

# FastAPI SQLAlchemy Async: AsyncSession and selectinload

**In short.** For async work create `create_async_engine` with the `asyncpg` or `aiosqlite` driver and an `async_sessionmaker`, and run queries with `await session.execute(select(...))`. Load relationships in advance with `selectinload`: touching a relationship that is not loaded raises an error in async code.

In the [lab](session_lab.md) you saw two SELECT statements for a newsroom and its news items. What happens to the number of queries when there are a hundred newsrooms?

## Plain Python first { #plain-python }

The Python standard library has an SQLite driver, `sqlite3`. Let's save two news items and find the Ukrainian ones:

```python title="plain_sql.py"
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE news (id INTEGER PRIMARY KEY, title TEXT NOT NULL, lang TEXT NOT NULL)")
conn.executemany("INSERT INTO news (title, lang) VALUES (?, ?)",
                 [("Курс гривні на сьогодні", "uk"), ("Погода в Києві", "ru")])

lang = "uk"
rows = conn.execute("SELECT id, title, lang FROM news WHERE lang = ?", (lang,)).fetchall()
print("1. рядки:", rows)                                          # tuples
news = [{"id": r[0], "title": r[1], "lang": r[2]} for r in rows]  # into dictionaries, by hand
print("2. словник:", news[0]["title"])

lang = "uk' OR '1'='1"                                            # a "language" sent by an attacker
print("3. f-рядок:", conn.execute(f"SELECT id FROM news WHERE lang = '{lang}'").fetchall())
```

In the output, `рядки` means "rows" and `словник` means "dictionary"; the titles are "Today's hryvnia rate" and "Weather in Kyiv".

```text
1. рядки: [(1, 'Курс гривні на сьогодні', 'uk')]
2. словник: Курс гривні на сьогодні
3. f-рядок: [(1,), (2,)]
```

It works, but:

- **the result is tuples**: is `r[1]` the title? To get `news["title"]` you translate by hand;
- **SQL is a string**: one typo in a column name, and you see the error only when the query runs;
- **an f-string opens the door to injection**: in line 3 the "language" `uk' OR '1'='1` returned **all** the news;
- **every database has its own SQL**: SQLite expects `?`, the PostgreSQL driver uses a different parameter notation;
- **`sqlite3` is synchronous**: inside `async def` it stops the whole server while it waits for the database.

## How SQLAlchemy solves it { #solution }

A table is described by a class, and a query is built from Python expressions:

```python title="sa_sql.py (fragment)"
class NewsRow(Base):
    __tablename__ = "news"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str]
    lang: Mapped[str]


stmt = select(NewsRow).where(NewsRow.lang == "uk")
rows = (await session.scalars(stmt)).all()
```

```text
1. SQLite:     SELECT news.id, news.title, news.lang  FROM news  WHERE news.lang = ?
   PostgreSQL: SELECT news.id, news.title, news.lang  FROM news  WHERE news.lang = %(lang_1)s::VARCHAR
2. об'єкти: Курс гривні на сьогодні | NewsRow
3. та сама «мова»: []
```

| Plain `sqlite3` | SQLAlchemy |
|---|---|
| SQL as a string | SQL from the expressions `select(...).where(...)`; a mistake in a column name shows at once |
| tuples, translation by hand | `NewsRow` objects: `rows[0].title` |
| f-string → injection | a value is always a separate parameter: the "language" `uk' OR '1'='1` found `[]` |
| its own SQL for every database | one expression → SQL for the dialect (line 1) |
| a synchronous driver | an async engine (`aiosqlite`, `asyncpg`) does not block the server |

SQL has not gone anywhere: SQLAlchemy **builds** it for you. You can always look at it, with `echo=True` or `str(stmt.compile(...))`.

## The problem { #problem }

Text SQL can be run with parameters. The risk of injection appears when data from a request is put straight into the text of a command. Core builds SQL from Python expressions, and the ORM connects rows with objects. In async FastAPI there are also traps that synchronous code does not have: accessing an unloaded relationship `news.source`, which in Django or synchronous SQLAlchemy would quietly run SQL, fails here with `MissingGreenlet`, and the "fix" inside a loop turns into N+1. This page is about how the engine, connection and session are built, how Core differs from the ORM and how to load relationships so that there are two queries, not five hundred and one.

The examples are [`examples/databases/sqlalchemy_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/sqlalchemy_demo.py) with the models from [`models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/models.py): `Source` and `News` (a news item) with a one-to-many relationship. They were run with SQLAlchemy 2.1.8 on SQLite (aiosqlite) and PostgreSQL 16 (asyncpg); where the output differs, both are shown.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    E["AsyncEngine<br>one per process"] --> P["connection pool"]
    P --> C["AsyncConnection<br>Core: Row objects"]
    P --> S["AsyncSession<br>ORM: one per request"]
    S --> M["identity map<br>row ↔ object"]
    S --> U["unit of work<br>changes → INSERT/UPDATE"]
    U --> T["COMMIT / ROLLBACK"]

    class E,P step
    class C,S decision
    class M,U warning
    class T success
```

| Object | What it is | How many |
|---|---|---|
| `AsyncEngine` (`create_async_engine`) | dialect + driver + **connection pool** | one per process ([SQLAlchemy Connection Pool: pool_size and max_overflow](connection_pool.md)) |
| `AsyncConnection` (`engine.connect()`, `engine.begin()`) | one connection from the pool; runs Core queries, returns `Row` | for the time of the operation |
| `async_sessionmaker` | a session factory with settings (`expire_on_commit`, `autoflush`) | one |
| `AsyncSession` | the **workplace**: holds the transaction, the identity map and the list of changes | one per HTTP request ([SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md)) |

A session does not hold a connection all the time: it takes one from the pool at the first query and gives it back after `commit()`/`rollback()`/`close()`.

## Core and the ORM { #core-orm }

SQLAlchemy is two layers. **Core** works with tables and rows: `select(table.c.id)`, `insert(table)`, the result is a `Row` (similar to a named tuple). The **ORM** works with classes: `select(News)` returns `News` objects, and the session watches their changes. The ORM is built on top of Core, and both use the same `select()` function.

```python title="sqlalchemy_demo.py (fragment)"
news_table = News.__table__
async with engine.connect() as conn:                      # Core: a connection, no session
    result = await conn.execute(
        select(news_table.c.id, news_table.c.title).where(news_table.c.lang == "ru").order_by(news_table.c.id))
    raw = await conn.execute(text("SELECT count(*) FROM news WHERE views > :min"), {"min": 500})

async with sessions() as session:                         # ORM: a session
    objs = (await session.scalars(select(News).where(News.lang == "ru").order_by(News.id))).all()
    pairs = (await session.execute(select(News.lang, func.count()).group_by(News.lang).order_by(News.lang))).all()
    both = (await session.execute(select(News, Source.name).join(News.source).where(News.id == 1))).one()
```

In the output, `рядок` means "row", `параметром` "parameter" and `стовпці` "columns".

```text
--- 1. Core: таблиці й рядки
   рядок Core: (2, 'Курс евро снизился') | тип: Row | row.title: Курс евро снизился
   text() з параметром: 5
--- 2. ORM: об'єкти, scalars, execute
   scalars(select(News)): [News(id=2, views=320), News(id=5, views=450)]
   execute(select(стовпці)): [('en', 1), ('ru', 2), ('uk', 6)]
   execute(select(News, Source.name)): (News(id=1, views=540), 'rbc.ua')
```

| Method | Returns | When |
|---|---|---|
| `session.scalars(select(News))` | the first column of every row: `News` objects | a list of entities |
| `session.scalar(select(...))` | one value or `None` | `count(*)`, one object |
| `session.execute(select(a, b))` | `Row`s with several columns | aggregates, "object + column" pairs |
| `session.get(News, 1)` | an object by primary key or `None` | "find it or 404" |
| `result.all()` / `.one()` / `.one_or_none()` / `.first()` | a list / exactly one / one or `None` / the first | `.one()` raises an exception if the number of rows is not 1 |

**When Core.** Bulk operations without objects (`insert(...).values([...])` for thousands of rows, `update(...).where(...)`, reports with `GROUP BY`) are faster and clearer without the ORM: no objects are created and the identity map does not work. News Hub does just that: `add_many` is one Core `INSERT … ON CONFLICT`, `stats` is a `GROUP BY` ([step 3](../tutorials/03_sqlalchemy_alembic/repository.md#sql)). **When the ORM**: when you need an object, to read it, change an attribute, return it in a `response_model`.

!!! note "The 2.0 style"
    `session.query(News).filter(...)` is the old API (1.x). `AsyncSession` does not have it; in new code use only `select()` + `session.scalars()`/`execute()`.

## Identity map { #identity-map }

In the output, `запитів` means "queries".

```text
--- 3. identity map: один рядок — один об'єкт у сесії
   get(1) is get(1): True | select(...) is get(1): True | SQL-запитів: 2
   після views = 999 і нового SELECT: 999 (autoflush відправив UPDATE до SELECT)
```

- **In one session, one row is one object.** The second `get(1)` did not go to the database: the object is already in the identity map. `select(...)` did (2 queries), but returned **the same** object.
- **`select` does not overwrite a changed object with data from the database.** We changed `views` in memory, and a new `SELECT` showed 999. `autoflush` (on by default) did its job here: before the query the session sent an `UPDATE`. News Hub creates sessions with `autoflush=False` and calls `flush()` explicitly ([step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#flush)).
- **The identity map lives within a session.** Another session (another request) gets its own object. That is why a session is not cached between requests: it would return stale data and grow in memory.

## Lazy loading in async { #lazy-loading }

A `relationship()` is **lazy** by default (`lazy="select"`): `news.source` is not loaded together with the news item, it runs a `SELECT` at the moment of the first access. In synchronous code you don't notice this. In async, accessing an attribute is not an `await`, and SQL cannot be run:

```python title="sqlalchemy_demo.py (fragment)"
item = await session.get(News, 1)
print(item.source)                                   # SQL is needed, and there is no await
print(await item.awaitable_attrs.source)             # explicit lazy loading
await session.refresh(item, ["source"])              # or load the attribute and then read it as usual
strict = await session.scalar(select(News).where(News.id == 2).options(raiseload("*")))
print(strict.source)
```

In the output, `після` means "after".

```text
--- 4. ліниве завантаження в async                                     (PostgreSQL)
   item.source          MissingGreenlet: greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place? (Backgr
   awaitable_attrs      Source('rbc.ua')
   після refresh        Source('rbc.ua')
   raiseload('*')       InvalidRequestError: 'News.source' is not available due to lazy='raise'
```

On SQLite the first error is wrapped differently, `StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has not been called…`, and a `RuntimeWarning: coroutine 'Connection.cursor' was never awaited` appears in stderr. The cause is the same.

### How it works { #greenlet }

The SQLAlchemy ORM is written synchronously. `AsyncSession` runs it inside a **greenlet** (a light stack switcher): when the synchronous ORM code needs the database, the greenlet hands control back to the driver's `await`. This works only inside calls that started with `await session....`. Accessing an attribute is ordinary Python, not an `await`; no greenlet is running, and SQLAlchemy answers with `MissingGreenlet` ("was IO attempted in an unexpected place?"). That is why `greenlet` is a required dependency of async SQLAlchemy: you install `sqlalchemy[asyncio]`. SQLAlchemy 2.1 no longer installs it by itself: in a clean environment without `[asyncio]` the very first `create_async_engine` gives `ImportError: The SQLAlchemy asyncio module requires that the Python 'greenlet' library is installed`.

| Way | What it does | When |
|---|---|---|
| `options(selectinload(...))`, `joinedload(...)` | load the relationship in the same query | **by default**: you know in advance that the relationship is needed |
| `await obj.awaitable_attrs.rel` | lazy loading with `await` (needs `AsyncAttrs` in `Base`) | rarely, for one object; in a loop it is N+1 |
| `await session.refresh(obj, ["rel"])` | load the attribute(s) | after `commit` with `expire_on_commit=True`, for one object |
| `relationship(lazy="raise")` / `options(raiseload("*"))` | any lazy access is a clear error | so that a forgotten `selectinload` fails in tests, not in `response_model` |

The same happens when the relationship is read not by your code but by Pydantic: a `response_model` with a nested model and `from_attributes=True` accesses `post.author` and gets `MissingGreenlet` (or `DetachedInstanceError` if the session is already closed), wrapped in `ResponseValidationError` → 500. A walk through with the output is in [`from_attributes` and SQLAlchemy](../02_typing_and_pydantic/config_dict.md#from-attributes).

### A SQL expression in an attribute { #expression-attribute }

```python
row = await session.get(News, 1)
row.views = News.views + 1                          # UPDATE … SET views = views + 1 on flush
```

```text
--- 9. SQL-вираз в атрибуті: row.views = News.views + 1
   до flush:     BinaryExpression news.views + :views_1
   після flush:  MissingGreenlet: greenlet_spawn has not been called; can't call await_() here. Was IO attempted in an unexpected place? (Backgr
   після refresh: 541
```

You can assign a SQL expression to an attribute, and `flush` will send an atomic `UPDATE … SET views = views + 1`. But until `flush` the attribute holds not a number but an expression (`int(row.views)` or `row.views or 0` give `TypeError`), and after `flush` the attribute is **expired**: SQLAlchemy does not know which value the database computed and wants to read it again, which in async is `MissingGreenlet` again. If you need the value, use `await session.refresh(row, ["views"])`. It is simpler to write `update(News).where(...).values(views=News.views + 1)`: it is the same atomic `UPDATE`, and SQLAlchemy updates the object in the session itself ([SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#lost-update)).

## N+1 and loading strategies { #n-plus-one }

What N+1 is and what it costs on 500 sources is in [SQL Queries for an API](sql_for_api.md#n-plus-one). Here is which queries each strategy builds.

```python title="sqlalchemy_demo.py (fragment)"
sources = (await session.scalars(select(Source).order_by(Source.id))).all()
counts = {s.name: len(await s.awaitable_attrs.news) for s in sources}           # 1 + N

result = await session.scalars(select(Source).options(selectinload(Source.news)).order_by(Source.id))
result = await session.scalars(select(Source).options(joinedload(Source.news)).order_by(Source.id))
sources = result.unique().all()
```

In the output, `SQL-запитів` means "SQL queries".

```text
--- 5. N+1: джерела і їхні новини (один-до-багатьох)                   (PostgreSQL)
   awaitable_attrs у циклі: {'rbc.ua': 4, 'ukrinform': 3, 'pravda': 2, 'suspilne': 0} | SQL-запитів: 5
   selectinload            {'rbc.ua': 4, 'ukrinform': 3, 'pravda': 2, 'suspilne': 0} | SQL-запитів: 2
      SQL: SELECT sources.id, sources.name FROM sources ORDER BY sources.id
      SQL: SELECT news.source_id, news.id, news.url, news.title, news.lang, news.views, news.scraped_at FROM news WHERE news.source_id IN ($1::INTEGER, $2::INTEGER, $3::INTEGER, $4::INTEGER) ORDER BY news.id
   joinedload              {'rbc.ua': 4, 'ukrinform': 3, 'pravda': 2, 'suspilne': 0} | SQL-запитів: 1
      SQL: SELECT sources.id, sources.name, news_1.id AS id_1, news_1.source_id, news_1.url, news_1.title, news_1.lang, news_1.views, news_1.scraped_at FROM sources LEFT OUTER JOIN news AS news_1 ON sources.id = news_1.source_id ORDER BY sources.id, news_1.id
   joinedload без unique(): InvalidRequestError: The unique() method must be invoked on this Result, as it contains results that include joined eager loads aga
```

Step by step, what `selectinload(Source.news)` does:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. the main query"]
        direction LR
        a0["SELECT … FROM sources"] --> a1["4 Source objects<br>id 1, 2, 3, 4"]
    end
    subgraph S1 ["2. collect the keys"]
        direction LR
        b0["ids of the loaded<br>sources"] --> b1["IN (1, 2, 3, 4)"]
    end
    subgraph S2 ["3. the second query"]
        direction LR
        c0["SELECT … FROM news<br>WHERE source_id IN (…)"] --> c1["9 News objects"]
    end
    subgraph S3 ["4. sort them by source"]
        direction LR
        d0["rbc.ua: 4 · ukrinform: 3<br>pravda: 2 · suspilne: 0"] --> d1["s.news are ready<br>without await"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,b0,c0 step
    class a1,c1 warning
    class b1 decision
    class d0 step
    class d1 success
```

| | `selectinload` | `joinedload` |
|---|---|---|
| queries | 2 (one more for each level of relationships) | 1 |
| SQL | a second `SELECT … WHERE fk IN (…)` | `LEFT OUTER JOIN` in the main query |
| collections (one-to-many) | **recommended**: parent rows are not duplicated | every source is repeated as many times as it has news items; needs `.unique()` |
| many-to-one (`news.source`) | works | **recommended**: one `JOIN`, the number of rows does not grow |
| with `LIMIT` | `LIMIT` on the main query, as you expect | SQLAlchemy wraps the main query in a subquery (section 7 below) |
| large `IN` | split into batches of 500 keys | — |

### Many-to-one and the identity map { #many-to-one }

```text
--- 6. N+1: новини і їхнє джерело (багато-до-одного)
   9 новин, 3 різні джерела | SQL-запитів: 4
```

Not 1 + 9 but 1 + 3: many-to-one lazy loading first looks for the object by primary key in the identity map and goes to the database only for sources that are not there yet. On test data with a few sources N+1 is therefore almost invisible, while on real data, where every news item has its own author, it appears. Count the queries at real volumes.

### `LIMIT` and `joinedload` of a collection { #joinedload-limit }

```text
--- 7. LIMIT і joinedload колекції
   2 джерела: {'rbc.ua': 4, 'ukrinform': 3}
      SQL: SELECT anon_1.id, anon_1.name, news_1.id AS id_1, news_1.source_id, news_1.url, news_1.title, news_1.lang, news_1.views, news_1.scraped_at FROM (SELECT sources.id AS id, sources.name AS name FROM sources ORDER BY sources.id LIMIT $1::INTEGER) AS anon_1 LEFT OUTER JOIN news AS news_1 ON anon_1.id = news_1.source_id ORDER BY anon_1.id, news_1.id
```

A `LIMIT 2` with a plain `JOIN` would cut **result rows**, that is, two news items, not two sources. SQLAlchemy knows this and moves the `LIMIT` into a subquery. The result is correct, but the query is more complex, and on large tables its plan is worth a look. For pages of collections with relationships, use `selectinload`.

## Bulk writes { #bulk }

In the output, `рядків` means "rows".

```python
new_ids = (await session.scalars(insert(Source).returning(Source.id), [{"name": "lb.ua"}, {"name": "nv.ua"}])).all()
```

```text
--- 8. insert(...).returning і ORM-масовий запис
   insert().returning(id): [5, 6]
```

`session.add()` for thousands of objects means thousands of objects in memory and in the identity map. `session.execute(insert(Model), [dict, dict, …])` (ORM bulk insert) sends one `INSERT` per batch and with `.returning()` returns the `id`s. For "insert if it does not exist" use `postgresql.insert(...).on_conflict_do_nothing()` ([SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#on-conflict)).

## In News Hub { #news-hub }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../interactive/db_session_flow.html){ target=_blank }

`db.py` and `tables.py` of step 3 are explained in [SQLAlchemy Create Table Example with an Async Engine](../tutorials/03_sqlalchemy_alembic/engine_and_table.md): the address from `DATABASE_URL`, one `engine` per process, `async_sessionmaker(engine, expire_on_commit=False, autoflush=False)`, `NewsRow` on `Mapped[...]`.

| From this page | In News Hub |
|---|---|
| Core for bulk operations | `add_many`/`insert_new` is one `INSERT … ON CONFLICT … RETURNING`; `stats` is a `GROUP BY`; `clear` is `delete(NewsRow).returning(NewsRow.id)` |
| ORM for one object | `BaseRepository.get` → `session.get`; `PATCH` changes attributes of the object, `commit()` sends the `UPDATE` ([step 3](../tutorials/03_sqlalchemy_alembic/crud.md#patch)) |
| `scalars(select(...))` | `find`, `search`, `latest`, `find_unanalyzed` |
| `autoflush=False` + an explicit `flush()` | `BaseRepository.add` ([step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#flush)) |
| relationships, `selectinload`, N+1 | **none**: News Hub has no `relationship()` and no foreign keys, `NewsRow`, `SourceRow`, `SubscriptionRow` are independent tables, so a `MissingGreenlet` from a lazy relationship cannot happen here |
| `from_attributes` | `NewsOut` is built from `NewsRow` ([step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md#two-models)), without nested models |

If a relationship appears in News Hub (for example `news.source_id → sources.id` and `relationship()`), the rule from this page is: `lazy="raise"` in the model, and `selectinload`/`joinedload` in every repository query that returns data for a `response_model`.

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| `news.source` without loading it in async | `MissingGreenlet` (SQLite: `StatementError` with it inside) | `selectinload`/`joinedload`; `lazy="raise"` so that the error is clear |
| a `response_model` with a nested model, the relationship not loaded | `ResponseValidationError` → 500 | `options(selectinload(...))` in the repository query |
| `await s.awaitable_attrs.rel` in a loop | N+1 | one loading option for the whole query |
| `joinedload` of a collection without `.unique()` | `InvalidRequestError: The unique() method must be invoked…` | `.unique()` or `selectinload` |
| `joinedload` of a collection with `LIMIT` | a complex subquery | `selectinload` |
| `session.query(...)` in async | `AttributeError`: `AsyncSession` does not have it | `select()` + `scalars()` |
| `sqlalchemy` without `[asyncio]` (SQLAlchemy 2.1) | `ImportError: … requires that the Python 'greenlet' library is installed` | `sqlalchemy[asyncio]` in `requirements.txt` |
| a session in a global variable or a cache | the data of one request is visible in another; the identity map grows | a session per request through `Depends` |
| one `AsyncSession` in several concurrent tasks (`asyncio.gather`) | the SQLAlchemy documentation forbids it: the session state is not designed for parallel calls | a separate session per task |
| `row.views = News.views + 1` and then reading `row.views` | an expression until `flush`, `MissingGreenlet` after it | `update(...).values(views=News.views + 1)` or `refresh` |
| the ORM for a bulk insert of thousands of rows | thousands of objects, slow | `session.execute(insert(Model), [...])` |

## Debugging { #debugging }

- **`echo=True`** in `create_async_engine` prints every SQL statement with its parameters. In tests it is handier to count: `event.listen(engine.sync_engine, "before_cursor_execute", ...)`, which is how `count_queries` in the example shows `SQL-запитів: 5` ("SQL queries: 5"). A test "the endpoint makes no more than 2 queries" catches N+1 before production.
- **`MissingGreenlet`**: in the traceback find the line of your own code above `sqlalchemy/orm/attributes.py`: it is the attribute that was read without loading. Often it is not your line but Pydantic in the `response_model`.
- **`RuntimeWarning: coroutine 'Connection.cursor' was never awaited`** on SQLite is a consequence of `MissingGreenlet`, not a separate problem.
- **`DetachedInstanceError`**: an object is read after the session was closed: the session closed before Pydantic built the response, or the object was passed into a background task. Pass the `id` to the background, not the ORM object.
- **SQL without a database**: `print(stmt.compile(dialect=postgresql.dialect()))`, or with `compile_kwargs={"literal_binds": True}` to see the values instead of `$1`.
- **The state of an object**: `sqlalchemy.inspect(obj)`: `.persistent`, `.detached`, `.expired_attributes`, `.unloaded` (which relationships are not loaded yet).

## Security { #security }

- **`text()` only with parameters** (`:name` + a dictionary). `select().where(News.lang == value)` parametrizes by itself. A demonstration of injection through an f-string in `text()` is in [SQL Queries for an API](sql_for_api.md#security).
- **`literal_binds=True` only for debugging.** It inserts values into the SQL text; running such a string with user data is the same injection.
- **Don't return an ORM object as it is.** A `response_model` with an explicit list of fields is a filter: `password_hash` is in the row but not in the response ([`from_attributes`](../02_typing_and_pydantic/config_dict.md#from-attributes)). An ORM object converted through `__dict__` or `jsonable_encoder` without a model returns everything that is loaded.
- **Lazy loading is also a data leak.** A relationship that Pydantic "read in" through `from_attributes` (in synchronous code this does not fail) can return related objects that the endpoint did not intend to show. `lazy="raise"` makes every load explicit.

## Questions { #questions }

1. How do `AsyncEngine`, `AsyncConnection` and `AsyncSession` differ, and how many of each should there be?
2. When Core and when the ORM? Give an example from News Hub for each.
3. Why does the second `session.get(News, 1)` not make a query, while `select(News).where(News.id == 1)` does, but returns the same object?
4. Why does `news.source` work in synchronous code but give `MissingGreenlet` in async?
5. How does `selectinload` differ from `joinedload` in queries and result? Which do you take for a collection, and which for many-to-one?
6. Why did N+1 for `news.source` on 9 news items give 4 queries, not 10?
7. Why use `relationship(lazy="raise")` if the relationship has to be loaded anyway?
8. What is in `row.views` after `row.views = News.views + 1`, before and after `flush`?

??? success "Answers"

    1. The engine is the connection pool and the dialect, one per process. A connection is one connection for Core queries, for the time of an operation. A session is the ORM workplace with an identity map and a transaction, one per HTTP request.
    2. Core for bulk operations and reports without objects: `add_many` (`INSERT … ON CONFLICT`), `stats` (`GROUP BY`). The ORM when you need an object: `get` for "find it or 404", `PATCH` by changing attributes.
    3. `get` first looks in the identity map by primary key. `select` always goes to the database, but for a row that is already in the session it returns the existing object (and does not overwrite its unsaved changes).
    4. Lazy loading runs SQL at the moment the attribute is accessed. In async, SQL can be run only through `await`, and accessing an attribute is not an `await`; the greenlet through which SQLAlchemy calls the async driver is not running.
    5. `selectinload`: 2 queries (the second with `IN (…)`), parent rows are not duplicated: for collections. `joinedload`: 1 query with `LEFT OUTER JOIN`; for collections it duplicates parent rows (needs `.unique()`) and complicates `LIMIT`; for many-to-one it is the best.
    6. Many-to-one lazy loading looks for the source in the identity map by key; a query goes out only for the first access to each of the 3 sources: 1 + 3.
    7. So that a forgotten load gives a clear error at once (and in tests), not a `MissingGreenlet` inside Pydantic or a silent N+1.
    8. Before `flush`, a SQL expression (`BinaryExpression`), not a number. After `flush` the attribute is expired: the database computed the value, and reading it needs SQL, which in async is `MissingGreenlet`. `await session.refresh(row, ["views"])` gives the value.

## What's next { #next }

[SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md): when the session does a `COMMIT`, what breaks it until `rollback()`, `expire_on_commit` and what happens when two requests change the same row at the same time.

**Sources:** SQLAlchemy 2.0: [Asynchronous I/O (asyncio)](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html) (the sections "Preventing Implicit IO when Using AsyncSession" and "Using AsyncSession with Concurrent Tasks"), [ORM Querying Guide — Relationship Loading Techniques](https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html), [Session Basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html), [ORM Bulk INSERT](https://docs.sqlalchemy.org/en/20/orm/queryguide/dml.html), [Error Messages — MissingGreenlet](https://docs.sqlalchemy.org/en/20/errors.html#error-xd2s); FastAPI: [SQL (Relational) Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/).
