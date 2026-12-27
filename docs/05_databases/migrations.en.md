---
title: "Alembic autogenerate: Safe Migrations and Data Changes"
description: "What Alembic autogenerate sees and what it misses: a renamed column, NOT NULL on a table with rows, data migrations, indexes without locks and downgrade."
---

# Alembic autogenerate: Safe Migrations and Data Changes

**In short.** `alembic revision --autogenerate` compares the models with the database and writes a draft migration. Always read it: it sees a renamed column as a removal and an addition, so the data would be lost. Add `NOT NULL` to a table with rows in three steps: a nullable column, filling it, the constraint.

## Plain Python first { #plain-python }

Without tools, the application itself creates the table at startup. Version 1:

```python title="plain_schema_v1.py"
import sqlite3

conn = sqlite3.connect("app.db")
conn.execute("CREATE TABLE IF NOT EXISTS news (id INTEGER PRIMARY KEY, title TEXT)")   # version 1
conn.execute("INSERT INTO news (title) VALUES ('Курс гривні')")
conn.commit()
print("v1:", conn.execute("SELECT * FROM news").fetchall())
```

```text
v1: [(1, 'Курс гривні')]
```

Now a `summary` column has appeared in the code. Version 2 runs on the **same** database (in its output, `помилка` means "error"):

```python title="plain_schema_v2.py"
import sqlite3

conn = sqlite3.connect("app.db")
# version 2: a summary column was added in the code
conn.execute("CREATE TABLE IF NOT EXISTS news (id INTEGER PRIMARY KEY, title TEXT, summary TEXT)")
try:
    print("v2:", conn.execute("SELECT id, title, summary FROM news").fetchall())
except sqlite3.OperationalError as e:
    print("v2: помилка:", e)
```

```text
v2: помилка: no such column: summary
```

`CREATE TABLE IF NOT EXISTS` saw that the table was there and **did nothing**. The code expects the new schema, the database has the old one. To fix it by hand you write `ALTER TABLE news ADD COLUMN summary TEXT`. But then you have to remember on which server you have already run it, on which you haven't, and in what order to run the next changes. In effect you invent your own schema versioning system.

## How Alembic solves it { #solution }

Alembic is that system. Every schema change is a separate migration file with `upgrade()` and `downgrade()`. The database remembers by itself which version has been applied, in the `alembic_version` table. The `alembic upgrade head` command runs only the migrations this database has not had yet. The first News Hub migration on SQLite (the migration's description is in Ukrainian: "the news table of the aggregator"):

```text
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
```

The second command, `alembic current`, answers `0001 (head)`: the database knows its version, and running it again will do nothing.

## The problem { #problem }

`Base.metadata.create_all()` creates the tables that are missing and does not touch the existing ones. A production database with thousands of news items has to get a new column, an index or a rename **without losing data**, in the same way on every server and with a way to roll back. Alembic keeps schema changes as code. But `alembic revision --autogenerate` is only a draft: it sees a rename as "delete and add" (with data loss), it does not see a change of `server_default` or `CHECK` at all, and in a shared database it offers to delete other people's tables. `NOT NULL` on a filled table fails, `CREATE INDEX` blocks writes, and a new version of the application with a new column breaks the old one, which is still running during the deployment.

The basics of Alembic on the News Hub example (`env.py`, the first migration, `upgrade`/`downgrade`/`current`/`history`, `--sql`, transactional DDL) are covered in [step 3: Alembic migrations](../tutorials/03_sqlalchemy_alembic/alembic.md). Here the topic is what to do when the schema changes on a live database. The example is [`examples/databases/migrations_demo/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/migrations_demo/env.py) (the chain 0001–0004) and [`migrations_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/migrations_demo.py), Alembic 1.20.1, SQLite and PostgreSQL 16 (a separate `migrations` database).

## Mental model { #mental-model }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../interactive/db_session_flow.html){ target=_blank }

During a deployment the old and the new versions of the application work **at the same time** (the old container is still serving requests, the new one is already starting), and the migration runs between them. So every migration has to be compatible with **both** versions of the code. A change that is not compatible with the old version is split into steps: **expand** (add the new thing without breaking the old) → switch the code → **contract** (remove the old thing).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. before the deployment"]
        direction LR
        a0["schema 0001<br>news: id, url, title"] ~~~ a1["application v1<br>knows nothing about category"]
    end
    subgraph S1 ["2. migration 0002: expand"]
        direction LR
        b0["ADD COLUMN category<br>NULL allowed"] --> b1["UPDATE … SET category<br>for existing rows"]
    end
    subgraph S2 ["3. v1 and v2 work together"]
        direction LR
        c0["v1 inserts<br>without category → NULL"] ~~~ c1["v2 always writes<br>category"]
    end
    subgraph S3 ["4. migration 0003: contract"]
        direction LR
        d0["fill the NULLs<br>left by v1"] --> d1["SET NOT NULL"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,a1,c0 step
    class b0,b1 warning
    class c1 decision
    class d0 warning
    class d1 success
```

| Change | Safe right away? | How |
|---|---|---|
| a new table, a new nullable column | yes | one migration (like News Hub's `0002`) |
| a new `NOT NULL` column | no: the old code inserts without it | expand (nullable + data) → contract (`NOT NULL`), or `server_default` |
| rename a column | no: the old code reads the old name | new column → the code writes to both → data → the code reads the new one → delete the old one |
| delete a column | no, while at least one version of the code reads it | first the code without the column, then the migration |
| an index on a large table | blocks writes while it is being built | `CREATE INDEX CONCURRENTLY` |
| narrow a type, add `CHECK` | no, if there are rows that don't pass | check and fix the data, then the constraint |

## A migration with data { #data-migration }

In the code below, the category strings are Ukrainian data: `"Економіка"` ("Economy") and `"Новини"` ("News").

```python title="migrations_demo/versions/0002_category_expand.py (fragment)"
# The table "as it is in this migration", not an imported model: the model will change, the migration must always work.
news = sa.table("news", sa.column("id", sa.Integer), sa.column("url", sa.String), sa.column("category", sa.String))


def upgrade() -> None:
    with op.batch_alter_table("news") as batch:
        batch.add_column(sa.Column("category", sa.String(length=100), nullable=True))
    op.execute(
        news.update()
        .where(news.c.category.is_(None))
        .values(category=sa.case((news.c.url.like("%/economy/%"), "Економіка"), else_="Новини"))
    )
```

```python title="migrations_demo/versions/0003_category_contract.py (fragment)"
def upgrade() -> None:
    # rows the old version managed to insert between 0002 and 0003
    op.execute(news.update().where(news.c.category.is_(None)).values(category="Новини"))
    with op.batch_alter_table("news") as batch:
        batch.alter_column("category", existing_type=sa.String(length=100), nullable=False)
```

`migrations_demo.py` imitates a deployment: two news items before `0002`, and one inserted by the "old version" between `0002` and `0003`:

In the output below, `після` means "after" and the migration descriptions are in Ukrainian.

```text
--- 1. 0001, дані старої версії застосунку, потім 0002 (expand + data migration)
    після 0002: [(1, 'Економіка'), (2, 'Новини'), (3, None)]
    після head: [(1, 'Економіка'), (2, 'Новини'), (3, 'Новини')]
```

```text
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news — таблиця новин
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, category: expand — новий стовпець nullable і заповнення наявних рядків (data migration)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, category: contract — NOT NULL, коли всі версії застосунку вже пишуть category
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, індекс за title без блокування запису (PostgreSQL: CREATE INDEX CONCURRENTLY)
```

The result is the same on SQLite and PostgreSQL.

- **`sa.table(...)` instead of `from app.tables import News`.** A migration is a snapshot of the schema at its own moment. In a year the model will have different columns (or will not exist), and a migration that imports the model will stop working on a new database.
- **Data goes in one `UPDATE`, not in a Python loop.** On millions of rows even that is slow and locks rows: such updates are split into batches (`WHERE id BETWEEN …`) and run separately from the schema change.
- **`0003` fills the gaps once more**: between the migrations the old version inserted a row without `category` (`(3, None)`), and without this `SET NOT NULL` would fail.

## `NOT NULL` at once on a table with rows { #not-null }

```python
Operations(MigrationContext.configure(sync)).add_column("news", Column("source", String(100), nullable=False))
```

```text
--- 4. NOT NULL одразу, на таблиці з рядками
    IntegrityError: column "source" of relation "news" contains null values          (PostgreSQL)
    OperationalError: Cannot add a NOT NULL column with default value NULL            (SQLite)
```

On a developer's empty database such a migration passes, on the production one it fails. The options: expand/contract, as above, or `server_default=`, and then the database fills the existing rows with the default value (in PostgreSQL 11+, without rewriting the table for a constant).

## What autogenerate sees { #autogenerate }

`migrations_demo.py` compares the changed models with the database at `head` using the same function that `alembic revision --autogenerate` calls (`compare_metadata`):

In the output, `перейменували` means "renamed", `додали` "added", and `нічого не знайдено` "nothing found".

```text
--- 3. що бачить autogenerate (модель проти бази на head)
    перейменували title → headline   → ['add_column headline', 'remove_index ix_news_title', 'add_index ix_news_headline', 'remove_column title']
    String(100) → String(200)        → ['modify_type news.category']
    nullable=False → True            → ['modify_nullable news.category']
    додали server_default            → нічого не знайдено
    додали CHECK                     → нічого не знайдено
    перейменували таблицю            → ['add_table articles', 'add_index ix_articles_title', 'remove_index ix_news_title', 'remove_table news']
```

The result is the same on SQLite and PostgreSQL.

| Change in the model | Autogenerate | What to do |
|---|---|---|
| a new table, column, index, `UNIQUE` | sees it | read the migration |
| a type (`String(100)` → `String(200)`) | sees it (`compare_type=True` by default since Alembic 1.12) | check that the data fits the new type |
| `nullable` | sees it | for `NOT NULL`, the data first |
| **renaming a column** | `add_column` + `remove_column`: **the data is lost** | by hand: `op.alter_column("news", "title", new_column_name="headline")`; on a live database, expand/contract |
| **renaming a table** | `add_table` + `remove_table` | by hand: `op.rename_table("news", "articles")` |
| `server_default` | does not see it (`compare_server_default=False` by default) | add `op.alter_column(..., server_default=...)` by hand or turn the comparison on in `env.py` |
| `CheckConstraint` | does not see it | `op.create_check_constraint(...)` by hand |

Autogenerate compares **the model with the database**, not the model with the previous model: it has no history, so it cannot tell "a column disappeared and another one of the same type appeared" from a rename. That is why every generated migration is read before the commit ([step 3: autogenerate is a draft](../tutorials/03_sqlalchemy_alembic/alembic.md#autogenerate)).

### A shared database: autogenerate offers to delete other people's tables { #include-object }

When `migrations_demo.py` was first run in the `postgres` database, which already held the tables of other examples, `alembic check` failed:

```text
INFO  [alembic.autogenerate.compare.tables] Detected removed table 'audit'
INFO  [alembic.autogenerate.compare.tables] Detected removed table 'sources'
INFO  [alembic.autogenerate.compare.tables] Detected removed table 'balances'
alembic.util.exc.AutogenerateDiffsDetected: New upgrade operations detected: [('remove_table', Table('audit', MetaData(), …
```

For autogenerate, "a table in the database that is not in `Base.metadata`" means "delete the table". A migration generated from such a database would contain `op.drop_table` for someone else's data. The solutions: a separate database (or schema) for each application, which is what the example does (`createdb migrations`); or `include_name`/`include_object` in `context.configure(...)` in `env.py`, which skips tables that are not in `target_metadata`.

## `alembic check` in CI { #alembic-check }

```text
--- 2. alembic check: модель і база збігаються?
No new upgrade operations detected.
INFO  [alembic.autogenerate.compare.tables] Detected added column 'news.summary'
    AutogenerateDiffsDetected: New upgrade operations detected: [('add_column', None, 'news', Column('summary', String(length=300), table=<ne
```

The model got a column without a migration, and `check` sees it. From the command line:

```text
$ alembic -c migrations_demo/alembic.ini check            # база на 0003, модель — 0004
FAILED: Target database is not up to date.
$ echo $?
255
$ alembic -c migrations_demo/alembic.ini upgrade head && alembic -c migrations_demo/alembic.ini check
No new upgrade operations detected.
$ echo $?
0
```

`check` works only with a database at `head`, so CI first runs `alembic upgrade head` on a **clean** database (this verifies that the whole chain goes through), then `alembic check`. Tests will not replace this: test databases are created from the models (`create_all`), and the column is there. How this is done in News Hub, and what happens with a "forgotten" migration, is in [step 12: `alembic check`](../tutorials/12_ci_cd/what_to_check.md#alembic-check). Don't forget: `check` has the same blind spots as autogenerate (`server_default`, `CHECK`).

## An index without locking { #concurrently }

```python title="migrations_demo/versions/0004_title_index.py"
def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.create_index("ix_news_title", "news", ["title"], postgresql_concurrently=True)
```

```text
$ alembic -c migrations_demo/alembic.ini upgrade 0003:0004 --sql
BEGIN;

-- Running upgrade 0003 -> 0004

COMMIT;

CREATE INDEX CONCURRENTLY ix_news_title ON news (title);

BEGIN;

UPDATE alembic_version SET version_num='0004' WHERE alembic_version.version_num = '0003';

COMMIT;
```

- **An ordinary `CREATE INDEX` blocks writes to the table** for the whole time it is being built; on a large table that means minutes without `INSERT`/`UPDATE`.
- **`CONCURRENTLY` builds the index without blocking writes**, but it cannot run inside a transaction. On PostgreSQL Alembic wraps a migration in a transaction (transactional DDL), hence `autocommit_block()`: Alembic does a `COMMIT`, runs the statement outside a transaction and opens a new one (you can see this in the SQL above).
- **The price is fewer guarantees.** If `CONCURRENTLY` fails, an invalid index is left behind (`\d news` shows `INVALID`), and `alembic_version` stays at the previous version. You drop the index and run the migration again. That is why such an operation is kept in a separate migration.
- On SQLite `postgresql_concurrently` is ignored: it is an ordinary `CREATE INDEX`, and `0004` passes there too.

## Locks during a migration { #locks }

`ALTER TABLE` takes the strongest lock on a table (`ACCESS EXCLUSIVE`). If a long transaction is reading the table right now, the migration waits in a queue, and **all** new queries to the table line up behind it, even ordinary `SELECT`s, so the API hangs although the change itself takes no time. The protection is a short lock wait in the migration:

```python title="migrations_demo.py (fragment)"
await reader.execute(text("BEGIN"))
await reader.execute(text("SELECT count(*) FROM news"))      # the report holds ACCESS SHARE
await migration.execute(text("SET lock_timeout = '1s'"))
await migration.execute(text("ALTER TABLE news ADD COLUMN source varchar(100)"))
```

```text
--- 7. ALTER TABLE за довгим запитом: lock_timeout (PostgreSQL)
    через 1.0 с: DBAPIError: canceling statement due to lock timeout
```

The migration did not get the lock and failed after a second, instead of hanging the API for as long as the report ran. You repeat it later. In a migration this is `op.execute("SET lock_timeout = '5s'")` at the start of `upgrade()`, or once in `env.py` for all PostgreSQL migrations.

## Two heads { #heads }

Two developers in different branches created migrations from the same `0004`:

```text
--- 5. дві гілки з однаковим down_revision
Generating /tmp/tmpy5si_69t/migrations/versions/0005a_a_summary_column.py ...  done
Generating /tmp/tmpy5si_69t/migrations/versions/0005b_b_views_column.py ...  done
0005a (head)
0005b (head)
    CommandError: Multiple head revisions are present for given argument 'head'; please specify a specific target revision, '<br
Generating /tmp/tmpy5si_69t/migrations/versions/0006_merge_a_and_b.py ...  done
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005b, b: views column
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005a, a: summary column
INFO  [alembic.runtime.migration] Running upgrade 0005a, 0005b -> 0006, merge a and b
0006 (head) (mergepoint)
```

After the branches are merged in git, the chain has forked: `alembic heads` shows two heads, and `upgrade head` refuses. `alembic merge heads -m "…"` creates an empty migration with `down_revision = ("0005a", "0005b")`. The order in which the branches are applied is not guaranteed (here `0005b` came before `0005a`), so they must not depend on each other. `alembic heads` in CI with a check for "exactly one head" catches this before the merge.

## `downgrade` is not a "back" button { #downgrade }

```text
--- 6. downgrade до 0001: дані category втрачено
INFO  [alembic.runtime.migration] Running downgrade 0004 -> 0003, індекс за title без блокування запису (PostgreSQL: CREATE INDEX CONCURRENTLY)
INFO  [alembic.runtime.migration] Running downgrade 0003 -> 0002, category: contract — NOT NULL, коли всі версії застосунку вже пишуть category
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, category: expand — новий стовпець nullable і заповнення наявних рядків (data migration)
    стовпці: ['id', 'url', 'title']
```

`downgrade` brings back the **schema**, not the data: `category`, filled by the migration and by users, disappeared together with the column. Another `upgrade` will fill it again by the rule from `0002`, not with what people typed. On a production database you roll back with a new migration "forward" (a fix), and a backup before the migration protects you from data loss ([step 11](../tutorials/11_compose_deploy/backup_restore.md)). `downgrade` is useful in development and in CI, as a check that the migration can be reversed.

## In News Hub { #news-hub }

| From this page | In News Hub |
|---|---|
| the chain | `0001` (news) → `0002` (LLM analysis) → `0003` (sources) → `0004` (subscriptions) ([`steps/12_ci_cd/migrations/versions/`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/migrations/versions/0002_llm_analysis.py)) |
| expand without contract | `0002` adds 5 columns, **all nullable**: its comment says that the existing rows stay without analysis (NULL) and no data is rewritten, so the change is compatible with the old version of the code |
| a reread automatic migration | `0001`: the `sa.text('now()')` from autogenerate was replaced with `sa.func.now()` ([step 3](../tutorials/03_sqlalchemy_alembic/alembic.md#autogenerate)); `0002`: the docstring says it was generated and reread |
| `batch_alter_table` | `render_as_batch` for SQLite in `env.py`: SQLite cannot do `ALTER COLUMN` |
| a separate migration step | the `migrate` service (`alembic upgrade head`) in Compose; `api` starts after it has finished successfully ([step 11](../tutorials/11_compose_deploy/startup_order.md#change)) |
| `alembic check` in CI | `alembic upgrade head` + `alembic check` on a clean PostgreSQL before `pytest` ([step 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check)) |
| `CONCURRENTLY`, `lock_timeout`, data migration | not used: the indexes were created together with the tables, and there was no data to move |

So far the News Hub schema has only grown (new tables and nullable columns), which is pure expand. The first change that will need expand/contract is any rename or `NOT NULL` on `news`.

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| an automatic migration nobody read | a rename becomes `drop_column`, the data is lost | read every one; `op.alter_column(new_column_name=...)` |
| `import` of models in a migration | an old migration fails when the model has changed | `sa.table(...)` / `sa.column(...)` in the migration itself |
| a `NOT NULL` column on a filled table | `contains null values` (PostgreSQL), `Cannot add a NOT NULL column` (SQLite) | nullable → data → `NOT NULL`, or `server_default` |
| renaming in one step | the old version of the code fails during the deployment | expand/contract |
| `CREATE INDEX` on a large table | writes are blocked for minutes | `postgresql_concurrently=True` in `autocommit_block()` |
| `ALTER TABLE` without `lock_timeout` | queries queue up behind the migration, the API hangs | `SET lock_timeout` in the migration |
| autogenerate in a shared database | `drop_table` for other people's tables | a separate database/schema or `include_object` |
| two heads after a branch merge | `Multiple head revisions are present` | `alembic merge heads`; a check in CI |
| `downgrade` on the production database as a "rollback" | the data of the new columns is lost | a fix in a new migration; a backup before the migration |
| every API process runs the migrations at startup | several `upgrade`s race at the same time | a separate step (`migrate`) before the API starts |
| tests on `create_all` and no `upgrade head` at all | a broken migration chain is green in CI | `alembic upgrade head` + `alembic check` in CI |

## Debugging { #debugging }

- **`alembic upgrade head --sql`** (or `0003:0004 --sql`): SQL without a database, to check what exactly will run and to hand it to an administrator.
- **`alembic current`**, **`alembic history --verbose`**, **`alembic heads`**: where the database is, what the chain is, how many heads there are.
- **`Target database is not up to date`**: `check` or `revision --autogenerate` on a database that is not at `head`: run `upgrade head` first.
- **`Can't locate revision identified by '…'`**: `alembic_version` holds a version that is not in `versions/` (the migration was deleted or renamed after it was applied). Don't delete applied migrations.
- **Autogenerate "does not see" a table**: the module with the models is not imported in `env.py`, and `Base.metadata` is empty ([step 3](../tutorials/03_sqlalchemy_alembic/alembic.md#env)).
- **A migration "hangs"**: in PostgreSQL run `SELECT pid, wait_event_type, query FROM pg_stat_activity WHERE wait_event_type = 'Lock'`: the migration is waiting for a lock behind a long query.

## Security { #security }

- **A backup before a migration** on the production database, and a tested restore ([step 11](../tutorials/11_compose_deploy/backup_restore.md)). `downgrade` does not bring data back.
- **A separate user for migrations.** The rights for `CREATE`/`ALTER`/`DROP` belong to the migrations, not to the user the API runs as.
- **No secrets in `alembic.ini`.** The address with the password comes from an environment variable (`DATABASE_URL` in `env.py`, as in News Hub); `alembic.ini` is committed to git.
- **A data migration is also code that works with user data.** `op.execute` with an f-string and values from the database is the same injection: use `sa.table(...).update().values(...)` or `sa.text(...)` with parameters.

## Questions { #questions }

1. Why must every migration be compatible with both the old and the new version of the application?
2. How do you add a `NOT NULL` column to a table with data without stopping the API?
3. What does autogenerate do if you rename a column in the model? What is the right way?
4. Which changes does autogenerate not see by default?
5. Why don't migrations import the application's models?
6. Why is `autocommit_block()` needed for `CREATE INDEX CONCURRENTLY`, and what happens if it fails?
7. Why is `alembic check` in CI run after `upgrade head` on a clean database?
8. What do you do with two heads after a branch merge?
9. Why is `downgrade` not a way to roll back a failed release on the production database?

??? success "Answers"

    1. During a deployment both versions work at the same time, and the migration runs between them: if it breaks the old version, some requests fail until the old containers stop.
    2. Expand: add a nullable column and fill the existing rows. Deploy code that always writes the column. Contract: fill the `NULL`s that the old version managed to insert, then `SET NOT NULL`. Or do it at once with `server_default`.
    3. `add_column` for the new one + `remove_column` for the old one, so the data of the old column is gone. Do it by hand with `op.alter_column(..., new_column_name=...)`, and on a live database use expand/contract through a new column.
    4. `server_default`, `CheckConstraint`, renames (it sees them as a delete and an add).
    5. A migration is a snapshot of the schema at its own moment. The model will change or disappear, and the old migration will stop working on a new database; `sa.table(...)` describes the table as it was.
    6. `CONCURRENTLY` cannot run inside a transaction, and on PostgreSQL Alembic wraps a migration in a transaction. If it fails, an invalid index is left behind; you drop it and repeat the migration.
    7. `check` works only with a database at `head`; `upgrade head` on a clean database also verifies that the whole chain goes through. Tests don't check this, because their databases are created from the models.
    8. `alembic merge heads`: an empty migration with two `down_revision`s; the branches must not depend on each other, because the order in which they are applied is not guaranteed.
    9. It brings back the schema, not the data: the columns with user data disappear. A rollback is a new migration forward, plus a backup before the migration.

## What's next { #next }

Part V is complete: [SQL Queries for an API](sql_for_api.md) → [SQLAlchemy async](sqlalchemy_async.md) → [transactions](transactions_and_uow.md) → [Repository](repository_pattern.md) → [the pool](connection_pool.md) → migrations. How all of this is put together in News Hub is in [step 3](../tutorials/03_sqlalchemy_alembic/index.md); how migrations are run in Compose is in [step 11](../tutorials/11_compose_deploy/startup_order.md); how they are checked in CI is in [step 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check). Next in the book: [Part VI. Middleware, Cache and Background Tasks](../06_middleware_cache_jobs/README.md).

**Sources:** Alembic: [Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html), [Auto Generating Migrations](https://alembic.sqlalchemy.org/en/latest/autogenerate.html) (the sections "What does Autogenerate Detect (and what does it not detect?)" and "Controlling What to be Autogenerated"), [Working with Branches](https://alembic.sqlalchemy.org/en/latest/branches.html), [Running “Batch” Migrations for SQLite](https://alembic.sqlalchemy.org/en/latest/batch.html), [Operation Reference](https://alembic.sqlalchemy.org/en/latest/ops.html), [Runtime Objects — autocommit_block](https://alembic.sqlalchemy.org/en/latest/api/runtime.html); PostgreSQL: [CREATE INDEX — Building Indexes Concurrently](https://www.postgresql.org/docs/current/sql-createindex.html#SQL-CREATEINDEX-CONCURRENTLY), [ALTER TABLE](https://www.postgresql.org/docs/current/sql-altertable.html), [Explicit Locking](https://www.postgresql.org/docs/current/explicit-locking.html); Martin Fowler: [Parallel Change (expand/contract)](https://martinfowler.com/bliki/ParallelChange.html).
