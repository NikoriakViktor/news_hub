---
title: "FastAPI Database Guide: SQLAlchemy, Sessions, Alembic"
description: "A FastAPI database guide: SQL an API needs, async SQLAlchemy 2, a session per request, transactions, the Repository pattern, connection pool and Alembic."
---

# FastAPI Database Guide: SQLAlchemy, Sessions, Alembic

**In short.** FastAPI has no database or ORM of its own, so you assemble the parts: a driver passes queries, SQLAlchemy builds SQL and links rows to objects, a session holds the transaction, and Alembic changes the schema. An endpoint gets the session through `Depends`.

SQLAlchemy 2 in asynchronous mode, a session and a transaction per request, the Repository and Unit of Work patterns, the connection pool, Alembic migrations.

## The ladder of abstractions { #ladder }

Start with the question you need to solve. The driver passes a query to the database, Core builds SQL, and the ORM connects rows with objects. A repository gives operations names from the subject area. You can also build it without an ORM. `Depends` decides who passes a dependency into a function. By itself it does not run SQL. Below is one way to combine these tools in News Hub.

```mermaid
flowchart BT
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    L1["1 · sqlite3 / asyncpg<br>SQL as a string, tuples"] --> L2["2 · SQLAlchemy Core<br>SQL from Python expressions"]
    L2 --> L3["3 · SQLAlchemy ORM<br>row = object, session"]
    L3 --> L4["4 · Repository<br>repo.latest(10)"]
    L4 --> L5["5 · FastAPI Depends<br>repo: RepoDep"]

    class L1 step
    class L2,L3 warning
    class L4 decision
    class L5 success
```

| Rung | What you write | What it hides | Where it is explained |
|---|---|---|---|
| 1. driver (`sqlite3`, `asyncpg`) | `conn.execute("SELECT … WHERE lang = ?", (lang,))` | only the network and the database protocol | [SQL Queries for an API](sql_for_api.md) |
| 2. SQLAlchemy Core | `select(news).where(news.c.lang == lang)` | the SQL text, the difference between dialects (`?` or `%(lang_1)s`), passing values as parameters | [SQLAlchemy async](sqlalchemy_async.md#core-orm) |
| 3. SQLAlchemy ORM | `session.add(NewsRow(...))`, `row.title` | tuples → objects, `INSERT`/`UPDATE` from attribute changes, the transaction | [SQLAlchemy async](sqlalchemy_async.md), [transactions](transactions_and_uow.md) |
| 4. Repository | `await repo.latest(10)` | which query exactly is needed; in tests, that there is no database | [Repository](repository_pattern.md) |
| 5. `Depends` | `repo: RepoDep` | where the session and the repository for this request came from | [Dependencies](../03_fastapi_core/dependencies.md) |

Apart from the ladder there is **Alembic**: it hides not queries but the history of schema changes ([Migrations](migrations.md)).

Every section of this part follows the same plan: **plain Python first** (`sqlite3` from the standard library, a run) → **the problem** (what hurts in it) → **how it is solved** by SQLAlchemy, a pattern or Alembic. When something is unclear on an upper rung, go one rung down: there you can see what exactly it hides.

## Sections

| Section | Code | Status |
|---|---|---|
| [SQL Queries for an API](sql_for_api.md) | — | ready |
| [From Mapped to rollback](session_lab.md) | `examples/databases/session_lab.py` | ready |
| [SQLAlchemy async](sqlalchemy_async.md) | `steps/03_sqlalchemy_alembic/news_hub/db.py`, `tables.py` | ready |
| [SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md) | — | ready |
| [Django ORM and SQLAlchemy: who is responsible for writing](orm_architecture.md) | `examples/databases/orm_architecture.py` | ready |
| [Repository Pattern in Python: SQLAlchemy Example](repository_pattern.md) | — | ready |
| [SQLAlchemy Connection Pool: pool_size and max_overflow](connection_pool.md) | — | ready |
| [Alembic migrations](migrations.md) | `steps/03_sqlalchemy_alembic/migrations/` | ready |

## In practice: Zero to Hero

- [Step 3. The Database: SQLAlchemy and Alembic](../tutorials/03_sqlalchemy_alembic/index.md) — `steps/03_sqlalchemy_alembic`
- The notes route, [chapters 8–11](../notes_tutorial/08_raw_sql.md): the same ladder (raw SQL, engine, ORM, migrations), but synchronous and on SQLite.

Next: [SQL Queries for an API](sql_for_api.md), the queries, indexes and constraints hidden under every rung.

**Haven't chosen a database yet?** In the book "Architecture and Patterns in Python": [SQL, documents, graphs or vectors](https://nikoriak.dev/python-architecture-patterns/en/architecture/choose_database/) and [how to design tables](https://nikoriak.dev/python-architecture-patterns/en/architecture/schema_design/).

**Official documentation:** [SQL (Relational) Databases](https://fastapi.tiangolo.com/tutorial/sql-databases/): a session per request; [SQLAlchemy: ORM Quick Start](https://docs.sqlalchemy.org/en/21/orm/quickstart.html): a class, a session, a query; [Alembic: Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html): the first migration.
