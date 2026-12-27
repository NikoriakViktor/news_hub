---
title: "Slow LIKE in PostgreSQL: a pg_trgm Index and EXPLAIN"
description: "How to speed up substring search in PostgreSQL: why a B-tree does not help LIKE with a leading percent, a pg_trgm GIN index, CONCURRENTLY and a plan test."
---

# Slow LIKE in PostgreSQL: a pg_trgm Index and EXPLAIN { #final }

**In short.** An ordinary index does not help a `LIKE '%word%'` search because the pattern starts with `%`. You need the `pg_trgm` extension and a GIN index that searches by groups of three characters: on 200,000 rows the query went from 15 to 0.09 ms. First look with `EXPLAIN` which column the code searches, and put the index on it.

| | |
|---|---|
| Starting point | [step 12](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd` |
| What it trains | a query plan (`EXPLAIN`), the `pg_trgm` trigram index, a migration without locking the table, model ↔ migration ↔ `alembic check`, a test that checks the plan of the real query |
| Difficulty | ★★★ |
| Estimated time | 4–6 h |
| Ready patch | [`news_hub_search_index.patch`](news_hub_search_index.patch) |

## Story { #story }

News Hub has been running for half a year, and the database holds two hundred thousand news items. Olena writes to her son: "Search has started to
think for a while. I search for «Кременчук» (Kremenchuk, a city), and the page answers noticeably slower than in winter". The search code has not changed in this time,
only the amount of data has.

The first thought is "let us add an index on the title, the endpoint searches by title". Adding an index is easy. It is harder
to check that the database really uses it. In this lab you will first find out **which SQL** the code sends to the database,
then measure, and only then change the schema. And a test will prove that the index works exactly for the query that
`NewsRepository.search` executes.

## Goal { #goal }

**Problem.** `GET /api/news/search?q=…` searches for a substring through
[`NewsRepository.search`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/repository.py).
It searches not in `title` but in the `search_text` column: this is the title, the original title, the summary and the keywords,
brought to one letter case back in Python ([step 9](../tutorials/09_telegram_bot/index.md), migration 0008). The condition is
`NewsRow.search_text.contains(fold(q), autoescape=True)`. On the snapshot of 168 news items it is instant. On 200,000 news items
PostgreSQL scans the whole table every time, because `%` at the start of the pattern makes an ordinary B-tree useless.

**Change.** Migration 0011 adds a trigram index on `search_text`. GIN with `gin_trgm_ops` breaks a string into triples of
characters and searches by them. Along the way the migration removes an index that speeds nothing up (`ix_subscriptions_chat_id`).

**Result.** The same query on 200,000 rows goes from 15 ms to 0.09 ms. The tests check the model, the migration in both directions
and the **query plan** on PostgreSQL. The final lab differs from the others exactly in this: here "it works" is proved by a measurement, not
by green tests.

**Rule.** Build an index for the expression that the code **really** sends to the database, not for the one that the name of the
endpoint or `print(stmt)` suggests.

## Where we start { #start }

A copy of step 12 in the root of the book's repository:

```bash
cp -r steps/12_ci_cd lab_final
cd lab_final
pip install -r requirements-dev.txt
pytest -q                     # 609 passed, 8 deselected
mypy --strict news_hub        # Success: no issues found in 43 source files
```

Step 12 already has migrations 0001–0010 (the last one is `0010_analytics_days.py`), so yours will be **0011** with
`down_revision = "0010"`. Check it yourself: `alembic heads` shows `0010 (head)`.

For the query plan you need PostgreSQL. The simplest way is the `postgres` service from the step's Compose
([step 11](../tutorials/11_compose_deploy/index.md)):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres
export DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD з .env>@localhost:5432/news_hub
export TEST_DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD з .env>@localhost:5432/news_hub_test
```

In these two lines `<POSTGRES_PASSWORD з .env>` means "`POSTGRES_PASSWORD` from `.env`". The `news_hub_test` database is separate: the tests do `drop_all` / `create_all`. Create it once:
`docker compose exec postgres createdb -U news news_hub_test`.

## Part 1. Measure before you fix { #measure }

First find out which SQL PostgreSQL receives. `print(stmt)` is no good for this: without a dialect SQLAlchemy prints
the "default" variant.

```python
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite

from news_hub.search import fold
from news_hub.tables import NewsRow

stmt = select(NewsRow.id).where(NewsRow.search_text.contains(fold("Кременчук"), autoescape=True))
print(stmt)                                        # the default dialect
print(stmt.compile(dialect=sqlite.dialect()))
print(stmt.compile(dialect=postgresql.dialect()))
```

```text
WHERE (news.search_text LIKE '%' || :search_text_1 || '%' ESCAPE '/')
WHERE (news.search_text LIKE '%' || ? || '%' ESCAPE '/')
WHERE (news.search_text LIKE '%%' || %(search_text_1)s::VARCHAR || '%%' ESCAPE '/')
```

Only the `WHERE` line is shown, SQLAlchemy 2.1.10. On all dialects it is **`search_text LIKE …`**: not `title`, not
`ILIKE` and not `lower(…)`. `fold()` removed the letter case back in Python, and the database no longer needs to care about it.

Now the plan. Take a table with 200,000 rows in which `search_text` is the title in lowercase, and the same query as in
`search()`. Take a word that is in no row. This is the worst case: the database has to make sure that there are no
matches. PostgreSQL 16.16:

```sql
EXPLAIN (ANALYZE, COSTS OFF)
SELECT id FROM bench WHERE search_text LIKE '%кременчук%' ORDER BY id LIMIT 20;
```

```text
-- 1. без індексу
 ->  Parallel Seq Scan on bench (actual time=11.626..11.627 rows=0 loops=3)
       Filter: (search_text ~~ '%кременчук%'::text)
       Rows Removed by Filter: 66667
 Execution Time: 14.978 ms

-- 2. CREATE INDEX … USING gin (title gin_trgm_ops)
 ->  Parallel Seq Scan on bench (actual time=9.742..9.742 rows=0 loops=3)
       Filter: (search_text ~~ '%кременчук%'::text)
       Rows Removed by Filter: 66667
 Execution Time: 13.023 ms

-- 3. CREATE INDEX … USING gin (search_text gin_trgm_ops)
 ->  Bitmap Heap Scan on bench (actual time=0.035..0.035 rows=0 loops=1)
       Recheck Cond: (search_text ~~ '%кременчук%'::text)
       ->  Bitmap Index Scan on bench_search_trgm (actual time=0.034..0.034 rows=0 loops=1)
             Index Cond: (search_text ~~ '%кременчук%'::text)
 Execution Time: 0.087 ms
```

The three labels in the output mean: "1. without an index", then the `CREATE INDEX` on `title`, then on `search_text`.

??? note "How the `bench` table was created"
    ```sql
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
    CREATE TABLE bench (id serial PRIMARY KEY, title varchar(300) NOT NULL, search_text text NOT NULL);
    INSERT INTO bench (title, search_text)
    SELECT t, lower(t) FROM (
        SELECT 'Новина ' || i || ': ' || (ARRAY['Бюджет', 'Гривня', 'Київ', 'Львів', 'НБУ', 'Енергетика', 'Погода',
                                                'Експорт', 'Освіта', 'Медицина'])[1 + i % 10] || ' ' || md5(i::text) AS t
        FROM generate_series(1, 200000) AS i) AS s;
    VACUUM ANALYZE bench;
    ```

    Each of the three measurements was made after `CREATE INDEX` and `ANALYZE bench`. Between the measurements the previous index was removed. The time
    changes a little from run to run (without an index 26 ms was also seen), but the kind of plan does not.

Index 2 exists but **is not used**: the query asks about `search_text`, and the index is built on `title`. This is the
index that is easiest to add "on autopilot", because the endpoint seems to search by title. Index 3 matches the expression of the query. The price:
on this table there are 33 MB of data and another 48 MB of index.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · code"]
        direction LR
        C1["search_text.contains(fold(q))"] --> C2["postgresql dialect"]
    end
    subgraph S2["2 · SQL in the database"]
        direction LR
        Q1["search_text LIKE '%кременчук%'"]
    end
    subgraph S3["3 · planner"]
        direction LR
        D1{"an index on<br>the same expression?"}
    end
    subgraph S4["4 · result"]
        direction LR
        R1["gin (title …)<br>no: Seq Scan, 13 ms"]
        R2["gin (search_text …)<br>yes: Bitmap Index Scan, 0.09 ms"]
    end
    S1 --> S2 --> S3
    D1 -->|no| R1
    D1 -->|yes| R2

    class C1,C2,Q1 step
    class D1 decision
    class R1 error
    class R2 success
```

!!! warning "A frequent case is not the same as a rare one"
    For a word that is in every tenth row (`'%бюджет%'`, "budget"), the same query with index 3 picks a completely different plan:

    ```text
    ->  Index Scan using bench_pkey on bench (actual time=0.023..0.056 rows=20 loops=1)
          Filter: (search_text ~~ '%бюджет%'::text)
          Rows Removed by Filter: 180
    Execution Time: 0.071 ms
    ```

    The first 20 matches already appear at the start of the scan by `id`, and the database stops. An index is one more option for
    the planner, not an order. Measure on both rare and frequent values.

## Requirements { #requirements }

1. **Migration `0011`** (`migrations/versions/0011_search_index.py`, `down_revision = "0010"`):
    - PostgreSQL: `CREATE EXTENSION IF NOT EXISTS pg_trgm`, then
      `CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_news_search_text_trgm ON news USING gin (search_text gin_trgm_ops)`;
    - SQLite (tests and local runs): an ordinary index `ix_news_search_text_trgm` on `search_text`. There is no trigram
      there, but the schema must match the model;
    - remove `ix_subscriptions_chat_id`: its column is the start of `UNIQUE (chat_id, keyword)`, so a search by `chat_id`
      uses the unique index anyway;
    - `downgrade()` puts everything back as it was (on PostgreSQL, `DROP INDEX CONCURRENTLY`).
2. **The model** (`news_hub/tables.py`) knows about both changes: `Index("ix_news_search_text_trgm", …)` in
   `NewsRow.__table_args__`, `SubscriptionRow.chat_id` without `index=True`.
3. **The tests on PostgreSQL** create the schema through `create_all`, not through migrations, so `pg_trgm` must appear there too.
4. `pytest -q` is green on SQLite and on PostgreSQL. The sequence `alembic upgrade head` → `alembic check` →
   `alembic downgrade -1` → `alembic upgrade head` → `alembic check` passes without errors on both databases.
   `mypy --strict news_hub` is clean.
5. The measurements in [Part 1](#measure) are yours: on your own machine and your own data, with the PostgreSQL version number.

## Acceptance criteria { #acceptance }

Put the file into `tests/integration/test_search_index.py`. The last test runs only with `TEST_DATABASE_URL` pointing to
PostgreSQL. It checks not that the index exists but that **the SQL that `search()` sends** uses this index.
The test does not rewrite the search condition, it captures the real query through the `before_cursor_execute` event.

```python title="tests/integration/test_search_index.py"
"""Final lab: an index for search (migration 0011).

The model, the migration and the query plan are three places that must match. The query plan test runs only on PostgreSQL:
    TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test pytest tests/integration/test_search_index.py
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Index, event, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.schema import CreateIndex

from news_hub.db import Base, make_engine
from news_hub.repository import NewsRepository
from news_hub.tables import NewsRow, SubscriptionRow

PROJECT = Path(__file__).resolve().parents[2]
INDEX = "ix_news_search_text_trgm"
REDUNDANT = "ix_subscriptions_chat_id"
PG_URL = os.getenv("TEST_DATABASE_URL", "")


def indexes(model: type[Base]) -> dict[str, Index]:
    return {str(index.name): index for index in model.__table__.indexes}   # type: ignore[attr-defined]


def test_model_declares_trigram_index_on_search_text() -> None:
    index = indexes(NewsRow).get(INDEX)
    assert index is not None, f"NewsRow не оголошує {INDEX} — alembic check на PostgreSQL впаде"
    ddl = str(CreateIndex(index).compile(dialect=postgresql.dialect()))
    assert "USING gin (search_text gin_trgm_ops)" in ddl              # search() — search_text LIKE '%…%'


def test_subscriptions_have_no_redundant_chat_id_index() -> None:
    assert REDUNDANT not in indexes(SubscriptionRow)


def alembic(db: Path, *args: str) -> None:
    env = os.environ | {"DATABASE_URL": f"sqlite+aiosqlite:///{db}"}
    subprocess.run([sys.executable, "-m", "alembic", *args], cwd=PROJECT, env=env,
                   capture_output=True, text=True, check=True)


def sqlite_indexes(db: Path) -> set[str]:
    with sqlite3.connect(db) as conn:
        return {name for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}


def test_migration_0011_upgrade_and_downgrade(tmp_path: Path) -> None:
    db = tmp_path / "news_hub.db"
    alembic(db, "upgrade", "head")
    after_upgrade = sqlite_indexes(db)
    alembic(db, "downgrade", "-1")
    after_downgrade = sqlite_indexes(db)
    assert INDEX in after_upgrade and REDUNDANT not in after_upgrade
    assert INDEX not in after_downgrade and REDUNDANT in after_downgrade


@pytest.mark.skipif(not PG_URL.startswith("postgresql"), reason="план запиту — лише на PostgreSQL (TEST_DATABASE_URL)")
@pytest.mark.asyncio
async def test_search_uses_trigram_index() -> None:
    """Not a condition copied into the test, but the SQL that NewsRepository.search really sends."""
    engine = make_engine(PG_URL)
    sent: list[tuple[str, Any]] = []

    def capture(conn: Any, cursor: Any, statement: str, parameters: Any, context: Any, executemany: bool) -> None:
        if statement.lstrip().startswith("SELECT") and "FROM news" in statement:
            sent.append((statement, parameters))

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)                  # before_create → CREATE EXTENSION pg_trgm
    event.listen(engine.sync_engine, "before_cursor_execute", capture)
    async with async_sessionmaker(engine)() as session:
        await NewsRepository(session).search("Кременчук")
    event.remove(engine.sync_engine, "before_cursor_execute", capture)
    [(statement, parameters)] = sent
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL enable_seqscan = off"))      # an empty table: otherwise a Seq Scan is cheaper
        plan = "\n".join(row[0] for row in await conn.exec_driver_sql(f"EXPLAIN {statement}", parameters))
    await engine.dispose()
    assert f"Bitmap Index Scan on {INDEX}" in plan, plan
```

`SET LOCAL enable_seqscan = off` is not cheating. On an empty table a scan really is cheaper than any index, and without
this the planner will never show whether it **can** take the index. Whether it **will** take it on live data is shown by
the measurements from Part 1.

**Before the change** (step 12 as it is, with `TEST_DATABASE_URL` on PostgreSQL 16; long lines shortened):

```text
E       AssertionError: NewsRow не оголошує ix_news_search_text_trgm — alembic check на PostgreSQL впаде
E       AssertionError: assert 'ix_subscriptions_chat_id' not in {'ix_subscriptions_chat_id': Index('ix_subscriptions_chat_id', Column('chat_id', BigInteger(), table=<subscriptions>, nullable=False))}
E       AssertionError: assert ('ix_news_search_text_trgm' in {'ix_chat_settings_digest_enabled', 'ix_news_ai_category', 'ix_news_category', 'ix_news_event_id', 'ix_news_lang', 'ix_news_sentiment', ...})
E       AssertionError: Limit  (cost=0.14..44.49 rows=1 width=3658)
E           ->  Index Scan using news_pkey on news  (cost=0.14..44.49 rows=1 width=3658)
E                 Filter: (search_text ~~ '%кременчук%'::text)
FAILED tests/integration/test_search_index.py::test_model_declares_trigram_index_on_search_text
FAILED tests/integration/test_search_index.py::test_subscriptions_have_no_redundant_chat_id_index
FAILED tests/integration/test_search_index.py::test_migration_0011_upgrade_and_downgrade
FAILED tests/integration/test_search_index.py::test_search_uses_trigram_index
4 failed in 4.40s
```

The first message in this output means "NewsRow does not declare `ix_news_search_text_trgm`, `alembic check` on PostgreSQL will fail". On SQLite the plan test is skipped: `3 failed, 1 skipped in 4.24s`.

**After the change:**

```text
$ pytest -q                                   # SQLite
612 passed, 1 skipped, 8 deselected
$ TEST_DATABASE_URL=postgresql+asyncpg://… pytest -q
613 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Migrations, on both databases:

```text
$ alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, Пошук — trigram-індекс на news.search_text; прибрати зайвий індекс subscriptions.chat_id
No new upgrade operations detected.
$ alembic downgrade -1 && alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running downgrade 0011 -> 0010, …
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, …
No new upgrade operations detected.
```

The Ukrainian text in the first log line is the description of the migration: "Search: a trigram index on news.search_text; remove the redundant index subscriptions.chat_id".

```text
$ docker compose exec postgres psql -U news -d news_hub -c '\d news' | grep trgm
    "ix_news_search_text_trgm" gin (search_text gin_trgm_ops)
```

**The lab is done when:**

- [ ] `tests/integration/test_search_index.py` is in the project unchanged and green on SQLite (with one `skipped`) and
      on PostgreSQL (without `skipped`);
- [ ] the circle `upgrade` → `check` → `downgrade -1` → `upgrade` → `check` passes on both databases;
- [ ] you have your **own** measurements from Part 1: the PostgreSQL version, the amount of data, the plan before and after;
- [ ] you can explain why an index on `title` would not have helped here.

## Think before you write code { #think }

??? question "Think: the endpoint is called "news search", and the user looks for a city name in the title. Why will an index on `title` not help?"
    Because the database receives not "search in the title" but concrete SQL: `search_text LIKE '%кременчук%'`. The planner compares
    the expression from the condition with the expressions that indexes are built on. `title` is another column, so for this
    query an index on it does not exist. The measurements above show it: with `gin (title …)` the plan is the same `Parallel Seq Scan`. The sneaky part is that
    `alembic check` and all 609 old tests are green with such an index. Only the plan test sees the mistake.

??? question "Think: why does the test capture SQL through `before_cursor_execute` instead of building the condition itself?"
    If the test writes `NewsRow.search_text.contains(…)` itself, it checks its own copy of the condition. After somebody
    changes `search()` (say, adds `func.lower(...)` or moves to `matches(Query)`), the test stays green while the
    index stops working. The captured query is exactly the SQL that `search()` sends to the database, and the test breaks
    together with it.

??? question "Think: why `CREATE INDEX CONCURRENTLY` and not an ordinary `CREATE INDEX`?"
    An ordinary `CREATE INDEX` blocks writes to the table while the index is being built. On two hundred thousand rows GIN is built in
    seconds, on millions in minutes, and all this time the news collection waits. `CONCURRENTLY` builds an index without such
    blocking. But it cannot run inside a transaction, and Alembic wraps every migration in a transaction. Hence the
    `autocommit_block()` in the solution.

??? question "Think: an index speeds up search. What does it slow down?"
    Every insert and change of `search_text`: GIN has to be updated together with the table. It also takes space: on `bench` the table
    takes 33 MB, and the index 48 MB, that is, more than the data itself. For News Hub, where reading is far more frequent than
    writing, the trade is worth it. But it is a decision, not a free speed-up, and it is worth measuring (see
    [Check it yourself](#self-check)).

## Hints { #hints }

??? tip "Why `CONCURRENTLY` and what `autocommit_block` is"
    `CREATE INDEX CONCURRENTLY` cannot run inside a transaction. `with op.get_context().autocommit_block():`
    temporarily takes the migration out of it. If `CONCURRENTLY` fails halfway, an "invalid" index is left. That is why the
    solution has `IF NOT EXISTS` and `DROP INDEX CONCURRENTLY IF EXISTS` in `downgrade()`.

??? tip "An index with an operator class in the model"
    `Index(name, "search_text", postgresql_using="gin", postgresql_ops={"search_text": "gin_trgm_ops"})`. On SQLite
    the `postgresql_*` parameters are ignored, and `create_all` creates an ordinary index on `search_text`, just like the migration.

??? tip "`create_all` and the extension"
    `Base.metadata.create_all` does not run migrations, so the `CREATE EXTENSION` from `0011` will not be there in the tests. The
    `before_create` event on `Base.metadata` fires before the tables are created. That is the place for
    `CREATE EXTENSION IF NOT EXISTS pg_trgm` (only if `connection.dialect.name == "postgresql"`).

??? tip "`git apply` from a subfolder does nothing"
    If `lab_final` is inside the book's repository, `cd lab_final && git apply ../docs/labs/…patch` changes
    nothing and reports no error. With `-v` you can see the reason: `Skipped patch 'migrations/versions/0011_search_index.py'`.
    Git counts the paths in the patch from the root of the repository. Apply it from the root:
    `git apply --directory=lab_final docs/labs/news_hub_search_index.patch`. Outside a repository
    `cd lab_final && git apply /шлях/до/news_hub_search_index.patch` works like an ordinary `patch -p1` (`/шлях/до/` means "path to").

## Approach to the solution { #solution }

??? success "Approach to the solution"
    The full solution is in the patch [`news_hub_search_index.patch`](news_hub_search_index.patch) (a new migration + changes to
    `tables.py`). Checking that it applies to your copy, and applying it, from the root of the repository:

    ```bash
    git apply --check --directory=lab_final docs/labs/news_hub_search_index.patch
    git apply --directory=lab_final docs/labs/news_hub_search_index.patch
    ```

    The migration:

    ```python title="migrations/versions/0011_search_index.py (fragment)"
    revision: str = "0011"
    down_revision: Union[str, Sequence[str], None] = "0010"


    def upgrade() -> None:
        # (chat_id) is the start of UNIQUE (chat_id, keyword): a search by chat_id uses the unique index
        op.drop_index("ix_subscriptions_chat_id", table_name="subscriptions")
        if op.get_bind().dialect.name != "postgresql":                    # SQLite (tests): an ordinary index
            op.create_index("ix_news_search_text_trgm", "news", ["search_text"])
            return
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
        with op.get_context().autocommit_block():
            op.execute("CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_news_search_text_trgm "
                       "ON news USING gin (search_text gin_trgm_ops)")


    def downgrade() -> None:
        if op.get_bind().dialect.name == "postgresql":
            with op.get_context().autocommit_block():
                op.execute("DROP INDEX CONCURRENTLY IF EXISTS ix_news_search_text_trgm")
        else:
            op.drop_index("ix_news_search_text_trgm", table_name="news")
        op.create_index("ix_subscriptions_chat_id", "subscriptions", ["chat_id"])
    ```

    The model:

    ```python title="news_hub/tables.py (fragment)"
    class NewsRow(Base):
        ...
        # search() — search_text.contains(q): `search_text LIKE '%…%'` → a trigram index (migration 0011)
        __table_args__ = (Index("ix_news_search_text_trgm", "search_text", postgresql_using="gin",
                                postgresql_ops={"search_text": "gin_trgm_ops"}),)


    class SubscriptionRow(Base):
        ...
        chat_id: Mapped[int] = mapped_column(BigInteger)          # without index=True


    # create_all (tests on PostgreSQL) must know about the extension too: without it gin_trgm_ops does not exist
    @event.listens_for(Base.metadata, "before_create")
    def create_pg_trgm(target: object, connection: Connection, **kw: Any) -> None:
        if connection.dialect.name == "postgresql":
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    ```

    Three details, each of which was shown by a run, not by reading the code:

    1. **The index goes into the model too.** If you add only the migration without changes in `tables.py`, on PostgreSQL you get:
       ```text
       FAILED: New upgrade operations detected: [('remove_index', Index('ix_news_search_text_trgm', Column('search_text', TEXT(), …))), ('add_index', Index('ix_subscriptions_chat_id', …))]
       ```
       This is the same `alembic check` as in the `postgres` job ([step 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check)).
    2. **The extension is for `create_all` too.** Without the `before_create` listener the tests on a clean PostgreSQL database fail:
       ```text
       asyncpg.exceptions.UndefinedObjectError: operator class "gin_trgm_ops" does not exist for access method "gin"
       ```
    3. **The expression must be the same as in the query.** The variant with `gin (title gin_trgm_ops)` (both in the migration and in the model) passes
       `alembic check` and all 609 old tests on PostgreSQL. But `test_search_uses_trigram_index` shows
       `Index Scan using news_pkey … Filter: (search_text ~~ '%кременчук%'::text)`. Green tests without a plan check would have
       let this mistake through.

## Check it yourself { #self-check }

- [ ] `EXPLAIN ANALYZE` on your own data: a rare word, a frequent word, a word with `%` (`autoescape` — `ESCAPE '/'` in the plan).
- [ ] A search with operators (`бюджет OR гривня`, `-погода`: "budget OR hryvnia", "-weather") goes through `matches(Query)`, not through `contains`. Does
      such a query use the same index? Add a second `search()` call with a `Query` to the plan test and check.
- [ ] How much space does the index take (`SELECT pg_size_pretty(pg_relation_size('ix_news_search_text_trgm'))`) and how much the table?
- [ ] How much slower did the collection become: measure `POST /api/scrape` with the index and without it (every insert updates GIN).
- [ ] `alembic downgrade -1` on PostgreSQL — `\d subscriptions` shows `ix_subscriptions_chat_id` again.
- [ ] Why is `ix_subscriptions_chat_id` redundant and `uq_subscription_chat_keyword` not? Show the `EXPLAIN` of the
      `for_chat()` query.
- [ ] `TopicRow` has the same pair: an index on `chat_id` and `UNIQUE (chat_id, text)`. Is it redundant too? If so, how do you
      remove it in the same migration 0011, and what should the test check then?

## After the lab: your own extension { #own-project }

Next comes your own extension of News Hub (or your own project on the same stack). What counts is not the amount of code but
**your** decisions: what you added, how you checked it, what you measured.

| | Start with this | If you want more |
|---|---|---|
| code | a package with modules by responsibility, types in public functions | `mypy --strict` |
| data | PostgreSQL or SQLite + Alembic migrations; constraints in the schema (`UNIQUE`, `CHECK`, FK) | Redis for a cache or counters |
| interface | a REST API **or** a bot | two interfaces over one logic, like the API and the bot in News Hub |
| tests | logic + API; a test that catches a mistake you really made | a test of the query plan or the number of queries |
| running | `README.md`: how to start in 5 minutes; `.env.example` without secrets | `Dockerfile` + `docker-compose.yml` |
| CI | tests on every PR | an image + a smoke test |
| security | secrets only from environment variables; access checks for other people's data | a rate limit; SSRF protection if you download from URLs |

Topics that sit well on News Hub: a new RSS source + trigram search + a daily LLM digest in Telegram; a price monitor
(a scraper + a cache + bot notifications); keyset pagination of the feed for endless scrolling.

### Work plan { #plan }

| Stage | Result | Check |
|---|---|---|
| 1. idea | README: the problem, the user, 3–5 MVP features | can be explained in 30 seconds |
| 2. skeleton | a repository, a package, dependencies, the first test, CI | a green check mark on the first PR |
| 3. data | models, migrations, constraints | `alembic check` in CI |
| 4. MVP features | endpoints or bot commands, each with a test | tests in CI |
| 5. running | `Dockerfile`, `docker-compose.yml`, `.env.example` | `docker compose up --wait` on a clean machine |
| 6. audit | indexes for the real queries, `EXPLAIN` | the plan shows the index where you expect it |
| 7. showing it | 5–7 minutes, a demo | the checklist below |

## How to Show Your Project { #defense }

To colleagues, at a job interview, at a meetup or to future users. 5–7 minutes with a demo are enough. The structure:

1. **The problem** (30–60 s): one concrete person, their situation and how much the problem costs them. Not "many people
   have a problem with the news".
2. **The solution** (30 s): three steps of the user, not a list of technologies.
3. **The demo** (2–3 min): **one** scenario from the user's action to the result, not a tour of the endpoints.
4. **How it works** (1 min): one diagram (the components and where the state lives) and **one decision with proof**: how you
   measured it. "I have 613 tests" is a fact; "search over 200 thousand news items took 15 ms, after a trigram index 0.09 ms,
   `EXPLAIN ANALYZE`, PostgreSQL 16" is a story that people will remember.
5. **What exists and what comes next** (30 s): honestly separate what is done from the plans; the next steps are measurable.

### Checklist before showing it { #defense-checklist }

- [ ] The stack is up **before** you show it: `docker compose up --wait`, the smoke script is green.
- [ ] The data is prepared: fixtures, a site snapshot, the Telegram twin — no "I will just register now".
- [ ] There is a backup plan — a video of the same scenario: the network goes down exactly when you need it.
- [ ] A large font in the terminal and the browser; ≤ 12 slides, one idea per slide.
- [ ] CI is green on the last commit; the link to the repository is on a slide.
- [ ] The README and the slides show only what really works; plans are marked as plans.
- [ ] Numbers come from measurements (the command, the data, the version), assumptions are marked as assumptions.

### Questions you will be asked { #defense-questions }

1. Who already uses it? Whom did you talk to about the problem?
2. How is it better than what people do now?
3. How much does one user cost (the server, LLM calls)?
4. What happens if the source site changes its layout or closes its RSS?
5. What was the hardest part and how did you solve it?
6. How do you know that the code works? What exactly do the tests check, and what do they **not** check?
7. What would you do differently if you started from zero?

The structure of an answer: a short direct answer → one fact → what you will do next. "I do not know, I will check it this way" is a strong
answer; a made-up number is a weak one, somebody will check it.

**Official documentation:** [PostgreSQL: Full Text Search](https://www.postgresql.org/docs/current/textsearch.html) — `tsvector` and `tsquery`; [Query Parameter Models](https://fastapi.tiangolo.com/tutorial/query-param-models/) — a group of parameters as one model.
