---
title: "FastAPI PostgreSQL Tutorial: Add a Database to a Project"
description: "How to connect PostgreSQL to FastAPI with SQLAlchemy: the engine, a session, a repository, CRUD and Alembic migrations. Step 3 of the news aggregator."
---

# FastAPI PostgreSQL Tutorial: Add a Database to a Project

**In short.** Data in memory disappears together with the process, so it is moved to a database. In FastAPI use SQLAlchemy with the `asyncpg` driver for PostgreSQL: one `engine` per application and one session per request. Keep the SQL in a separate repository class, and change tables with Alembic migrations.

> **Code for this step:** [`steps/03_sqlalchemy_alembic`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/03_sqlalchemy_alembic).
>
> **Before you start:** [Step 1. The First API with FastAPI](../01_fastapi_basics/index.md): you have a FastAPI application and the `NewsStore` storage passed through `Depends`.

> **What you will take away from this step.** You will move the news from the memory of a process into a database. You will understand what an engine, a session and a transaction are, why you need a repository and why COMMIT has to happen before the client gets the response. You will add full CRUD for a single news item and learn to change the database schema with migrations without losing data.
>
> **How to read.** Every chapter has "Think" questions. Answer first on your own, even if you are only guessing, and only then open the hint.

## Where we are now { #where }

After step 2 the aggregator is an HTTP service with validated data. `POST /api/scrape` collects the news, `GET /api/news` serves them with filters, `/docs` describes the API. The endpoints get the storage through `Depends(get_store)` and do not know how it is built.

And it is built very simply: `NewsStore` is a dictionary `url → NewsItem` in the memory of the uvicorn process.

## Story: the news that disappears { #problem }

At night Dmytro sees the same headline again: on one site, in two channels, retold in two more. Five times the same news item, and every time his heart sinks as if it were something new. He wants a simple thing from the filter: one news item, one time.

News Hub has a small version of this trouble. One news item from rbc.ua is on the front page, in the general feed and in its section, and every new collection brings it again. You can tell "the same one" from a "new one" by the `url`: the address of a news item does not change, however many times you collect it. (The same event on different sites with different addresses will not be recognized by `url`: this is an honest limit of the trick.) But first it turns out that the storage does not even keep what it has already collected.

Let's run two experiments with the code of step 2. First we start **two** uvicorn processes, on ports 8031 and 8032. This happens on a real server: to handle more requests, several copies of the application are started. They are called **workers**. We collect a snapshot of the news through the first process and ask both how many news items they have.

??? question "Think: the first process saved 168 news items. How many will the second one show?"
    A run of step 2:

    ```text
    8031 POST /api/scrape: {'news_saved': 168, 'news_total': 168}
    8031 GET /api/news/count: {'count': 168}
    8032 GET /api/news/count: {'count': 0}
    ```

    Zero. Every process has **its own memory**, and so its own `NewsStore` dictionary. The second process knows nothing about the news of the first one. A client whose request lands on the "wrong" worker sees an empty feed.

The second experiment: stop the first process (`Ctrl+C`) and start it again.

??? question "Think: what will `GET /api/news/count` return after the restart?"
    ```text
    8031 GET /api/news/count: {'count': 0}
    ```

    The dictionary lived in the memory of the process. The process ended, the memory was freed, the news is gone. This happens on every restart: a code update, `--reload`, a server crash.

There are two more problems. The experiment does not show them, but you will notice them as soon as the API starts to grow:

- **only our code keeps `url` unique.** Any other program that writes data knows nothing about this rule;
- **there is no single news item.** The API cannot find, change or delete one news item: it has no identifier.

At the end of the step you will repeat both experiments and see a different result. The answer is [in the CRUD chapter](crud.md#persistence).

## Idea: a blackboard in your room and a shared archive { #idea }

Imagine a newsroom. So far every journalist writes the news **in chalk on a blackboard in their own room**. A colleague from the next room cannot see that board. And in the evening the cleaner wipes it.

??? question "Think: what has to change in the newsroom so that everyone sees the notes and they survive the night?"
    You need a **shared archive** outside the rooms:

    1. The archive stands on its own, so the records do not disappear when a journalist goes home. This is the **database**: a separate program (PostgreSQL) or a file (SQLite).
    2. All the journalists go to the archive. These are several processes with the same `DATABASE_URL`.
    3. The archive has an **archivist** who watches over the rules: "there is already a card with this `url`". These are the database constraints `UNIQUE` and `NOT NULL`.
    4. Every card has a **number**. This is the `id`, by which you can find, change or delete one news item.
    5. If the shape of the card itself changes (a new field appears), the archive is not thrown away. The cards are rewritten by following an instruction. These are **migrations**.

So we need a **database**: the data lives outside the process, the database itself checks the rules (`UNIQUE`, `NOT NULL`), every row has an `id`. We also need a way to change the database schema together with the code without losing the news already collected.

This gives the plan of the step. Connect to the archive. Teach the code to talk to it. Visit it once per request. Work with single cards. Change the shape of the cards with instructions.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| engine, session factory, the `news` table as the `NewsRow` class | `news_hub/db.py`, `tables.py` | [SQLAlchemy Create Table Example with an Async Engine](engine_and_table.md) |
| `NewsRepository`: the same contract as `NewsStore`, but SQL | `news_hub/repository.py` | [FastAPI Repository Pattern Example with SQLAlchemy Upsert](repository.md) |
| `get_db`: one session and transaction per request, COMMIT before the response | `news_hub/db.py`, `api.py` | [FastAPI get_db Dependency: SQLAlchemy Session per Request](session_per_request.md) |
| dependencies `SessionDep` → `RepoDep` → `RowDep`, `Query`, the body: what an endpoint receives | `news_hub/api.py` | [Annotated and Depends](endpoint_inputs.md) |
| `POST /api/news`, `GET/PATCH/DELETE /api/news/{news_id}`, search; `201/404/409/204` | `news_hub/api.py` | [FastAPI CRUD with SQLAlchemy: PATCH, 201, 404 and 409](crud.md) |
| schema migrations, PostgreSQL in Docker | `migrations/`, `alembic.ini`, `docker-compose.yml` | [Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL](alembic.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 2: in the process memory"]
        direction LR
        A0["api.py"] -- "Depends" --> S0["NewsStore<br>dict url → NewsItem"]
        S0 --> L0["disappears on<br>restart"]
    end
    subgraph NEW ["step 3: database"]
        direction LR
        A1["api.py<br>CRUD, 201/404/409/204"] -- "Depends" --> R1["NewsRepository<br>all the SQL"]
        A1 -- "Depends, scope=function" --> G1["get_db<br>session and transaction"]
        R1 --> G1
        G1 --> DB[("PostgreSQL<br>or SQLite")]
        M1["Alembic<br>migrations/"] --> DB
        T1["tables.py<br>NewsRow"] -.-> R1
        T1 -.-> M1
    end
    subgraph NEXT ["next"]
        direction LR
        N1["step 4: Redis cache<br>in front of the repository"] ~~~ N2["step 5: API tests<br>on a test database"] ~~~ N3["step 7: LLM columns<br>migration 0002"]
    end
    OLD --> NEW --> NEXT

    class A0,S0 step
    class L0 error
    class A1,R1,T1 step
    class G1 warning
    class DB,M1 success
    class N1,N2,N3 success
```

Every block of the new design has one job. `api.py` accepts HTTP. `NewsRepository` writes SQL. `get_db` opens and closes the transaction. Alembic creates and changes the tables.

??? question "Think: the endpoints of step 3 do not know whether PostgreSQL or SQLite is under them. Who does know, and how can you make sure of it?"
    Only the **repository** knows: it is the only place with SQL. The tests make sure of it: the same 32 tests pass on both databases. The `TEST_DATABASE_URL` variable chooses the database for the tests.

Four ideas that hold the step together:

- **The repository is the only place with SQL.** The endpoints do not know whether PostgreSQL or SQLite is under them. The same 32 tests pass on both databases (`TEST_DATABASE_URL`).
- **Transaction = request.** `get_db` opens a session, the endpoint does its work, and COMMIT happens before the response (`scope="function"`). The same principle for several repositories is called Unit of Work: [Part V](../../05_databases/README.md).
- **The data rules live in the database.** `UNIQUE (url)` holds for the API, for the migrations and for any other program that writes to `news`. The code only turns a violation into a clear `409`.
- **The schema lives in git.** `tables.py` describes what the table should look like. `migrations/` describes how to get there from any earlier version.

## Reading order { #reading-order }

1. [SQLAlchemy Create Table Example with an Async Engine](engine_and_table.md): connecting to the database and a table as a class.
2. [FastAPI Repository Pattern Example with SQLAlchemy Upsert](repository.md): the same methods, but SQL; `ON CONFLICT` and gaps in `id`.
3. [FastAPI get_db Dependency: SQLAlchemy Session per Request](session_per_request.md): `get_db`, `flush`, `scope="function"`.
4. [Annotated and Depends](endpoint_inputs.md): path, `Query`, body, `Depends` and `Annotated`; the path of one request from text to JSON.
5. [FastAPI CRUD with SQLAlchemy: PATCH, 201, 404 and 409](crud.md): `201`, `404`, `409`, `204`, `PATCH` of only the fields that were sent.
6. [Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL](alembic.md): the database schema as code.
7. [Checkpoint](checkpoint.md): tests, practice, self-check.

The theory for this step: [Part V. Databases: async SQLAlchemy and Alembic](../../05_databases/README.md) and [Dependencies: when the code after `yield` runs](../../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

## Running it { #run }

From the step folder `steps/03_sqlalchemy_alembic`:

```bash
pip install -r requirements.txt
pytest -q                           # 32 passed (in-memory SQLite)
mypy --strict news_hub              # Success: no issues found in 9 source files

# database: without DATABASE_URL it is the file news_hub.db (SQLite) next to the project; with PostgreSQL:
docker compose up -d db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub   # Windows: set DATABASE_URL=...

alembic upgrade head                # create / update the tables
fastapi dev                          # → http://127.0.0.1:8000/docs
```

The same tests on PostgreSQL (create the `news_hub_test` database in advance):

```bash
TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test pytest -q   # 32 passed
```

- `/docs`: first `POST /api/scrape` with `{"source": "snapshot"}`, then `GET /api/news`;
- Postman: Import → `postman/news_hub.postman_collection.json` → Run collection;
- without Postman: `npx newman run postman/news_hub.postman_collection.json`.

??? question "Think: what happens if you skip `alembic upgrade head` and start uvicorn right away?"
    In step 3 `lifespan` **does not create** the tables: that is the job of migrations. The server starts, and `/health` answers. But `GET /api/news` returns `500`, and the uvicorn log says `sqlite3.OperationalError: no such table: news`.

!!! warning "Run `alembic upgrade head` first"
    In step 3 `lifespan` **does not create** the tables: that is the job of migrations. Without `alembic upgrade head` the server starts and `/health` answers, but `GET /api/news` returns `500`, and the uvicorn log says `sqlite3.OperationalError: no such table: news`. Run `alembic upgrade head` with the same `DATABASE_URL` as the server.

## Files of the step { #files }

Now the same thing, file by file: what appears, what changes, what disappears.

| File | What is in it | New? |
|---|---|---|
| [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py) | `DATABASE_URL`, `make_engine`, `SessionFactory`, `Base`, `get_db` | new |
| [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/tables.py) | `NewsRow`: the `news` table (SQLAlchemy 2.0) | new |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/repository.py) | `BaseRepository`, `NewsRepository`: `add_many`, `create`, `find`, `search`, `stats`, `clear` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) | `SessionDep`, `RepoDep`, `RowDep`, `NewsOut`, `NewsCreate`, `NewsPatch`; 11 operations | changed |
| `news_hub/store.py` | `NewsStore` from step 2 | removed |
| [`migrations/versions/0001_news_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/versions/0001_news_table.py) | the first migration: the `news` table and three indexes | new |
| [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/env.py), [`alembic.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/alembic.ini) | async migrations; the database address comes from `news_hub.db` | new |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/docker-compose.yml) | PostgreSQL 16 for development | new |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py) | the `client` fixture: a separate engine and empty tables for every test | new |
| [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py) | 9 CRUD tests | new |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_api.py) | 11 API tests; the fixture moved to `conftest.py` | changed |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/postman/news_hub.postman_collection.json) | 13 requests (there were 7): CRUD added | changed |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/requirements.txt) | `sqlalchemy[asyncio]>=2.1.10`, `asyncpg`, `aiosqlite`, `alembic` | changed |
| `news_hub/models.py`, `parser.py`, `snapshot.py`, `scraper.py` | from steps 1–2 | unchanged |

The structure after the step:

```text
news_hub/
├── news_hub/
│   ├── parser.py     ← parse_rbc_news + типи: HTML → list[RawNews]
│   ├── models.py     ← NewsItem (Pydantic), validate_news: RawNews → перевірені / відхилені
│   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[RawNews]
│   ├── scraper.py    ← крок 2: сторінки rbc.ua через aiohttp — разом (gather) або по черзі
│   ├── db.py         ← крок 3: engine, сесії, get_db (сесія й транзакція на запит)
│   ├── tables.py     ← крок 3: NewsRow — таблиця news (SQLAlchemy 2.0)
│   ├── repository.py ← крок 3: NewsRepository — увесь SQL; замінив NewsStore з кроку 2
│   └── api.py        ← FastAPI: /api/news (+ CRUD /api/news/{id}), /stats, POST /api/scrape
├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
├── migrations/       ← крок 3: Alembic — версії схеми бази (0001: таблиця news)
├── alembic.ini
├── docker-compose.yml ← крок 3: PostgreSQL 16 для розробки
├── postman/news_hub.postman_collection.json   ← 13 запитів з перевірками
├── examples/         ← before_dict.py / after_typed.py — що бачить mypy
└── tests/            ← pytest: моделі, парсер, знімок, API і CRUD (TestClient; SQLite або PostgreSQL)
```

## Comparison with step 2 { #diff }

```bash
git diff --no-index --stat steps/02_typing_pydantic steps/03_sqlalchemy_alembic
git diff --no-index steps/02_typing_pydantic/news_hub steps/03_sqlalchemy_alembic/news_hub
```

The experiments from the story were run on the code of step 2: two processes `uvicorn news_hub.api:app --port 8031` and `--port 8032` (FastAPI 0.166, uvicorn 0.56).

## Summary { #summary }

1. Data in the memory of a process disappears together with the process, and other processes do not see it. Its place is in a database.
2. The endpoints do not know which database is under them: all the SQL lives in the repository.
3. One HTTP request is one session and one transaction, and COMMIT happens before the response.
4. The database itself checks the data rules (`UNIQUE`, `NOT NULL`), and only migrations change the schema.

## What comes next { #next }

Start with the chapter [SQLAlchemy Create Table Example with an Async Engine](engine_and_table.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 4. Middleware, Cache and Redis](../04_middleware_redis/index.md): now every `GET /api/news` is an SQL query to the database. The natural next question is how not to go to the database for the same thing every time. Step 4 puts a Redis cache in front of the repository, limits how often requests can come and moves the collection into the background.

**Official documentation:** [SQL (Relational) Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/): a session per request; [SQLAlchemy: Asynchronous I/O](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html): `AsyncSession`.
