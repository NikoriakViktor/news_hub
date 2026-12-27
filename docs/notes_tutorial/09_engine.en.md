---
title: "SQLAlchemy Engine Explained: create_engine, Pool and text()"
description: "What the SQLAlchemy engine does: create_engine, a database URL in one line, the connection pool, text with parameters, and moving from SQLite to PostgreSQL."
---

# SQLAlchemy Engine Explained: create_engine, Pool and text()

**In short.** SQLAlchemy is a Python library for working with databases. Its base is the `engine`: you create it once for the whole server with `create_engine(DATABASE_URL)`, it keeps a pool of connections and passes your queries with parameters to the database in the format it needs.

> Route ["Zero to Hero: Notes"](index.md) · chapter 9 of 24 (part 2, database step 2 of 4) · [← 8. SQLite: Data in a Database](08_raw_sql.md) · [10. SQLAlchemy ORM: Models and Session →](10_orm.md)
> Code: [`examples/notes_api/db_02_engine_text`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_02_engine_text) — [`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/db.py), [`notes_app/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/storage.py), [`notes_app/request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/request_log.py).
> Theory: [Connection pool](../05_databases/connection_pool.md) — the same thing for the news aggregator, in the async version.

> **What you will take away from this chapter.** You will connect to the same database through SQLAlchemy and understand three things it gives you: the database address in one line (`DATABASE_URL`), a connection pool that is created once for the whole server, and named parameters like `:title`, which SQLAlchemy itself translates into the format of a specific database. The SQL stays the same — only the "translator" changes. You will also look inside the translator: what layers SQLAlchemy is made of, how `echo=True` shows every command, how to describe a table with a `Table` object, and how an async engine differs from a regular one.

## Where we are { #where-we-are }

After [chapter 8](08_raw_sql.md) the notes live in the file `notes.db`, and the storage talks to the database with SQL commands through the `sqlite3` module. At startup `init_db` prepares the table; for every request `get_connection` opens a new connection and closes it after the response. Values go into SQL as `?` parameters.

## Story: "But our server runs PostgreSQL" { #story }

Dmytro shows the code to a colleague who looks after the servers. The colleague scrolls through `storage.py` and frowns:

— Nice. But on the production server we have PostgreSQL, not SQLite. How much of this has to be rewritten?

??? question "Think: which parts of the chapter 8 code are tied to SQLite and will break on PostgreSQL?"
    Almost everything that touches the database:

    - `sqlite3.connect("notes.db")` — PostgreSQL has a different driver (`psycopg`) and a completely different address: server, port, user, password, database name;
    - the `?` parameter marks — the `psycopg` driver expects `%s` or `%(title)s`;
    - `cursor.lastrowid` — in PostgreSQL you find out the new id in another way (`RETURNING id`);
    - `INTEGER PRIMARY KEY AUTOINCREMENT` — in PostgreSQL this is `SERIAL` or `GENERATED ... AS IDENTITY`.

    On top of that, a connection to a PostgreSQL server means a network, a handshake and a password check. Opening and closing it for **every** request is noticeably slow.

## Idea: a translator and telephone lines { #idea }

Imagine that Dmytro negotiates with partners from different countries. One option is to learn five languages. Another is to hire a **translator**: Dmytro always speaks Ukrainian, and the translator knows how to say the same thing in German or Japanese.

**SQLAlchemy** is that translator between your Python code and the driver of a specific database. You write `:title`, and it passes `?` to SQLite and `%(title)s` to PostgreSQL. You say "here is the database address", and it picks the driver itself.

The second half of the idea is **telephone lines**. Laying a new line to the archive is expensive. So the newsroom has several lines already laid: a journalist takes a free one, talks and **returns** it, without cutting it. This is a **connection pool**.

??? question "Think: which of these should be one for the whole server, and which should each request have for itself?"
    The translator and the set of lines are **one for the whole server**: they are expensive to create, and everyone needs them. But the **line a request is holding right now** belongs to that request: two requests cannot talk over the same line at the same time.

    This is the same split you already saw in chapters 7–8: expensive things use `scope="lifespan"`, cheap things are made per request with `yield`.

## Theory: database address, engine and pool { #theory }

### The database address is one line { #theory-url }

SQLAlchemy describes a connection with one string, the **database URL**:

```text
sqlite:///notes.db                                         файл notes.db поруч
postgresql+psycopg://user:password@localhost:5432/notes    PostgreSQL на сервері
└───┬────┘ └──┬──┘   └─────┬─────┘ └───┬───┘ └┬─┘ └─┬─┘
  база    драйвер       вхід         хост   порт  назва бази
```

The first line is the file `notes.db` next to the code; the second is PostgreSQL on a server. The labels under it read, from left to right: database, driver, login, host, port, database name.

The three slashes in `sqlite:///notes.db` are not a typo: two belong to the `://` scheme, and the third separates an empty "host" (a file database has none) from the path. The format is described in detail in the SQLAlchemy documentation: [Database URLs](https://docs.sqlalchemy.org/en/20/core/engines.html#database-urls).

In the code the address comes from the `DATABASE_URL` environment variable, and without it the address is `sqlite:///notes.db`. So the same code works unchanged with a file on a laptop, with a temporary database in tests and with PostgreSQL on a server.

### Engine: a connection factory with a pool { #theory-engine }

`create_engine(url)` creates an **engine**. An engine is **not** a connection. It is an object that:

- knows the address and the dialect of the database (how to "speak" to SQLite or PostgreSQL);
- keeps a **pool** of connections: it opens the first one when needed, and after use it does not close it but puts it back;
- hands out a connection from the pool on `engine.connect()` and takes it back when the `with` block ends.

| | Chapter 8 (`sqlite3`) | Chapter 9 (SQLAlchemy) |
|---|---|---|
| once at startup | `init_db`: the table | `get_engine`: engine, table |
| for every request | `sqlite3.connect(...)` — a **new** connection | `engine.connect()` — a connection **from the pool** |
| after the response | `conn.close()` — close | return to the pool |
| when the server stops | — | `engine.dispose()` — close all connections in the pool |

How the pool works, and why it also **limits** the number of connections to the database, is covered in [Connection pool](../05_databases/connection_pool.md) and in the SQLAlchemy documentation: [Connection Pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html).

### What is inside the engine: the layers of SQLAlchemy { #theory-layers }

The colleague opens `requirements.txt`, sees `sqlalchemy` there and is surprised:

— Isn't SQLAlchemy an ORM? So where are the models?

There are no models, and that is not a mistake. SQLAlchemy is not one thing but several layers stacked on top of each other. The ORM is only the top one. In this chapter Dmytro works with the layers **below** it.

Remember the translator. In fact there is a whole agency behind that person, and everyone in it does their own part:

- the **editor** builds a phrase from your words — this is SQL Expression: `select()`, `text()`;
- the **translator** knows the language of a specific country — this is the dialect: `sqlite`, `postgresql`;
- the **dispatcher** hands out a free telephone line — this is the pool: `QueuePool`;
- the **line itself**, which carries the conversation, is the driver (DBAPI). The line no longer belongs to the agency but to the telephone company.

On a diagram the layers look like this:

```text
SQLAlchemy ORM        Session, класи-моделі                 ← розділ 10
─────────────────────────────────────────────────────────────────────
SQLAlchemy Core       Schema/Types       Table, Column, String
                      SQL Expression     select(), text()
                      Engine             create_engine(url)
                        ├─ Pool          QueuePool: тримає з'єднання
                        └─ Dialect       sqlite / postgresql: як писати SQL
─────────────────────────────────────────────────────────────────────
DBAPI (драйвер)       sqlite3 · psycopg · aiosqlite · asyncpg
```

The Ukrainian notes in the diagram say: the ORM has `Session` and model classes and comes in chapter 10; `QueuePool` holds the connections; the dialect knows how to write the SQL; DBAPI is the driver.

In this chapter we work with **Core**: the engine, the pool, the dialect and `text()`. The ORM appears in the next one.

??? question "Think: the `sqlite3` module from chapter 8 — which layer is it in? Did SQLAlchemy replace it?"
    No, it did not. `sqlite3` is the bottom layer, **DBAPI**: a driver for a specific database that follows the [PEP 249](https://peps.python.org/pep-0249/) standard. This is no longer SQLAlchemy. It still talks to the file `notes.db`, and SQLAlchemy only gives it commands.

    That is why the address `postgresql+psycopg://…` contains two words: the database and the driver. The translator has to know not only the language but also which line to speak over.

Dmytro does not want to take the diagram on trust. He wants to see what his endpoint **really** does with the database. So next to the notes project he sets up a laboratory, [`examples/engine_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics): each file is a small FastAPI application on the same notes, with one engine and a couple of endpoints. There is no need to start a server: the script itself sends requests to its application through `TestClient` and prints what happened.

!!! info "How to read the laboratory output"
    Every HTTP request in the output has three parts:

    - `──► GET /notes` — a request came into FastAPI (for `POST` there is also `тіло: …`, "body", next to it);
    - the `SQL  …` lines — the `echo=True` log: what the engine sent to the database and with which parameters (the date and the logger name at the start of the line were removed by the helper [`http_trace.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/http_trace.py));
    - `◄── 200 · SQL-запитів: 1` — the response status and how many SQL commands this request cost (`SQL-запитів` means "SQL queries"; `BEGIN`, `COMMIT` and `ROLLBACK` are not counted). Below it is the JSON the client received.

    Lines without `──►` at the top, such as `--- старт (lifespan)` ("startup"), are what the application does when it starts and stops. All the outputs below come from the files in [`expected_output/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics/expected_output).

Dmytro's first request goes to the engine itself. [`03_layers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/03_layers.py) has a service endpoint, `GET /engine`: it asks the application's engine what it is made of and returns the answer as JSON (`layers_sqlite.txt` and `layers_pg.txt`):

=== "SQLite"

    ```text
    ──► GET /engine
    ◄── 200 · SQL-запитів: 0
        {
          "engine": "Engine(sqlite://)",
          "dialect": "sqlite",
          "driver": "pysqlite",
          "dbapi_module": "sqlite3.dbapi2",
          "pool": "StaticPool"
        }
    ```

=== "PostgreSQL"

    ```text
    ──► GET /engine
    ◄── 200 · SQL-запитів: 0
        {
          "engine": "Engine(postgresql+psycopg://postgres:***@127.0.0.1:55439/notes)",
          "dialect": "postgresql",
          "driver": "psycopg",
          "dbapi_module": "psycopg",
          "pool": "QueuePool"
        }
    ```

`SQL-запитів: 0` (zero SQL queries): the endpoint only read the attributes of the engine and did not go to the database. Notice that the engine hides the password behind `***` in its own description. And `sqlite://` without a file name is a database **in memory**: the laboratory does not need a file on disk. Why its pool is `StaticPool` and not `QueuePool`, as with PostgreSQL, is explained in the trap [below](#sqlite-memory-pool).

What the **dialect** is for is easy to see with the search from [chapter 8](08_raw_sql.md#case-trap). Taras searched for "Мол" and wanted to find "молоко" ("milk"). Dmytro describes this search once, with `select()`, and gives it to the endpoint `GET /notes/search`:

```python
def search_stmt(q: str):
    """SQL Expression Language: the query as a Python object, the same for any database."""
    return select(notes.c.title).where(notes.c.title.ilike(f"%{q}%")).limit(5)


@app.get("/notes/search")
def search(q: str) -> list[str]:
    """Django: Note.objects.filter(title__icontains=q)[:5]. The SQL in the log comes from the dialect of THIS database."""
    with engine.connect() as conn:
        return list(conn.scalars(search_stmt(q)))
```

The database has three notes: "Купити молоко" ("Buy milk"), "Молоко для кави" ("Milk for coffee") and "Звіт" ("Report"). Dmytro runs the same application twice, with SQLite and with `DATABASE_URL` pointing to PostgreSQL, and searches for `молоко`:

=== "SQLite"

    ```text
    ──► GET /notes/search?q=молоко
        SQL  BEGIN (implicit)
        SQL  SELECT notes.title 
             FROM notes 
             WHERE lower(notes.title) LIKE lower(?)
              LIMIT ? OFFSET ?
        SQL  [generated in 0.00017s] ('%молоко%', 5, 0)
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        ["Купити молоко"]
    ```

=== "PostgreSQL"

    ```text
    ──► GET /notes/search?q=молоко
        SQL  BEGIN (implicit)
        SQL  SELECT notes.title 
             FROM notes 
             WHERE notes.title ILIKE %(title_1)s::VARCHAR 
              LIMIT %(param_1)s::INTEGER
        SQL  [generated in 0.00016s] {'title_1': '%молоко%', 'param_1': 5}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        ["Купити молоко", "Молоко для кави"]
    ```

The endpoint code is one, but the SQL in the log is different: each dialect translated `.ilike(...)` into the language of its own database. To see both translations side by side without running two databases, the application also has `GET /notes/search/sql`: it compiles the same `select()` for both dialects and does not go to the database:

```text
──► GET /notes/search/sql?q=молоко
◄── 200 · SQL-запитів: 0
    {
      "sqlite": "SELECT notes.title \nFROM notes \nWHERE lower(notes.title) LIKE lower(?)\n LIMIT ? OFFSET ?",
      "postgresql": "SELECT notes.title \nFROM notes \nWHERE notes.title ILIKE %(title_1)s::VARCHAR \n LIMIT %(param_1)s::INTEGER"
    }
```

??? question "Think: why did SQLite get `lower(...) LIKE lower(?)` and not `ILIKE`? And where did “Молоко для кави” go on SQLite?"
    SQLite has no `ILIKE` operator. The dialect knows this and expresses "compare ignoring case" with what this database can do. You write `.ilike(...)` once, and the dialect translates it for each database.

    But a translator does not give the database new skills. In SQLite `lower()`, just like `LIKE`, knows upper and lower case only for Latin letters. "Молоко для кави" starts with a capital Cyrillic "М", `lower()` did not make it lowercase, and the row did not match `%молоко%`. So SQLite found one note, while PostgreSQL with `ILIKE` found both. The Cyrillic trap from chapter 8 stays on SQLite; on PostgreSQL it does not exist.

The path of this query through the layers:

```mermaid
flowchart TD
    subgraph L1["SQL Expression: your code"]
        direction LR
        code["select(notes.c.title)<br>.where(title.ilike('%молоко%'))"]
    end
    subgraph L2["Dialect: translates for the database in the address"]
        direction LR
        which{"which database<br>is in the engine?"} -- sqlite --> sq["lower(notes.title)<br>LIKE lower(?)"]
        which -- postgresql --> pg["notes.title<br>ILIKE %(title_1)s"]
    end
    subgraph L3["Pool: hands out connections"]
        direction LR
        pool["QueuePool<br>connections"]
    end
    subgraph L4["DBAPI: the driver, no longer SQLAlchemy"]
        direction LR
        d1["sqlite3<br>notes.db"] ~~~ d2["psycopg<br>PostgreSQL"]
    end
    L1 --> L2 --> L3 --> L4
    class code,pool,d1,d2 step;
    class which decision;
    class sq,pg success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

#### Trap: in-memory SQLite and FastAPI threads { #sqlite-memory-pool }

SQLAlchemy chooses the pool for SQLite itself, and the choice depends on the address. The end of the same `03_layers.py` prints what you get for three addresses, and then starts one more application, with an in-memory database and the default pool (`layers_sqlite.txt`):

```text
sqlite:///notes.db (файл)       → QueuePool
sqlite:// (у пам'яті)           → SingletonThreadPool  — своє з'єднання (і своя база!) на кожен потік
sqlite:// + poolclass=StaticPool → StaticPool  — одне з'єднання на всіх

SQLite у пам'яті з пулом за замовчуванням: create_all у lifespan, а def-ендпоінт — в іншому потоці
    lifespan: create_all — у потоці event loop

──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.title 
         FROM notes
    SQL  [generated in 0.00010s] ()
    SQL  ROLLBACK
    помилка в ендпоінті: OperationalError: (sqlite3.OperationalError) no such table: notes
◄── 500 · SQL-запитів: 1
    Internal Server Error
```

The first three lines are the addresses: a file gets `QueuePool`; memory gets `SingletonThreadPool`, with its own connection (and its own database!) for every thread; `StaticPool` is one connection for everyone. After that lifespan runs `create_all` in the event loop thread, and the endpoint fails with `no such table: notes`.

The table was created, but the endpoint does not see it. An in-memory SQLite database lives as long as its connection is open, and every connection has **its own**. `SingletonThreadPool` gives each thread a separate connection. Lifespan created the table in the event loop thread, but FastAPI runs a `def` endpoint in another thread, so it got a different connection with an empty database.

That is why the laboratory sets `poolclass=StaticPool` (one connection for all threads) and `check_same_thread=False` for the in-memory database. The file `notes.db` in the notes project needs none of this: it uses `QueuePool`, and all connections open the same file.

### `echo=True`: SQL through the eyes of SQLAlchemy { #theory-echo }

In chapter 8 the SQL in the console was shown by `set_trace_callback` from the `sqlite3` module, and in this chapter's project it is shown by our `log_sql`. Both have to be connected with code. But Dmytro just wants to look at what the engine sends to the database for every API request, without writing any logging code.

For that it is enough to ask the engine itself. `echo=True` is like the speakerphone on a telephone: everything the translator says into the line can be heard in the room. In [`01_sync_echo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/01_sync_echo.py) Dmytro puts together a minimal notes API: an engine with `echo=True`, a connection per request, like `get_connection` in the project, and two endpoints.

```python
engine = create_engine(                 # ONE engine for the whole application: created at import time
    URL,
    echo=True,           # print SQL; in production — False
    # pool_size=5,       # how many connections the pool keeps open (does not apply to in-memory SQLite)
    # max_overflow=10,   # how many more can be opened above pool_size at peak
    **memory_sqlite(URL),
)


def get_connection() -> Iterator[Connection]:
    with engine.connect() as conn:                                # end of the block without commit() → ROLLBACK
        yield conn


@app.get("/notes")
def list_notes(conn: ConnDep) -> list[dict]:
    """Django: Note.objects.values("id", "title"). Only reading, so we do not call commit()."""
    rows = conn.execute(text("SELECT id, title FROM notes ORDER BY id")).mappings().all()
    return [dict(r) for r in rows]
```

`memory_sqlite(URL)` is `StaticPool` for the in-memory database from the [trap above](#sqlite-memory-pool); for PostgreSQL it adds nothing. At startup lifespan creates the table and the first note, "Вивчити FastAPI" ("Learn FastAPI"). Dmytro sends `GET /notes` ([`sync_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/sync_sqlite.txt), [`sync_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/sync_pg.txt)):

=== "SQLite"

    ```text
    ──► GET /notes
        SQL  BEGIN (implicit)
        SQL  SELECT id, title FROM notes ORDER BY id
        SQL  [generated in 0.00017s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Вивчити FastAPI"}]
    ```

=== "PostgreSQL"

    ```text
    --- старт застосунку (lifespan): перше з'єднання engine, таблиця
        SQL  select pg_catalog.version()
        SQL  [raw sql] {}
        SQL  select current_schema()
        SQL  [raw sql] {}
        SQL  show standard_conforming_strings
        SQL  [raw sql] {}
        SQL  BEGIN (implicit)
        SQL  CREATE TABLE notes (id INTEGER PRIMARY KEY, title VARCHAR(200))
        SQL  [generated in 0.00008s] {}
        SQL  INSERT INTO notes (id, title) VALUES (1, 'Вивчити FastAPI')
        SQL  [generated in 0.00014s] {}
        SQL  COMMIT

    === 1. GET: читання → BEGIN (implicit) … ROLLBACK

    ──► GET /notes
        SQL  BEGIN (implicit)
        SQL  SELECT id, title FROM notes ORDER BY id
        SQL  [generated in 0.00018s] {}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Вивчити FastAPI"}]
    ```

The line `[generated in 0.00017s] ()` holds the query parameters: there are none here, so it is an empty tuple (SQLite) or an empty dictionary (PostgreSQL). And `generated in` says that SQLAlchemy has just built this SQL for the first time.

??? question "Think: the endpoint only read data. Where do `BEGIN` and `ROLLBACK` come from?"
    A SQLAlchemy connection always works inside a transaction: the first query opens it implicitly (`BEGIN (implicit)`). The `get_connection` dependency finished the `with engine.connect()` block without `conn.commit()`, so the engine **rolled** the transaction **back**. For reading this does no harm, but anything written without `commit()` would be lost.

    The first three PostgreSQL lines are service queries: on the first connection the dialect asks the server for its version and settings. Here the first connection was opened by lifespan when the application started. In `GET /notes` the connection already comes from the pool, so there are no service queries there.

The same `GET /notes`, step by step:

```mermaid
flowchart TD
    subgraph S1["get_connection: with engine.connect()"]
        direction LR
        take["connection<br>from the pool"]
    end
    subgraph S2["conn.execute(text(...))"]
        direction LR
        begin["BEGIN (implicit)"] --> sel["SELECT id, title<br>FROM notes ORDER BY id"]
    end
    subgraph S3["the endpoint's response"]
        direction LR
        rows["200<br>id 1, 'Вивчити FastAPI'"]
    end
    subgraph S4["end of the with block in the dependency"]
        direction LR
        q{"was there a<br>conn.commit()?"} -- yes --> commit["COMMIT<br>POST /notes"]
        q -- no --> rb["ROLLBACK<br>GET /notes"]
    end
    S1 --> S2 --> S3 --> S4
    class take,begin,sel,commit step;
    class rows success;
    class q decision;
    class rb warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Now a write with parameters. The second endpoint of the same application takes a note from the request body and passes it as a dictionary, and the code has the same `VALUES (:id, :title)` for both databases:

```python
@app.post("/notes", status_code=201)
def create_note(note: NoteIn, conn: ConnDep) -> dict:
    """Django: Note.objects.create(...). Parameters :id, :title — echo will show them separately from the SQL."""
    conn.execute(text("INSERT INTO notes (id, title) VALUES (:id, :title)"), note.model_dump())
    conn.commit()                                                  # without it — ROLLBACK, and there will be no note
    return note.model_dump()
```

Dmytro adds the note "Купити молоко":

=== "SQLite"

    ```text
    ──► POST /notes   тіло: {"id": 2, "title": "Купити молоко"}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (id, title) VALUES (?, ?)
        SQL  [generated in 0.00019s] (2, 'Купити молоко')
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 2, "title": "Купити молоко"}
    ```

=== "PostgreSQL"

    ```text
    ──► POST /notes   тіло: {"id": 2, "title": "Купити молоко"}
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (id, title) VALUES (%(id)s, %(title)s)
        SQL  [generated in 0.00013s] {'id': 2, 'title': 'Купити молоко'}
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"id": 2, "title": "Купити молоко"}
    ```

Three things are easy to see here. The values go on a **separate line**, not inside the command. The dialect translated `:id` and `:title` differently: into `?` for `sqlite3` and into `%(id)s`, `%(title)s` for `psycopg`. And this time there is `COMMIT` at the end, not `ROLLBACK`: the endpoint itself called `conn.commit()`.

The third request is `GET /notes` again (SQLite):

```text
──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT id, title FROM notes ORDER BY id
    SQL  [cached since 0.01228s ago] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [{"id": 1, "title": "Вивчити FastAPI"}, {"id": 2, "title": "Купити молоко"}]
```

The note is there because `POST` committed it. And instead of `generated in` we now see `cached since 0.01228s ago`: SQLAlchemy had already built this SQL for the first `GET`, so it took the ready one from its cache. Every new HTTP request is a new transaction (`BEGIN … ROLLBACK`), but not a new translation.

In the notes project `echo` is not turned on. Instead, `log_sql` from `request_log.py` prints the same SQL **on one line**, next to the lines about the API request ([result below](#result)). The principle is the same: SQLAlchemy reports every command before handing it to the driver. `echo=True` is the quickest way to take a look; our log is easier to read.
### `text()` and named parameters { #theory-text }

In SQLAlchemy raw SQL is wrapped in `text(...)`, and the values are passed as a **dictionary** with names:

```python
# chapter 8
conn.execute("SELECT id, title, done FROM notes WHERE id = ?", (note_id,))
# chapter 9
conn.execute(text("SELECT id, title, done FROM notes WHERE id = :id"), {"id": note_id})
```

| `sqlite3` | SQLAlchemy | What it gives you |
|---|---|---|
| `"... WHERE id = ?"` | `text("... WHERE id = :id")` | the parameter has a **name** — no need to count `?` marks |
| `(note_id,)` — a tuple | `{"id": note_id}` — a dictionary | you can pass `model.model_dump()` directly |
| `row["title"]` through `row_factory` | `.mappings()` → `row["title"]` | a row as a dictionary |
| `.fetchone()` | `.first()`, `.one()`, `.scalar_one()` | `.one()` raises an error if there is not exactly one row |
| `cursor.lastrowid` | `INSERT ... RETURNING id, title, done` | the database returns the new row right away; PostgreSQL works this way too |
| `conn.commit()` | `conn.commit()` | the same — "commit as you go" |

The rule from [chapter 8](08_raw_sql.md#injection) has not changed: values go only as parameters. They are just written as `:name` now. How SQLAlchemy sends parameters: [Sending Parameters](https://docs.sqlalchemy.org/en/20/tutorial/dbapi_transactions.html#sending-parameters).

### `MetaData` and `Table`: a table as an object { #theory-metadata }

In our `db.py` the table is a `CREATE TABLE …` string inside `text()`. For Python it is just text. Make a mistake in a column name in a `SELECT`, and you will find out only when the query reaches the database. Add a column, and you have to hunt for it in every SQL string.

Remember the filing cabinet from chapter 8. A **description** can hang on its door: which drawers there are and what lies in each one. From such a description a carpenter can build a cabinet that does not exist yet. And a journalist can find the right drawer without opening them all one after another.

In Core this description is `MetaData`, a catalog of tables. Each `Table` is an entry in it about one table. SQLAlchemy generates the SQL from this description itself. This is the middle layer between raw SQL and the ORM.

Dmytro decides to try it on his notes, for now in the laboratory ([`04_metadata.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/04_metadata.py)). He describes the table once, and the application's lifespan creates it:

```python
from sqlalchemy import Boolean, Column, Connection, Integer, MetaData, String, Table, create_engine, insert, select

metadata_obj = MetaData()                 # catalog of tables

notes_table = Table(
    "notes",
    metadata_obj,                         # the table registers itself in the catalog
    Column("id", Integer, primary_key=True),
    Column("title", String(200), nullable=False),
    Column("done", Boolean, nullable=False, default=False),
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    metadata_obj.create_all(engine)       # CREATE TABLE for every table in the catalog that does not exist yet
    yield
    metadata_obj.drop_all(engine)
    engine.dispose()
```

(In the file, lifespan also prints headings and, before startup, silently removes the table if the previous run crashed; those lines are left out here.)

The catalog knows about the table even before it appears in the database. The script prints this before the application starts; `каталог` is "catalog" and `колонки` is "columns":

```text
--- каталог: ['notes'] | колонки: ['id', 'title', 'done']
```

And this is what `create_all` sent to the database at startup ([`metadata_sqlite.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/metadata_sqlite.txt), [`metadata_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/metadata_pg.txt)):

=== "SQLite"

    ```text
    --- старт (lifespan): create_all — SQLAlchemy сам пише CREATE TABLE
        SQL  BEGIN (implicit)
        SQL  PRAGMA main.table_info("notes")
        SQL  [raw sql] ()
        SQL  PRAGMA temp.table_info("notes")
        SQL  [raw sql] ()
        SQL  
             CREATE TABLE notes (
             	id INTEGER NOT NULL, 
             	title VARCHAR(200) NOT NULL, 
             	done BOOLEAN NOT NULL, 
             	PRIMARY KEY (id)
             )
             
        SQL  [no key 0.00004s] ()
        SQL  COMMIT
    ```

=== "PostgreSQL"

    ```text
    --- старт (lifespan): create_all — SQLAlchemy сам пише CREATE TABLE
        SQL  BEGIN (implicit)
        SQL  SELECT pg_catalog.pg_class.relname 
             FROM pg_catalog.pg_class JOIN pg_catalog.pg_namespace ON pg_catalog.pg_namespace.oid = pg_catalog.pg_class.relnamespace 
             WHERE pg_catalog.pg_class.relname IN (%(table_names_1)s::VARCHAR) AND pg_catalog.pg_class.relkind = ANY (ARRAY[%(param_1)s::VARCHAR, %(param_2)s::VARCHAR, %(param_3)s::VARCHAR, %(param_4)s::VARCHAR, %(param_5)s::VARCHAR]) AND pg_catalog.pg_table_is_visible(pg_catalog.pg_class.oid) AND pg_catalog.pg_namespace.nspname != %(nspname_1)s::VARCHAR
        SQL  [cached since 0.004687s ago] {'param_1': 'r', 'param_2': 'p', 'param_3': 'f', 'param_4': 'v', 'param_5': 'm', 'nspname_1': 'pg_catalog', 'table_names_1': 'notes'}
        SQL  
             CREATE TABLE notes (
             	id SERIAL NOT NULL, 
             	title VARCHAR(200) NOT NULL, 
             	done BOOLEAN NOT NULL, 
             	PRIMARY KEY (id)
             )
             
        SQL  [no key 0.00009s] {}
        SQL  COMMIT
    ```

There is one description, but the `CREATE TABLE` differs: `Integer` with `primary_key=True` became `INTEGER` in SQLite and `SERIAL` in PostgreSQL, a counter that hands out the numbers itself.

??? question "Think: why does `create_all` first run `PRAGMA table_info` (and on PostgreSQL, a query to `pg_catalog.pg_class`)?"
    To **check** whether the table already exists. `create_all` creates only those tables from the catalog that are not in the database yet. So you can run it at every startup: the second time it will not break anything. This is the same `IF NOT EXISTS` that Dmytro wrote by hand in chapter 8. Each database has its own way to check: SQLite asks `PRAGMA`, PostgreSQL asks its system catalog.

Now writing and reading also go through objects, without SQL strings. Taras's app sends several notes in one request, so Dmytro makes an endpoint for a batch, and the list of notes can be filtered by `done`:

```python
@app.post("/notes/bulk-full", status_code=201)
def create_many_full(notes: list[NoteIn], conn: ConnDep) -> dict:
    """The same, but model_dump() without exclude_unset: the same keys in every dictionary."""
    rows = [n.model_dump() for n in notes]
    print("    словники для insert():", rows)
    conn.execute(insert(notes_table), rows)
    conn.commit()
    return {"inserted": len(rows)}


@app.get("/notes")
def list_notes(conn: ConnDep, done: bool | None = None) -> list[dict]:
    """Django: Note.objects.filter(done=False).values("id", "title", "done")."""
    stmt = select(notes_table.c.id, notes_table.c.title, notes_table.c.done).order_by(notes_table.c.id)
    if done is not None:
        stmt = stmt.where(notes_table.c.done.is_(done))
    return [dict(r) for r in conn.execute(stmt).mappings()]
```

=== "SQLite"

    ```text
    ──► POST /notes/bulk-full   тіло: [{"title": "Купити молоко"}, {"title": "Вивчити FastAPI", "done": true}]
        словники для insert(): [{'title': 'Купити молоко', 'done': False}, {'title': 'Вивчити FastAPI', 'done': True}]
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, done) VALUES (?, ?)
        SQL  [generated in 0.00016s] [('Купити молоко', 0), ('Вивчити FastAPI', 1)]
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"inserted": 2}

    === 2. select().where(...) замість рядка SQL

    ──► GET /notes?done=false
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.done 
             FROM notes 
             WHERE notes.done IS 0 ORDER BY notes.id
        SQL  [generated in 0.00012s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Купити молоко", "done": false}]
    ```

=== "PostgreSQL"

    ```text
    ──► POST /notes/bulk-full   тіло: [{"title": "Купити молоко"}, {"title": "Вивчити FastAPI", "done": true}]
        словники для insert(): [{'title': 'Купити молоко', 'done': False}, {'title': 'Вивчити FastAPI', 'done': True}]
        SQL  BEGIN (implicit)
        SQL  INSERT INTO notes (title, done) VALUES (%(title)s::VARCHAR, %(done)s)
        SQL  [generated in 0.00016s] [{'title': 'Купити молоко', 'done': False}, {'title': 'Вивчити FastAPI', 'done': True}]
        SQL  COMMIT
    ◄── 201 · SQL-запитів: 1
        {"inserted": 2}

    === 2. select().where(...) замість рядка SQL

    ──► GET /notes?done=false
        SQL  BEGIN (implicit)
        SQL  SELECT notes.id, notes.title, notes.done 
             FROM notes 
             WHERE notes.done IS false ORDER BY notes.id
        SQL  [generated in 0.00017s] {}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Купити молоко", "done": false}]
    ```

Two notes make one `INSERT` with a list of parameters, and `SQL-запитів: 1` (one SQL query). The line `словники для insert()` shows the dictionaries passed to `insert()`. The SQLite dialect wrote Python's `False` as `0` (and in `WHERE notes.done IS 0`): there is no separate boolean type there, as you remember from chapter 8. PostgreSQL received real `False`/`True` and writes `IS false`.

The whole application, step by step:

```mermaid
flowchart TD
    subgraph M1["MetaData() and Table(...)"]
        direction LR
        cat["catalog<br>['notes']"] --> cols["columns<br>id, title, done"]
    end
    subgraph M2["lifespan: create_all(engine)"]
        direction LR
        pragma["PRAGMA<br>table_info notes"] --> q{"does the table<br>exist already?"}
        q -- no --> create["CREATE TABLE notes"]
        q -- yes --> skip["do<br>nothing"]
    end
    subgraph M3["POST /notes/bulk-full and GET /notes?done=false"]
        direction LR
        ins["INSERT<br>2 rows"] --> where["WHERE<br>notes.done IS 0"] --> rows["200: id 1,<br>'Купити молоко'"]
    end
    M1 --> M2 --> M3
    class cat,cols,pragma,skip,ins,where step;
    class q decision;
    class create,rows success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

!!! warning "Trap: keys in a list of dictionaries"
    When you pass a list to `insert()`, the set of columns is taken from the **first** dictionary. A key that is missing from the first dictionary is silently lost in the ones that follow. So every dictionary must have the same keys.

This is exactly how an "optimization" that is easy to make in an API goes wrong: in PATCH Dmytro is already used to `model_dump(exclude_unset=True)`, taking only the fields the client really sent. In the second endpoint, `POST /notes/bulk`, he writes the same thing: `rows = [n.model_dump(exclude_unset=True) for n in notes]`. Taras sends two notes, "Подзвонити мамі" ("Call mom") and "Здати звіт" ("Hand in the report"), and only the second one has `"done": true`:

```text
──► POST /notes/bulk   тіло: [{"title": "Подзвонити мамі"}, {"title": "Здати звіт", "done": true}]
    словники для insert(): [{'title': 'Подзвонити мамі'}, {'title': 'Здати звіт', 'done': True}]
    SQL  BEGIN (implicit)
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)
    SQL  [generated in 0.00013s] [('Подзвонити мамі', 0), ('Здати звіт', 0)]
    SQL  COMMIT
◄── 201 · SQL-запитів: 1
    {"inserted": 2}

──► GET /notes
    SQL  BEGIN (implicit)
    SQL  SELECT notes.id, notes.title, notes.done 
         FROM notes ORDER BY notes.id
    SQL  [generated in 0.00012s] ()
    SQL  ROLLBACK
◄── 200 · SQL-запитів: 1
    [
      {"id": 1, "title": "Купити молоко", "done": false},
      {"id": 2, "title": "Вивчити FastAPI", "done": true},
      {"id": 3, "title": "Подзвонити мамі", "done": false},
      {"id": 4, "title": "Здати звіт", "done": false}
    ]
```

The dictionaries are different, but the parameters are `('Здати звіт', 0)`: the `True` from the second dictionary is gone. The response is `201`, there is no error, and only the next `GET` shows that "Здати звіт" is not marked as done. On PostgreSQL it is the same (`metadata_pg.txt`): `{'title': 'Здати звіт', 'done': False}`. The cure is `model_dump()` without `exclude_unset`, as in `/notes/bulk-full` above.

Three ways to describe the same table, side by side:

| | `text()` | `MetaData` + `Table` (Core) | ORM (chapter 10) |
|---|---|---|---|
| table | a `CREATE TABLE` string | `Table("notes", metadata_obj, Column(...))` | `class NoteRow(Base)` |
| catalog of tables | — | `metadata_obj` | `Base.metadata` — the same `MetaData` |
| create the tables | `conn.execute(text("CREATE …"))` | `metadata_obj.create_all(engine)` | `Base.metadata.create_all(engine)` |
| result | rows | rows | `NoteRow` objects |

??? question "Think: why does Alembic in chapter 11 need the line `target_metadata = Base.metadata`?"
    `MetaData` is a catalog of all the tables described in the code. For `--autogenerate` to find the difference between the code and the database, it needs exactly this catalog. In the ORM it is kept by `Base.metadata`: every class that inherits from `Base` registers its own `Table` there, like `notes_table` above.

The notes project goes straight from `text()` to the ORM in [chapter 10](10_orm.md). The `Table` layer is still worth knowing: the ORM stands on it, and this is exactly how many-to-many link tables are described ([chapter 11+](11b_whole_project.md#anatomy)).

### Sync and async engine { #theory-async }

The colleague scrolls through the code of the news aggregator from [Part V](../05_databases/sqlalchemy_async.md) and asks:

— All the endpoints there are `async def`, with `await` at every step. But in the notes they are plain `def`. Why?

Imagine a waiter. One takes an order to the kitchen and stands at the hatch until the dish is ready. Another hands over the order and goes to the next table, and will come back for the dish when the kitchen rings. In the same time the second one will serve more tables. But only when the kitchen really does cook for a long time, and only if the waiter never gets stuck anywhere.

`await` is exactly that "I'll go to another table while they cook". The engine has an async "twin" for this kind of work. Its SQL is the same; the driver and the `await` are different.

Dmytro tries this on the familiar notes API, in [`02_async_engine.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/02_async_engine.py). The endpoint is the same `GET /notes` as in `01_sync_echo.py`, and the SQL is the same too:

=== "Sync"

    ```python
    engine = create_engine(URL, echo=True, **memory_sqlite(URL))   # postgresql+psycopg://…


    def get_connection() -> Iterator[Connection]:
        with engine.connect() as conn:                                # end of the block without commit() → ROLLBACK
            yield conn


    @app.get("/notes")
    def list_notes(conn: ConnDep) -> list[dict]:
        """Django: Note.objects.values("id", "title"). Only reading, so we do not call commit()."""
        rows = conn.execute(text("SELECT id, title FROM notes ORDER BY id")).mappings().all()
        return [dict(r) for r in rows]
    ```

=== "Async"

    ```python
    async_engine = create_async_engine(ASYNC_URL, echo=True)                 # sqlite+aiosqlite / postgresql+asyncpg


    async def get_session() -> AsyncIterator[AsyncSession]:
        """A session per request: async with … yield. Closing the session after the response is async too."""
        async with AsyncSession(async_engine) as session:
            yield session


    @app.get("/notes")
    async def list_notes(session: SessionDep) -> list[dict]:
        res = await session.execute(text("SELECT id, title FROM notes ORDER BY id"))   # await → the result
        return [dict(r) for r in res.mappings().all()]
    ```

    Lifespan is async too: `async with async_engine.begin() as conn` and `await conn.execute(...)` for the table and the first notes, and `await async_engine.dispose()` at shutdown.

`AsyncSession` is an async **session**; sessions are covered in detail in [chapter 10](10_orm.md#theory-session). Here it only runs the same `text(...)`. This is `GET /notes` on PostgreSQL in the two applications ([`sync_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/sync_pg.txt) and [`async_pg.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/engine_basics/expected_output/async_pg.txt)):

=== "psycopg, `def`"

    ```text
    ──► GET /notes
        SQL  BEGIN (implicit)
        SQL  SELECT id, title FROM notes ORDER BY id
        SQL  [generated in 0.00018s] {}
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Вивчити FastAPI"}]
    ```

=== "asyncpg, `async def`"

    ```text
    ──► GET /notes
        SQL  BEGIN (implicit)
        SQL  SELECT id, title FROM notes ORDER BY id
        SQL  [generated in 0.00007s] ()
        SQL  ROLLBACK
    ◄── 200 · SQL-запитів: 1
        [{"id": 1, "title": "Купити молоко"}, {"id": 2, "title": "Вивчити FastAPI"}]
    ```

The same `BEGIN`, the same `SELECT`, the same `ROLLBACK`, and before them, at startup, the same three PostgreSQL service queries. The difference is only in small things: `asyncpg` prints empty parameters as `()` and `psycopg` as `{}`, and the async application starts with two notes, not one. The database sees no difference: only the way Python waits has changed. The first line of the output shows who carries the queries now: `=== база: PostgreSQL, драйвер: asyncpg, пул: AsyncAdaptedQueuePool` (database, driver, pool).

What exactly changes in the code:

| | Sync | Async |
|---|---|---|
| create | `create_engine(url)` | `create_async_engine(url)` |
| driver in the address | `sqlite://`, `postgresql+psycopg://` | `sqlite+aiosqlite://`, `postgresql+asyncpg://` |
| connection | `with engine.connect() as conn` | `async with engine.connect() as conn` |
| session per request ([chapter 10](10_orm.md)) | `with Session(engine) as session` | `async with AsyncSession(engine) as session` |
| run SQL | `conn.execute(...)` | `await conn.execute(...)`, `await session.execute(...)` |
| close the pool | `engine.dispose()` | `await engine.dispose()` |
| pool (PostgreSQL) | `QueuePool` | `AsyncAdaptedQueuePool` |
| FastAPI endpoint | `def` — FastAPI runs it in a separate thread | `async def` |

??? question "Think: what happens if you forget `await` before `session.execute(...)` in an endpoint?"
    Dmytro checks this with a separate endpoint of the same application:

    ```python
    @app.get("/notes/first-forgot-await")
    async def first_note_forgot_await(session: SessionDep) -> dict:
        res = session.execute(text("SELECT id, title FROM notes ORDER BY id"))         # without await
        print("    без await:", re.sub(r"0x[0-9a-f]+", "0x…", repr(res)))
        return dict(res.first()._mapping)                                             # a coroutine has no .first()
    ```

    ```text
    ──► GET /notes/first-forgot-await
        без await: <coroutine object AsyncSession.execute at 0x…>
        помилка в ендпоінті: AttributeError: 'coroutine' object has no attribute 'first'
    ◄── 500 · SQL-запитів: 0
        Internal Server Error
    ```

    `SQL-запитів: 0`, zero SQL queries: without `await` the query was not even sent. `res` is only a **promise** to run it (a coroutine), and there is no result in it yet. The waiter wrote the order in a notepad but never took it to the kitchen. The client got `500`, and at the end of the output Python also reminds us about the forgotten promise:

    ```text
    sys:1: RuntimeWarning: coroutine 'AsyncSession.execute' was never awaited
    ```

The two paths side by side:

```mermaid
flowchart TD
    subgraph A1["await session.execute(text(...))"]
        direction LR
        sent["SQL went<br>to the database"] --> result["200<br>2 notes"]
    end
    subgraph A2["session.execute(text(...)) without await"]
        direction LR
        coro["coroutine<br>AsyncSession.execute"] --> nosql["SQL was<br>not sent"]
    end
    subgraph A3["res.first()"]
        direction LR
        err["AttributeError<br>no .first()"] --> e500["500<br>Internal Server Error"]
    end
    A1 ~~~ A2
    A2 --> A3
    class sent step;
    class result success;
    class coro,nosql warning;
    class err,e500 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

??? question "Think: so why does the notes project stay sync?"
    Async helps when the server **waits** a lot — for the network, for a remote database — and can serve other requests in that time. But then the whole chain has to be async: an `async def` endpoint, an async driver, `await` at every step. One blocking operation inside `async def` will stop the whole server.

    For notes on SQLite, sync is simpler and safer: FastAPI itself runs `def` endpoints in a thread pool. The async engine, `AsyncSession` and `asyncpg` are in the [news aggregator](../05_databases/sqlalchemy_async.md), where the server really does wait for the network.

Dmytro makes a mental note next to the news bot idea: a service that visits a dozen sites by itself is exactly the "waits a long time for the network" case. There will be `async` there, but later, once the sync notes have become familiar.

How to choose:

```mermaid
flowchart TD
    q1{"waits a long time<br>for the network?"}
    q1 -- no --> sync["def endpoints<br>notes"]
    q1 -- yes --> q2{"is the whole<br>chain async?"}
    q2 -- yes --> async["async def<br>news aggregator"]
    q2 -- no --> trap["one blocking call<br>stops everything"]
    trap --> sync
    class q1,q2 decision;
    class sync,async success;
    class trap warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```
## Code change: `db.py` { #change-db }

[`notes_app/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/db.py):

```python
def get_engine() -> Iterator[Engine]:                      # ONCE, at startup
    url = os.environ.get("DATABASE_URL", "sqlite:///notes.db")
    engine = create_engine(url)
    log_sql(engine)                                        # print every SQL command to the server console
    with engine.begin() as conn:                           # begin(): one transaction, COMMIT at the end of the block
        conn.execute(CREATE_TABLE)
        if conn.execute(text("SELECT COUNT(*) FROM notes")).scalar_one() == 0:
            conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done)"), FIRST_NOTES)
    try:
        yield engine
    finally:
        engine.dispose()                                   # close all connections in the pool


EngineDep = Annotated[Engine, Depends(get_engine, scope="lifespan")]


def get_connection(engine: EngineDep) -> Iterator[Connection]:     # for EVERY request
    with engine.connect() as conn:
        try:
            yield conn
        finally:
            ...                                            # log: "returning the connection to the pool"


ConnectionDep = Annotated[Connection, Depends(get_connection)]
```

| Code | What it does |
|---|---|
| `create_engine(url)` | an engine for the database in the address; no connection is open yet |
| `engine.begin()` | a connection + a transaction; `COMMIT` at the end of the block (or `ROLLBACK` if there was an exception inside) |
| `conn.execute(text(...), FIRST_NOTES)` | `FIRST_NOTES` is a **list** of dictionaries: SQLAlchemy will run `INSERT` for each one (like `executemany`) |
| `yield engine` in `scope="lifespan"` | the engine lives as long as the server runs; the code after `yield` runs at shutdown |
| `engine.dispose()` | close all connections in the pool — the server leaves cleanly |
| `engine.connect()` in `with` | take a connection from the pool; the end of the block returns it |

`check_same_thread=False` is not needed here: for file-based SQLite, SQLAlchemy itself sets up the pool so that connections can be passed between threads.

## Code change: `storage.py` — the same SQL { #change-storage }

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/storage.py). The SQL is the same, only its wrapping has changed:

```python
def get(self, note_id: int) -> Note | None:
    row = self.conn.execute(text("SELECT id, title, done FROM notes WHERE id = :id"),
                            {"id": note_id}).mappings().first()
    return row_to_note(row) if row else None

def create(self, data: NoteCreate) -> Note:
    row = self.conn.execute(text("INSERT INTO notes (title, done) VALUES (:title, :done) "
                                 "RETURNING id, title, done"),
                            data.model_dump()).mappings().one()
    self.conn.commit()
    return row_to_note(row)

def update(self, note_id: int, changes: dict) -> Note:
    note = self.get(note_id).model_copy(update=changes)
    self.conn.execute(text("UPDATE notes SET title = :title, done = :done WHERE id = :id"),
                      note.model_dump())
    self.conn.commit()
    return note
```

??? question "Think: in `update` we pass `note.model_dump()` — the dictionary `{"id": 4, "title": ..., "done": ...}`. How does SQLAlchemy know which value goes where?"
    By **name**. The SQL contains `:title`, `:done`, `:id`, and the dictionary of the `Note` model has exactly these keys. With `?` you would have to watch the order: `(note.title, note.done, note_id)`, and swapping two values is a silent error. Named parameters remove this error.

`INSERT ... RETURNING` means the database inserts a row and **returns it right away**, together with the id it gave out. There is no need to ask separately "which id did you give it?". SQLite has supported `RETURNING` since version 3.35, PostgreSQL for a long time.

`dependencies.py` changed only in its comments; `routers/notes.py` and `schemas.py` did not change by a single character.

## Result: parameters separate from the command { #result }

From the folder `examples/notes_api/db_02_engine_text`:

```bash
pip install -r requirements.txt          # + sqlalchemy
fastapi dev
```

??? warning "Windows: `ImportError: DLL load failed while importing _cache_key_cy: An Application Control policy has blocked this file`"
    The code is not to blame here. SQLAlchemy has compiled modules (`.pyd`) for speed, and Windows (Smart App Control or another security policy) does not let Python load them. The server crashes already at `from sqlalchemy import ...`. The same modules in pure Python lie right next to them, but Python picks the `.pyd` first. There are two ways out.

    **1. A pure Python build of SQLAlchemy.** On PyPI it sits next to the regular one: the file `sqlalchemy-…-py3-none-any.whl`. In PowerShell, in your `.venv`:

    ```powershell
    pip download sqlalchemy --no-deps --only-binary :all: --platform any -d $env:TEMP\sa_wheel
    pip install --force-reinstall --no-deps (Get-ChildItem $env:TEMP\sa_wheel\sqlalchemy-*-py3-none-any.whl).FullName
    python -c "from sqlalchemy.util import has_compiled_ext; print(has_compiled_ext())"
    ```

    The last command should print `False`: there are no compiled modules. Building SQLAlchemy from source (`--no-binary sqlalchemy`) will not help: if the computer has a compiler, the build will create the same `.pyd` files again. In a learning project you will not notice the difference in speed. Do not turn off Smart App Control for this: you can turn it on again only by reinstalling Windows.

    **2. Running in WSL** (Linux inside Windows): this policy does not apply there. See below how to do it.

??? tip "Running through WSL"
    The Windows environment `.venv` does not work in WSL: it contains `.pyd` files and `python.exe`, while WSL needs Linux packages. So WSL gets a separate environment; create it once:

    ```bash
    python3 -m venv ~/.venvs/notes
    ```

    After that there are three steps. The `C:` drive in WSL is `/mnt/c`, so the path to the step's folder is a full one (replace `<твоє_ім'я>` with your user name and `<де_лежить>` with the place where the project lies):

    ```bash
    cd /mnt/c/Users/<твоє_ім'я>/<де_лежить>/news_hub/examples/notes_api/db_02_engine_text
    source ~/.venvs/notes/bin/activate
    pip install -r requirements.txt
    fastapi dev --port 8001
    ```

    In the browser on Windows: http://127.0.0.1:8001/docs.

    | What | Why |
    |---|---|
    | `cd /mnt/c/...` with the full path | after opening WSL you are in the home folder `~`; the relative path `examples/...` will not be found from there |
    | an environment in `~/.venvs`, not in the project folder | WSL reads files on `/mnt/c` slowly; installing there takes several times longer |
    | running from the step's folder, not from `notes_app` | that is where `pyproject.toml` is, from which `fastapi dev` takes the application |
    | `--port 8001` | if 8000 is already taken (for example, by a server in Windows), you will get `Address already in use` |

    Next time you only need `cd` to the right step, `source ~/.venvs/notes/bin/activate` and `fastapi dev --port 8001`. For each new step, first run `pip install -r requirements.txt` in its folder.

In [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_02_engine_text/notes_app/request_log.py) `log_sql(engine)` subscribes to the SQLAlchemy event [`before_cursor_execute`](https://docs.sqlalchemy.org/en/20/core/events.html#sqlalchemy.events.ConnectionEvents.before_cursor_execute) — "I am about to run SQL". Now the log shows the SQL **the way the database receives it**: with parameter marks and, separately, the parameters themselves (`параметри`). In the log `залежність` is "dependency" and `ендпоінт` is "endpoint". This is the real log of the same requests as in chapter 8 (the requests after `DELETE` are left out; then the server is stopped with `Ctrl+C`):

```text
INFO:     Waiting for application startup.
    залежність get_engine: створюємо engine під час старту сервера
    адреса бази(url='sqlite:///notes.db')
    SQL  CREATE TABLE IF NOT EXISTS notes ( id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0 )
    SQL  SELECT COUNT(*) FROM notes
    SQL  INSERT INTO notes (title, done) VALUES (?, ?)   параметри: [('Купити молоко', False), ('Вивчити FastAPI', False), ('Подзвонити мамі', True)]
    SQL  COMMIT
INFO:     Application startup complete.

──► GET /notes?search=мол
    залежність get_connection: взяли з'єднання з пулу
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='мол', done=None)
    SQL  SELECT id, title, done FROM notes WHERE title LIKE ? ORDER BY id LIMIT ? OFFSET ?   параметри: ('%мол%', 10, 0)
◄── 200 GET /notes?search=мол · 28.5 мс
    залежність get_connection: повертаємо з'єднання в пул

──► POST /notes   тіло: {"title": "Купити хліб"}
    залежність get_connection: взяли з'єднання з пулу
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
    SQL  INSERT INTO notes (title, done) VALUES (?, ?) RETURNING id, title, done   параметри: ('Купити хліб', False)
    SQL  COMMIT
◄── 201 POST /notes · 67.4 мс
    залежність get_connection: повертаємо з'єднання в пул

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_connection: взяли з'єднання з пулу
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    SQL  UPDATE notes SET title = ?, done = ? WHERE id = ?   параметри: ('Купити хліб', True, 4)
    SQL  COMMIT
◄── 200 PATCH /notes/4 · 51.2 мс
    залежність get_connection: повертаємо з'єднання в пул

──► DELETE /notes/4
    залежність get_connection: взяли з'єднання з пулу
    залежність get_note_or_404(note_id=4)
    SQL  SELECT id, title, done FROM notes WHERE id = ?   параметри: (4,)
    ендпоінт delete_note(note=Note(id=4, title='Купити хліб', done=True))
    SQL  DELETE FROM notes WHERE id = ?   параметри: (4,)
    SQL  COMMIT
◄── 204 DELETE /notes/4 · 33.4 мс
    залежність get_connection: повертаємо з'єднання в пул
INFO:     Shutting down
INFO:     Waiting for application shutdown.
    залежність get_engine: закрили з'єднання пулу (зупинка сервера)
INFO:     Application shutdown complete.
```

??? question "Think: in the code we wrote `:title`, but the log shows `?`. Who replaced it, and why?"
    SQLAlchemy did. It knows which parameter format is expected by the driver of the database in `DATABASE_URL`: for `sqlite3` it is `?`. For `psycopg` and PostgreSQL it would translate to `%(title)s`. You write `:title` once, and the translator adjusts the text for each database.

What else you can see:

1. **Parameters are separate from the command** — in the chapter 8 log `sqlite3` printed the values inside the SQL, and that could be confusing. Here everything is honest: the command `... WHERE id = ?` and, separately, `параметри: (4,)`.
2. **"Took a connection from the pool" / "returning it to the pool"** (`взяли з'єднання з пулу` / `повертаємо з'єднання в пул`) instead of "opened / closed". The connection is not closed after the request — the next one will get it.
3. **At shutdown** `get_engine` ran the code after `yield`: `engine.dispose()` closed the connections in the pool.
4. **`RETURNING id, title, done`** — `POST` does not make a separate `SELECT`; the new note came back together with the `INSERT`.

The sequence of one `POST` in time ("Купити хліб" is "Buy bread"):

```mermaid
sequenceDiagram
    participant C as Client
    participant F as FastAPI
    participant D as get_connection
    participant P as Engine pool
    participant DB as notes.db
    C->>F: POST /notes {"title": "Купити хліб"}
    F->>D: dependency for the request
    D->>P: engine.connect()
    P-->>D: connection from the pool
    F->>DB: INSERT ... VALUES (?, ?) RETURNING ...<br>parameters: ('Купити хліб', False)
    DB-->>F: row (4, 'Купити хліб', 0)
    F->>DB: COMMIT
    F-->>C: 201 {"id": 4, ...}
    D->>P: end of with: connection back to the pool
```

## Summary and rule { #rule }

- The database address is one line, `DATABASE_URL`; the code does not know whether it is SQLite or PostgreSQL.
- There is one `engine` for the whole server (`scope="lifespan"`), and it keeps the connection pool; at shutdown — `engine.dispose()`.
- A connection is per request, comes from the pool and returns to the pool.
- Raw SQL goes in `text(...)`; values go as named parameters `:name`, in a dictionary.
- Layers: Core (engine, pool, dialect, `text()`, `select()`) sits on top of the DBAPI driver; the ORM sits on top of Core.
- `MetaData` is a catalog of tables, `Table` is a table as an object; `create_all` writes `CREATE TABLE` itself; the ORM stands on the same `MetaData`.
- `echo=True` lets you see every SQL command, `BEGIN`/`COMMIT`/`ROLLBACK` and the parameters.
- An async engine is the same SQL through `create_async_engine`, `async with` and `await`; the whole chain must be async.
- The SQL has not changed: here SQLAlchemy is only a translator and a connection dispatcher.

## How Django does it { #django }

| What | Django | Here |
|---|---|---|
| database address | [`DATABASES = {"default": {"ENGINE": ..., "NAME": ...}}`](https://docs.djangoproject.com/en/5.2/ref/settings/#databases) | `DATABASE_URL = "sqlite:///notes.db"` |
| move to PostgreSQL | change `DATABASES` | change `DATABASE_URL` (+ the `psycopg` driver) |
| connection per request | Django opens it itself; `CONN_MAX_AGE` keeps it open between requests | `get_connection` takes it from the `engine` pool |
| raw SQL | [`with connection.cursor() as c: c.execute("... %s", [x])`](https://docs.djangoproject.com/en/5.2/topics/db/sql/#executing-custom-sql-directly) | `conn.execute(text("... :x"), {"x": x})` |

In Django Dmytro never created an "engine": Django itself plays this role, based on the `DATABASES` settings. FastAPI does not do this, and that is why you write `get_engine`. In return, it is easy to see exactly what happens and when.

## Compared with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_01_sqlite_raw/notes_app examples/notes_api/db_02_engine_text/notes_app
```

```text
 .../notes_app/db.py                                | 86 +++++++++++-----------
 .../notes_app/dependencies.py                      |  6 +-
 .../notes_app/main.py                              | 18 ++---
 .../notes_app/request_log.py                       | 18 ++++-
 .../notes_app/storage.py                           | 53 +++++++------
 5 files changed, 100 insertions(+), 81 deletions(-)
```

| File | Change |
|---|---|
| `db.py` | `init_db` → `get_engine` (engine + pool); `get_connection` takes from the pool |
| `storage.py` | `?` → `:name`, `text(...)`, `.mappings()`, `RETURNING` |
| `request_log.py` | `log_sql` through SQLAlchemy events: parameters shown separately |
| `dependencies.py`, `main.py` | comments and description |
| `requirements.txt` | + `sqlalchemy` |
| `routers/notes.py`, `schemas.py` | **no changes** |

Compare the `storage.py` of the two steps: `git diff --no-index examples/notes_api/db_01_sqlite_raw/notes_app/storage.py examples/notes_api/db_02_engine_text/notes_app/storage.py` — every SQL command is recognizable, only the marks and the calls have changed.

## Try it { #try }

1. Run it with another database: `DATABASE_URL=sqlite:///other.db fastapi dev` (PowerShell: `$env:DATABASE_URL="sqlite:///other.db"`, then `fastapi dev`). A new file with three notes will appear.
2. Create several notes in a row and look at the console: `взяли з'єднання з пулу` ("took a connection from the pool"), and there are no new connections to the file.
3. Stop the server — the last line is `закрили з'єднання пулу` ("closed the connections in the pool").
4. Add `echo=True` to `create_engine(url)` in `db.py` and create a note. Compare the `echo` log with the `log_sql` lines: what does only `echo` show?
5. Run the scripts from [`examples/engine_basics`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/engine_basics) on PostgreSQL (the commands are in the folder's README) and compare your outputs with `expected_output/`: what changed, apart from the time in `[generated in …]`? Then in `02_async_engine.py` remove `await` before `session.execute` in `list_notes` and compare `GET /notes` with what `GET /notes/first-forgot-await` already shows.

## Check yourself { #questions }

??? question "How does an `engine` differ from a connection?"
    A connection is one "conversation" with the database. An `engine` is a connection factory with a pool: it knows the address and the dialect, hands out connections and takes them back. There are many connections and they are short; there is one engine for the whole server.

??? question "Why is `get_engine` `scope="lifespan"`, while `get_connection` is per request?"
    The engine and the pool are expensive to create, and all requests share them. A connection, on the other hand, carries the transaction of a specific request, so each request has its own.

??? question "Why is `:title` better than `?`?"
    The parameter has a name: values are passed as a dictionary, the order does not matter, and you can hand over a model's `model_dump()`. And SQLAlchemy itself translates `:title` into the format of the specific database driver.

??? question "Who translates `.ilike(...)` into `lower(...) LIKE lower(?)` for SQLite and into `ILIKE` for PostgreSQL?"
    The dialect. It knows what the specific database in the address can do and writes SQL in its language. The query code stays the same.

??? question "How does `metadata_obj.create_all(engine)` differ from `CREATE TABLE` in `text()`?"
    The table is described by a `Table` object in the `MetaData` catalog, and SQLAlchemy writes `CREATE TABLE` itself. First it checks whether the table already exists, and it creates only the missing ones. The ORM (`Base.metadata`) and Alembic stand on the same `MetaData`.

??? question "What will appear in the console if you read data through `engine.connect()` and do not call `commit()`?"
    `BEGIN (implicit)`, the query itself and `ROLLBACK`: a connection is always in a transaction, and without `commit()` the engine rolls it back.

??? question "What does `session.execute(...)` of an async session return without `await`?"
    A coroutine — a promise to run the query. The SQL is not sent (`SQL-запитів: 0`), `.first()` on it fails with `AttributeError`, and the endpoint responds with `500`.

??? question "What does `INSERT ... RETURNING` do?"
    It inserts a row and right away returns its columns, together with the id the database gave out. You do not need a separate `SELECT` or `lastrowid`, and it works the same way in PostgreSQL.

## What's next { #next }

**Growth point.** A human still writes the SQL: every `SELECT`, every `INSERT`, and we translate the result rows into `Note` by hand. Add a new field, and you have to rewrite all the commands. In [chapter 10](10_orm.md) the table will become a Python class, and SQLAlchemy will build the SQL — like `models.py` and `Note.objects` in Django.

Documentation: [SQLAlchemy: creating an engine](https://docs.sqlalchemy.org/en/20/tutorial/engine.html), [the `echo` log](https://docs.sqlalchemy.org/en/20/core/engines.html#configuring-logging), [Asynchronous I/O](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html), [connections, `text()`, `commit()`](https://docs.sqlalchemy.org/en/20/tutorial/dbapi_transactions.html), [FastAPI lifespan dependencies](https://fastapi.tiangolo.com/advanced/lifespan/).
