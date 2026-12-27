---
title: "SQL Queries for APIs: SELECT, JOIN, GROUP BY, Indexes"
description: "SQL queries with examples for an API: SELECT and WHERE, NULL, GROUP BY, JOIN vs LEFT JOIN, WITH, indexes and EXPLAIN, transactions and the N+1 problem."
---

# SQL Queries for APIs: SELECT, JOIN, GROUP BY, Indexes

**In short.** A SQL query tells the database which data you need: `SELECT` picks columns, `WHERE` filters rows, `JOIN` connects tables, `GROUP BY` counts totals. For a query to be fast, the column in the condition should have an index, and `EXPLAIN` helps you check that.

## The problem { #problem }

The ORM writes SQL for you, but it does not think for you. Is `GET /api/news?lang=uk` slow because there is no index, or because there is not one query but a hundred and one? `/api/news/stats` counts in Python what the database would count with a single `GROUP BY`. The report "sources without negative news" silently loses sources, because the filter is in the wrong place in a `LEFT JOIN`. Two requests at the same time overwrite each other's changes. A news item with `lang = 'pl'` gets into the database, because the check was only in Pydantic and the import script went around it. To see such mistakes, you need to read the SQL that SQLAlchemy builds and know what the database can do by itself.

This page is SQL from the point of view of an API: a schema with keys and constraints, the queries behind typical endpoints, the indexes for them, transactions and N+1. All examples were run on PostgreSQL 16.14.

## Mental model { #mental-model }

We **write** `SELECT` first, but the database **runs** its parts in a different order:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    F["1. FROM / JOIN<br>rows of the tables"] --> W["2. WHERE<br>discard rows"]
    W --> G["3. GROUP BY<br>collect into groups"]
    G --> H["4. HAVING<br>discard groups"]
    H --> S["5. SELECT<br>compute the columns"]
    S --> O["6. ORDER BY<br>sort"]
    O --> L["7. LIMIT / OFFSET<br>a page for the API"]

    class F,G,S,O step
    class W,H warning
    class L success
```

Two rules follow from this, and they explain most mistakes:

- in `WHERE` you cannot use an alias from `SELECT` (`AS ...`): at step 2 it does not exist yet;
- `WHERE` filters **rows** before grouping, `HAVING` filters **groups** after it.

| What the API asks for | What it is in SQL |
|---|---|
| `GET /items/{id}` | `WHERE id = $1`, the primary key, there is always an index |
| `GET /items?lang=uk&limit=20` | `WHERE … ORDER BY … LIMIT`: you need an index for the filter **and** the sorting |
| `GET /items/stats` | `GROUP BY` with `count`/`sum`, in the database, not in Python |
| `GET /sources` with the number of news items | `LEFT JOIN … GROUP BY` |
| `POST /items` with a unique field | `UNIQUE` + `INSERT … ON CONFLICT` |
| "+1 view" | `UPDATE … SET views = views + 1`, atomically |

## Tables, keys, constraints { #keys }

Two tables: sources and news. The script is [`examples/databases/sql/sql_basics.sql`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/sql/sql_basics.sql), run it with `docker exec -i part05-pg psql -U postgres < sql/sql_basics.sql` (the container is in the example's README).

```mermaid
erDiagram
    SOURCES ||--o{ NEWS : "publishes"
    SOURCES {
        int id PK
        text name UK
        text url UK
    }
    NEWS {
        int id PK
        int source_id FK
        text url UK
        text title "CHECK length >= 5"
        text lang "CHECK uk, ru, en"
        text category
        int views "CHECK >= 0"
        text sentiment "NULL - not analyzed yet"
        timestamptz published_at
    }
```

The data in the outputs on this page is in Ukrainian: titles of news items, and the categories `Економіка` (Economy), `Енергетика` (Energy), `Технології` (Technology), `Суспільство` (Society) and `Світ` (World).

```sql
CREATE TABLE sources (
    id   integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name text NOT NULL UNIQUE,
    url  text NOT NULL UNIQUE
);

CREATE TABLE news (
    id           integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id    integer NOT NULL REFERENCES sources (id),
    url          text NOT NULL UNIQUE,
    title        text NOT NULL CHECK (length(title) >= 5),
    lang         text NOT NULL CHECK (lang IN ('uk', 'ru', 'en')),
    category     text NOT NULL,
    views        integer NOT NULL DEFAULT 0 CHECK (views >= 0),
    sentiment    text CHECK (sentiment IN ('positive', 'neutral', 'negative')),
    published_at timestamptz NOT NULL DEFAULT now()
);
```

| Notation | What it means |
|---|---|
| `PRIMARY KEY` | a column that identifies a row uniquely; no two can be the same; an index is created automatically |
| `GENERATED ALWAYS AS IDENTITY` | the database generates the number: 1, 2, 3… (the modern replacement for `SERIAL`) |
| `REFERENCES sources (id)` | a **foreign key**: a news item cannot point to a source that does not exist |
| `NOT NULL` | the value is required. `NULL` in SQL is like `None`: "there is no value" |
| `UNIQUE` | duplicates are forbidden; an index is created automatically |
| `CHECK (condition)` | a row for which the condition is false will not be written |
| `DEFAULT` | the value if none was given |
| `timestamptz` | a moment in time with a time zone; for an API always this one, not `timestamp` |

**One-to-many.** One source, many news items. That is why a news item stores only `source_id`, not the name and address of the source: if the name changes, we change one row in `sources`, not thousands of news items. Removing such repetitions is the essence of **normalization**.

### Constraints keep bad data out { #constraints }

```sql
INSERT INTO news (source_id, url, title, lang, category) VALUES (1, 'https://x/10', 'Новина', 'pl', 'Світ');
INSERT INTO news (source_id, url, title, lang, category) VALUES (99, 'https://x/11', 'Новина', 'uk', 'Світ');
INSERT INTO news (source_id, url, title, lang, category) VALUES (1, 'https://www.rbc.ua/ukr/news/1', 'Дубль', 'uk', 'Світ');
INSERT INTO news (source_id, url, lang, category) VALUES (1, 'https://x/12', 'uk', 'Світ');
```

```text
ERROR:  new row for relation "news" violates check constraint "news_lang_check"
DETAIL:  Failing row contains (10, 1, https://x/10, Новина, pl, Світ, 0, null, 2026-11-12 03:52:47.156932+00).
ERROR:  insert or update on table "news" violates foreign key constraint "news_source_id_fkey"
DETAIL:  Key (source_id)=(99) is not present in table "sources".
ERROR:  duplicate key value violates unique constraint "news_url_key"
DETAIL:  Key (url)=(https://www.rbc.ua/ukr/news/1) already exists.
ERROR:  null value in column "title" of relation "news" violates not-null constraint
DETAIL:  Failing row contains (13, 1, https://x/12, null, uk, Світ, 0, null, 2026-11-12 03:52:47.157811+00).
```

- **Every error names the broken rule**, and the row is not written. Pydantic checks the request body, but an import script, a migration or another service goes around Pydantic. Nobody can go around a constraint in the schema.
- **The name of the constraint is in the error text** (`news_url_key`). It is how the API tells "this `url` already exists" (`409`) from other violations.
- **The `id` numbers were "burned".** The failed inserts got `id` 10–13 before the constraints were checked, and the next successful news item will be 14, not 10. The counter does not go back, and that is normal ([step 3: gaps in `id`](../tutorials/03_sqlalchemy_alembic/repository.md#id-gaps)).

### `UPDATE`, `DELETE`, `RETURNING` { #dml }

```sql
UPDATE news SET views = views + 1 WHERE id = 8 RETURNING id, views;
DELETE FROM sources WHERE name = 'rbc.ua';
```

```text
 id | views
----+-------
  8 |   281
(1 row)

UPDATE 1
ERROR:  update or delete on table "sources" violates foreign key constraint "news_source_id_fkey" on table "news"
DETAIL:  Key (id)=(1) is still referenced from table "news".
```

- **`RETURNING`** returns what the database wrote, in the same query: the new `id` after `INSERT`, the new value after `UPDATE`. A `201` or `200` response with a body does not need a second `SELECT`.
- **`views = views + 1`** is calculated by the database, at the moment of writing. That is not the same as "read `views` in Python, add 1, write": why, is on the page [SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#lost-update).
- **A foreign key protects from deletion too**: a source that has news items cannot be deleted. Other options are set in the schema: `REFERENCES sources (id) ON DELETE CASCADE` (delete the news items together with the source) or `ON DELETE SET NULL`.

!!! danger "Don't forget `WHERE`"
    `UPDATE news SET category = 'Інше';` without `WHERE` changes **all** rows (`Інше` means "Other"), `DELETE FROM news;` deletes all of them. The database does not ask again. Before a dangerous `UPDATE`/`DELETE`, first run a `SELECT` with the same `WHERE`, or work inside a transaction and look at the result before `COMMIT`.

## `SELECT`: filters, `NULL`, sorting { #select }

```sql
SELECT id, title, views FROM news WHERE views >= 500 ORDER BY views DESC;

SELECT id, title, lang, sentiment
FROM news
WHERE lang IN ('ru', 'en') OR title LIKE 'Г%'
ORDER BY id;
```

```text
 id |                title                | views
----+-------------------------------------+-------
  7 | Графіки відключень на тиждень       |  1250
  3 | Укрзалізниця призначила нові поїзди |   980
  4 | Енергетики відновили живлення       |   760
  6 | Kyiv hosts a tech summit            |   610
  1 | Гривня зміцнилася на міжбанку       |   540
(5 rows)

 id |             title             | lang | sentiment
----+-------------------------------+------+-----------
  1 | Гривня зміцнилася на міжбанку | uk   | positive
  2 | Курс евро снизился            | ru   | negative
  5 | Цены на топливо выросли       | ru   | negative
  6 | Kyiv hosts a tech summit      | en   | neutral
  7 | Графіки відключень на тиждень | uk   | negative
(5 rows)
```

- `=` and `<>` are equal and not equal (one `=`, not `==`); `AND`, `OR`, `NOT`, and brackets, as in Python.
- `IN (...)` is a value from a list; `BETWEEN a AND b` is a range including both ends.
- `LIKE 'Г%'` is a pattern: `%` is any characters, `_` is one character. `ILIKE` (PostgreSQL) ignores case. `%` and `_` in text from a client are part of the pattern too, see [Security](#security).
- **Without `ORDER BY` the order is not guaranteed.** The database returns rows as it finds convenient, and after an `UPDATE` the order may change. For pagination this means duplicates and gaps between pages, so you always need sorting, with a unique column at the end (`ORDER BY published_at DESC, id DESC`). Offset or cursor: see the page [Collections](../01_http_and_rest/collections.md#pagination).

### `NULL` is not a value { #null }

```sql
SELECT count(*) AS by_equals FROM news WHERE sentiment = NULL;
SELECT count(*) AS by_is FROM news WHERE sentiment IS NULL;
```

```text
 by_equals
-----------
         0
(1 row)

 by_is
-------
     2
(1 row)
```

A comparison with `NULL` gives not `true` but `NULL`, and the row is discarded. "No value" is checked only with `IS NULL` / `IS NOT NULL`. In SQLAlchemy `NewsRow.analyzed_at.is_(None)` builds exactly `IS NULL`; `== None` does too, but linters complain about it.

### An alias in `WHERE` { #alias }

```sql
SELECT id, views * 2 AS double_views FROM news WHERE double_views > 2000;
```

```text
ERROR:  column "double_views" does not exist
LINE 1: ...ECT id, views * 2 AS double_views FROM news WHERE double_vie...
                                                             ^
```

The execution order from the [mental model](#mental-model): `WHERE` (step 2) comes before `SELECT` (step 5). Repeat the expression (`WHERE views * 2 > 2000`) or wrap the query in a subquery or `WITH`.

## Aggregates, `GROUP BY`, `HAVING` { #group-by }

Aggregate functions fold many rows into one value: `count`, `sum`, `avg`, `min`, `max`. `GROUP BY` calculates them **for each group**: it is Python's `Counter` in one line of SQL, and without sending all the rows to the application.

```sql
SELECT count(*) AS news, sum(views) AS views, round(avg(views), 2) AS avg_views FROM news WHERE lang = 'uk';

SELECT category, count(*) AS news, sum(views) AS views
FROM news
GROUP BY category
ORDER BY views DESC, category;
```

```text
 news | views | avg_views
------+-------+-----------
    6 |  4201 |    700.17
(1 row)

  category   | news | views
-------------+------+-------
 Енергетика  |    2 |  2010
 Економіка   |    4 |  1591
 Технології  |    2 |  1000
 Суспільство |    1 |   980
(4 rows)
```

Step by step, what the database does with `GROUP BY category` (in the diagram `Eco` is Economy, `En` is Energy, `Tech` is Technology, `Soc` is Society):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. FROM news — 9 rows"]
        direction LR
        a0["540 Eco · 320 Eco · 980 Soc · 760 En · 450 Eco<br>610 Tech · 1250 En · 281 Eco · 390 Tech"]
    end
    subgraph S1 ["2. GROUP BY category — 4 groups"]
        direction LR
        b0["Eco: 540, 320, 450, 281"] ~~~ b1["En: 760, 1250"] ~~~ b2["Tech: 610, 390"] ~~~ b3["Soc: 980"]
    end
    subgraph S2 ["3. count, sum — a row per group"]
        direction LR
        c0["Eco: 4 · 1591"] ~~~ c1["En: 2 · 2010"] ~~~ c2["Tech: 2 · 1000"] ~~~ c3["Soc: 1 · 980"]
    end
    subgraph S3 ["4. ORDER BY views DESC"]
        direction LR
        d0["En 2010 → Eco 1591<br>→ Tech 1000 → Soc 980"]
    end
    S0 --> S1 --> S2 --> S3

    class a0 step
    class b0,b1,b2,b3 warning
    class c0,c1,c2,c3 success
    class d0 step
```

`HAVING` is a filter on groups, after the aggregates:

```sql
SELECT category, sum(views) AS views
FROM news
GROUP BY category
HAVING sum(views) > 1500
ORDER BY category;
```

```text
  category  | views
------------+-------
 Економіка  |  1591
 Енергетика |  2010
(2 rows)
```

!!! warning "Every column is either in `GROUP BY` or in an aggregate"
    ```sql
    SELECT category, title, sum(views) FROM news GROUP BY category;
    ```

    ```text
    ERROR:  column "news.title" must appear in the GROUP BY clause or be used in an aggregate function
    LINE 1: SELECT category, title, sum(views) FROM news GROUP BY catego...
                             ^
    ```

    The group `Економіка` (Economy) has four titles. Which one should be shown in the single row of the group? PostgreSQL does not guess, it refuses. (SQLite will run such a query and take the title from an arbitrary row of the group: one more difference that only tests on PostgreSQL catch.)

## `JOIN` and `LEFT JOIN` { #join }

`news` has only source numbers. The name comes from a join: for each news item, find the row of `sources` where `sources.id = news.source_id`.

```sql
SELECT n.id, s.name AS source, n.title
FROM news AS n
JOIN sources AS s ON s.id = n.source_id
WHERE n.lang = 'uk'
ORDER BY n.id;
```

```text
 id |  source   |                title
----+-----------+--------------------------------------
  1 | rbc.ua    | Гривня зміцнилася на міжбанку
  3 | ukrinform | Укрзалізниця призначила нові поїзди
  4 | pravda    | Енергетики відновили живлення
  7 | pravda    | Графіки відключень на тиждень
  8 | rbc.ua    | Нацбанк зберіг облікову ставку
  9 | ukrinform | Стартап зі Львова залучив інвестиції
(6 rows)
```

`JOIN` (in full, `INNER JOIN`) keeps only the pairs for which the `ON` condition is true. The `suspilne` source, which has no news, disappears from it. For the report to contain **all** sources you need `LEFT JOIN`: all rows of the left table, and `NULL` in the right table's columns where there is no pair.

```sql
SELECT s.name, count(n.id) AS negative_news
FROM sources AS s
LEFT JOIN news AS n ON n.source_id = s.id AND n.sentiment = 'negative'
GROUP BY s.id, s.name
ORDER BY negative_news DESC, s.name;
```

```text
   name    | negative_news
-----------+---------------
 rbc.ua    |             2
 pravda    |             1
 suspilne  |             0
 ukrinform |             0
(4 rows)
```

- `count(n.id)` counts only non-`NULL` values, so `suspilne` has 0, not 1. `count(*)` would give 1: the "empty" row from a `LEFT JOIN` is a row too.
- `coalesce(sum(n.views), 0)` is "the first non-`NULL`", like `x if x is not None else 0`: `sum` over an empty group gives `NULL`, not 0.
- A condition on the right table goes in `ON`, not in `WHERE`:

The same report, but with the filter moved to `WHERE`:

```sql
SELECT s.name, count(n.id) AS negative_news
FROM sources AS s
LEFT JOIN news AS n ON n.source_id = s.id
WHERE n.sentiment = 'negative'
GROUP BY s.id, s.name
ORDER BY negative_news DESC, s.name;
```

```text
  name  | negative_news
--------+---------------
 rbc.ua |             2
 pravda |             1
(2 rows)
```

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. LEFT JOIN: ukrinform and suspilne"]
        direction LR
        a0["ukrinform × 3 news items<br>sentiment: positive, neutral, NULL"] ~~~ a1["suspilne × nothing<br>a row with NULL"]
    end
    subgraph S1 ["2. WHERE n.sentiment = 'negative'"]
        direction LR
        b0{"NULL = 'negative'?"} -- no --> b1["row discarded"]
    end
    subgraph S2 ["3. GROUP BY"]
        direction LR
        c0["no ukrinform and suspilne<br>groups at all"]
    end
    S0 --> S1 --> S2

    class a0,a1 step
    class b0 decision
    class b1,c0 error
```

`LEFT JOIN` gave every source a row, and then `WHERE` threw away all rows where `sentiment` is not `'negative'`, together with the "empty" rows of sources without a pair. The report turned into an `INNER JOIN`, and nobody noticed: there is no error, just fewer rows. A filter on the right table of a `LEFT JOIN` goes into `ON`; then it chooses the **pairs** instead of throwing sources away.

## Subqueries and `WITH` { #subqueries }

A subquery is a `SELECT` inside another query. News items more popular than average:

```sql
SELECT id, title, views FROM news WHERE views > (SELECT avg(views) FROM news) ORDER BY views DESC;
```

```text
 id |                title                | views
----+-------------------------------------+-------
  7 | Графіки відключень на тиждень       |  1250
  3 | Укрзалізниця призначила нові поїзди |   980
  4 | Енергетики відновили живлення       |   760
(3 rows)
```

A long query is easier to read if you give the intermediate result a name: a **CTE** (`WITH`), like a variable holding the result of a query:

```sql
WITH source_views AS (
    SELECT source_id, sum(views) AS views
    FROM news
    GROUP BY source_id
)
SELECT s.name, sv.views
FROM source_views AS sv
JOIN sources AS s ON s.id = sv.source_id
WHERE sv.views > (SELECT avg(views) FROM source_views)
ORDER BY sv.views DESC;
```

```text
   name    | views
-----------+-------
 pravda    |  2010
 ukrinform |  1980
(2 rows)
```

In SQLAlchemy it is the same: `select(...).subquery()`, `select(...).cte("source_views")` and `.scalar_subquery()` for a value in `WHERE`.

## Indexes and `EXPLAIN` { #indexes }

Without an index `WHERE url = '...'` looks through the whole table, a linear search. An **index** is a separate structure (in PostgreSQL a B-tree by default) that finds rows by value in `O(log n)`. `EXPLAIN` shows the query plan, `EXPLAIN ANALYZE` also runs the query and shows the real time. The script is [`sql/indexes.sql`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/sql/indexes.sql): 200,000 generated news items, `ANALYZE news`, then the plans.

**1. `PRIMARY KEY` and `UNIQUE` already have an index:**

```text
 Index Scan using news_url_key on news  (cost=0.42..8.44 rows=1 width=113)
   Index Cond: (url = 'https://gen/777'::text)
```

**2. A foreign key does not get an index.** PostgreSQL checks `REFERENCES` through an index on the **target** table (`sources.id`), while the `news.source_id` column stays without an index:

```text
EXPLAIN SELECT count(*) FROM news WHERE source_id = 4;
 ...
               ->  Parallel Seq Scan on news  (cost=0.00..4611.71 rows=20779 width=0)
                     Filter: (source_id = 4)

CREATE INDEX news_source_id_idx ON news (source_id);
 ...
         ->  Bitmap Index Scan on news_source_id_idx  (cost=0.00..546.31 rows=49869 width=0)
               Index Cond: (source_id = 4)
```

Every `JOIN` on `source_id` and every `DELETE FROM sources` (the check that there are no references) goes through the whole of `news` without this index. In SQLAlchemy: `mapped_column(ForeignKey("sources.id"), index=True)`.

**3. The API feed: filter + sorting + `LIMIT`.** `GET /news?lang=uk`, the latest 20:

```text
EXPLAIN ANALYZE SELECT id, title FROM news WHERE lang = 'uk' ORDER BY published_at DESC LIMIT 20;
 Limit  (cost=6353.75..6356.08 rows=20 width=54) (actual time=13.407..15.702 rows=20 loops=1)
   ->  Gather Merge  ...
         ->  Sort  ...
               Sort Key: published_at DESC
               Sort Method: top-N heapsort  Memory: 30kB
               ->  Parallel Seq Scan on news  ... (actual time=0.010..7.839 rows=22224 loops=3)
                     Filter: (lang = 'uk'::text)
                     Rows Removed by Filter: 44446
 Execution Time: 15.731 ms

CREATE INDEX news_lang_published_idx ON news (lang, published_at DESC);
 Limit  (cost=0.42..5.10 rows=20 width=54) (actual time=0.060..0.067 rows=20 loops=1)
   ->  Index Scan using news_lang_published_idx on news  ... (actual time=0.059..0.064 rows=20 loops=1)
         Index Cond: (lang = 'uk'::text)
 Execution Time: 0.091 ms
```

Without an index the database read all 200,000 rows, threw away 133,338 and sorted the rest to return 20. A **composite index** `(lang, published_at DESC)` is already ordered the way the query asks: the database reads exactly 20 entries from it, 0.09 ms against 15.7 ms. The order of the columns matters: first the one in `WHERE` with `=`, then the one in `ORDER BY`. Separate indexes on `lang` and on `published_at` do not give this.

**4. A B-tree does not speed up substring search:**

```text
CREATE INDEX news_lower_title_idx ON news (lower(title));
EXPLAIN SELECT id FROM news WHERE lower(title) LIKE '%новина 777%';
   ->  Parallel Seq Scan on news  (cost=0.00..4820.06 rows=8 width=4)
         Filter: (lower(title) ~~ '%новина 777%'::text)

EXPLAIN SELECT id FROM news WHERE lower(title) = 'згенерована новина 777';
   ->  Bitmap Index Scan on news_lower_title_idx  (cost=0.00..43.92 rows=1000 width=0)
         Index Cond: (lower(title) = 'згенерована новина 777'::text)

CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE INDEX news_title_trgm_idx ON news USING gin (lower(title) gin_trgm_ops);
EXPLAIN SELECT id FROM news WHERE lower(title) LIKE '%новина 777%';
   ->  Bitmap Index Scan on news_title_trgm_idx  (cost=0.00..86.06 rows=20 width=4)
         Index Cond: (lower(title) ~~ '%новина 777%'::text)
```

- **An index on an expression** `lower(title)` works only when the query contains **the same expression**, and only for `=` or a prefix, not for `%…%`.
- `LIKE '%word%'` (that is how `icontains` searches in SQLAlchemy) is sped up by a **trigram** GIN index from the `pg_trgm` extension.

**5. The price of indexes:**

```text
          name           |  size
-------------------------+---------
 news                    | 28 MB
 news_url_key            | 14 MB
 news_lower_title_idx    | 13 MB
 news_title_trgm_idx     | 7480 kB
 news_lang_published_idx | 6184 kB
 news_pkey               | 4408 kB
 news_source_id_idx      | 1368 kB
```

The indexes together are bigger than the table itself, and every `INSERT`/`UPDATE` updates each of them. You create an index for a particular query that really exists in the API, not "just in case". On a production table use `CREATE INDEX CONCURRENTLY`, so that writes are not blocked ([migrations](migrations.md#concurrently)).

## Transactions { #transactions }

Moving money from a fund to an author takes two changes. If the program crashes between them, the money disappears or gets doubled. A **transaction** is a group of commands that runs in full or not at all.

In the data below `фонд` is "fund" and `автор` is "author".

```sql
CREATE TABLE balances (owner text PRIMARY KEY, amount numeric(10, 2) NOT NULL CHECK (amount >= 0));
INSERT INTO balances VALUES ('фонд', 1000), ('автор', 0);

BEGIN;
UPDATE balances SET amount = amount - 300 WHERE owner = 'фонд';
UPDATE balances SET amount = amount + 300 WHERE owner = 'автор';
COMMIT;
```

```text
 owner | amount
-------+--------
 автор | 300.00
 фонд  | 700.00
```

Now 900, more than is left in the fund:

```sql
BEGIN;
UPDATE balances SET amount = amount + 900 WHERE owner = 'автор';
UPDATE balances SET amount = amount - 900 WHERE owner = 'фонд';
SELECT * FROM balances;
ROLLBACK;
SELECT * FROM balances ORDER BY owner;
```

```text
BEGIN
UPDATE 1
ERROR:  new row for relation "balances" violates check constraint "balances_amount_check"
DETAIL:  Failing row contains (фонд, -200.00).
ERROR:  current transaction is aborted, commands ignored until end of transaction block
ROLLBACK
 owner | amount
-------+--------
 автор | 300.00
 фонд  | 700.00
```

- The second `UPDATE` violated the `CHECK`. After an error the transaction is **broken**: PostgreSQL does not run even a `SELECT` in it until there is a `ROLLBACK`. In SQLAlchemy this is `PendingRollbackError` ([SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#broken-session)).
- The first `UPDATE`, the +900 for the author, was cancelled together with everything else: the balances are as they were before `BEGIN`.
- `numeric(10, 2)` is an exact decimal number; in Python it arrives as `Decimal`. For money, not `float`.

The properties of transactions are known by the short name **ACID**:

| | What it guarantees |
|---|---|
| **Atomicity** | all or nothing |
| **Consistency** | all constraints hold after the transaction |
| **Isolation** | parallel transactions do not see each other's unfinished changes |
| **Durability** | after `COMMIT` the changes survive even a server power-off |

Without `BEGIN` every `psql` command is a separate transaction with an immediate `COMMIT`. **Isolation** comes in different levels: PostgreSQL's default is `READ COMMITTED`, and two reads in one transaction may see different data. Levels, the lost update, `SELECT … FOR UPDATE` and `ON CONFLICT` are on the page [SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#isolation).

## N+1: a hundred and one queries instead of two { #n-plus-one }

The endpoint "sources with their news": one query for the sources, and then **for each source** one more for its news. N sources mean N+1 queries. Each one alone is fast, so there is nothing suspicious in the log, but together they are network round trips to the database, and their number grows with the data. [`examples/databases/n_plus_one.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/n_plus_one.py), 500 sources × 4 news items:

The output is in Ukrainian: `запитів` means "queries" and `мс` means "ms".

```text
база: postgresql; 500 джерел × 4 новини
   awaitable_attrs у циклі      новин: 2000 | запитів:  501 |   292.9 мс
   selectinload                 новин: 2000 | запитів:    2 |    13.7 мс
   joinedload                   новин: 2000 | запитів:    1 |    14.4 мс
   GROUP BY (лише лічильники)   новин: 2000 | запитів:    1 |     1.3 мс
```

```text
база: sqlite; 500 джерел × 4 новини
   awaitable_attrs у циклі      новин: 2000 | запитів:  501 |   433.6 мс
   selectinload                 новин: 2000 | запитів:    2 |    15.2 мс
   joinedload                   новин: 2000 | запитів:    1 |    15.5 мс
   GROUP BY (лише лічильники)   новин: 2000 | запитів:    1 |     1.2 мс
```

- **The same result, 20 times slower**, and this is PostgreSQL on the same computer. The time varies between runs (in a repeated run on PostgreSQL 240.7 ms against 12.2 ms), the ratio does not. With the database in another container or data centre, every query also adds network delay.
- **There are two solutions:** a `JOIN` (everything in one query) or a second query with `WHERE source_id IN (...)` for all sources at once. In SQLAlchemy these are `joinedload` and `selectinload`, explained on the page [SQLAlchemy 2 async](sqlalchemy_async.md#n-plus-one).
- **If you only need numbers, use `GROUP BY`.** Don't pull 2000 rows to count them with `len()`.

## In News Hub { #news-hub }

The News Hub schema is the `news` table and, from steps 8–9, `sources` and `subscriptions` ([`steps/12_ci_cd/news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/tables.py)). SQLAlchemy builds SQL from it, and step 3 shows that SQL for every repository method ([which SQL SQLAlchemy builds](../tutorials/03_sqlalchemy_alembic/repository.md#sql)).

| From this page | Where in News Hub |
|---|---|
| `UNIQUE (url)`, a data rule in the database | `url: Mapped[str] = mapped_column(String(500), unique=True)` ([step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md#table)) |
| `UNIQUE` on a pair of columns | `UniqueConstraint("chat_id", "keyword")` in `SubscriptionRow` |
| an index for a filter | `index=True` on `source`, `lang`, `category`, from step 7 `ai_category`, `sentiment` |
| `GROUP BY` instead of `Counter` | `NewsRepository.stats()`; `NULL` (not analyzed yet) is cut off by `where(column.is_not(None))` |
| `IS NULL` | `find_unanalyzed`: `NewsRow.analyzed_at.is_(None)` |
| `ORDER BY` for stable pages | `find`: `order_by(NewsRow.id).offset(skip).limit(limit)` |
| `INSERT … ON CONFLICT … RETURNING` | `add_many` / `insert_new` ([step 3](../tutorials/03_sqlalchemy_alembic/repository.md#add-many)) |
| case-insensitive substring search | `search`: `NewsRow.title.icontains(q, autoescape=True)` |

News Hub has no foreign keys: `news.source` is a string with the name of a site, not a reference to `sources.id`, so `JOIN` and N+1 do not come up in its queries. `search` builds `LIKE '%…%'`, which, as shown above, an ordinary index does not help. On thousands of news items you don't notice it; for a large table use a trigram index.

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| a data rule only in Pydantic | a script, a migration or another service writes bad data | `NOT NULL`, `UNIQUE`, `CHECK`, `REFERENCES` in the schema; Pydantic for a clear 422 |
| `WHERE x = NULL` | always 0 rows | `IS NULL`; in SQLAlchemy `.is_(None)` |
| no `ORDER BY` in a paginated query | duplicates and gaps between pages | `ORDER BY` with a unique column at the end |
| a filter on the right table of a `LEFT JOIN` in `WHERE` | rows without a pair silently disappear | put the condition in `ON` |
| `count(*)` after a `LEFT JOIN` | 1 instead of 0 for a row without a pair | `count(n.id)` |
| `sum` over an empty group | `NULL` in JSON instead of 0 | `coalesce(sum(...), 0)` |
| a column outside `GROUP BY` | an error on PostgreSQL, an arbitrary value on SQLite | an aggregate, or the column in `GROUP BY` |
| statistics in Python over all rows | memory and time grow with the table | `GROUP BY` in the database |
| no index on a foreign key | a `JOIN` and deleting the parent row are full scans | `index=True` on the FK |
| separate indexes on `lang` and `published_at` | the feed `WHERE lang ORDER BY published_at` still sorts | a composite index in the order of the query |
| an index "just in case" | slower writes, disk space | an index for a query, checked with `EXPLAIN` |
| `UPDATE`/`DELETE` without `WHERE` | all rows changed | first a `SELECT` with the same `WHERE`; a transaction |
| a query in a loop over the results of another query | N+1 | `JOIN`, `IN (...)`, `selectinload` |

## Debugging { #debugging }

- **See the SQL the application sends**: `create_async_engine(url, echo=True)` or the `sqlalchemy.engine` logger at `INFO` level. To count the queries per endpoint use the `before_cursor_execute` event (that is what `count_queries` does in [`examples/databases/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/models.py)). A hundred identical `SELECT … WHERE source_id = …` queries are N+1.
- **Compile a query without a database**: `print(stmt.compile(dialect=postgresql.dialect()))`, which is how step 3 shows the repository's SQL.
- **The plan**: copy the query into `psql` and run `EXPLAIN ANALYZE`. Look for a `Seq Scan` on a large table, `Rows Removed by Filter`, a `Sort` before a `Limit`. After a bulk load run `ANALYZE table_name`, otherwise the planner works from old statistics.
- **Slow queries on the server**: the `pg_stat_statements` extension, or `log_min_duration_statement = 200` in the PostgreSQL settings.
- **`psql`**: `\d news` shows columns, indexes, constraints, foreign keys; `\di+` shows indexes with their sizes.

## Security { #security }

**SQL injection** means that text from a client becomes part of the SQL. [`examples/databases/injection_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/injection_demo.py), the same on SQLite and PostgreSQL:

```python title="injection_demo.py (fragment)"
attack = "x' OR '1'='1"
unsafe = await session.execute(text(f"SELECT count(*) FROM news WHERE lang = '{attack}'"))
safe = await session.execute(text("SELECT count(*) FROM news WHERE lang = :lang"), {"lang": attack})
```

The output is in Ukrainian: `рядків` means "rows".

```text
--- 1. пошук за мовою з рядка запиту ?lang=
    f-рядок у text():          9 рядків (усі новини)
    text() з :lang:            0
    select().where(...):       None
--- 2. ?sort= : назву стовпця параметром не передаси
    ORDER BY :col → виконалось, але сортує за константою, а не за стовпцем
    sort='views'                      → [7, 3, 4]
    sort='views; DROP TABLE news'     → 422: дозволено ['id', 'title', 'views']
--- 3. ?q= : % і _ у LIKE — теж «код»
    q='%'     icontains: 9 | icontains(autoescape=True): 0
    q='_'     icontains: 9 | icontains(autoescape=True): 0
    q='зміц'  icontains: 1 | icontains(autoescape=True): 1
    SQL: SELECT news.id  FROM news  WHERE (news.title ILIKE '%' || '50/%' || '%' ESCAPE '/')
```

- **Values only as parameters.** `x' OR '1'='1` closed the quotes and added a condition that is always true: the query returned all rows. Instead of `OR` there could be `; DROP TABLE`. `select().where(News.lang == x)` and `text("… :lang")` send the value separately from the SQL: the driver never inserts it into the query text. An f-string, `+` or `.format()` inside `text()`: never, not even "for a quick check".
- **Identifiers cannot be passed as parameters.** `ORDER BY :col` ran without an error, but it sorts by the constant string `'views'`, that is, not at all. A column name from `?sort=` goes only through an **allow list** (`SORTABLE = {"id": News.id, ...}`), and 422 for the rest.
- **`%` and `_` from a client are part of the `LIKE` pattern.** `?q=%` found all 9 news items; on a large table it is also a full scan on every request. `icontains(q, autoescape=True)` escapes them (`ESCAPE '/'`), and News Hub does exactly that in `search`.
- **Minimal rights.** The database user the API runs as must not own the schema or be a superuser: then even a successful injection cannot `DROP TABLE`. Migrations run as a separate user with DDL rights.
- **Database error texts are not for the client.** `DETAIL: Key (url)=(...) already exists` reveals data and the schema. The client gets `409` with your own message, the full text goes to the log ([API errors](../01_http_and_rest/errors.md)).

## Questions { #questions }

1. Why does `WHERE sentiment = NULL` find nothing?
2. How is `WHERE` different from `HAVING`? Why can't you write `sum(views) > 1500` in `WHERE`?
3. The report "all sources and the number of negative news items" lost the sources with zero. Where is the mistake?
4. Why do you need `count(n.id)` after a `LEFT JOIN`, not `count(*)`?
5. Which columns have an index without `CREATE INDEX`, and which obvious candidate does not?
6. Which index does `WHERE lang = 'uk' ORDER BY published_at DESC LIMIT 20` need, and why not two separate ones?
7. What happens to the first `UPDATE` of a transaction if the second one violates a `CHECK`? What happens with the next `SELECT` in the same transaction?
8. What is N+1, and how do you remove it if you need the rows? And if you only need the counts?
9. Why can't a column name for `?sort=` be passed as a parameter, and how do you protect yourself from injection then?

??? success "Answers"

    1. A comparison with `NULL` gives `NULL`, not `true`, and the row is discarded. For "no value" use `IS NULL`.
    2. `WHERE` filters rows before grouping, `HAVING` filters groups after it. At the `WHERE` step there are no groups yet, so no sums over them either.
    3. The condition on the right table (`n.sentiment = 'negative'`) is in `WHERE`. For sources without a pair `sentiment` is `NULL`, the row is discarded, and the `LEFT JOIN` in fact becomes an `INNER JOIN`. Put the condition in `ON`.
    4. For a row without a pair, `LEFT JOIN` gives one row with `NULL`s; `count(*)` counts it as 1, `count(n.id)` counts only non-`NULL` values, so 0.
    5. `PRIMARY KEY` and `UNIQUE`. A foreign key (`news.source_id`) does not get an index, yet `JOIN`s and the check on deleting the parent row go through it.
    6. A composite `(lang, published_at DESC)`: it is already ordered the way the query asks, and the database reads exactly 20 entries from it. With two separate indexes the database either filters by `lang` and sorts everything it found, or walks through the whole of `published_at`, discarding other languages.
    7. It is cancelled: a transaction is all or nothing. PostgreSQL rejects the next `SELECT` (`current transaction is aborted`) until there is a `ROLLBACK`.
    8. One query for the list and one more for each of its elements. Remove it with a `JOIN` or a second query with `IN (...)` (`joinedload`/`selectinload`). For counts, use `GROUP BY` without loading rows.
    9. A parameter is always a **value**: `ORDER BY :col` sorts by a constant. The column name is taken from a dictionary of allowed ones (an allow list), and everything else gets `422`.

## What's next { #next }

[Session: flush and commit](session_lab.md): reproduce the insert of a news item and check what stays in the table after a rollback.

**Sources:** PostgreSQL: [Tutorial](https://www.postgresql.org/docs/current/tutorial.html) (the sections "The SQL Language" and "Advanced Features"), [Constraints](https://www.postgresql.org/docs/current/ddl-constraints.html), [Queries](https://www.postgresql.org/docs/current/queries.html) (`JOIN`, `GROUP BY`, `WITH`), [Indexes](https://www.postgresql.org/docs/current/indexes.html) (including "Multicolumn Indexes" and "Indexes on Expressions"), [Using EXPLAIN](https://www.postgresql.org/docs/current/using-explain.html), [pg_trgm](https://www.postgresql.org/docs/current/pgtrgm.html), [Transactions](https://www.postgresql.org/docs/current/tutorial-transactions.html); SQLAlchemy: [Using SELECT Statements](https://docs.sqlalchemy.org/en/20/tutorial/data_select.html); [OWASP — SQL Injection Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html).
