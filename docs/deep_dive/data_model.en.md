---
title: "PostgreSQL and Redis Together: What to Store Where"
description: "What to store in PostgreSQL and what in Redis, on a FastAPI project: six tables, Redis key names with TTL, migrations, indexes, SQLite and a Redis outage."
---

# PostgreSQL and Redis Together: What to Store Where

**In short.** Keep in PostgreSQL what must not be lost: news, subscriptions, summaries. Keep in Redis what can be restored or gets old by itself: a cache, counters, job statuses. Almost every Redis key should have a time to live, and its name should show what is in it, for example `rate:login:<address>`.

> News Hub Deep Dive · page 3 of 6. Code: [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/tables.py),
> [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/repository.py),
> [`migrations/versions/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/migrations/versions),
> [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/cache.py).
> Theory: [Part V. Databases](../05_databases/README.md), [step 3](../tutorials/03_sqlalchemy_alembic/index.md),
> [Redis](../06_middleware_cache_jobs/redis_basics.md).

> **What you will take away from this page.** You will know everything that News Hub stores: six tables in the database and more than twenty
> kinds of keys in Redis. For each one: who writes it, who reads it, how long it lives and from which step it appeared. You will also learn how
> the schema developed (ten migrations), where SQLite and PostgreSQL behave differently, and what happens when Redis
> disappears.

## The Task { #task }

Late in the evening. Dmytro gets a notification: "the database disk is 85% full". He needs to answer
three questions quickly: what is growing (news? subscriptions? analytics summaries?), what can be cleaned up without loss, and what
will break if he restarts Redis for a moment to free some memory.

??? question "Think: Redis and PostgreSQL both "store data". How are they different for Dmytro when he decides what can be deleted?"
    PostgreSQL is **memory that must not be lost**: a news item, a person's subscription, the analytics summary for last
    week. Nothing is deleted from there without a backup.

    Redis in News Hub is **memory that can be restored** (almost all of it): the feed cache is rebuilt from the database in one
    request, the analysis cache with a new model call (more expensive, but possible), a limit counter just starts from zero.
    Almost every key has a TTL, so it deletes itself.

    So Dmytro's order of thinking is: first find what is growing in the database, and only then what can be lost in Redis. This
    page is exactly such a description: table by table, key by key.

## Tables { #tables }

Imagine a library. There is the main catalog of books (`news`), a list of suppliers (`sources`), readers' cards with
their favorite topics (`subscriptions`, `topics`), the mailing schedule (`chat_settings`) and a diary of "what was read
on this day" (`analytics_days`). The catalogs are not tied together with threads: a reader's card does not point to a specific
book, it only says "I am interested in the budget".

```mermaid
erDiagram
    news {
        int id PK
        string url UK "500, unique"
        string title "300"
        string source "100, index"
        string lang "2, index"
        string category "100, index"
        time published_time "NULL"
        datetime scraped_at "now()"
        string summary "300, NULL"
        string ai_category "30, NULL, index"
        string sentiment "10, NULL, index"
        json keywords "NULL"
        datetime analyzed_at "NULL"
        int event_id "NULL, index"
        string original_title "300, NULL"
        text search_text "empty string"
        string lead "300, NULL"
        string brief "200, NULL"
    }
    sources {
        int id PK
        string url UK "500, unique"
        string name "100"
        datetime created_at "now()"
    }
    subscriptions {
        int id PK
        bigint chat_id "index"
        string keyword "40"
        datetime created_at "now()"
    }
    topics {
        int id PK
        bigint chat_id "index"
        string text "200"
        json keywords
        datetime created_at "now()"
    }
    chat_settings {
        bigint chat_id PK
        bool digest_enabled "index"
        smallint digest_hour "0–23, Kyiv"
        date last_digest_on "NULL"
        datetime updated_at "now()"
    }
    analytics_days {
        date day PK
        json stats "analytics.DayStats"
        datetime created_at "now()"
    }
    alembic_version {
        string version_num PK "0010"
    }
```

There are **no** foreign keys between the tables, and this is not an oversight.

??? question "Think: a subscription to the word «бюджет» ("budget") is a "chat ↔ news" relationship. Why is there no `news_id` column in `subscriptions`?"
    Because a subscription is a **rule**, not a link to a particular news item. News that matches the word will appear
    tomorrow, the day after, in a month, and none of it is in the database yet when the person subscribes. The "word ↔
    title" match is computed in Python (`bot/formatting.py:60` `matches`) after every scrape, for the new news, and is not
    stored.

    The other tables work the same way:

    - `sources` holds only the addresses of the RSS feeds the admin added. A news item from RSS does not remember which source it came from:
      `news.source` is the domain from the URL (`rbc.ua`, `pravda.com.ua`);
    - `news.event_id` is the id of another news item in the same table (the first item of the event), not a foreign key: the "head" item
      may be deleted, and then the event simply falls apart, without cascades.

| Table | Model | Migration | Step | Who writes | Who reads |
|---|---|---|---|---|---|
| `news` | `NewsRow` (`tables.py:26`) | `0001`, `0002`, `0007`–`0009` | 3, 7, 9 | `NewsRepository.insert_new` (scrape: API, background job, RSS, collector), `create`, `PATCH`, `save_analysis`, `set_event`, `fill_leads`, `delete`, `clear` | `find`, `search`, `stats`, `count`, `latest`, `find_events`, `event_members`, `find_unanalyzed` |
| `sources` | `SourceRow` (`tables.py:63`) | `0003` | 8 | `SourceRepository.create`, `delete` | `all`, `get` → `POST /api/sources/{id}/fetch`, the collector |
| `subscriptions` | `SubscriptionRow` (`tables.py:76`) | `0004` | 9 | `SubscriptionRepository.subscribe`, `unsubscribe`, `remove_chat` (the chat blocked the bot) | `list_for_chat`, `by_chat` (mailing) |
| `chat_settings` | `ChatSettingsRow` (`tables.py:94`) | `0005` | 9 | `ChatSettingsRepository.save`, `disable`; `claim_due` marks "sent today" | `claim_due` (morning digest) |
| `topics` | `TopicRow` (`tables.py:108`) | `0006` | 9 | `TopicRepository.create`, `remove`, `remove_chat` | `list_for_chat`, `all` (mailing by topics) |
| `analytics_days` | `AnalyticsDayRow` (`tables.py:127`) | `0010` | 9 | `analytics.save_snapshots` (the collector, once a day) | `GET /api/analytics`: trend lines for 7–14 days |

What is growing at Dmytro's? Almost certainly `news`: the collector adds news on schedule every `SCRAPE_INTERVAL_MINUTES`.
`analytics_days` gets one row per day, `chat_settings` one row per chat. That is exactly why `analytics_days` appeared
(migration `0010`, step 9): the day summaries have to live on even when the old news is cleaned up.

### The Columns of `news` { #news-columns }

| Column | Type | NULL | Where the value comes from |
|---|---|---|---|
| `id` | `INTEGER` PK | no | the database; it grows with the time of scraping, so `latest` sorts by `id DESC` |
| `url` | `VARCHAR(500)`, `UNIQUE` | no | `NewsItem.url`; uniqueness is what `ON CONFLICT (url) DO NOTHING` and `409` rely on |
| `title` | `VARCHAR(300)` | no | `NewsItem.title`, 10–300 characters; for world feeds, the translation |
| `source` | `VARCHAR(100)`, index | no | the domain from the URL without `www.` |
| `lang` | `VARCHAR(2)`, index | no | the language from the site registry (`sites.py`); for rbc.ua, `/ukr/` → `uk`, `/rus/` → `ru` |
| `category` | `VARCHAR(100)`, index | no | the section in the URL path (`CATEGORIES`, `models.py:28`) or from RSS `<category>`; changed by `PATCH` |
| `published_time` | `TIME` | yes | "HH:MM" from the feed or the time from ISO `<time datetime>` |
| `scraped_at` | `DATETIME(timezone=True)`, `server_default now()` | no | the database, at the moment of INSERT |
| `summary`, `ai_category`, `sentiment`, `keywords`, `analyzed_at` | `VARCHAR(300)`, `VARCHAR(30)` index, `VARCHAR(10)` index, `JSON`, `DATETIME(tz)` | yes | `save_analysis` (`repository.py:231`); `NULL` means not analyzed yet |
| `event_id` | `INTEGER`, index | yes | `EventGrouper` after a scrape (`set_event`); `NULL` means the news item is its own event |
| `original_title` | `VARCHAR(300)` | yes | the title in the original language for world feeds (`describe.py`) |
| `search_text` | `TEXT`, `server_default ''` | no | `search_text_of` (`search.py:64`): title, original, summary, keywords, lead, description, lowered with `casefold()` |
| `lead` | `VARCHAR(300)` | yes | the description from the site feed or the article page, without a model (`lead.py`) |
| `brief` | `VARCHAR(200)` | yes | one sentence from the model (`describe.py`) |

The LLM analysis lies in the same row, not in a separate table: one news item has one analysis, and a repeated analysis
(`?force=true`) overwrites the previous one. A separate table would be needed for an analysis history or for several models
per news item; there is none of that now.

??? question "Think: `search_text` is a copy of what is already in `title`, `summary`, `keywords`. Duplicating data is bad. Why have this column?"
    Because SQLite cannot lower the case of Cyrillic: the built-in `lower('НБУ')` returns `'НБУ'` ("НБУ" is the abbreviation of the National Bank of Ukraine). A search for «нбу» did not
    find «НБУ». The first attempt (step 3) was to replace `lower()` in SQLite with a Python function (`db.py:32`
    `_unicode_lower`). It worked, but `lower(title) LIKE '%нбу%'` over several columns would rewrite
    the string in memory for every news item every time.

    The solution of step 9 is to compute the "text for search" **once at write time**, in Python, where `casefold()` knows
    any alphabet, and to search with `search_text LIKE '%нбу%'` without any `lower()`, the same way in SQLite and PostgreSQL.
    The price of duplication is the duty to update the column after every change: that is why `refresh_search_text(row)`
    is called by `PATCH` (`api.py:984`), `save_analysis` and `fill_leads`. `_unicode_lower` is still in `db.py`, but
    the repository queries no longer rely on it.

### One News Item, Six Forms { #news-forms }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    RAW["RawNews<br>TypedDict, strings only"] --> V{"NewsItem<br>Pydantic"}
    V -->|"no"| REJ["Rejected<br>raw + errors"]
    V -->|"yes"| VAL["news_values()<br>dict of columns"]
    VAL --> ROW["NewsRow<br>table row"]
    ROW --> OUT["NewsOut<br>API response"]
    ROW --> NEW["NewNews<br>for the mailing"]

    class RAW,VAL,NEW step
    class V decision
    class ROW,OUT success
    class REJ error
```

| Form | Where | Why it is separate |
|---|---|---|
| `RawNews` | `parser.py:31` | this is how HTML or RSS gives the data: strings, not checked yet; any source returns exactly this |
| `NewsItem` | `models.py:83` | a checked news item: either it is correct or it does not exist (`ValidationError` → `Rejected`, `models.py:157`) |
| `news_values()` | `repository.py:72` | a dictionary of columns for `INSERT`, with `search_text` already computed |
| `NewsRow` | `tables.py:26` | a table row: `id`, scrape time, analysis, event, the things HTML does not have |
| `NewsOut` | `api.py:453` | `NewsItem` + the database fields; `from_attributes=True`, so it is built straight from `NewsRow` |
| `NewNews` | `repository.py:60` | only what the mailing and WebSocket need: the result of `RETURNING id, title, url, lang, source, lead, brief` |

Why there are several models and not one for everything: [step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md).

## Migrations { #migrations }

A database schema is not a photo but a history. Every step that needed a new column or table added a page to this
history: a migration. The database on the server remembers which page it read last (`alembic_version`), and
`alembic upgrade head` reads the rest.

The migration names in the output below are in Ukrainian; the table after it explains each one.

```text
$ alembic history
0009 -> 0010 (head), analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
<base> -> 0001, news table — таблиця новин агрегатора (крок 3)
```

| Migration | What it does | Manual edits and decisions |
|---|---|---|
| `0001_news_table.py` | the `news` table (8 columns), `UNIQUE (url)`, indexes `ix_news_category`, `ix_news_lang`, `ix_news_source` | `server_default=sa.text('now()')` (PostgreSQL only) → `sa.func.now()`: each database gets its own SQL |
| `0002_llm_analysis.py` | 5 analysis columns, all `nullable=True`; indexes `ix_news_ai_category`, `ix_news_sentiment` | existing rows are not rewritten: they stay with `NULL`; `batch_alter_table` is for SQLite |
| `0003_sources_table.py` | the `sources` table, `UNIQUE (url)` | `server_default` → `sa.func.now()` |
| `0004_subscriptions_table.py` | the `subscriptions` table, `UNIQUE (chat_id, keyword)` named `uq_subscription_chat_keyword`, index `ix_subscriptions_chat_id` | `chat_id` is `BigInteger`: the ids of Telegram groups (`-100…`) do not fit into 32 bits |
| `0005_chat_settings_table.py` | the `chat_settings` table, `chat_id` is the primary key (one row per chat), index `ix_chat_settings_digest_enabled` | `autoincrement=False`: the id is given by Telegram, not the database |
| `0006_topics_table.py` | the `topics` table, `UNIQUE (chat_id, text)` (`uq_topic_chat_text`), index `ix_topics_chat_id` | `keywords` is JSON: the filter words the model picked from the topic |
| `0007_news_event_id.py` | `news.event_id` + index `ix_news_event_id` | existing news is `NULL`: each item is its own event; new items are sorted by `events.py` after a scrape |
| `0008_news_search_text.py` | `news.original_title`, `news.search_text` (`server_default ''`) | a **data migration**: existing news is filled in with the same `search_text_of` as the application uses, in batches of 500 rows |
| `0009_news_lead_brief.py` | `news.lead`, `news.brief` | there is nothing to fill them from (we do not call a model in a migration): `NULL`, the collector fills them later |
| `0010_analytics_days.py` | the `analytics_days` table, the primary key is the date | there is nothing to fill past days from: the collector adds them while the news is still in the database |

??? question "Think: `0008` calls `search_text_of` from the application code inside the migration itself. But `0009` does **not** call the model for `brief`, although it could. Why a different decision?"
    `search_text_of` is a pure function: the same input gives the same result, without the network, in milliseconds. It is
    safe to run it in a migration for all rows: the migration stays predictable and fast.

    A model call means network, money, limits, possible failures. A migration that depends on an external API may fail
    halfway, become paid and take hours on a large database, and `migrate` in Compose blocks the start of `api`. So
    `0009` only adds empty columns, and the collector fills them little by little, "a few news items per scrape". The rule:
    a data migration uses only pure functions.

    One subtlety of `0008`: the import `from news_hub.search import search_text_of` ties the migration to the code. If
    `search_text_of` ever changes, the old migration on a new database will compute the **new** text. For search that is
    even better, but it is worth knowing.

`migrations/env.py` takes the database address from `news_hub.db.DATABASE_URL`, not from `alembic.ini`: the application and the migrations
always look at the same database. For SQLite, `render_as_batch` is turned on (`migrations/env.py:34`): it has no
`ALTER COLUMN`, and Alembic rebuilds the table by copying.

Applying them to a clean SQLite database, the output (from a run of `trace_run.py`):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)

$ alembic check
No new upgrade operations detected.
```

`alembic check` compares `tables.py` with the database after the migrations: "No new upgrade operations" means the models and the migrations
match. In CI the `postgres` job does this on PostgreSQL 16 ([What the Tests Check → CI](test_map.md#ci)); in this
run it was checked on SQLite.

What is in the database after the migrations (SQLite, `sqlite_master`; the `news` table and the new tables of step 9):

```sql
CREATE TABLE news (
	id INTEGER NOT NULL,
	url VARCHAR(500) NOT NULL,
	title VARCHAR(300) NOT NULL,
	source VARCHAR(100) NOT NULL,
	lang VARCHAR(2) NOT NULL,
	category VARCHAR(100) NOT NULL,
	published_time TIME,
	scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, summary VARCHAR(300), ai_category VARCHAR(30), sentiment VARCHAR(10), keywords JSON, analyzed_at DATETIME, event_id INTEGER, original_title VARCHAR(300), search_text TEXT DEFAULT '' NOT NULL, lead VARCHAR(300), brief VARCHAR(200),
	PRIMARY KEY (id),
	UNIQUE (url)
)
CREATE TABLE chat_settings (
	chat_id BIGINT NOT NULL,
	digest_enabled BOOLEAN NOT NULL,
	digest_hour SMALLINT NOT NULL,
	last_digest_on DATE,
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (chat_id)
)
CREATE TABLE topics (
	id INTEGER NOT NULL,
	chat_id BIGINT NOT NULL,
	text VARCHAR(200) NOT NULL,
	keywords JSON NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_topic_chat_text UNIQUE (chat_id, text)
)
CREATE TABLE analytics_days (
	day DATE NOT NULL,
	stats JSON NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (day)
)
```

The columns from `0002`, `0007`, `0008`, `0009` are appended to the end of the `scraped_at` line: that is what `ALTER TABLE … ADD
COLUMN` looks like in SQLite. `sa.func.now()` became `CURRENT_TIMESTAMP`, which is exactly "each database gets its own SQL".

!!! warning "The tests do not apply migrations"
    The test database is created with `Base.metadata.create_all` (`tests/integration/conftest.py`, `TestDatabase.create_tables`),
    not with `alembic upgrade head`. So a green `pytest` says nothing about migrations. Three other places check
    them: `alembic upgrade head` + `alembic check` in the `postgres` job, the image test
    `tests/docker/test_image.py::test_migrations_run_on_a_volume` and the `migrate` service in the Compose smoke test.
    How to add a migration without missing any of this: [How to Add New Code](extending.md#migration).

## Indexes and the Queries That Need Them { #indexes }

An index is like the alphabetical index at the end of a book: without it you leaf through all the pages to find "budget". But
every index has to be updated when you add a page. So there are indexes only where something really is looked up by them.

| Index | Columns | Which query uses it |
|---|---|---|
| `UNIQUE (url)` in `news` | `url` | `INSERT … ON CONFLICT (url) DO NOTHING` (`repository.py:114`), `409` in `POST /api/news` |
| `ix_news_source`, `ix_news_lang`, `ix_news_category` | one each | the filters `GET /api/news?source=&lang=&category=` (`find`, `repository.py:181`) and `GROUP BY` in `/api/news/stats` |
| `ix_news_ai_category`, `ix_news_sentiment` | one each | the filters `?ai_category=&sentiment=` and the analysis statistics |
| `ix_news_event_id` | `event_id` | the grouping `coalesce(event_id, id)` in `find_events` and `event_members` (`/api/events`, `/api/events/top`) |
| `UNIQUE (url)` in `sources` | `url` | `409` in `POST /api/sources` |
| `uq_subscription_chat_keyword` | `chat_id, keyword` | `ON CONFLICT (chat_id, keyword) DO NOTHING`: a repeated subscription adds nothing (`repository.py:301`) |
| `ix_subscriptions_chat_id` | `chat_id` | `list_for_chat`, `unsubscribe`, `remove_chat` |
| `uq_topic_chat_text`, `ix_topics_chat_id` | `chat_id, text`; `chat_id` | the same topic twice gives `409` instead of a duplicate; the list of a chat's topics |
| `ix_chat_settings_digest_enabled` | `digest_enabled` | `claim_due`: every hour, only the chats with the digest turned on |
| PK `analytics_days.day` | `day` | one summary per day; a range of days for trends |

??? question "Think: the search goes over `search_text`, and there is no index on it. Is that a mistake?"
    No. The search is `search_text LIKE '%бюджет%'` (`бюджет` means "budget"), with a `%` **in front** (the word may stand in the middle of the text). An ordinary
    B-tree index searches by the beginning of a string, so it would not help such a `LIKE` anyway: the database would still
    look through all the rows.

    For a few thousand news items, a full scan takes milliseconds. For millions, you would need PostgreSQL full-text search
    (`tsvector` + GIN) or a `pg_trgm` trigram index, but that ties you to one database, and SQLite
    in the tests cannot do it ([Part V](../05_databases/README.md)).

## SQLite and PostgreSQL: What Differs { #dialects }

One code, two databases: SQLite locally, in the tests and in the image without `DATABASE_URL`; PostgreSQL in Compose and in the
`postgres` job of CI. The difference is hidden in a few places:

| What | Where | Why |
|---|---|---|
| `insert(...).on_conflict_do_nothing()` | `repository.py:119–121`, `:303–306` | `ON CONFLICT` is dialect syntax: `postgresql.insert` or `sqlite.insert` by `dialect.name` |
| Cyrillic case in search | `search_text` (`search.py:64`), `repository.py:95` | `casefold()` in Python at write time; the query is `LIKE` without `lower()`, the same in both databases |
| `lower()` with Unicode | `db.py:32` `_unicode_lower` | left over from step 3: the built-in SQLite `lower()` knows only the Latin alphabet |
| connection pool | `db.py:26` | `pool_size=10, max_overflow=20, pool_pre_ping=True`, only for PostgreSQL |
| migrations | `migrations/env.py:34` | `render_as_batch` only for SQLite |

One more difference shows in the API response. `DateTime(timezone=True)` in PostgreSQL is `timestamp with time zone`, while
SQLite does not store the zone: a value read from SQLite comes back without a zone. A fresh analysis in the run (`t11`)
returned `"analyzed_at":"2026-12-16T12:35:39.080684Z"`: a value from Python, not yet from the database. A client that compares
times has to take this into account, or work with PostgreSQL, as in Compose.

## Redis: What Is in There { #redis }

Redis in News Hub is not one function but a whole set of drawers with different rules: the feed cache, the cache of model
responses, limit counters, job status, breaker state, the memory of webhook deliveries, the collector's "lock", the states of bot
forms and the live update channel. Here is what was in it after the [run `t00`–`t27`](request_lifecycle.md#run)
(`redis-cli --scan`, TTL in seconds at the moment of viewing):

```text
job:151934bb9b7e type=hash ttl=86394
job:af7208626bb0 type=hash ttl=86396
llm:analysis:b5bf0e76fdebde35 type=string ttl=604794
login:fail:8c6976e5b5410415bde908bd4dee15df type=string ttl=899
news:v0:list:025d3dc46bc9 type=string ttl=53
news:v1:list:025d3dc46bc9 type=string ttl=54
news:v2:list:025d3dc46bc9 type=string ttl=54
news:version type=string ttl=-1
rate:analyze:127.0.0.1 type=string ttl=54
rate:login:127.0.0.1 type=string ttl=293
rate:scrape:127.0.0.1 type=string ttl=54
webhook:delivery:dd0123456789abcd type=string ttl=596
```

`ttl=-1` is a key without a lifetime: only `news:version` lives forever. The rest clean themselves up.

| Key | Type | TTL | Who writes | Who reads | Step |
|---|---|---|---|---|---|
| `news:version` | string number | none | `NewsCache.invalidate`: `INCR` (`cache.py:99`) | `NewsCache.key` (`cache.py:77`) | 4 |
| `news:v<version>:list:<sha1[:12]>`, `…:stats:…` | JSON string | 60 (`NewsCache.TTL`) | `list_news`, `news_stats` on a miss | the same ones | 4 |
| `rate:<action>:<client>`: `scrape`, `analyze`, `login`, `web` | counter | the window from `LIMITS` (60 or 300) | `RateLimiter.hit`: `INCR` + `EXPIRE NX` in one transaction (`middleware.py:145`) | the same | 4, 7, 8, 9 |
| — client `tg<id>` or `sub` | | | the bot (role `bot` + `X-Bot-User`) and the Mini App: a per-person limit (`rate_client`) | | 9 |
| — client `collector` | | | the scheduled collector: the same `LIMITS["scrape"]` (`collector.py:134`) | | 9 |
| `rate:bot:tg<user_id>` | counter | 60 | the bot's `RateLimitMiddleware` (`bot/middlewares.py:33`): a message from a person | the same | 9 |
| `login:fail:<sha256(name)[:32]>` | counter | 900 (`LOGIN_FAIL_WINDOW`), from the first failure | `LoginGuard.failed`: `INCR` + `EXPIRE NX` (`security.py:159`); a successful login does `DEL` | `LoginGuard.retry_after`: ≥ 20 → `429` | 8 |
| `job:<12 hex>` | hash | 86400 (`JOB_TTL`) | `JobStore`: `HSET` + `EXPIRE` in a transaction (`jobs.py:78`) | `GET /api/scrape/jobs/{id}`, `GET /api/analyze/jobs/{id}` | 4, 7 |
| `llm:analysis:<sha256[:16]>` | JSON string | 604800 (7 days) | `AnalysisCache.set` (`analysis.py:97`) | `AnalysisCache.get` | 7 |
| `cb:llm:failures` | counter | 300 (`window`), from the first failure | `CircuitBreaker.record_failure` (`llm.py:355`) | the same | 7 |
| `cb:llm:open` | `1` | 300 (`cooldown`) | `record_failure` after 5 failures (`llm.py:358`) | `retry_after`: the `TTL` of the key = how much longer to wait | 7 |
| `webhook:delivery:<delivery id>` | `job_id` | 600 (2 × 5 min) | `claim_delivery`: `SET … NX EX` (`webhooks.py:86`) | the same: the key already exists → a repeat, answer `200` with that job | 8 |
| `llm:explain:<hash>` | JSON string | 7 days | `assist.explain` (`assist.py:103`) | the same | 9 |
| `llm:ask:<hash>` | JSON string | 600 (`ASK_CACHE_TTL`) | `assist.ask` (`assist.py:141`): the news changes, the answer is short-lived | the same | 9 |
| `llm:event:<hash>` | JSON string | 3 days (`EVENT_TTL`) | `assist.analyze_event` (`assist.py:223`): a new site in the event means a new key | the same | 9 |
| `llm:day:v<PV>:<period>:<day>` | JSON string | 26 h (`DAY_TTL`) | the day summary (`assist.py:333`) | `POST /api/analytics/summary` | 9 |
| `llm:describe:<sha256[:24]>` | JSON string | 7 days | `describe_news` (`describe.py:97`) | the same | 9 |
| `search:variants:<sha256[:32]>` | JSON string | 7 days | `search.llm_variants` (`search.py:136`): spelling variants of a word from the model | the same | 9 |
| `web:gnews:<sha256[:32]>` | JSON string | 600 | `websearch.web_search` (`websearch.py:106`) | the same | 9 |
| `collector:slot` | `1` | the scrape interval | `Collector.__call__`: `SET NX EX` (`collector.py:131`): a scrape no more often than the interval, even with several processes | the same | 9 |
| `analytics:snapshot:<day>` | `1` | 26 h | `SET NX EX` (`collector.py:264`): the day summary is written once | the same | 9 |
| aiogram FSM keys (`fsm:…`) | strings | 3600 (`FSM_TTL`, `bot/factory.py`) | `RedisStorage`: the state of an unfinished bot form | the same | 9 |
| `news:live` | a pub/sub **channel**, not a key | — | `live.publish_news` (`live.py:64`) after a scrape | `live.listen` (`live.py:99`) in every `api` process → WebSocket clients | 9 |

The keys of step 9 and `cb:llm:*` did not appear in the run: `FakeLLM` is not a real model, so the model was not
called "for people", the collector and the bot were not running, and there were no provider failures.

Two values from the run: `webhook:delivery:dd0123456789abcd` = `af7208626bb0` is the `job_id` from `t19`, which the repeats
`t20` and `t21` received too; `login:fail:8c6976e5…` = `2` means the two failed attempts of `t22`. The name in the key is a hash
(`sha256("admin")[:32]` = `8c6976e5b5410415bde908bd4dee15df`): an arbitrary string from a client does not get into Redis.

??? question "Think: `collector:slot` is just `SET NX EX`. Why is it needed if the collector already starts once every `SCRAPE_INTERVAL_MINUTES`?"
    Because "once per interval" is counted by **each process separately**. Run `api` in two copies (two uvicorn workers, two
    containers), and each schedule loop will decide it is time to scrape. Two scrapes at once mean double load on the
    source sites and double model calls.

    `SET collector:slot 1 NX EX <interval>` is atomic: of two processes only one will set the key, the other will see
    "taken" and skip. And the TTL frees the slot by itself, even if the winning process dies in the middle of a scrape. The same
    trick is used by `analytics:snapshot:<day>`, `webhook:delivery:<id>` and `UPDATE … RETURNING` in
    `claim_due` for the digest ([step 9, the collector](../tutorials/09_telegram_bot/scheduled_collector.md)).

### The Cache Version: From 0 to 7 { #cache-version }

The feed cache is not deleted by a pattern (`KEYS news:*` blocks Redis): every write simply increases
`news:version`, and the old keys stop being read. It is like a new edition of a reference book: nobody takes the old copies
off the shelves, everyone just takes the latest edition, and in time the cleaner (TTL) throws the old ones away.

In the run the version reached `7`, and every increase has an author:

| Request | Who increased it | Version | Why |
|---|---|---|---|
| `t03` `POST /api/scrape` | the `invalidate_cache` middleware | 1 | `path == "/api/scrape"`, status 200 |
| `t06` `PATCH /api/news/1` | middleware | 2 | `path.startswith("/api/news")` |
| `t11` `POST /api/news/2/analyze` | middleware | 3 | the same |
| `t12` the same, `"source":"db"` | middleware | 4 | the path and status are the same, although the data did not change |
| `t13` `POST /api/scrape/jobs` | `run_scrape_job` (`jobs.py:97`) | 5 | the middleware does not touch this path: the background job increases it itself, after its own COMMIT |
| `t17` `POST /api/scrape` | middleware | 6 | — |
| `t19` `POST /api/webhooks/scrape` | `run_scrape_job` | 7 | the same as `t13` |

```text
--- Redis ---
GET news:version: 7
```

`401` (`t15`, `t16`, `t22`), `409` (`t10`) and `429` (`t18`) did not change the version: `invalidate_cache` looks at
`status_code < 400`. The webhook repeats `t20` and `t21` (`200`) did not either: the middleware does not touch the path `/api/webhooks/scrape`,
and there was no second scrape that would increase the version itself. The bot subscription `t26` (`201`) did not either: the path
`/api/subscriptions/…` has nothing to do with the feed.

??? question "Think: `t13` and `t19` saved 0 new news items (`news_saved: 0`), yet increased the version anyway. And `t12` changed nothing. Is this a bug?"
    It is a small inefficiency, not a bug: the cache is cleared more often than needed, but never less often. The middleware and
    `run_scrape_job` do not know whether something really changed, so they choose the safe option: clear it. The price is one extra
    `SELECT` on the next feed request.

    The opposite mistake, forgetting to clear the cache when the data changed, is much worse: for a minute the user would see
    the old category although `PATCH` answered `200`. Between "extra work" and "an untruth on the screen", a cache should choose
    the first ([step 4, invalidation](../tutorials/04_middleware_redis/cache.md#invalidation)).

### Job Status Is a Hash { #job-hash }

```text
HGETALL job:151934bb9b7e: {'job_id': '151934bb9b7e', 'kind': 'scrape', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': '168', 'news_saved': '0', 'news_analyzed': '0', 'news_failed': '0', 'created_at': '2026-12-16T12:35:39+00:00', 'finished_at': '2026-12-16T12:35:39+00:00'}
```

All values in Redis are strings (`'168'`, not `168`): a hash stores only strings. `JobStatus.model_validate`
(`jobs.py:75`) turns them back into numbers and `Literal`: here Pydantic is again a trust boundary, this time between Redis and
the API. `news_saved: 0` because `t03` had already saved those 168 news items.

### If Redis Is Unavailable { #redis-down }

What happens when Redis disappears? The answer is neither "everything falls over" nor "nothing happens": each part decides for itself. The script
[`examples/deep_dive/redis_down.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/redis_down.py)
starts the application with `REDIS_URL` pointing to a port where nothing is listening:

```text
$ cd steps/12_ci_cd && python ../../examples/deep_dive/redis_down.py
GET /health              → 200 {"status":"ok"}
GET /health/ready        → 503 {"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}}
GET /api/news?limit=1    → 200 []
GET /api/news/count      → 200 {"count":0}
GET /api/events/top      → 200 {"hours":24,"events":[],"more":[]}
```

??? question "Think: why did the application start at all without Redis? `lifespan` calls `make_redis()`."
    Because `make_redis()` only creates the client: the connection is opened on the first command. So `/health` (the process
    is alive) answers `200`, while `/health/ready` (can it take traffic) gives an honest `503` with the name of the exception. This is
    how it is designed in [step 10](../tutorials/10_docker/health_shutdown.md): "alive" and "ready" are different questions.

    The feed (`/api/news`) answers `200` from the database (the database in the run is empty, hence `[]`): `NewsCache` catches
    `RedisError`, writes a `WARNING` and behaves as a miss. The counter and "top right now" work: they do not need Redis.

| Who | Redis is down | Where |
|---|---|---|
| `/health/ready` | `503`, `"redis": "<exception name>"` | `api.py:632` |
| `NewsCache` (feed, statistics, analytics) | a cache miss: data from the database, `WARNING`; a write answers `201`, invalidation is skipped | `cache.py`: `except RedisError` in `key`, `get`, `set`, `invalidate` |
| `AnalysisCache`, the caches of `assist`, `describe`, `search`, `websearch` | a cache miss; the work goes on, only more expensive | `except RedisError` in `analysis.py:88`, `:98`, `assist.py:90`, `:97`, `describe.py:133`, `search.py:149`, `websearch.py:115` |
| `rate_limit`: scrape, analysis; the web search limit | fail-open: the request goes without a limit, `WARNING` | `middleware.py:196`, `web_lookup` in `api.py` |
| `rate_limit`: login | fail-closed: `503` + `Retry-After: 60` | `FAIL_CLOSED_ACTIONS` in `middleware.py` |
| `CircuitBreaker` | considers itself closed, the LLM is called | `llm.py:346`, `:361`, `:367` |
| endpoints that do not need Redis | work | `GET /api/news/count`, `/api/events/top` in the run above |
| `JobStore`, `LoginGuard`, `claim_delivery`, `collector:slot` | the exception is not caught → `500` with `X-Request-ID` (or a scrape failure in the log) | `jobs.py`, `security.py`, `webhooks.py`, `collector.py` |
| the bot | the message limit and FSM are in Redis: the bot does not answer | `bot/middlewares.py`, `RedisStorage` |

So caches are "a speed-up, not a condition for working", limits have an explicit policy (login closes, the rest
let requests through with a warning), while job statuses, webhook deliveries and the bot do not work without Redis: there Redis is not
a copy but the only place where the state lives. Why the cache and the limits behave differently: [Patterns in the Code](patterns.md#cache-aside).
In Compose `api` starts only after `redis: service_healthy`; if Redis disappears while it is already running, the healthcheck
of `api` (the same `/health/ready`) will show `unhealthy` in `docker compose ps` after a few checks. Compose itself does not take traffic
away from such a container: nginx keeps proxying to `api:8000`.

## Reference { #reference }

| What | Where |
|---|---|
| tables | 6: `news`, `sources`, `subscriptions`, `chat_settings`, `topics`, `analytics_days` (`tables.py`) |
| migrations | `0001`–`0010`, `alembic upgrade head`, `alembic check` |
| search | `news.search_text` (`casefold` in Python) + `LIKE` |
| feed cache | `news:version` + `news:v<n>:<name>:<hash>`, 60 s |
| keys with `SET NX` | `collector:slot`, `analytics:snapshot:<day>`, `webhook:delivery:<id>` |
| Redis is down | `/health/ready` 503; caches (feed, LLM) and the breaker go on without the cache; limits are fail-open, login is `503`; jobs, webhooks, the bot do not work |

## What Next { #next }

[FastAPI Design Patterns: Examples from a Real Project](patterns.md): the names for the decisions you have just seen: Repository, Unit of Work, Cache-aside…
and where each of them is in the code.

**Official documentation:** [SQLAlchemy: Declarative Tables](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html): `Mapped` and `mapped_column`; [PostgreSQL: Indexes](https://www.postgresql.org/docs/current/indexes.html): when an index helps.
