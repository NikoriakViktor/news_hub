---
title: "FastAPI Repository Pattern Example with SQLAlchemy Upsert"
description: "The repository pattern in a FastAPI project: all SQL in one class, endpoints almost unchanged, SQL injection safety and ON CONFLICT DO NOTHING."
---

# FastAPI Repository Pattern Example with SQLAlchemy Upsert

**In short.** A repository is a class that holds all the SQL, while endpoints only call its methods. That is why in-memory storage can be replaced by a database with almost no change to the API. Let the database itself drop duplicates: `INSERT … ON CONFLICT DO NOTHING` skips a record that already exists.

> Step 3 · chapter 2 of 6. Code: [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/repository.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py).
> Theory: [Part V. Databases → the Repository pattern](../../05_databases/README.md).

> **What you will take away from this chapter.** You will replace the `NewsStore` dictionary with a `NewsRepository` class that talks to the database, and barely touch the endpoints. You will see which SQL SQLAlchemy builds from Python expressions, why values from a request never become part of the SQL text, and how the database itself filters out duplicates with one statement. You will also find out why the `id` values of the news have gaps and why that is normal.

## The task { #task }

In step 2 the endpoints worked with the storage through the methods `add_many`, `find`, `count`, `stats`, `clear`. They did not know there was a dictionary inside. This is what the list of news looked like, for example:

```python
return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

Now there has to be a database inside. You could write SQL right in every endpoint. But then the SQL would spread all over `api.py`, and replacing the database (or even changing one table) would touch a dozen functions.

We need another way: replace the implementation **without rewriting the endpoints**, and keep all the SQL in one place.

## Idea: an archivist behind a window { #idea }

In the newsroom from the [step overview](index.md#idea) the journalists do not walk among the archive shelves themselves. They come to the **archivist's window** and say: "give me five news items in Ukrainian", "file these cards", "how many cards are in each category?". The journalist does not know how the archive is laid out inside. And does not need to.

??? question "Think: the archive moved to another building and the shelves were rearranged. What has to change in the work of the journalists?"
    Nothing. Only the archivist's work changes. The journalists still ask for the same things with the same words.

    This is the **Repository pattern**. The endpoints are the journalists. The repository is the archivist: a class whose methods are everything the endpoints need from the data. Only it knows how exactly the data is obtained (a dictionary, SQLite, PostgreSQL).

In step 2 we already had a "window": the methods of `NewsStore`. That is why the replacement will be cheap. We keep the window the same and change the archivist.

## Change 1: the same contract, another implementation { #contract }

The **contract** of a class is the set of its methods with their parameters and results. `NewsRepository` has **the same methods as `NewsStore`**: `add_many`, `find`, `count`, `stats`, `clear`. Plus a few new ones for a single news item.

`repository.py` has two classes:

- `BaseRepository`: general CRUD for any table: find by `id`, add, delete, count;
- `NewsRepository`: adds the methods specific to news.

```python title="news_hub/repository.py (fragment)"
ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, obj_id: int) -> ModelT | None:
        return await self._session.get(self.model, obj_id)

    async def add(self, obj: ModelT) -> ModelT:
        self._session.add(obj)
        await self._session.flush()      # INSERT now, to get the id and constraint errors; COMMIT is in get_db
        return obj

    async def delete(self, obj: ModelT) -> None: ...
    async def count(self) -> int:
        return (await self._session.execute(select(func.count()).select_from(self.model))).scalar_one()


class NewsRepository(BaseRepository[NewsRow]):
    model = NewsRow

    async def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
                   lang: str = "") -> list[NewsRow]:
        stmt = select(NewsRow).order_by(NewsRow.id).offset(skip).limit(limit)
        if category:
            stmt = stmt.where(NewsRow.category == category)
        if source:
            stmt = stmt.where(NewsRow.source == source)
        if lang:
            stmt = stmt.where(NewsRow.lang == lang)
        return list((await self._session.scalars(stmt)).all())

    async def stats(self) -> dict[str, dict[str, int]]:
        result: dict[str, dict[str, int]] = {}
        for field in ("category", "lang", "source"):
            column = getattr(NewsRow, field)
            rows = await self._session.execute(
                select(column, func.count()).group_by(column).order_by(func.count().desc(), column))
            result[field] = {value: count for value, count in rows}
        return result
```

Let's look at the main points:

1. `ModelT = TypeVar("ModelT", bound=Base)` and `Generic[ModelT]`: `BaseRepository` is written once for **any** table. `BaseRepository[NewsRow]` means "the same code, but for `NewsRow`". mypy then knows that `get` returns `NewsRow | None`.
2. `__init__(self, session)`: the repository gets the **session** from outside and does not create it itself. Where it comes from is in [chapter 3](session_per_request.md).
3. `get` is `session.get(model, id)`: find a row by its primary key.
4. `add` adds the object and calls `flush()` right away, that is, it sends the `INSERT` to the database inside the open transaction. Why right away is explained in [chapter 3](session_per_request.md#flush).
5. `find` builds the query in parts: first `SELECT … ORDER BY id OFFSET … LIMIT …`, then it adds `WHERE` only for the filters that were passed. `scalars(stmt)` returns `NewsRow` objects, not tuples.
6. `stats`: for each of the three fields, one query with `GROUP BY` and `count()`.

??? question "Think: `NewsStore` was created once in `lifespan` and lived while the server was running. Can you create `NewsRepository` once for the whole server in the same way?"
    No. The repository holds a **session**, and a session is the workplace of one request, with one transaction. One repository for the whole server would mean one transaction for all clients at once. So a repository is created **for every request**, with the session of that request.

The full comparison of the old and the new storage:

| `NewsStore` (step 2) | `NewsRepository` (step 3) |
|---|---|
| created once in `lifespan`, lives as long as the server runs | created **for every request** with the session of that request |
| ordinary methods (`def`) | `async def` methods: they wait for the database with `await` |
| `find` is a list comprehension over the dictionary | `find` is `SELECT … WHERE … ORDER BY id LIMIT … OFFSET …` |
| `stats` is a `Counter` in Python | `stats` is `GROUP BY` in the database |
| returns `NewsItem` | returns `NewsRow`; `NewsOut` turns it into JSON |

??? question "Think: judging by this table, what exactly has to change in the `list_news` endpoint?"
    Three things: the dependency type (a repository instead of the storage), `await` before the call (the methods are now `async`) and the response model (`NewsOut` instead of `NewsItem`, because we return `NewsRow`). The call `find(...)` itself, with the same arguments, stays.

The endpoint really changed only in these three places:

```diff title="news_hub/api.py: step 2 → step 3"
-StoreDep = Annotated[NewsStore, Depends(get_store)]
+SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]
+
+def get_repo(session: SessionDep) -> NewsRepository:
+    return NewsRepository(session)
+
+RepoDep = Annotated[NewsRepository, Depends(get_repo)]

-@app.get("/api/news", response_model=list[NewsItem], ...)
-async def list_news(store: StoreDep, ...) -> list[NewsItem]:
-    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+@app.get("/api/news", response_model=list[NewsOut], ...)
+async def list_news(repo: RepoDep, ...) -> list[NewsRow]:
+    return await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

The dependencies became a chain: `RepoDep` → `get_repo` → `SessionDep` → `get_db`. The endpoint asks for a repository. The repository asks for a session. `get_db` opens the session ([chapter 3](session_per_request.md)). FastAPI untangles this chain by itself for every request. It was for exactly this kind of replacement that in step 2 the storage came through `Depends` and not through a global variable.

## Result: which SQL SQLAlchemy builds { #sql }

`select(NewsRow).where(...)` is not SQL yet, it is a **description of a query** made of Python objects. SQLAlchemy builds the SQL from it at the last moment, for a particular database. We can ask it to show this SQL without a database:

```python
from sqlalchemy import func, select
from sqlalchemy.dialects import postgresql

from news_hub.tables import NewsRow

pg = postgresql.dialect()

find = select(NewsRow).where(NewsRow.lang == "uk").order_by(NewsRow.id).offset(0).limit(5)
print(find.compile(dialect=pg), "\n")

stats = select(NewsRow.lang, func.count()).group_by(NewsRow.lang).order_by(func.count().desc(), NewsRow.lang)
print(stats.compile(dialect=pg), "\n")

add_many = (postgresql.insert(NewsRow)
            .values(url="https://www.rbc.ua/ukr/news/x.html", title="Заголовок новини", source="rbc.ua",
                    lang="uk", category="Новини", published_time=None)
            .on_conflict_do_nothing(index_elements=["url"]).returning(NewsRow.id))
print(add_many.compile(dialect=pg))
```

??? question "Think: we wrote `NewsRow.lang == "uk"`. Will the string `'uk'` appear in the SQL text?"
    No:

    ```text
    SELECT news.id, news.url, news.title, news.source, news.lang, news.category, news.published_time, news.scraped_at
    FROM news
    WHERE news.lang = %(lang_1)s::VARCHAR ORDER BY news.id
     LIMIT %(param_1)s::INTEGER OFFSET %(param_2)s::INTEGER

    SELECT news.lang, count(*) AS count_1
    FROM news GROUP BY news.lang ORDER BY count(*) DESC, news.lang

    INSERT INTO news (url, title, source, lang, category, published_time) VALUES (%(url)s::VARCHAR, %(title)s::VARCHAR, %(source)s::VARCHAR, %(lang)s::VARCHAR, %(category)s::VARCHAR, %(published_time)s::TIME WITHOUT TIME ZONE) ON CONFLICT (url) DO NOTHING RETURNING news.id
    ```

    Instead of `'uk'` there is `%(lang_1)s`, a place for a **parameter**. The value goes to the database separately from the SQL text.

What you can see in this SQL:

- `%(lang_1)s`, `%(param_1)s` are **parameters**: the values go to the database separately from the SQL text. You cannot do SQL injection through the `?lang=` or `?category=` filter: the user's string never becomes part of the query. (**SQL injection** is an attack where someone slips a piece of SQL into a request field, and the database runs it.)
- `stats` counts in the database (`GROUP BY`) and does not drag all the rows into Python. Only a few rows with totals reach Python.
- `ORDER BY news.id`: without it the database may give the rows in any order, and `skip`/`limit` would "wander" between requests: the same news item could get onto two pages, and another one onto none.

??? question "Think: why is there `ORDER BY` in `find` if the news is stored in the table in the order it was added anyway?"
    Because "stored in the order it was added" is not a promise of the database. SQL guarantees an order only when you ask for it with `ORDER BY`. Without it the database is free to give the rows in whatever order is convenient for it, and for pagination (`OFFSET`/`LIMIT`) this means unpredictable pages.

## Change 2: `add_many`, the database filters out duplicates { #add-many }

A news collection brings 168 news items. Some of them may already be in the database from the previous collection. In step 2 `NewsStore.add_many` checked every `url` in the dictionary. How do you do this with a database?

??? question "Think: the simplest way is to do a `SELECT` for every news item ('is there such a url?') and, if there is none, an `INSERT`. What is wrong with that?"
    Two problems.

    1. **Speed.** That is 168 `SELECT`s and up to 168 `INSERT`s: hundreds of trips to the database for one collection.
    2. **Correctness.** Between the `SELECT` and the `INSERT` another collection may manage to insert the same `url`. Then the second one fails on `UNIQUE`. This race is analyzed in the [checkpoint](checkpoint.md#find-bug-race), with a run.

    It is better to hand the decision to the database **with one statement**.

This is how it is done:

```python title="news_hub/repository.py (fragment)"
def news_values(item: NewsItem) -> dict[str, Any]:
    """A validated NewsItem → the values of the table columns."""
    return {"url": str(item.url), "title": item.title, "source": item.source, "lang": item.lang,
            "category": item.category, "published_time": item.published_time}


async def add_many(self, items: Iterable[NewsItem]) -> int:
    """INSERT … ON CONFLICT (url) DO NOTHING: the database filters out duplicates; returns how many were added."""
    rows = [news_values(item) for item in items]
    if not rows:
        return 0
    dialect = self._session.get_bind().dialect.name
    stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
        .values(rows).on_conflict_do_nothing(index_elements=["url"]).returning(NewsRow.id)
    return len((await self._session.execute(stmt)).all())
```

Line by line:

1. `news_values(item)` translates a validated `NewsItem` into a dictionary of table columns. `url` turns from `HttpUrl` into an ordinary string.
2. `if not rows: return 0`: the database will not accept an empty `INSERT`, so we handle an empty list separately.
3. `dialect = ...dialect.name`: we find out which database the session is talking to: `"postgresql"` or `"sqlite"`.
4. `.values(rows)`: **one `INSERT` for the whole collection**, not 168 separate ones.
5. `.on_conflict_do_nothing(index_elements=["url"])` is **`ON CONFLICT (url) DO NOTHING`**: the database silently skips a row whose `url` already exists. The database itself checks `UNIQUE`, atomically, that is, with no gap in which someone could get in.
6. `.returning(NewsRow.id)`: **`RETURNING news.id`** returns the `id` of the inserted rows only. So `len(...)` is "how many are really new". This is `news_saved` in the report of `POST /api/scrape`.

??? question "Think: why choose between `postgresql.insert` and `sqlite.insert`? Can't we take the ordinary `insert`?"
    `ON CONFLICT` is an extension of SQL, not part of the standard. Both PostgreSQL and SQLite have it, but SQLAlchemy builds it through the dialect module: only `postgresql.insert` and `sqlite.insert` have the method `on_conflict_do_nothing`. So `add_many` picks the right one by the dialect of the session.

### Step by step: a second collection and gaps in `id` { #id-gaps }

Now the most interesting part. We collect the same snapshot a second time. All 168 `url`s are already there. There will be no new rows. But what happens to the `id` counter?

The point is that for every row PostgreSQL takes the next value of the `id` counter (`nextval`) **before** checking `UNIQUE`. If the row is then skipped, the number is already spent:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["first collection: 168 news items"]
        direction LR
        a0["id 1 … 168<br>168 inserted"] ~~~ a1["id counter = 168"]
    end
    subgraph S1 ["second collection, row 1: url already there"]
        direction LR
        b0["nextval → 169"] --> b1{"url in news?"} -- yes --> b2["DO NOTHING<br>id 169 is lost"]
    end
    subgraph S2 ["rows 2–168: the same"]
        direction LR
        c0["nextval → 170 … 336"] --> c1["all urls exist<br>0 inserted"]
    end
    subgraph S3 ["POST /api/news: a new url"]
        direction LR
        d0["nextval → 337"] --> d1{"url in news?"} -- no --> d2["INSERT<br>id = 337"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1 step
    class b0,c0,d0 warning
    class b1,d1 decision
    class b2,c1 error
    class d2 success
```

Let's check on a real server with PostgreSQL 16. The table is empty (`alembic upgrade head` on a new database). We collect the snapshot twice and add one new news item:

```python
import httpx

api = httpx.Client(base_url="http://127.0.0.1:8000")
for attempt in (1, 2):
    report = api.post("/api/scrape", json={"source": "snapshot"}).json()
    print(f"збір {attempt}:", {key: report[key] for key in ("news_found", "news_saved", "news_total")})

created = api.post("/api/news", json={"title": "Гривня зміцнилася до долара на міжбанку",
                                      "url": "https://www.rbc.ua/ukr/news/hryvnia-777.html"}).json()
print("нова новина: id =", created["id"])
```

??? question "Think: there are 168 news items in the database, and the new one is the 169th. Which `id` will it get on PostgreSQL?"
    In the output `збір` means "collection" and `нова новина` means "new news item".

    ```text
    збір 1: {'news_found': 168, 'news_saved': 168, 'news_total': 168}
    збір 2: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    нова новина: id = 337
    ```

    337, not 169. The second collection inserted nothing, but it "ate" 168 numbers: 169 … 336.

??? question "Think: and on SQLite, with the same code?"
    The same code on SQLite (without `DATABASE_URL`):

    ```text
    збір 1: {'news_found': 168, 'news_saved': 168, 'news_total': 168}
    збір 2: {'news_found': 168, 'news_saved': 0, 'news_total': 168}
    нова новина: id = 169
    ```

    In SQLite `INTEGER PRIMARY KEY` takes the largest `id` + 1, and skipped rows do not take numbers. One program, different `id`s on different databases.

Gaps in `id` are normal: **`id` is an identifier, not a counter of news items**. It promises only one thing: two rows will not have the same `id`. If you want to know how many news items there are, ask `count(*)` (`/api/news/count`), not the largest `id`.

## The trap: "we have 337 news items" { #pitfall }

A colleague builds a "news in total" counter on the frontend from the `id` of the last news item in the list.

??? question "Think: what will it show after two collections of the snapshot and one added news item on PostgreSQL?"
    337 instead of 169: the last `id` is 337, as in the run above. On SQLite the same frontend would show 169, and the bug would hide until the move to PostgreSQL.

    **Rule:** the number of items is `count(*)` (`GET /api/news/count`). `id` only identifies a row.

## Summary and rule { #rule }

1. The repository is the only place with SQL. The endpoints call its methods and do not know which database is under them.
2. `NewsRepository` has the same contract as `NewsStore`, so the endpoints changed in three words: the dependency type, `await`, the response model.
3. SQLAlchemy passes values separately from the SQL text, so the user's string does not become part of the query.
4. The database filters out duplicates with one `INSERT … ON CONFLICT DO NOTHING`. The `id`s may "jump" because of it, and that is normal.

!!! tip "Rule"
    All the SQL goes into the repository, and an endpoint only calls its methods. When the database can check a data rule (`UNIQUE`, `ON CONFLICT`), hand it to the database with one statement instead of checking it in Python.

## Check yourself { #questions }

1. You need to add a "news by category and language at the same time" filter. What changes in the endpoint and what in the repository?
2. Why does `stats` not load all the news and count it with a `Counter`, as in step 2?
3. Why does `add_many` return `len(...)` of the `RETURNING` result and not the number of news items passed in?
4. On PostgreSQL, after several collections a new news item got `id = 505`, and `count` is 170. Is that a bug?

??? success "Answers"

    1. The endpoint already passes `category` and `lang` to `find`; in the repository `find` already adds both `WHERE` conditions. So nothing: the filters combine by themselves. A new filter is added to `find` with one more `.where(...)` condition.
    2. Because then you would have to drag all the rows of the table into Python. `GROUP BY` counts in the database, and only the totals reach Python.
    3. `ON CONFLICT DO NOTHING` skips duplicates silently. `RETURNING news.id` returns the `id` of the rows that were really inserted only, so their number is "how many are new".
    4. No. Repeated collections spent counter numbers on skipped rows. `id` is an identifier, the number of items is `count(*)`.

## Reference { #reference }

| `NewsRepository` method | SQL | Comes from |
|---|---|---|
| `get(id)` | `SELECT … WHERE id = :id` (through `session.get`) | `BaseRepository` |
| `add(obj)` | `INSERT` right away through `flush()`; COMMIT is in `get_db` | `BaseRepository` |
| `delete(obj)` | `DELETE` through `flush()` | `BaseRepository` |
| `count()` | `SELECT count(*) FROM news` | `BaseRepository` |
| `add_many(items)` | `INSERT … ON CONFLICT (url) DO NOTHING RETURNING id` | `NewsRepository` |
| `create(item)` | `add(NewsRow(...))`; a duplicate `url` → `IntegrityError` | `NewsRepository` |
| `find(...)` | `SELECT … WHERE … ORDER BY id LIMIT … OFFSET …` | `NewsRepository` |
| `search(q, limit)` | `ILIKE` (PostgreSQL) / `lower(...) LIKE lower(...)` (SQLite) | `NewsRepository` |
| `stats()` | `SELECT <field>, count(*) … GROUP BY <field>` for `category`, `lang`, `source` | `NewsRepository` |
| `clear()` | `DELETE FROM news RETURNING id` | `NewsRepository` |

| | PostgreSQL | SQLite |
|---|---|---|
| `id` after skipped `ON CONFLICT` rows | the counter is already spent (`nextval` before the `UNIQUE` check) → gaps | largest `id` + 1 → no gaps |
| a new news item after two snapshot collections | `id = 337` | `id = 169` |

**Next:** [FastAPI get_db Dependency: SQLAlchemy Session per Request](session_per_request.md). The repository gets a session from outside. The next question is where it comes from and when the changes become final.

**Official documentation:** [SQLAlchemy: SELECT Statements](https://docs.sqlalchemy.org/en/21/orm/queryguide/select.html): filtering, sorting, limits; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends` and `Annotated` aliases.
