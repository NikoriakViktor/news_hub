---
title: "FastAPI Example Project Explained: a Full Code Walkthrough"
description: "A finished FastAPI application explained as a whole: processes, the request path, tables and Redis keys, patterns, 617 tests and where to add new code."
---

# FastAPI Example Project Explained: a Full Code Walkthrough

**In short.** This section explains a finished application not step by step but as one system: 43 modules, 48 endpoints, 6 tables and 617 tests. Start with the system map, then follow the path of one request, and after that open what you need: data, patterns, tests or recipes for new code.

> The version taken apart here is [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd). [Step 13](../tutorials/13_streams/index.md) only adds streams to it.
> How we got there: [Zero to Hero](../tutorials/README.md), steps 0–12. Theory: parts I–X of the book.

> **What you will take away from this section.** You will see News Hub not as twelve separate steps but as one system:
> which processes are running, what happens to one request on its way from nginx to the database, what sits in the tables
> and in Redis, what the decisions we made along the way are called, and what each of the 617 tests checks. And most
> important, you will know where to add new code so that you break nothing.

## Why this section exists { #why }

Imagine you have gone through all twelve steps. You remember **how** each decision appeared: in step 4 we added a cache,
because the feed was read more often than it was written; in step 8 we locked writing behind a token, because anyone could
wipe the database; in step 9 the bot became a client of the API. This is history, and it explains well **why** the code is
the way it is.

Now a task arrives: "Subscribers complain that notifications come late. Look into it." History does not help much here.
You need something else: where exactly the mailing lives, who starts it, in which process, after which transaction,
through which Redis key it goes. In other words, you need a **map**.

??? question "Think: you have just moved to a new city and you know the way from home to work. Is that enough to find a pharmacy when you need one urgently?"
    No. You know **one route**, a sequence of turns that you have walked many times. But the pharmacy may be two blocks
    to the side, and the route says nothing about it. To find it you need a **map**: all the streets at once, without the
    order in which you discovered them.

    It is the same with code. The steps of the book are a route: change after change, in the order they appeared. The Deep
    Dive is a map: the same final version, but laid out so that you can find any place without walking the whole road again.

The Deep Dive is the same final version, but taken apart **as a whole**:

| Zero to Hero (route) | Deep Dive (map) |
|---|---|
| "what changed in step N" | "how it works now" |
| ordered by when things appeared | ordered from processes down to a line of code |
| one module at a time | all modules together: who calls whom |
| `git diff` between steps | `file:line` in the final code |

Who it is for: you have gone through the steps and want to see the whole system, or you came straight to the finished app
and want to extend it. We do not repeat the theory here. Instead we link to the steps and parts of the book where it is
explained in full.

## What is in News Hub now { #inventory }

Before reading the map, it helps to know its scale. The first rule of the Deep Dive: **numbers come from the code, not from
memory**. Every number below was produced by a command that you can repeat.

??? question "Think: why be so strict? Why not just write "about 40 modules" and "a few hundred tests"?"
    Because the app grows and the text does not. The previous version of this section counted 26 modules and 372 tests.
    Since then step 9 has grown (the bot became a client of the API; events, a Mini App, analytics and a scheduled
    collector appeared), and there are now 43 modules and 617 tests. A number "from memory" goes out of date silently, and
    the reader starts to doubt the whole text.

    A number with its command next to it can be checked in a second. If the command gives something else, the text is out
    of date, and you see it at once.

| What | How many | Where the number comes from |
|---|---|---|
| Python modules in `news_hub/` | 43: 32 in the package root and 11 in `bot/` | `mypy --strict news_hub` → `Success: no issues found in 43 source files` |
| HTTP endpoints | 48 + the WebSocket `/ws/news`; 47 in OpenAPI (`GET /` only redirects to `/app`) | `app.routes` |
| who has access | 21 without a token, 13 admin only, 8 bot only, 6 for a "reader" (the admin, the bot on behalf of a person, or a person from the Mini App) | the dependencies `require_admin`, `require_bot`, `require_reader`; the `PUBLIC` list in `tests/integration/test_admin_api.py` |
| tables / migrations | 6 (`news`, `sources`, `subscriptions`, `chat_settings`, `topics`, `analytics_days`) / 10 (`0001`…`0010`) | `alembic history` |
| Compose services | 5 + 2 in profiles (`bot` is in the `polling` profile, `twin`) | `docker-compose.yml` |
| tests | 617: 609 by default (321 unit + 288 integration) + 6 `docker` + 2 `llm` | `pytest --collect-only -m ""`; `pytest -q` → `609 passed, 8 deselected` |
| CI jobs | 7 (`tests` is a matrix of two Python versions) | `.github/workflows/news_hub.yml` |

## The system map { #map }

Let's start from the highest point: who talks to whom. No code, only roles.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    U["client<br>curl · Swagger · Mini App"] --> NG["nginx<br>:80"]
    TG["Telegram<br>webhook"] --> NG
    NG --> API["api<br>FastAPI · uvicorn"]
    API --> PG[("PostgreSQL<br>6 tables")]
    API --> RD[("Redis<br>cache · limits · jobs · FSM")]
    API --> SRC["news sites<br>rbc.ua · RSS"]
    API --> LLM["LLM<br>Gemini · Claude"]
    API --> TG2["Telegram Bot API<br>replies and mailing"]
    MIG["migrate<br>alembic upgrade head"] --> PG

    class U,TG,TG2,SRC step
    class NG,API decision
    class PG,RD success
    class LLM,MIG warning
```

Read the arrows as sentences: "the client goes to nginx", "nginx passes the request to the API", "the API writes to
PostgreSQL". Notice that almost all arrows start from one box, `api`. This is no accident: it is the main architectural
decision of the final version.

??? question "Think: where is the Telegram bot on this map? It has no box of its own."
    The bot lives **inside** `api` (in webhook mode) or as a separate process without a database (in polling mode). In
    both cases it is a **client of the HTTP API**: each of its buttons is a request to the same endpoints that Swagger and
    the Mini App use. The bot has no database, no SQL and no rules of its own.

    That is why it is not shown separately on the map: from the point of view of data, the bot is one more "client", like
    `curl`. How exactly the bot calls the API without leaving the process is shown on the page
    [Project Architecture](architecture.md#bot-client).

Where each arrow comes from, and which processes these really are, is on the page [FastAPI Architecture Diagram: Processes, Layers, Modules](architecture.md).

## Pages of this section { #pages }

| Page | What question it answers |
|---|---|
| [FastAPI Architecture Diagram: Processes, Layers, Modules](architecture.md) | which processes are running, what lives inside `api` (background tasks, the bot, the schedule, the WebSocket), which layers the code has and who imports whom (a graph taken from the code), the **module map** and environment variables |
| [FastAPI Request Lifecycle: from nginx to COMMIT and Back](request_lifecycle.md) | what happens to one request from nginx to the response: middleware, rate limit, `Depends`, session, cache, SQL, background tasks, error codes, with a log of a run |
| [PostgreSQL and Redis Together: What to Store Where](data_model.md) | tables and columns, migrations `0001`–`0010`, indexes, SQLite versus PostgreSQL, all Redis keys with their TTL, what happens when Redis goes down |
| [FastAPI Design Patterns: Examples from a Real Project](patterns.md) | Repository, Unit of Work, DI, Strategy, Adapter, Decorator, Circuit breaker, Cache-aside, Fail-fast, Pub/Sub…: where each one is in the code, why, and since which step |
| [FastAPI Test Suite Example: What 617 Tests Really Check](test_map.md) | which tests exist, what is real in them and what is replaced, what each file catches, **CI**: which jobs run what |
| [How to Add an Endpoint, Migration or Bot Button in FastAPI](extending.md) | a new news source, an endpoint, a bot action, a migration, an environment variable: which files and tests to touch |

Read from top to bottom: each page builds on the previous one. If you came with a specific task ("add an endpoint"), go
straight to [How to Add an Endpoint, Migration or Bot Button in FastAPI](extending.md): its links lead back to the places you need.

## Run the final version locally { #run }

It is best to read the map while the app is running next to you and you can check every statement. Without Docker,
PostgreSQL, Redis or an LLM key:

```bash
cd steps/12_ci_cd
pip install -r requirements-dev.txt
python -m news_hub.security                # password → the lines ADMIN_PASSWORD_HASH='…' and JWT_SECRET='…'
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'
export REDIS_URL=fakeredis:// LLM_PROVIDER=fake
alembic upgrade head                       # the file news_hub.db, migrations 0001 → 0010
fastapi dev                                # http://127.0.0.1:8000/docs
```

`fastapi dev` takes the app from `pyproject.toml` (`[tool.fastapi] entrypoint = "news_hub.api:app"`). Locally `/docs`
exists, because `DOCS_ENABLED` is `true` by default; in Compose it is `false`, and `/docs`, `/redoc`, `/openapi.json`
answer `404`. A run with `DOCS_ENABLED=false`:

```text
12:40:26 INFO news_hub: 8a9e317a GET /docs → 404 0.6 ms
12:40:26 INFO news_hub: c79a6e81 GET /redoc → 404 0.4 ms
12:40:26 INFO news_hub: 53b7c44e GET /openapi.json → 404 0.4 ms
```

Why it is this way: [Project Architecture → configuration](architecture.md#config).

??? question "Think: what happens if you skip the line with `ADMIN_PASSWORD_HASH` and `JWT_SECRET`? Will the app fail to start?"
    It starts, and reading works. But everything that needs a token (writing, the bot, actions with the model) honestly
    answers `503`. A run without these two variables:

    ```text
    12:40:22 INFO news_hub: eccb3e8e GET /health/ready → 200 18.5 ms
    12:40:22 INFO news_hub: 3a3c49f3 POST /api/scrape → 503 4.3 ms
    12:40:22 INFO news_hub: 06969e70 GET /api/subscriptions/1 → 503 3.0 ms
    12:40:22 INFO news_hub: b8d322d1 POST /api/news/1/explain → 503 4.1 ms
    ```

    ```json
    {"detail":"адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH"}
    ```

    The message says: admin access is not configured, set `JWT_SECRET` and `ADMIN_PASSWORD_HASH`. This is on purpose:
    "not configured" is a normal state (a part is switched off), while "configured badly" is an error at startup. Both
    strategies are explained in [Patterns in the Code → Fail-fast](patterns.md#fail-fast).

The logs on the pages of this section were recorded by the script
[`examples/deep_dive/trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py):
an SQLite file, `LLM_PROVIDER=fake`, `WEB_SEARCH=off`, but a real Redis (`redis:7-alpine` in a container), to show keys
and TTLs. With `fakeredis://` the app answers in the same way, only the keys live in the memory of the process.

The whole system in Compose is [step 11](../tutorials/11_compose_deploy/index.md), and the same path in CI is
[step 12](../tutorials/12_ci_cd/index.md).

## Reference { #reference }

| What | Where |
|---|---|
| final code | `steps/12_ci_cd` |
| everything in one run | `python ../../examples/deep_dive/trace_run.py` from `steps/12_ci_cd` (needs Redis on `127.0.0.1:6391`) |
| import graph | `python examples/deep_dive/imports.py steps/12_ci_cd` |
| which tests import a module | `python examples/deep_dive/test_imports.py steps/12_ci_cd` |
| Redis is unavailable | `python ../../examples/deep_dive/redis_down.py` from `steps/12_ci_cd` |
| checks before a commit | `pytest -m unit`, `pytest`, `mypy --strict news_hub`; Compose: `scripts/smoke.sh` |

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files.
