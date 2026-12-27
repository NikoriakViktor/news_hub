---
title: "LLM Cache with Redis: How to Reduce LLM API Costs"
description: "How not to pay a language model twice for the same text: the result in the database, a Redis cache by text hash and prompt version, a separate rate limit."
---

# LLM Cache with Redis: How to Reduce LLM API Costs

**In short.** Do not ask the model twice about the same thing. First look for the result in the database, then in the Redis cache by the hash of the text, and only then make a paid request. Add the prompt version to the cache key so that you do not get old answers after changing it. Give the expensive endpoint its own limit.

> Step 7 · chapter 6 of 7. Code: [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/tables.py), [`migrations/versions/0002_llm_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/migrations/versions/0002_llm_analysis.py), [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py) (`AnalysisCache`), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/middleware.py).
> Example: [`examples/llm_api/cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/cache_demo.py).
> Theory: [Part V. Databases](../../05_databases/README.md), [Part VI. Middleware, cache, background tasks](../../06_middleware_cache_jobs/README.md), [LLM API: tokens](../../09_integrations/llm_api.md#tokens).

> **What you will take away from this chapter.** You will learn to keep a paid answer where you will look for it: the result in the news row (new columns and a migration), and in a Redis cache by a hash of the text, with the prompt version in the key. You will walk three layers from the cheapest, database → cache → model, and see that the same headline after deleting and scraping again costs not a single token. And the expensive endpoint gets its own rate limit.

## The task { #task }

Analysis costs tokens, and a free Gemini key is limited in requests per minute and per day. So the model must see every text **once**: neither a repeated request for the same news item, nor the same headline after `DELETE /api/news` and a new scrape, should go to the provider.

Dmytro presses "refresh analysis" three times a day, and once a week he clears the database and scrapes the news again. Half of the headlines are the same.

## Plain Python first { #plain-python }

The simplest cache is a dictionary by the news `id`. Let us check it on three requests: news item 1, news item 1 again, and news item 169, the same headline after deleting and scraping again: [`cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/cache_demo.py):

```python title="examples/llm_api/cache_demo.py (fragment)"
    by_id: dict[int, str] = {}
    calls = 0
    for news_id in (1, 1, 169):            # 169 is the same headline after DELETE and a new scrape
        if news_id not in by_id:
            calls += 1
            by_id[news_id] = f"аналіз «{TITLE}»"
```

??? question "Think: how many times will the model see this headline?"
    ```text
    $ python examples/llm_api/cache_demo.py
    --- простий Python: словник за id новини ---
    викликів моделі: 2 | ключі: [1, 169]
    ```

    The output says "plain Python: a dictionary by news id" and "model calls: 2 | keys: [1, 169]". Twice. A dictionary by `id` protects against a repeat of the **same news item**, but not against the **same text** with a new `id`. Also, the dictionary lives in the memory of one process and disappears on restart.

## The problem { #problem }

We need two different "archives":

1. **The analysis of a particular news item**, so that the feed, the filters and the statistics see it. This is data of the news item, and it belongs in its row in the database.
2. **The analysis of a particular text**, so as not to pay a second time for the same headline, whatever its `id`. This is a cache, and its key is the text itself (its hash).

And third: when the prompt or the schema changes, the old answers from the cache are no longer any good.

## The idea: a translation bureau with a card index { #idea }

A translation bureau has two card indexes:

| The translation bureau | News Hub |
|---|---|
| the client's folder: the translation filed with their case | the analysis columns in the `news` row |
| the general index "already translated texts" by first words | Redis `llm:analysis:<hash of the headline>` |
| a stamp "dictionary edition 2025" on the card; a new edition means old cards are not used | `PROMPT_VERSION` in the hash |
| first the client's folder, then the index, and only then the translator | database → cache → model |

## Change 1: the result goes into the news row { #db }

```python title="news_hub/tables.py (fragment)"
    # LLM analysis (step 7): NULL means not analyzed yet
    summary: Mapped[str | None] = mapped_column(String(300))
    ai_category: Mapped[str | None] = mapped_column(String(30), index=True)
    sentiment: Mapped[str | None] = mapped_column(String(10), index=True)
    keywords: Mapped[list[str] | None] = mapped_column(JSON)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
```

```mermaid
erDiagram
    news {
        int id PK
        string url UK "String(500)"
        string title "String(300)"
        string source "index"
        string lang "index"
        string category "site section, index"
        time published_time "nullable"
        datetime scraped_at "server_default now()"
        string summary "step 7, String(300), nullable"
        string ai_category "step 7, String(30), index"
        string sentiment "step 7, String(10), index"
        json keywords "step 7, nullable"
        datetime analyzed_at "step 7, NULL = not analyzed yet"
    }
```

??? question "Think: why are all the new columns `nullable` rather than, say, `sentiment` with the default value `нейтральна`?"
    Because `нейтральна` ("neutral") is an **answer**, while "not analyzed yet" is the **absence of an answer**. If all the existing 168 rows got `нейтральна`, the statistics would lie, and batch analysis would find nothing to analyze. `NULL` in `analyzed_at` honestly says "not yet", and that is exactly what `find_unanalyzed` searches for.

The migration was generated with `alembic revision --autogenerate` and read through by eye:

```python title="migrations/versions/0002_llm_analysis.py (fragment)"
def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('summary', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('ai_category', sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column('sentiment', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('keywords', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('analyzed_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(batch_op.f('ix_news_ai_category'), ['ai_category'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_sentiment'), ['sentiment'], unique=False)
```

- **All the columns are `nullable`.** Existing rows stay "not analyzed yet" (`NULL`), and the data is not rewritten. A news item is stored at once and analyzed later (or never).
- **`batch_alter_table`** because `env.py` switches on `render_as_batch` for SQLite (there is no `ALTER COLUMN` there); in PostgreSQL these are ordinary `ALTER TABLE` statements.
- **Indexes** on `ai_category` and `sentiment`, for the new filters `GET /api/news?ai_category=…&sentiment=…`.

A check on SQLite: up, down and up again (run on a temporary database):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
$ alembic downgrade 0001
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
```

In the log, `таблиця новин агрегатора (крок 3)` means "the aggregator news table (step 3)" and `колонки аналізу LLM у таблиці news (крок 7)` means "LLM analysis columns in the news table (step 7)".

```text
колонки: ['id', 'url', 'title', 'source', 'lang', 'category', 'published_time', 'scraped_at', 'summary', 'ai_category', 'sentiment', 'keywords', 'analyzed_at']
індекси: ['ix_news_sentiment', 'ix_news_ai_category', 'ix_news_source', 'ix_news_category', 'ix_news_lang', 'sqlite_autoindex_news_1']
```

The two lines list the columns and the indexes. Writing is one repository method; the batch task takes news items where `analyzed_at IS NULL`:

```python title="news_hub/repository.py (fragment)"
    async def find_unanalyzed(self, limit: int) -> list[NewsRow]:
        stmt = select(NewsRow).where(NewsRow.analyzed_at.is_(None)).order_by(NewsRow.id).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def save_analysis(self, row: NewsRow, analysis: NewsAnalysis) -> datetime:
        """Writes the analysis into the news row; returns the time of the analysis."""
        row.summary, row.ai_category, row.sentiment = analysis.summary, analysis.category, analysis.sentiment
        row.keywords = list(analysis.keywords)
        row.analyzed_at = analyzed_at = datetime.now(timezone.utc)
        await self._session.flush()
        return analyzed_at
```

## Change 2: a cache by the hash of the text { #cache }

The database knows the analysis of a **row**. But `DELETE /api/news` and a new scrape give new rows with new `id`s, while the texts are the same. For that there is a cache in Redis by the hash of the **headline**:

```python title="news_hub/analysis.py (fragment)"
PROMPT_VERSION = 1          # changed the prompt or schema → new version → the old cache is not read


def text_hash(title: str) -> str:
    return hashlib.sha256(f"v{PROMPT_VERSION}:{title.strip()}".encode()).hexdigest()[:16]


class AnalysisCache:
    """A finished analysis by the hash of the text: the same headline after DELETE and a new scrape costs no paid call."""

    TTL = 7 * 24 * 3600

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def get(self, title: str) -> NewsAnalysis | None:
        try:
            raw = await self._redis.get(f"llm:analysis:{text_hash(title)}")
        except RedisError:
            return None                               # the cache is a speed-up, not a condition of operation
        try:
            return NewsAnalysis.model_validate_json(raw) if raw else None
        except ValidationError:                       # an entry in the old format is just a cache miss
            return None

    async def set(self, title: str, analysis: NewsAnalysis) -> None:
        try:
            await self._redis.set(f"llm:analysis:{text_hash(title)}", analysis.model_dump_json(), ex=self.TTL)
        except RedisError:
            logger.warning("кеш аналізу недоступний")
```

- **The key is a hash, not the headline itself.** SHA-256, the first 16 hexadecimal characters: short, of the same length, without spaces or quotes in the key.
- **`PROMPT_VERSION` in the key.** Changed the prompt or the schema? Bump the version, and the old answers are no longer read (the test `test_cache_key_depends_on_prompt_version`).
- **`title.strip()`**: `"  заголовок "` and `"заголовок"` ("headline" with and without spaces) give one key.
- **An entry from the cache also passes `NewsAnalysis`.** An entry in the old format is just a miss, not a `500` (the test `test_broken_cache_entry_is_a_miss`).
- **Redis is down: the cache is switched off silently.** Analysis works, just without savings (the test `test_works_without_redis`).
- **A TTL of 7 days**: headlines age, and an endless cache would only take up Redis memory.

`analyze_news` itself first asks the cache, and after a successful analysis writes to it; `refresh=True` does not read the cache but updates it:

```python title="news_hub/analysis.py — analyze_news (fragment)"
    if cache and not refresh and (hit := await cache.get(title)):
        return AnalysisResult(hit, model="cache", cached=True)
    ...
    if cache:
        await cache.set(title, analysis)
    return AnalysisResult(analysis, model=reply.model, cached=False, input_tokens=tokens_in, output_tokens=tokens_out)
```

??? question "Think: `analyze_news` twice with the same cache, the second time with spaces around the headline. How many model calls, and how many tokens the second time?"
    ```text
    --- AnalysisCache: ключ — хеш тексту ---
    first: fake False 18 39
    second: cache True 0 0
    calls: 1 | keys: ['llm:analysis:c78716db3a20303d']
    ```

    The heading says "AnalysisCache: the key is a hash of the text". One call. The second time `cached=True`, `0` tokens: `strip()` brought both variants to one key.

And if the prompt version changes (the heading says "PROMPT_VERSION in the key", and `у кеші` means "in the cache"):

```text
--- PROMPT_VERSION у ключі ---
v1: c78716db3a20303d
v2: d6f503e618cc2853 | у кеші: None
```

The same headline gets a different key, and the old entry is not read. This is not "clearing" the cache: the old entries just live out their TTL, read by nobody.

## Three layers, from the cheapest { #layers }

```python title="news_hub/api.py — analyze (fragment)"
    if row.analyzed_at is not None and not force:
        stored = NewsAnalysis.model_validate({"summary": row.summary, "category": row.ai_category,
                                              "sentiment": row.sentiment, "keywords": row.keywords or []})
        return AnalyzeOut(news_id=row.id, source="db", model=None, analyzed_at=row.analyzed_at, analysis=stored)
    result = await analyze_news(row.title, llm, AnalysisCache(redis), refresh=force)
    analyzed_at = await repo.save_analysis(row, result.analysis)
```

Step by step, three requests for the same headline:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1 ["1. POST /api/news/1/analyze"]
        direction LR
        a1["analyzed_at<br>NULL"] --> a2["Redis llm:analysis:hash<br>miss"] --> a3["GuardedLLM → model<br>source = llm"] --> a4["save_analysis<br>+ cache.set for 7 days"]
    end
    subgraph R2 ["2. the same request again"]
        direction LR
        b1["analyzed_at is set<br>and no force"] --> b2["source = db<br>0 tokens"]
    end
    subgraph R3 ["3. DELETE /api/news, new scrape, new id"]
        direction LR
        c1["analyzed_at<br>NULL"] --> c2["Redis llm:analysis:hash<br>hit"] --> c3["source = cache<br>0 tokens"] --> c4["save_analysis<br>into the new row"]
    end
    R1 --> R2 --> R3

    class a1,c1,b1 decision
    class a2 step
    class a3 warning
    class a4,c4 step
    class b2,c2,c3 success
```

`?force=true` means analyze anew: the first layer is skipped, the cache is not read (`refresh=True`), and the new result overwrites both the row and the cache.

## The result { #result }

Through the API: the server of the step with `LLM_PROVIDER=fake`, SQLite after `alembic upgrade head`, Redis 7, the snapshot already scraped:

```text
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"llm","model":"fake","input_tokens":11,"output_tokens":24,"analyzed_at":"2026-12-16T11:10:29.635618Z","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"db","model":null,"input_tokens":0,"output_tokens":0,"analyzed_at":"2026-12-16T11:10:29.635618","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ redis-cli --scan --pattern 'llm:*'
llm:analysis:47de2101ec74c5e4
llm:analysis:437439a64783da76
llm:analysis:da984fa73d6af2aa
llm:analysis:e65ff22328aabb46
…
```

??? question "Think: why does the time in the first response end in `Z` and in the second it does not?"
    The first response returns the time that Python has just created (`datetime.now(timezone.utc)`), the second the one read from the database. SQLite does not store the time zone, and `DateTime(timezone=True)` returns a naive `datetime`, so there is no `Z` in the JSON. On PostgreSQL both responses are the same. It is the same reason why `NewsOut` declares `datetime` and not `AwareDatetime`: [`AwareDatetime` and SQLite](../../02_typing_and_pydantic/special_types.md#aware-response).

The test `test_same_title_after_rescrape_comes_from_cache` checks the third layer: after `DELETE /api/news` and a new news item with the same headline, the response has `source == "cache"`, and the model was called only once.

## What it costs { #cost }

`LLMReply` carries the input and output tokens, and so does the API response (`input_tokens`, `output_tokens`). The cost of one analysis:

```text
вартість = input_tokens × ціна_входу + output_tokens × ціна_виходу      (ціни — за 1 млн токенів)
```

The formula says "cost = input_tokens × input price + output_tokens × output price (prices per 1 million tokens)".

Prices change and differ between models: see [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing). With a free Gemini key the main limit is not money but [requests per minute and per day](https://ai.google.dev/gemini-api/docs/rate-limits). What keeps the spending down in `news_hub`:

| Mechanism | Where |
|---|---|
| analysis is not repeated: database → cache → model | `analyze`, `AnalysisCache` |
| one retry, not a loop | `analyze_news` |
| a ceiling on the answer | `LLM_MAX_TOKENS=2048` |
| a separate rate limit for analysis: 10 per 60 s from an address | `ANALYZE_RATE_LIMIT`, `middleware.py` |
| batch analysis goes one news item at a time and stops on an open breaker | `run_analyze_job` |
| the tokens of both attempts are counted | `AnalysisResult.input_tokens`, `output_tokens` |
| in a cached response and `source: db`, `0` tokens | `AnalyzeOut` |

## A rate limit of its own for analysis { #rate-limit }

The rate limit from step 4 protected `POST /api/scrape*` (5 per 60 s). Analysis is more expensive and often more frequent, so it has its **own** limit and its own counter:

```python title="news_hub/middleware.py (fragment)"
ANALYZE_RATE_LIMIT = int(os.getenv("ANALYZE_RATE_LIMIT", "10"))    # requests to the LLM per window


def limited_action(request: Request) -> str | None:
    """Which "expensive" action: scrape loads a site, analyze calls the LLM; None means no limit."""
    path = request.url.path
    if request.method != "POST":
        return None
    if path.startswith("/api/scrape"):
        return "scrape"
    if path.endswith("/analyze") or path.startswith("/api/analyze"):
        return "analyze"
    return None
```

??? question "Think: in the last minute there have already been three analysis requests from the address (two `analyze` and one `analyze/jobs`). How many of the next 11 will pass? And will a scrape pass after that?"
    Seven. The limit is 10 per window for **all** analysis requests from the address, and three are already used. A run on the same server:

    ```text
    200 200 200 200 200 200 200 429 429 429 429
    HTTP/1.1 429 Too Many Requests
    retry-after: 54
    {"detail":"забагато запитів: 10 за 60 с; спробуй через 54 с"}
    scrape: 200
    ```

    The message says "too many requests: 10 per 60 s; try again in 54 s". The scrape passes: the keys in Redis are separate, `rate:analyze:127.0.0.1` and `rate:scrape:127.0.0.1`. A used-up analysis limit does not get in the way of scraping.

The limit also counts requests that ended in `503` `LLM не налаштовано` ("LLM is not configured"): the middleware runs before the endpoint (the response in [chapter 1](llm_client.md#result) shows `x-ratelimit-remaining: 9`).

## Typical mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a cache by news `id` | the same headline after a new scrape means a new paid call | the key is a hash of the text |
| changing the prompt without `PROMPT_VERSION` | the cache serves answers to the old prompt | the version in the key |
| new columns `NOT NULL` with a default value | "invented" analyses in old rows | `nullable`, `NULL` = not analyzed yet |
| the cache as a condition of operation | Redis is down → analysis is down | `RedisError` → a miss |
| a shared rate limit for scraping and analysis | analysis "eats up" the scraping limit | a separate key `rate:analyze:…` |

## The rule { #rule }

!!! tip "Rule"
    Keep a paid answer where you will look for it: the result in the data row, and in a cache by a hash of the input text, with the prompt version in the key. Before calling the model, walk the layers from the cheapest: database → cache → model. Every call reports its tokens, and the expensive endpoint has its own rate limit.

## Summary { #summary }

1. **The result is in the news row:** five `nullable` columns, `NULL` = not analyzed yet, indexes for the filters.
2. **The cache is by a hash of the text** with `PROMPT_VERSION`; TTL 7 days; if Redis is down, it is just a miss.
3. **Three layers:** `db` (0 tokens) → `cache` (0 tokens) → `llm`.
4. **A rate limit of its own:** 10 analysis requests per 60 s from an address, separate from scraping.

## Check yourself { #check }

1. Why is the analysis cache keyed by a hash of the text and not by `id`?
2. You changed `SYSTEM_PROMPT` and left `PROMPT_VERSION` at `1`. What will happen?
3. What does `analyze` return for a news item that has already been analyzed, without `force`? How many tokens?
4. Redis is unavailable. What happens to analysis?

??? success "Answers"

    1. After `DELETE /api/news` and a new scrape the same texts get new `id`s; a cache by text recognizes them.
    2. For headlines already in the cache, answers to the old prompt will be returned, until the TTL ends.
    3. `source: "db"`, `model: null`, `0` tokens: the data comes from the row and the model is not called.
    4. The cache is switched off silently (`RedisError` → a miss), and the breaker lets calls through; analysis works, but without savings or protection.

**Next:** [Testing an LLM App in Python: FakeLLM, No Paid Calls](endpoints_and_tests.md): how all this comes out in the API and how it is tested without a single paid call.
