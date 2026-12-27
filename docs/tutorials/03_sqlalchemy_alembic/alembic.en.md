---
title: "Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL"
description: "An Alembic migration tutorial: why not create_all, how to read a migration file, run upgrade and downgrade, see the SQL and check autogenerate."
---

# Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL

**In short.** `create_all()` only creates tables that do not exist; only a migration can change an existing one without losing data. Alembic keeps every change in a file with `upgrade` and `downgrade` functions. The command `alembic upgrade head` applies all the new ones. Always read the file after `--autogenerate`: it can be wrong.

> Step 3 · chapter 6 of 6. Code: [`migrations/versions/0001_news_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/versions/0001_news_table.py), [`migrations/env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/migrations/env.py), [`alembic.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/alembic.ini), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/docker-compose.yml).
> Theory: [Part V. Databases → Alembic migrations](../../05_databases/README.md).

> **What you will take away from this chapter.** You will understand why tables in a working database are created and changed with **migrations** and not with `create_all()`. You will read the first migration of the step, run it forward and back on SQLite and PostgreSQL, see its SQL without a database and find out where autogenerate gets things wrong. And you will start PostgreSQL for development with one `docker compose up`.

## The task { #task }

The `news` table has to appear in the database. The simplest way is `Base.metadata.create_all()`: it creates the tables that do not exist.

??? question "Think: the database already holds thousands of news items. You added a new column to `NewsRow` and called `create_all()` again. What happens to the table?"
    Nothing. `create_all()` creates only the tables **that do not exist**. The `news` table is already there, so it skips it. The new column will not appear in the database, and the code that reads it will fail.

    Delete the table and create it again? Then thousands of news items are gone.

This is exactly what waits for us in [step 7](../07_llm_api/index.md): the table will get columns for the summary from an LLM, and a database with thousands of news items has to get them **without losing data**. And the schema must be the same on every computer and server.

## Idea: instructions for refitting the archive { #idea }

Let's go back to the archive from the [step overview](index.md#idea). The newsroom decided to add a "summary" field to the cards. The archive is not burned and started over. The archivist gets an **instruction**: "add an empty field 'summary' to every card". And in case the idea does not work out, a **reverse instruction**: "remove this field".

The instructions are numbered and kept in a folder in order. On the door of the archive hangs a sign: "instructions up to No. 3 have been carried out". A new archive in a branch office gets the same folder and carries out the instructions from No. 1, and becomes the same.

??? question "Think: what is needed to make this work with a database? List the parts."
    1. **Instructions as code**: files with steps "forward" (`upgrade`) and "back" (`downgrade`).
    2. **Order**: every instruction knows the previous one.
    3. **A sign on the door**: the database itself records up to which instruction it has been brought.
    4. **A tool** that reads the sign, finds the instructions not yet carried out and carries them out one by one.

    These are **migrations**: versions of the schema as code, in git next to the program. Every migration knows how to move one step forward (`upgrade`) and back (`downgrade`). The tool for SQLAlchemy is **Alembic**. `makemigrations`/`migrate` in Django work the same way.

Let's compare the two ways:

| | `Base.metadata.create_all()` | Alembic |
|---|---|---|
| create a table | yes | yes |
| add a column to an existing table | no | yes |
| roll a change back | no | `alembic downgrade -1` |
| which schema version the database has | unknown | the `alembic_version` table |
| where it is used in the step | `tests/conftest.py`: an empty database for every test | server and development |

`create_all` has not disappeared: in tests the database is empty and temporary every time, and that is just the place for it.

## Change 1: Alembic takes the database address from the application { #env }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../../interactive/db_session_flow.html){ target=_blank }

Alembic is a separate program. It is started with the `alembic` command and knows nothing about our application by itself. It has to be told two things: **which database** to change and **what** the schema should be. The file `migrations/env.py` does this:

```python title="migrations/env.py (fragment)"
from news_hub import tables  # noqa: F401 — the import registers the news table in Base.metadata
from news_hub.db import DATABASE_URL, Base

target_metadata = Base.metadata


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata,
                      render_as_batch=connection.dialect.name == "sqlite")   # SQLite cannot do ALTER COLUMN
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    connectable = create_async_engine(DATABASE_URL, poolclass=pool.NullPool)
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()
```

??? question "Think: the database address can be written into `alembic.ini`. Why is it taken here from `news_hub.db.DATABASE_URL`?"
    So that the application and the migrations **always** look at the same database. If the address is written in two places, sooner or later they will diverge: the migrations will create the table in one database, and the server will look for it in another. With one source, the environment variable `DATABASE_URL`, this is impossible as long as it is the same in both terminals.

Every line of `env.py` has its reason:

| Line | Why |
|---|---|
| `from news_hub import tables` | without the import `Base.metadata` is empty, and autogenerate "does not see" the `news` table |
| `DATABASE_URL` from `news_hub.db` | the application and the migrations **always** look at the same database; there is no address in `alembic.ini` |
| `create_async_engine` + `run_sync` | the drivers are async (`asyncpg`, `aiosqlite`), while Alembic works synchronously; `run_sync` joins them |
| `poolclass=pool.NullPool` | a migration is a one-off action, no connection pool is needed |
| `render_as_batch=...` | SQLite cannot do most `ALTER TABLE`; batch mode rebuilds the table: creates a new one, copies the data, swaps them |

`alembic.ini` holds only `script_location = migrations`, `prepend_sys_path = .` (so that `import news_hub` works from the step folder), the file name template `%%(rev)s_%%(slug)s` and the logging settings.

## Change 2: the first migration { #migration-0001 }

Here is the first "instruction": create the `news` table and three indexes:

```python title="migrations/versions/0001_news_table.py (fragment)"
revision: str = '0001'
down_revision: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('news',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('url', sa.String(length=500), nullable=False),
    ...
    sa.Column('scraped_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('url')
    )
    op.create_index(op.f('ix_news_category'), 'news', ['category'], unique=False)
    op.create_index(op.f('ix_news_lang'), 'news', ['lang'], unique=False)
    op.create_index(op.f('ix_news_source'), 'news', ['source'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_news_source'), table_name='news')
    op.drop_index(op.f('ix_news_lang'), table_name='news')
    op.drop_index(op.f('ix_news_category'), table_name='news')
    op.drop_table('news')
```

- `revision` / `down_revision` are the version and the previous version. Migrations form a chain: `None → 0001 → 0002 → …`. `None` in the first migration means "there was nothing before me".
- `upgrade` is a step forward: `op.create_table` and `op.create_index`. The columns are the same as in `NewsRow`.
- `downgrade` is the mirror of `upgrade` in reverse order: first the indexes, then the table.

??? question "Think: why does `downgrade` drop the indexes first and then the table, and not the other way round?"
    Because it rolls back the steps of `upgrade` in reverse order: what was created last is removed first. The indexes were created after the table and on the table, so they are removed earlier. This way every step of `downgrade` undoes exactly one step of `upgrade`.

Alembic commands (from the step folder):

```bash
alembic revision --autogenerate --rev-id 0001 -m "news table"   # compare NewsRow with the database → a migration file
alembic upgrade head                                            # apply all new migrations
alembic downgrade -1                                            # roll back the last one
alembic current                                                 # which version the database has
alembic history                                                 # all migrations
alembic check                                                   # whether the models match the database
```

`head` is the latest migration in the chain. `-1` means "one back".

What `alembic upgrade head` does, step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. settings"]
        direction LR
        a0["alembic.ini<br>script_location"] --> a1["migrations/env.py"] --> a2["DATABASE_URL<br>from news_hub.db"]
    end
    subgraph S1 ["2. where the database is now"]
        direction LR
        b0["SELECT version_num<br>FROM alembic_version"] --> b1{"table exists?"}
        b1 -- no --> b2["new database<br>version: base"]
        b1 -- yes --> b3["a version, e.g. 0001"]
    end
    subgraph S2 ["3. what to apply"]
        direction LR
        c0["down_revision<br>chain"] --> c1["from the current one<br>to head"]
    end
    subgraph S3 ["4. apply"]
        direction LR
        d0["upgrade() of each<br>one by one"] --> d1["alembic_version<br>= head"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1,b0,c0,c1,d0 step
    class a2 warning
    class b1 decision
    class b2,b3 step
    class d1 success
```

1. Alembic reads `alembic.ini`, finds `migrations/env.py`, and that file takes `DATABASE_URL`.
2. Alembic reads the "sign on the door", the `alembic_version` table. No table means the database is new, the version is `base`.
3. Following the `down_revision` chain, it finds the migrations from the current version to `head`.
4. It runs `upgrade()` of each one in turn and writes the new version into `alembic_version`.

## Result: a migration on SQLite and PostgreSQL { #result }

SQLite is a file in a temporary folder (`DATABASE_URL=sqlite+aiosqlite:///…/news_hub.db`). Let's go the circle: forward, look at the version and the history, back (`таблиця новин агрегатора (крок 3)` in the output means "the news table of the aggregator (step 3)"):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
$ alembic current
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
0001 (head)
$ alembic history
<base> -> 0001 (head), news table — таблиця новин агрегатора (крок 3)
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running downgrade 0001 -> , news table — таблиця новин агрегатора (крок 3)
```

??? question "Think: what will `alembic current` print after `downgrade -1`?"
    Nothing except the `INFO` lines: the database is at version `base` again, and there is no `news` table.

PostgreSQL 16 (`DATABASE_URL=postgresql+asyncpg://news:news@…/news_hub`):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
$ alembic current
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
0001 (head)
$ alembic check
...
No new upgrade operations detected.
```

??? question "Think: SQLite says 'non-transactional DDL', and PostgreSQL says 'transactional DDL'. What does this change if a migration fails in the middle?"
    **DDL** means the commands that change the schema: `CREATE TABLE`, `ALTER TABLE`, `CREATE INDEX`. "Transactional DDL" in PostgreSQL means that even `CREATE TABLE` runs in a transaction: a migration that failed in the middle is rolled back completely. SQLite cannot do this ("non-transactional DDL"): on it half of a migration can stay applied.

`alembic check` on PostgreSQL says `No new upgrade operations detected.`: the models in the code and the schema in the database match.

### The SQL of a migration without a database { #offline }

`--sql` is the "offline" mode: Alembic prints the SQL without running anything. This is how you check a migration before running it on a server, or give the SQL to a database administrator:

```text
$ alembic upgrade head --sql
BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 0001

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
);

CREATE INDEX ix_news_category ON news (category);

CREATE INDEX ix_news_lang ON news (lang);

CREATE INDEX ix_news_source ON news (source);

INSERT INTO alembic_version (version_num) VALUES ('0001') RETURNING alembic_version.version_num;

COMMIT;
```

(Alembic writes the `INFO` lines to stderr, so they will not get into a file with `> migration.sql`.)

Here you can see `alembic_version`, a service table with one row: the number of the current version. It is that same "sign on the door"; step 2 in the diagram above reads it. And `CREATE TABLE news` is the same SQL that we saw from `NewsRow` in [chapter 1](engine_and_table.md#table).

## Autogenerate is a draft, not a finished migration { #autogenerate }

You do not have to write migrations by hand. `alembic revision --autogenerate` compares `Base.metadata` with the database and writes the migration file itself. We checked what it writes for `NewsRow` on an empty PostgreSQL database (in a copy of the step, without the file `0001`):

```text
INFO  [alembic.autogenerate.compare.tables] Detected added table 'news'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_category' on '('category',)'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_lang' on '('lang',)'
INFO  [alembic.autogenerate.compare.constraints] Detected added index 'ix_news_source' on '('source',)'
Generating …/migrations/versions/0001_news_table.py ...  done
```

Everything was found. But let's look at one line of the generated file:

```python title="generated line"
sa.Column('scraped_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
```

??? question "Think: `NewsRow` has `server_default=func.now()`, and the generated migration has `sa.text('now()')`. What happens if you run such a migration on SQLite?"
    `sa.text('now()')` is the **text of a PostgreSQL function**. Alembic read from the database how it describes the default value and copied it word for word. On SQLite, `alembic upgrade head` with such a migration passes, but the very first `INSERT` fails:

    ```text
    OperationalError unknown function: now()
    ```

    It is sneaky: the migration "passed", and it broke later, on the first news item.

That is why in the migration of the step the line was fixed by hand to `server_default=sa.func.now()`: SQLAlchemy puts in the right SQL for each database (`now()` in PostgreSQL, `CURRENT_TIMESTAMP` in SQLite, [chapter 1](engine_and_table.md#table)). The docstring of the migration says so.

!!! warning "Autogenerate does not see everything"
    Autogenerate finds new tables, columns, indexes, constraints. But, for example, it sees a column **rename** as "drop the old one + add a new one", which loses data. Rule: **read every auto-generated migration before committing it**, and `alembic check` will show whether the models match the database.

## PostgreSQL for development: `docker-compose.yml` { #compose }

To check migrations on PostgreSQL, you have to run it somewhere. The simplest way is in Docker:

```yaml title="docker-compose.yml"
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: news_hub
      POSTGRES_USER: news
      POSTGRES_PASSWORD: news          # only for learning on your own computer
    ports:
      - "5432:5432"
    volumes:
      - pgdata:/var/lib/postgresql/data   # the data survives a container restart
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U news -d news_hub"]
      interval: 5s
      timeout: 5s
      retries: 10

volumes:
  pgdata:
```

```bash
docker compose up -d db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub
alembic upgrade head && fastapi dev
```

Compare `environment` with `DATABASE_URL`: database `news_hub`, user `news`, password `news`, port `5432`, the same values.

??? question "Think: you ran `docker compose down` and then `up`. Will the news survive?"
    Yes. `volumes: pgdata` means the data lives in a Docker volume, not in the container: `docker compose down` and `up` do not wipe it. Only `down -v` does.

- `volumes: pgdata`: the data lives in a Docker volume, not in the container: `docker compose down` and `up` do not wipe it (`down -v` does).
- `healthcheck` with `pg_isready`: Docker knows when the database is really ready to accept connections.
- The password `news` is only for your own computer. Secrets in environment variables come in [step 8](../08_security/index.md), and the application itself in a container in [step 10](../10_docker/index.md).

## The trap: "the migration passed, but the server does not see the table" { #pitfall }

In one terminal you set `DATABASE_URL` to PostgreSQL and ran `alembic upgrade head`. You started the server in another terminal, where the variable is not set.

??? question "Think: which database is the server looking at?"
    The SQLite file `news_hub.db` in the current folder, the default address from `news_hub/db.py`. The migration was applied to PostgreSQL, and the server works with SQLite, where there is no `news` table (or it is a different one). Hence `500` with `no such table: news` or "empty" news.

    **Rule:** `DATABASE_URL` must be the same for `alembic` and for the server.

## Summary and rule { #rule }

1. `create_all()` only creates missing tables. Only migrations can change an existing schema without losing data.
2. A migration is a file with `upgrade` and `downgrade`. Migrations form a chain through `down_revision`, and the `alembic_version` table keeps the version of the database.
3. `env.py` takes the database address from the application, so the migrations and the server look at the same database.
4. Autogenerate is a draft: it can write SQL for only one database (`sa.text('now()')`) or take a rename for a deletion. Read every auto-generated migration.

!!! tip "Rule"
    Change the database schema only with migrations: `tables.py` says what the table should be, `migrations/` says how to get there. Autogenerate is a draft: read the file, check it on both databases, run `alembic check`, and only then commit it to git.

## Check yourself { #questions }

1. The database is at version `0001`, and the folder has `0002` and `0003`. What will `alembic upgrade head` do?
2. Why does `env.py` use `NullPool` and not an ordinary pool?
3. You renamed the column `category` in `NewsRow` to `rubric` and ran autogenerate. What must you check in the generated file?
4. Why `alembic upgrade head --sql` if you can simply run the migration?

??? success "Answers"

    1. It reads `alembic_version` (`0001`), finds `0002` and `0003` through the `down_revision` chain, runs their `upgrade()` one by one and writes `0003`.
    2. A migration is a one-off action with one connection; there is no point in keeping a pool of open connections.
    3. Whether the rename turned into "drop `category` + add `rubric`": that would lose all the categories. Such a place is fixed by hand into a column rename.
    4. To see the SQL before it runs: to check the migration before running it on a server, or to give the SQL to a database administrator.

## Reference { #reference }

| Command | What it does |
|---|---|
| `alembic revision --autogenerate --rev-id 0001 -m "news table"` | compare the models with the database → a migration file (a draft) |
| `alembic upgrade head` | apply all new migrations |
| `alembic upgrade head --sql` | print the SQL without running anything |
| `alembic downgrade -1` | roll back the last one |
| `alembic current` | which version the database has |
| `alembic history` | all migrations |
| `alembic check` | whether the models match the database |

| | SQLite | PostgreSQL |
|---|---|---|
| DDL in a transaction | no ("non-transactional DDL") | yes ("transactional DDL") |
| `ALTER TABLE` | limited → `render_as_batch` | full |
| `server_default=sa.text('now()')` | `unknown function: now()` on the first `INSERT` | works |
| `server_default=sa.func.now()` | `CURRENT_TIMESTAMP` | `now()` |

**Next:** [Checkpoint](checkpoint.md). The step is put together: the database, the repository, a session per request, CRUD, migrations. What is left is to check that everything works and to practice.

**Official documentation:** [Alembic: Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html): the first migration; [Alembic: Autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html): what it notices and what it does not.
