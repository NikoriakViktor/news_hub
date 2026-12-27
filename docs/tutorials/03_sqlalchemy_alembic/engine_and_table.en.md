---
title: "SQLAlchemy Create Table Example with an Async Engine"
description: "How to connect PostgreSQL or SQLite with create_async_engine and describe a table with Mapped and mapped_column: the resulting SQL and why two models."
---

# SQLAlchemy Create Table Example with an Async Engine

**In short.** Take the database address from an environment variable and pass it to `create_async_engine`. Describe the table with a class using `Mapped[...]`: a type without `None` becomes `NOT NULL`, and `unique=True` becomes `UNIQUE`. A separate Pydantic model checks outside data: the table stores, the model checks.

If `Mapped` is new to you, [compare SQL with two related models](../../05_databases/session_lab.md). Then find in `NewsRow` the rule that will not let you save the same URL twice.

> Step 3 · chapter 1 of 6. Code: [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/tables.py).
> Theory: [Part V. Databases](../../05_databases/README.md).

> **What you will take away from this chapter.** You will understand what a database connection is made of: the address, the engine with its connection pool, the session factory. You will describe the `news` table as a class with type annotations and see which SQL it turns into for PostgreSQL and for SQLite. And you will find out why the project now has two models of one news item.

## The task { #task }

The news has to live in a database. But there are different databases. On a server it is PostgreSQL. On your laptop without Docker and in the tests SQLite is handier: it is just a file, you do not need to start anything.

So the connection has to be such that:

- the same code works with both PostgreSQL and SQLite;
- the database address is not hardcoded;
- the news table is described the same way we already describe data: with type annotations.

## Idea: an archive, phone lines and a desk { #idea }

Let's go back to the newsroom from the [step overview](index.md#idea). To work with the archive you need three things.

1. **The address of the archive.** Where to call and which language to speak.
2. **Phone lines to the archive.** Laying a line is expensive, so the newsroom keeps a few ready lines. A journalist takes a free one, talks and puts it back.
3. **The journalist's desk.** On it they collect the changes of one case. At the end they either hand everything in at once ("save") or sweep it into the bin ("cancel").

??? question "Think: which of these three things should be shared by the whole newsroom, and which should each journalist have their own for every case?"
    The address and the lines are **shared**, one set for the whole newsroom. The desk is **separate** for every case. You do not need to learn the address anew for each case, and laying lines every time is expensive. But the changes of one case must not get mixed with the changes of another, so every case has its own desk.

The same is true in the code. Four objects, and each has one job:

| In the newsroom | Object in code | What it is | How many |
|---|---|---|---|
| the address of the archive | `DATABASE_URL` | the database address in one string | one per process; from an environment variable |
| phone lines | `engine` | a **connection pool** to the database | one per process, created at import |
| handing out desks | `SessionFactory` | the session factory | one |
| a desk | a session (`AsyncSession`) | **the workplace of one request**: it collects changes, `commit()` sends them as one transaction | one per HTTP request ([chapter 3](session_per_request.md)) |

A **transaction** is a group of changes that the database carries out completely or not at all. `commit()` is what closes it.

## Change 1: `db.py`, the connection { #db }

This is how those four things look in code:

```python title="news_hub/db.py (fragment)"
# postgresql+asyncpg://news:news@localhost:5432/news_hub  — PostgreSQL (docker compose up -d db)
# sqlite+aiosqlite:///news_hub.db                          — a file next to the project
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///news_hub.db")


def make_engine(url: str = DATABASE_URL, echo: bool = False, **options: Any) -> AsyncEngine:
    if url.startswith("postgresql"):
        return create_async_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True, echo=echo, **options)
    sqlite_engine = create_async_engine(url, echo=echo, **options)
    event.listen(sqlite_engine.sync_engine, "connect", _unicode_lower)
    return sqlite_engine


engine = make_engine()

# expire_on_commit=False: after commit() the object's fields are available without a new SELECT
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


class Base(DeclarativeBase):
    """The base class of the models; Base.metadata is the table registry for Alembic and the tests."""
```

Line by line:

1. `DATABASE_URL = os.getenv(...)`: the address is taken from an environment variable. If there is no variable, the SQLite file `news_hub.db` is used. So the step works without PostgreSQL too.
2. `make_engine` creates the engine. For PostgreSQL with pool settings, for SQLite with a replaced `lower()` function (more about it below).
3. `engine = make_engine()`: one engine for the whole process, created when the module is imported.
4. `SessionFactory` is a factory that gives out a new session for every request. We will talk about `expire_on_commit` and `autoflush` in [chapter 3](session_per_request.md#flush).
5. `Base` is the base class for tables. `Base.metadata` collects the description of all the tables. Alembic and the tests read it.

### The database address { #url }

The database address is one string, but it has several parts.

??? question "Think: in `postgresql+asyncpg://news:news@localhost:5432/news_hub`, find the database language, the library, the password and the database name."
    The language is `postgresql`, the library is `asyncpg` (after the `+`), the password is the second `news` (after the colon), the database name is `news_hub` (after the last slash). A database address reads like an ordinary web address: protocol, who, where, what.

Read from left to right, the full address looks like this:

| Part | Meaning |
|---|---|
| `postgresql` | the **dialect**: which SQL language to generate |
| `+asyncpg` | the **driver**: the library that talks to the database; `asyncpg` and `aiosqlite` are asynchronous, so you can `await` them |
| `news:news` | user and password |
| `localhost:5432` | host and port |
| `/news_hub` | database name |

The dialect and the driver are different things. The dialect tells SQLAlchemy **which SQL to write** (it differs a little between PostgreSQL and SQLite). The driver is the **Python library** that delivers this SQL to the database and brings back the answer.

For SQLite it is `sqlite+aiosqlite:///news_hub.db`: three slashes and the path to the file. Without a path (`sqlite+aiosqlite://`) the database lives in memory. This is how the tests work.

The address is taken from an environment variable, so the code is the same on your computer, in the tests and on the server.

### The connection pool { #pool }

??? question "Think: why not open a new database connection for every HTTP request and close it right after?"
    Because it is expensive. Opening a connection to PostgreSQL means a network handshake and authentication (checking the user and the password). That adds extra delay to every request.

That is why the `engine` keeps a **pool**, a set of connections that are already open, just as the newsroom keeps phone lines ready. A request takes a connection from the pool, works and returns it. The pool settings in `make_engine`:

- `pool_size=10`: up to 10 connections stay open and wait for the next requests;
- `max_overflow=20`: at peak times up to 20 more temporary ones;
- `pool_pre_ping=True`: before giving out a connection, check that it is alive (PostgreSQL may have been restarted).

SQLite has its own connection model: it is a file, not a server. So these settings are only for PostgreSQL.

### SQLite and Cyrillic { #unicode-lower }

The second branch of `make_engine` replaces the `lower()` function in SQLite. Why? Let's look at the built-in one:

```python
import sqlite3

print(sqlite3.connect(":memory:").execute("select lower('ЗЕЛЕНСЬК'), lower('ABC')").fetchone())
```

??? question "Think: what will this code print?"
    ```text
    ('ЗЕЛЕНСЬК', 'abc')
    ```

    `lower()` turns Latin letters into lowercase and leaves Cyrillic ones as they are. The built-in `lower()` of SQLite knows only the Latin alphabet. (`ЗЕЛЕНСЬК` is the start of the name "Zelensky" in capital Cyrillic letters.)

    Without the replacement, the case-insensitive search (`/api/news/search?q=ЗЕЛЕНСЬК`, [chapter 5](crud.md#search)) would find nothing on SQLite.

`_unicode_lower` registers a Python version of `lower` on every new connection. And Python knows Cyrillic:

```python title="news_hub/db.py (fragment)"
def _unicode_lower(dbapi_connection: Any, _record: Any) -> None:
    dbapi_connection.create_function("lower", 1, lambda text: text.lower() if isinstance(text, str) else text,
                                     deterministic=True)
```

- `create_function("lower", 1, ...)` means "the `lower` function with one argument is now carried out by this Python function";
- `isinstance(text, str)`: `NULL` arrives as `None`, and we leave it as it is;
- `deterministic=True`: the same input gives the same answer, so SQLite can optimize it.

PostgreSQL does not need this: there `ILIKE` and `lower()` understand Unicode.

## Change 2: `tables.py`, a table as a class { #table }

A table is the blank form of an archive card: which fields, of which type, what is required. In SQLAlchemy 2.0 the form is described as a class:

```python title="news_hub/tables.py"
class NewsRow(Base):
    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)    # the database guarantees uniqueness, not the code
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(100), index=True)
    lang: Mapped[str] = mapped_column(String(2), index=True)
    category: Mapped[str] = mapped_column(String(100), index=True)
    published_time: Mapped[time | None] = mapped_column(Time)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

`Mapped[...]` is a type annotation, as in Pydantic. `mapped_column(...)` adds details for the database: the string length, uniqueness, an index.

??? question "Think: `title` has the type `Mapped[str]`, and `published_time` has `Mapped[time | None]`. How will these columns differ in the database?"
    In whether `NULL` (an empty value) can be written into them. Let's look at the SQL that SQLAlchemy builds from this class (from the step folder):

    ```python
    from sqlalchemy.dialects import postgresql
    from sqlalchemy.schema import CreateIndex, CreateTable

    from news_hub.tables import NewsRow

    print(CreateTable(NewsRow.__table__).compile(dialect=postgresql.dialect()))
    for index in sorted(NewsRow.__table__.indexes, key=lambda i: i.name):
        print(CreateIndex(index).compile(dialect=postgresql.dialect()))
    ```

    ```text
    CREATE TABLE news (
    	id SERIAL NOT NULL,
    	url VARCHAR(500) NOT NULL,
    	title VARCHAR(300) NOT NULL,
    	source VARCHAR(100) NOT NULL,
    	lang VARCHAR(2) NOT NULL,
    	category VARCHAR(100) NOT NULL,
    	published_time TIME WITHOUT TIME ZONE,
    	scraped_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    	PRIMARY KEY (id),
    	UNIQUE (url)
    )


    CREATE INDEX ix_news_category ON news (category)
    CREATE INDEX ix_news_lang ON news (lang)
    CREATE INDEX ix_news_source ON news (source)
    ```

    `title` got `NOT NULL`, and `published_time` did not. A type without `None` means "a required field".

Every entry in the class gives something specific in the table:

| Entry | What it gives in the table |
|---|---|
| `Mapped[str]` | a `NOT NULL` column |
| <code>Mapped[time &#124; None]</code> | `NULL` is allowed |
| `primary_key=True` | `id` is the primary key, the database gives the number |
| `unique=True` | the constraint `UNIQUE (url)` |
| `index=True` | an index: the `?lang=`, `?source=`, `?category=` filters do not go through the whole table |
| `server_default=func.now()` | the **database** sets the collection time at the moment of `INSERT` |

Read the SQL above once more and find every line of the class in it:

- `primary_key=True` → `PRIMARY KEY (id)`. The **primary key** is the number of the card. The database gives the number, so in PostgreSQL the type is `SERIAL` (a counter).
- `unique=True` → `UNIQUE (url)`. The database will not accept two rows with the same `url`.
- `index=True` → `CREATE INDEX`. An **index** is like the alphabetical index of a book. The `?lang=`, `?source=`, `?category=` filters do not go through the whole table.
- `server_default=func.now()` → `DEFAULT now()`. The **database** sets the collection time at the moment of `INSERT`.

The same type annotations that since step 2 describe data for mypy and Pydantic now describe the table too.

??? question "Think: SQLite has no `now()` function. What will SQLAlchemy do with `server_default=func.now()` for SQLite?"
    The same thing with `dialect=sqlite.dialect()` gives different SQL from the same model:

    ```text
    CREATE TABLE news (
    	id INTEGER NOT NULL,
    	...
    	published_time TIME,
    	scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
    	PRIMARY KEY (id),
    	UNIQUE (url)
    )
    ```

    `func.now()` is not the text of a function but "the current time" in general. SQLAlchemy puts in `now()` for PostgreSQL and `CURRENT_TIMESTAMP` for SQLite. We will come back to this in [migrations](alembic.md#autogenerate): there this difference breaks SQLite once.

## Result: two models of one news item { #two-models }

The project now has two news models: `NewsItem` from step 2 and `NewsRow`.

??? question "Think: why two? Why not add `id` and `scraped_at` fields to `NewsItem` and save it to the database?"
    Because they have different jobs and work at different times. `NewsItem` works **before** writing: it filters out bad data from the parser. At that moment there is no `id` yet, only the database will give it. `NewsRow` works **during** writing and reading: it knows the columns, types and constraints of the database.

The project now has two news models, and this is on purpose:

| | `NewsItem` (Pydantic, `models.py`) | `NewsRow` (SQLAlchemy, `tables.py`) |
|---|---|---|
| What for | to **check** data from the parser or the request body | to **store** a table row |
| Where the fields come from | from HTML and the URL | from the database: `id` and `scraped_at` are given by the database |
| Rules | title length, the rbc.ua domain, `Literal["uk", "ru"]` | column types, `UNIQUE`, `NOT NULL`, indexes |
| When it works | before writing | during writing and reading |

!!! note "Why not one model for everything"
    Mixing them means either dragging SQL into the checking of data from the parser, or dragging the checking rules (the rbc.ua domain, the title length) into the table. They have different jobs and work at different times. Later, in [step 7](../07_llm_api/index.md), the table will get new columns, while `NewsItem` for the parser stays the same.

The API response joins both models:

```python title="news_hub/api.py (fragment)"
class NewsOut(NewsItem):
    """NewsItem + what the database gives. from_attributes: it is built from a NewsRow object."""
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="номер новини в базі: для /api/news/{news_id}", examples=[42])
    scraped_at: datetime = Field(description="коли новину збережено в базу")
```

- `NewsOut(NewsItem)` has all the fields and rules of `NewsItem` plus two fields from the database.
- `from_attributes=True` lets Pydantic read fields from the **attributes** of an object (`row.title`, `row.id`), and not only from a dictionary.

So the endpoint returns a `NewsRow`, and `response_model=list[NewsOut]` turns it into JSON. Along the way it checks that the database holds a valid news item.

??? question "Think: `scraped_at` is declared as `DateTime(timezone=True)` in both databases. Will this value look the same in JSON on PostgreSQL and on SQLite?"
    No. One news item in the response of `GET /api/news?limit=1` on PostgreSQL (its title means "Reform of the Armed Forces"):

    ```text
    {'title': 'Реформа ЗСУ', 'url': 'https://www.rbc.ua/rus/news/reforma-zsu-kih-zmin-armiyi-chekati-vzhe-1777644218.html', 'source': 'rbc.ua', 'lang': 'ru', 'category': 'Новини', 'published_time': None, 'id': 1, 'scraped_at': '2026-11-11T21:08:28.009909Z'}
    ```

    On SQLite the same request gives `'scraped_at': '2026-11-11T21:10:57'`, without a time zone and microseconds. SQLite stores `CURRENT_TIMESTAMP` as a UTC string without a zone. One more reason to run the tests on PostgreSQL too.

## The trap: "I am on SQLite, and a Cyrillic search finds nothing" { #pitfall }

You write your own script and create an engine directly: `create_async_engine("sqlite+aiosqlite:///news_hub.db")`.

??? question "Think: what will happen to `/api/news/search?q=ЗЕЛЕНСЬК` in such a script?"
    The search will find nothing. Only `make_engine` registers the replacement of `lower()`. An engine created directly uses the built-in `lower()`, which does not know Cyrillic: `lower('ЗЕЛЕНСЬК')` stays `'ЗЕЛЕНСЬК'`.

    **Rule:** create your own SQLite engine through `make_engine`.

## Summary and rule { #rule }

1. The database address comes from an environment variable. The same code works with PostgreSQL and SQLite.
2. The `engine` is a connection pool, one per process. A session is the workplace of one request.
3. A class with `Mapped[...]` describes the table. A type without `None` becomes `NOT NULL`, `unique=True` becomes `UNIQUE`.
4. `NewsItem` checks data from outside, `NewsRow` stores a row. `NewsOut` joins them in the response.

!!! tip "Rule"
    The database address comes from an environment variable, there is one engine per process and one session per request. Describe a table as a class with `Mapped[...]`, and check data from outside with a separate Pydantic model: the table stores, the model checks.

## Check yourself { #questions }

1. You need to run the application with the database `news_prod` on the host `db.local`, user `app`, password `secret`. What will `DATABASE_URL` be?
2. You added the column `author: Mapped[str | None] = mapped_column(String(100))` to `NewsRow`. Will the SQL have `NOT NULL`?
3. Why is `pool_size` not passed for SQLite?
4. An endpoint returns a `NewsRow`, and `from_attributes=True` was removed from `NewsOut`. Where will Pydantic take the fields from now?

??? success "Answers"

    1. `postgresql+asyncpg://app:secret@db.local:5432/news_prod` (port 5432 is the standard one for PostgreSQL).
    2. No: `str | None` allows `NULL`.
    3. SQLite is a file, not a server with network connections; it has its own connection model, so `make_engine` passes the pool settings only for PostgreSQL.
    4. From nowhere: without `from_attributes` Pydantic reads fields only from a dictionary or another model, not from the attributes of an arbitrary object, so it cannot build a `NewsOut` from a `NewsRow`.

## Reference { #reference }

| Object | What it is | How many |
|---|---|---|
| `DATABASE_URL` | the database address: `dialect+driver://user:password@host:port/database` | one per process; from an environment variable |
| `engine` | a connection pool (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`: PostgreSQL only) | one per process |
| `SessionFactory` | the session factory (`expire_on_commit=False`, `autoflush=False`) | one |
| `AsyncSession` | the workplace of one request, one transaction | one per HTTP request |

| Entry in `NewsRow` | PostgreSQL | SQLite |
|---|---|---|
| `id: Mapped[int]`, `primary_key=True` | `id SERIAL NOT NULL`, `PRIMARY KEY (id)` | `id INTEGER NOT NULL`, `PRIMARY KEY (id)` |
| `Mapped[str]` + `String(500)` | `VARCHAR(500) NOT NULL` | the same |
| <code>Mapped[time &#124; None]</code> | `TIME WITHOUT TIME ZONE` (`NULL` is allowed) | `TIME` |
| `server_default=func.now()` | `DEFAULT now()` | `DEFAULT CURRENT_TIMESTAMP` |
| `unique=True` / `index=True` | `UNIQUE (url)` / `CREATE INDEX ix_news_<column>` | the same |

**Next:** [FastAPI Repository Pattern Example with SQLAlchemy Upsert](repository.md). We have a connection, we have a table. The next question is who will write the SQL so that the endpoints do not know about it.

**Official documentation:** [SQLAlchemy: Engine Configuration](https://docs.sqlalchemy.org/en/21/core/engines.html): the database address and `echo`; [SQLAlchemy: Declarative Tables](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html): `Mapped` and `mapped_column`.
