---
title: "What to Build after CRUD: a Bigger FastAPI Project"
description: "What to build with FastAPI after a simple CRUD: a news aggregator made of the same parts, how each part of the notes maps to it, and what is new there."
---

# What to Build after CRUD: a Bigger FastAPI Project { #next-news-hub }

**In short.** After CRUD, take a project where the data arrives on its own: news collected on a schedule, checked sources, a bot. Its structure is the same as in the notes: routers, models, storage, migrations and tests. Only the things around them are new.

> Route ["Zero to Hero: Notes"](index.md) · chapter 24 of 24 · [← 23. Django or FastAPI](django_or_fastapi.md)
> The next route: [Zero to Hero: the news aggregator](../tutorials/README.md).

> **What you will take away from this chapter.** You will see that the book's big project, the news aggregator, is built from the same parts that you have just assembled on notes. You will know which part of the notes matches which part of the news and what is new there, and you will be able to read a harder project without getting lost. You will also learn why Dmytro's news bot turned from a "collector of everything" into a filter, and what that changed in the plan.

## Where we are { #where-we-are }

Dmytro has walked the whole notes route. His API can do everything Taras asked for: the notes lie in a database and survive a restart, a frequent list is served from Redis, and an over-eager client gets 429. Everyone logs in with their own password and sees only their own notes, tests in CI check all of it, a language model turns mum's evening text into drafts, and mum opens the notes in a browser too. He understands why things are this way and not another: he added every part himself, when the problem appeared.

The end of 2021. Dmytro takes out the idea he put aside at the very beginning ([the route's story](index.md#story)): a Telegram bot that collects news from a dozen sites in one place. Now he knows where to start. A bot is just a client: it can send HTTP requests, just like Taras's app. So first he needs a service that **collects the news by itself** from sites, stores it in a database and serves it to any client: the bot, Taras's app, a browser. It sounds like a completely different project. Dmytro takes a sheet of paper and breaks it down into parts he already knows.

??? question "Think: what from the notes will be useful for the news? Try to name at least three parts before reading on."
    Almost everything. A news item is also a record with an id and fields, like a note. It needs the same endpoints (list, one, create, change, delete), Pydantic models for input and output, a storage over a database, a session per request, migrations.

    What is new is where the data comes from: a user does not write the news, the server itself **collects** it from the pages of sites. And there is a lot of it and it arrives at the same time, which is why `async` appears there.

## The same structure, other names { #same-shape }

| Notes | News | What is new there |
|---|---|---|
| `Note`, `NoteCreate`, `NoteUpdate` (`schemas.py`) | `NewsItem`, `NewsCreate`, `NewsPatch` | `url` checked with `HttpUrl`, categories, language |
| `routers/notes.py`, `APIRouter(prefix="/notes")` | `api.py`, the `/api/news` endpoints | search, statistics, `POST /api/scrape` to collect the news |
| `NoteStorage` in memory (`api_12_project`) | `NewsStore` ([step 1](../tutorials/01_fastapi_basics/index.md)) | the same technique: the storage is a `scope="lifespan"` dependency |
| `NoteStorage` over an ORM session (`db_03_orm`) | `NewsRepository` ([step 3](../tutorials/03_sqlalchemy_alembic/repository.md)) | a common `BaseRepository` for CRUD |
| `NoteRow` (`tables.py`) | `NewsRow` ([step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md)) | `url` with `unique=True`, indexes |
| `get_engine` + `get_session` (`db.py`) | `make_engine` + `get_db` ([a session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md)) | **async**: `AsyncSession`, `await`; `COMMIT` in a dependency with `scope="function"` |
| `INSERT` one at a time | `INSERT ... ON CONFLICT DO NOTHING` ([the full CRUD](../tutorials/03_sqlalchemy_alembic/crud.md)) | the database cuts off duplicates; a repeat is `409 Conflict` |
| `0001`, `0002` (Alembic) | `0001_news_table.py` ([migrations](../tutorials/03_sqlalchemy_alembic/alembic.md)) | an async connection in `env.py` |
| SQLite in a file | SQLite, or PostgreSQL with Docker Compose | a real database server |
| the search `Мол` does not find "молоко" ([chapter 8](08_raw_sql.md)) | `_unicode_lower` in `db.py` | SQLite gets a Python `lower` function that knows Cyrillic |
| `add_request_id` + `add_process_time` ([chapter 12](12_middleware.md)) | one middleware, `request_context` ([step 4: middleware](../tutorials/04_middleware_redis/middleware.md)) | the number and the time in one layer, a log line through `logging` |
| `NoteCache`: a version in the key, `INCR` ([chapter 13](13_cache.md)) | `NewsCache`: `news:version`, a key with a hash of the parameters ([step 4: cache](../tutorials/04_middleware_redis/cache.md)) | the async client `redis.asyncio`; both the feed and the statistics are cached |
| `CachedNoteStorage` clears the cache after `commit()` in the storage | the `invalidate_cache` middleware clears it after a successful write ([invalidation](../tutorials/04_middleware_redis/cache.md#invalidation)) | `COMMIT` is done by the `get_db` dependency, so clearing is possible only AFTER the endpoint's response, in middleware |
| the `limit_writes` dependency in `include_router` ([chapter 14](14_rate_limit.md)) | the `rate_limit` middleware on `POST /api/scrape*` ([step 4: rate limit](../tutorials/04_middleware_redis/rate_limit.md)) | async: the middleware does not block the server; the limit is on the expensive collecting, not on every change |
| `security.py`: `pwdlib` (Argon2), `create_access_token`, `read_token` ([chapter 15](15_auth.md)) | `security.py`: `hash_password` (bcrypt), `create_access_token`, `decode_token` ([step 8: admin and JWT](../tutorials/08_security/admin_jwt.md#token)) | the secret and settings are in `AdminSettings` with a key length check; bcrypt is computed outside the event loop ([threadpool](../tutorials/08_security/admin_jwt.md#threadpool)) |
| `POST /token` + a `users` table (many users) | one admin: the name and the bcrypt hash of the password are in the environment variables `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH` ([the task](../tutorials/08_security/admin_jwt.md#task)) | anyone can read the news, only the admin can write |
| `get_current_user` → `CurrentUser` in the router dependencies ([chapter 15](15_auth.md#current-user)) | the `require_admin` dependency on the writing endpoints ([admin dependency](../tutorials/08_security/admin_jwt.md#admin-dep)) | the right is not "your own notes" but "admin or not" |
| `limit_login`: 5 attempts in 60 s from one address ([chapter 16](16_owner.md#login-limit)) | a limit per address + `LoginGuard`: failed logins per name ([login limit](../tutorials/08_security/admin_jwt.md#login-limit), [lockout](../tutorials/08_security/admin_jwt.md#login-lockout)) | a thousand addresses no longer help to guess the password of one name |
| someone else's note → `404` ([chapter 16](16_owner.md#why-404)) | SSRF, webhook signatures, security tests ([step 8](../tutorials/08_security/index.md)) | the server goes out to the network itself, so there are new attacks |
| `LLMClient`, `ClaudeClient`, `FakeLLM`, `get_llm` ([chapter 19](19_llm.md#interface)) | `LLMClient`, `make_llm`, `FakeLLM` ([step 7: the LLM client](../tutorials/07_llm_api/llm_client.md#protocol)) | two providers (Gemini and Claude), a pool of models, a circuit breaker in Redis ([step 7](../tutorials/07_llm_api/index.md)) |
| `NoteDrafts` + `parse_drafts`, `<text>` and "data, not instructions" ([chapter 19](19_llm.md#parse)) | `NewsAnalysis`, `<news>` tags ([the JSON schema](../tutorials/07_llm_api/json_schema.md), [injection](../tutorials/07_llm_api/prompt_injection.md)) | one retry if the answer did not pass the schema; the analysis is saved in the database and cached |
| `def` endpoints | `async def` endpoints | pages are collected in parallel through `aiohttp` |

```mermaid
flowchart LR
    subgraph notes["Notes"]
        direction TB
        nr["routers/notes.py"] --> ns["NoteStorage"] --> nt["NoteRow<br>SQLite"]
    end
    subgraph news["News"]
        direction TB
        hr["api.py"] --> hs["NewsRepository"] --> ht["NewsRow<br>SQLite / PostgreSQL"]
        sc["scraper.py<br>parser.py"] --> hr
    end
    notes -->|the same structure| news
    class nr,ns,nt,hr,hs,ht step;
    class sc warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

In yellow is what the notes did not have: the page collector and the parser. The rest are layers you know.

Dmytro finished the sheet with this architecture in February 2022. Next came the first step of the code.

## 24 February { #february-24 }

On 24 February 2022 the full-scale invasion began, and the plan stopped. The news became endless: dozens of channels, the same alarming headlines going round from different sources, fakes next to verified reports. Dmytro scrolled the feed for hours, refreshed it at night, read the same headline for the third time from another channel, and knew no more because of it. Doomscrolling was tearing him apart.

One night his mum called. Olena had read something terrible in a channel with no source at all and could not fall asleep. They spent a long time trying to find out where it came from, and never did.

After that conversation Dmytro understood: he does not need **more** news. An aggregator that drags even more headlines into one place will only make things worse. What is needed is a **filter**: less, without duplicates, from sources you trust, and at a time you choose yourself, not when your hand reaches for the phone.

??? question "Think: what on the architecture sheet stays, and what changes, when a 'collector' becomes a 'filter'?"
    The structure stays the same: a service over a database, endpoints, a cache, a bot as a client of the API. The table above is still correct.

    What changes is the purpose of each part. A unique `url` is no longer a bit of tidiness but the first layer of the filter: the same news item from five collecting runs will not arrive five times. The limit and the cache protect not only the server but also a person from the hundredth refresh. And it is not enough for the bot to be able to "show everything"; it has to be able to show **what matters most**, and only when asked.

The bot turns from a "handy aggregator" into a filter, a protection from the flood. It does not replace the official air raid alert apps: they take care of safety, and the bot only reduces the information noise.

```mermaid
flowchart TD
    subgraph flow["Flow"]
        direction LR
        src["a dozen sites<br>and RSS feeds"] --> raw["the same headlines<br>several times over"]
    end
    subgraph filter["Filter"]
        direction LR
        dup["the database drops<br>a duplicate url"] --> llm["LLM: topic,<br>tone, summary"]
    end
    subgraph digest["Digest"]
        direction LR
        sub["subscriptions<br>to your own words"] --> dg["the main things by topic<br>at a time that suits you"]
    end
    flow --> filter --> digest
    class src,raw error;
    class dup,llm warning;
    class sub step;
    class dg success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

What this changes in the plan, step by step:

| What the person needs | Part of the service | Where it is in the book |
|---|---|---|
| one news item from five collecting runs is one news item | `url` with `unique=True`, `INSERT ... ON CONFLICT DO NOTHING` | [step 3: the full CRUD](../tutorials/03_sqlalchemy_alembic/crud.md) |
| not refreshing the feed a hundred times in a row | a cache in Redis, a limit on collecting, background collecting | [step 4](../tutorials/04_middleware_redis/index.md) |
| sources you trust, not "everything there is" | your own list of sites and RSS feeds; an AI agent adds new sources, and tests check them | [step 6](../tutorials/06_ai_dev_tools/index.md) |
| you cannot read hundreds of night headlines | LLM: topic, tone, a short summary; the model makes mistakes, and tone is not importance | [step 7](../tutorials/07_llm_api/index.md) |
| news comes by itself, not through refreshing at night | a Telegram bot: `/subscribe` to your own words, `/digest` with the main things by topic | [step 9](../tutorials/09_telegram_bot/index.md) |

The last row is for Olena: she will subscribe to what is hers and read a short digest instead of a wall of panic. The other steps (tests, security, Docker, deployment and CI) are needed so that the filter does not break quietly and works every day for family and friends.

## How to read the news aggregator { #how-to-read }

1. **Start with [step 0](../tutorials/00_first_api/index.md)**: it has the story of Taras's broken bot, where News Hub begins. You already know the API basics of step 0 from the notes, so after the story you can go straight through the [self-check](../tutorials/00_first_api/readiness.md) and move on to **[step 1](../tutorials/01_fastapi_basics/index.md)**, FastAPI over the news. Compare with [chapter 7](07_project.md): `NewsStore` is your `NoteStorage`, `get_store` with `scope="lifespan"` is your `get_storage`. What is new is the parser and the page collector: "where the data comes from", which the notes did not have.
2. **[Step 2](../tutorials/02_typing_pydantic/index.md)**: the `NewsItem` model. Data from someone else's site is checked on the way in, and `/docs` knows the fields of a news item. In the notes the `Note` model did this; here nobody types the data by hand, so the trust boundary is right after the parser.
3. **[Step 3](../tutorials/03_sqlalchemy_alembic/index.md)**: the database. Compare with [chapters 9–11](09_engine.md): the same pair, "the engine once, a session per request", only with `async`/`await`.
4. **[Step 4](../tutorials/04_middleware_redis/index.md)**: middleware, cache and rate limit. Compare with [chapters 12–14](12_middleware.md): the same ideas, but everything is async, and clearing the cache and the limit live in middleware. Background collecting tasks are new.
5. **Steps 5–12**: tests with mocks, LLM, security, a Telegram bot, Docker, CI/CD. Compare the LLM part with [chapter 19](19_llm.md): the same interface and `FakeLLM`, but two providers, a pool of models and a circuit breaker. The rest is not in the notes at all.

??? question "Think: in the notes every storage method did the `COMMIT` (`session.commit()`), and in the news the `get_db` dependency does. What does that change?"
    When the `COMMIT` is in the dependency, **the whole request** is one transaction: if the endpoint called two repository methods and the second one failed, nothing is saved. In the notes each method saved by itself, and this did not show, because each endpoint made only one change.

    In the news this matters, and `scope="function"` guarantees that the `COMMIT` happens **before** the response: the client will not get `201` for a record that was not saved afterwards. For the details see [A session per request and COMMIT](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

## Check yourself { #check }

??? question "Which part of the news aggregator matches your `NoteStorage` from the `db_03_orm` step?"
    `NewsRepository` from step 3: a class over a database session through which the endpoints read and write news without knowing SQL.

??? question "Why does `async` appear in the news, when the notes did not have it?"
    Notes are written by a person, one at a time, so ordinary `def` is enough: FastAPI runs them in a thread pool. The server collects news by itself from many pages at once; while one page is loading, it can wait for others. `async`/`await` makes it possible to do this in one thread. For the details see [Part IV. Async and Concurrency](../04_async/README.md).

??? question "Why `url` with `unique=True`, when the notes had no such restriction?"
    The server collects the news again and again, and the same item will come a second time. A unique `url` at the **database** level guarantees that there will be no duplicate, even if two collecting runs go at the same time. Notes are written by a person, and two identical notes are normal.

## What's next { #next }

[Zero to Hero: the news aggregator](../tutorials/README.md) is the map of all the steps, and then [step 0](../tutorials/00_first_api/index.md): Taras's bot broke because of a site's new design, and that is where Dmytro's filter begins. The theory for everything you saw in the notes is in the [FastAPI Book: theory](../01_http_and_rest/README.md): HTTP, Pydantic, the FastAPI core, databases.

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files; [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics.
