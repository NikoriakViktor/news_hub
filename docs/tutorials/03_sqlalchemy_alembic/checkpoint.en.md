---
title: "SQLAlchemy Practice Exercises: a Search and a Migration"
description: "FastAPI, SQLAlchemy and Alembic practice: checking the project on two databases, common errors, a search example, your own migration and two bug hunts."
---

# SQLAlchemy Practice Exercises: a Search and a Migration

**In short.** To practise working with a database, run the project on SQLite and PostgreSQL, study the ready search, and then write your own migration. In two exercises you need to find a bug in the code. At the end there is a table of all the ideas: engine, session, repository, migration.

> **What you will take away from this chapter.** You will check that the step works on both databases, go through a checklist and a table of typical errors, take the search apart as a worked example and write migration `0002` yourself. And in two "Find the bug" exercises you first explain on your own what went wrong, and only then read the analysis.

## Check that the step works { #check }

Let's start with the simplest thing: does everything put together in the step really work? The tests run twice: on in-memory SQLite (the default) and on PostgreSQL (through `TEST_DATABASE_URL`). This is how we check the promise from the [step overview](index.md#architecture): the endpoints do not know which database is under them.

From the folder `steps/03_sqlalchemy_alembic`:

```text
$ pytest -q -p no:cacheprovider
................................                                         [100%]
32 passed in 1.34s
$ TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test pytest -q -p no:cacheprovider
................................                                         [100%]
32 passed in 4.86s
$ mypy --strict news_hub
Success: no issues found in 9 source files
```

The time depends on the machine. The PostgreSQL tests were checked with PostgreSQL 16 (`postgres:16-alpine`, the same image as in `docker-compose.yml`).

Compared with step 2, 9 CRUD tests were added in `tests/test_crud.py`: `201` with `id` and derived fields, `409` on the same `url`, `422` on an invalid news item, `404`, `PATCH` of only the fields that were sent and persistence of the changes, `204`, statistics with `GROUP BY`, "COMMIT failed → `500`", case-insensitive search. `tests/test_api.py` has the same 11 tests, now on a test database; the OpenAPI check knows the new paths.

## Checklist { #checklist }

Each item is something you should be able to do or explain yourself, without hints. If an item does not work out, next to it is a link to the chapter that covers it.

- [ ] `alembic upgrade head` creates the table; `alembic current` → `0001 (head)`; `alembic check` → `No new upgrade operations detected.`
- [ ] `POST /api/scrape` with `{"source": "snapshot"}` → `news_saved: 168`; a second time → `news_saved: 0`, `news_total: 168`.
- [ ] `POST /api/news` → `201` with `id`; the same `url` a second time → `409`.
- [ ] `PATCH /api/news/{id}` with `{"category": "Економіка"}` ("Economy") changes the category and does not touch the title; a `GET` afterwards shows the new category.
- [ ] `DELETE /api/news/{id}` → `204` without a body; a second `GET` → `404`.
- [ ] After restarting uvicorn, `GET /api/news/count` returns the same number.
- [ ] Two uvicorn processes with the same `DATABASE_URL` show the same `count` ([the answer to the story](crud.md#persistence)).
- [ ] You can explain why on PostgreSQL a new news item after two collections gets `id = 337`, and on SQLite `169` ([gaps in `id`](repository.md#id-gaps)).
- [ ] You can explain what changes for the client if you remove `scope="function"` ([a session per request](session_per_request.md#result)).

## Typical errors { #mistakes }

Each row is a symptom that happens in this step. Read the table like a detective: symptom → cause → what to do. The most frequent cause is two different databases where you think there is one: the server, `alembic` and the tests take the address from environment variables, and as soon as one of them differs, strange things begin.

| Symptom | Cause | What to do |
|---|---|---|
| `500` on `/api/news`, the log says `sqlite3.OperationalError: no such table: news` | the migrations were not applied; `lifespan` does not create tables | `alembic upgrade head` with the same `DATABASE_URL` as the server |
| `FAILED: No 'script_location' key found in configuration.` | `alembic` was not started from the step folder, so `alembic.ini` was not found | `cd steps/03_sqlalchemy_alembic` |
| `ConnectionRefusedError: [Errno 111] Connect call failed ('127.0.0.1', 5432)` | PostgreSQL is not running or uses another port | `docker compose up -d db`, check `DATABASE_URL` |
| `alembic upgrade head` passed, but the server "does not see" the news | the migrations and the server look at different databases: `DATABASE_URL` is set in one terminal only | set `DATABASE_URL` in both; without it, it is the file `news_hub.db` in the current folder |
| `OperationalError unknown function: now()` on the first `INSERT` in SQLite | an auto-generated migration with `server_default=sa.text('now()')` | `sa.func.now()`, see [migrations](alembic.md#autogenerate) |
| `ResponseValidationError` with `'loc': ('response', 'id')`, `'input': None` | the object was returned before `flush()`: there was no `INSERT` yet, so there is no `id` | `await session.flush()` after `add`, see [a session per request](session_per_request.md#flush) |
| a Cyrillic search on SQLite finds nothing | the built-in `lower()` of SQLite does not know Cyrillic | `make_engine` registers `_unicode_lower`; create your own engine through `make_engine` |
| `201` in a test although the COMMIT "failed" | `Depends(get_db)` without `scope="function"` | `SessionDep` with `scope="function"` |

## Practice { #practice }

### Worked example: the search `GET /api/news/search?q=` { #worked-example }

In step 2 the search was a "try it yourself" task over a dictionary. In the first prototype of the aggregator it looked like this: `{"title": {"$regex": keyword, "$options": "i"}}`, and the user's string became a **regular expression** in MongoDB. In step 3 the search is SQL:

1. **Repository.** All the work is in one method:

    ```python title="news_hub/repository.py (fragment)"
    async def search(self, q: str, limit: int = 20) -> list[NewsRow]:
        stmt = select(NewsRow).where(NewsRow.title.icontains(q, autoescape=True)).order_by(NewsRow.id).limit(limit)
        return list((await self._session.scalars(stmt)).all())
    ```

    `icontains` means "contains, ignoring case". `autoescape=True` means that the characters `%` and `_` in `q` are searched for literally, not as "anything". This is the SQL it gives for `q="50%"` (`параметри` in the output means "parameters"):

    ```text
    PostgreSQL: WHERE (news.title ILIKE '%%' || %(title_1)s::VARCHAR || '%%' ESCAPE '/') ORDER BY news.id
    параметри:  {'title_1': '50/%', 'param_1': 20}
    SQLite:     WHERE (lower(news.title) LIKE '%' || lower(?) || '%' ESCAPE '/') ORDER BY news.id
    ```

    `q` is a parameter, not part of the SQL; the `%` in it is escaped as `/%`. SQLite has no `ILIKE`, so SQLAlchemy builds `lower(...) LIKE lower(...)`, and here the replacement of `lower()` from [chapter 1](engine_and_table.md#unicode-lower) is needed.

2. **Endpoint.** `q: Annotated[str, Query(min_length=2, max_length=60)]`: an empty or too long search is cut off before SQL (`422`).

3. **Order of routes.** `/api/news/search` is declared **before** `/api/news/{news_id}`: otherwise FastAPI would try to read `"search"` as `news_id: int` and answer `422`.

The result on PostgreSQL with the snapshot in the database (on SQLite, the same numbers):

```python
for q in ("зеленськ", "ЗЕЛЕНСЬК", "%%"):
    found = api.get("/api/news/search", params={"q": q, "limit": 100}).json()
    print(repr(q), "→", len(found), [news["title"][:40] for news in found[:2]])
print(api.get("/api/news/search", params={"q": "а"}).status_code)
```

??? question "Think: how many news items will `ЗЕЛЕНСЬК` find compared with `зеленськ`? What will `%%` find, all the news or none? And what will the server answer to `q=а`?"
    `зеленськ` is the start of the name "Zelensky" in lowercase Cyrillic letters.

    ```text
    'зеленськ' → 11 ['У Путіна образилися на дозвіл Зеленськог', 'Зеленський дозволив проведення параду в ']
    'ЗЕЛЕНСЬК' → 11 ['У Путіна образилися на дозвіл Зеленськог', 'Зеленський дозволив проведення параду в ']
    '%%' → 0 []
    422
    ```

    - Case does not matter: both requests find the same 11 news items (on SQLite thanks to the replacement of `lower()`).
    - `%%` is not "anything" but literally two percent signs: `autoescape=True` escaped them. There are no such titles.
    - `q=а` is one character, less than `min_length=2`: `422` before any SQL.

### Change the example { #modify }

1. Add to the search the filter `lang: Annotated[Literal["uk", "ru"] | None, Query()] = None`: in the repository it is one more condition `.where(NewsRow.lang == lang)`, as in `find`.
2. Add to `NewsRepository` the method `latest(limit)`, the newest by collection time (`order_by(NewsRow.scraped_at.desc())`), and the endpoint `GET /api/news/latest`. Do not forget the order of routes.

### Try it yourself: migration 0002 { #migration-0002 }

Prepare the table for summaries from an LLM ([step 7](../07_llm_api/index.md) will do it in its own way):

- in `NewsRow`, the column `summary: Mapped[str | None] = mapped_column(Text)`;
- `alembic revision --autogenerate --rev-id 0002 -m "news summary"` → **read** the migration file;
- `alembic upgrade head` on a database that already has news; `alembic downgrade -1` and `upgrade head` again;
- `summary` goes into `NewsOut` and `NewsPatch`.

**Check criteria:** the news collected before the migration stayed in place with `summary: null`; `PATCH {"summary": "…"}` saves the summary; `alembic check` says `No new upgrade operations detected.`; the tests pass on SQLite and PostgreSQL.

Hint: before creating the file, run `alembic check`: it will say that the models and the database have diverged (`FAILED: New upgrade operations detected: [('add_column', None, 'news', Column('summary', Text(), …))]`). On SQLite autogenerate wraps `add_column` in `with op.batch_alter_table('news') as batch_op:`; this is `render_as_batch` from `env.py`.

### Find the bug 1: `PATCH` with `null` { #find-bug-patch }

Remove the `not_null` validator from `NewsPatch` (this is what the first version of the step looked like) and start the server. A client wants to "erase" the title and sends:

```python
import httpx

base = "http://127.0.0.1:8000"
response = httpx.patch(f"{base}/api/news/1", json={"title": None})
print(response.status_code, repr(response.text))
print(httpx.get(f"{base}/api/news/1").json()["title"])
```

(Separate calls `httpx.patch`/`httpx.get`, not one `httpx.Client`: after an unhandled exception uvicorn closes the connection, and the next request through the same connection would get `httpx.ReadError: Connection reset by peer`.)

```text
500 'Internal Server Error'
Реформа ЗСУ
```

The second line of the output is the old title ("Reform of the Armed Forces"). And `{"title": "Коротко"}` ("Briefly") gives a correct `422`. Why is `null` a `500` and not a `422`? Is the data damaged? How do you fix it without breaking `PATCH {"category": …}` with no title?

??? success "Answer"

    `NewsPatch.title: str | None = Field(None, min_length=10, max_length=300)`. The type **allows** `None`, and `min_length` is not applied to `None`, so the body check passes. `model_dump(exclude_unset=True)` drops only the fields that are **not** in the body; an explicit `null` is a sent field, so the loop does `setattr(row, "title", None)`. Then `response_model=NewsOut` requires `title: str`, and it is the **response** that fails:

    ```text
    fastapi.exceptions.ResponseValidationError: 1 validation error:
      {'type': 'string_type', 'loc': ('response', 'title'), 'msg': 'Input should be a valid string', 'input': None}
    ```

    The data is intact: the exception happened before the COMMIT, and `get_db` did a ROLLBACK (besides, `title` in the table is `NOT NULL`). But `500` tells the client "the server broke", although it was the request that was broken.

    One fix is a validator that forbids `null` only for **sent** fields. By default Pydantic validators do not run for default values, so a skipped field stays "not sent" (the error message means "the field cannot be null; if you do not want to change it, do not send it"):

    ```python
    class NewsPatch(BaseModel):
        title: str | None = Field(None, min_length=10, max_length=300)
        category: str | None = Field(None, min_length=2, max_length=100)

        @field_validator("title", "category")
        @classmethod
        def not_null(cls, value: str | None) -> str:
            if value is None:
                raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
            return value
    ```

    This is the very validator that `NewsPatch` has in steps 3–12. With it all 32 tests pass, `mypy --strict` is clean, and

    ```text
    {'title': None} → 422 {'detail': [{'type': 'value_error', 'loc': ['body', 'title'], 'msg': 'Value error, поле не може бути null; не хочеш міняти — не передавай його', 'input': None, 'ctx': {'error': {}}}]}
    {'category': 'Економіка'} → 200 Економіка
    {} → 200 Економіка
    ```

    The test for this is in `test_patch_changes_only_given_fields_and_persists`: `{"title": null}` and `{"category": null}` give `422`, and the title stays the old one.

### Find the bug 2: "check, then insert" { #find-bug-race }

Someone decided that `ON CONFLICT` is complicated and wrote the collection "the simple way": for every news item check whether there is such a `url`, and only then add it. We start **two collections at the same time**, as when two users pressed "Collect", or a bot and a scheduler fired together:

```python
import asyncio

from sqlalchemy import delete, select

from news_hub.db import SessionFactory
from news_hub.models import validate_news
from news_hub.repository import news_values
from news_hub.snapshot import load_snapshot
from news_hub.tables import NewsRow

news, _ = validate_news(load_snapshot()[:20])


async def naive_add_many(items):
    async with SessionFactory() as session:
        saved = 0
        for item in items:
            exists = await session.scalar(select(NewsRow.id).where(NewsRow.url == str(item.url)))
            if exists is None:                     # "there is no such url yet, so I add it"
                session.add(NewsRow(**news_values(item)))
                saved += 1
        await session.commit()
        return saved


async def two_scrapes_at_once():
    async with SessionFactory() as session:
        await session.execute(delete(NewsRow))
        await session.commit()
    results = await asyncio.gather(naive_add_many(news), naive_add_many(news), return_exceptions=True)
    for result in results:
        print(type(result).__name__, str(result).splitlines()[0].split(") ", 1)[-1])


asyncio.run(two_scrapes_at_once())
```

PostgreSQL:

```text
int 20
IntegrityError duplicate key value violates unique constraint "news_url_key"
```

SQLite:

```text
int 20
IntegrityError UNIQUE constraint failed: news.url
```

Each collection "checked" all 20 `url`s, and each decided that the news items were not there. Why, and what do you do about it? Hint: look in the code for the places where `await` stands, and think about what the event loop does while one collection is waiting for the database.

??? success "Answer"

    **A "check-then-act" race.** There is a gap between the `SELECT` and the `COMMIT`, and at every `await` the event loop switches to the other collection. Both managed to do their `SELECT` before anybody did a `COMMIT`, so both "saw" an empty table. The first COMMIT went through, the second failed on `UNIQUE`: in a real endpoint that would be a `500`.

    In tests with one user this code always works: the bug shows only under parallel requests. The worst kind of bug: you do not see it in development.

    The fix is not to check in Python but to **hand the decision to the database with one statement**: `INSERT … ON CONFLICT (url) DO NOTHING` in `NewsRepository.add_many`. The same two simultaneous collections through `add_many`:

    ```text
    int 20
    int 0
    ```

    The database checks uniqueness atomically: every news item is inserted exactly once, and nobody failed. For a single `POST /api/news` it is the same rule from the other side: `UNIQUE` in the table + `IntegrityError` → `409`.

## Summary { #summary }

Everything you put together in the step, in one table. Each row is a concept and what to remember about it.

| Concept | What to remember |
|---|---|
| `DATABASE_URL` | dialect+driver://user:password@host:port/database; from an environment variable |
| `create_async_engine` | a connection pool; `asyncpg` for PostgreSQL, `aiosqlite` for SQLite |
| `Mapped` / `mapped_column` | a table as a class; <code>X &#124; None</code> means `NULL` is allowed |
| Pydantic vs SQLAlchemy model | data checking vs a table row; `from_attributes=True` joins them in the response |
| Session | the workplace of a request: changes → `flush` (SQL in a transaction) → `commit` |
| `get_db` + `scope="function"` | one session and transaction per request, COMMIT before the response |
| Repository | all the SQL in one place; the endpoints do not know which database |
| `ON CONFLICT DO NOTHING` | the database filters out duplicates atomically; the `id`s may "jump" because of it |
| CRUD codes | `201` created, `404` not found, `409` conflict, `204` deleted with no body |
| `exclude_unset=True` | `PATCH` changes only the sent fields; an explicit `null` is "sent" too |
| Alembic | schema versions in git; autogenerate is a draft, read it before committing |
| Check-then-act | "check, then insert" breaks under parallel requests: hand the data rule to the database |

## Self-check { #self-check }

1. How is `NewsRow` different from `NewsItem`, and why not one model for everything?
2. Why `flush()` in `repo.create` if the COMMIT will happen in `get_db` anyway?
3. What happens to the client if the COMMIT fails, with `scope="function"` and without it (FastAPI ≥ 0.118)?
4. Why do the news `id`s have gaps, and is that a problem?
5. Why migrations if there is `Base.metadata.create_all()`? And why then `create_all` in `conftest.py`?
6. Why did two simultaneous `naive_add_many` break, and two `add_many` did not?
7. An endpoint receives both `RepoDep` and `RowDep`. How many sessions are opened for a request?

??? success "Answers"

    1. `NewsItem` checks data from outside (length, domain, language); `NewsRow` describes a table row (column types, `UNIQUE`, `id` and `scraped_at` from the database). They have different jobs and work at different times; mixing them drags SQL into the checking or the checking rules into the table.
    2. So that the `INSERT` goes to the database now: the `UNIQUE` error happens in the endpoint, where it is turned into `409`, and `id` and `scraped_at` are already there for the response. Without `flush` the response has `id: None` → `500` (5 CRUD tests fail).
    3. With `scope="function"`, `500`: the dependency finishes before the response. Without it, the client has already got `200`/`201`, and the data is not saved (`assert 201 == 500`).
    4. PostgreSQL takes the counter value before checking `UNIQUE`, and the skipped rows "eat" it. Not a problem: `id` only identifies a row; the number of items is `count(*)`.
    5. `create_all` only creates missing tables. Migrations change an existing schema (add a column, an index) without losing data, in a controlled order, with rollback, and they are kept in git. In tests the database is empty and temporary every time, so `create_all` is the fastest way to get the same schema.
    6. `naive_add_many` decides in Python between `SELECT` and `COMMIT`, and the other collection manages to get in. `add_many` does one `INSERT … ON CONFLICT DO NOTHING`: the database checks uniqueness atomically.
    7. One: `get_db` is a shared dependency of both, and FastAPI caches its result within a request. So "find" and "delete" are one transaction.

## What comes next { #next }

**Growth point.** Now every `GET /api/news` is an SQL query to the database. The next question is how not to go to the database for the same thing every time, and how to protect the API from requests that come too often.

[Step 4. Middleware, Cache and Redis](../04_middleware_redis/index.md): a cache of `GET /api/news` in front of the repository, a limit on how often requests can come, collection in the background.

**Official documentation:** [SQL (Relational) Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/): a session per request; [SQLAlchemy: Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html): `commit`, `rollback`, `flush`.
