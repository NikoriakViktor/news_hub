---
title: "FastAPI Architecture Diagram: Processes, Layers, Modules"
description: "FastAPI application architecture on a finished example: Docker Compose services, what lives in the API process, code layers, imports and configuration."
---

# FastAPI Architecture Diagram: Processes, Layers, Modules

**In short.** Read a project from the top: first which processes run, then what lives in each of them, and only then the modules. The code here is divided into layers: input, scenarios, data checks, data and infrastructure. A higher layer calls a lower one, never the other way round, and a search through the imports can check this.

> News Hub Deep Dive · page 1 of 6. Code: [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd) —
> [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml),
> [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py),
> [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/bot/client.py),
> [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md) of step 12.
> Theory: [Compose](../10_docker_and_ci/compose.md), [Dependencies and lifespan](../03_fastapi_core/dependencies_lifecycle.md),
> [Telegram bots](../09_integrations/telegram_bots.md).

> **What you will take away from this page.** You will know which processes run in the final version and how they are
> connected; what exactly runs inside the `api` process besides the endpoints; why the bot has no database of its own; how
> the code is split into layers and how to check this with an import graph; what each of the 43 modules is responsible
> for; and what the app does when an environment variable is missing or set badly.

## The task { #task }

Dmytro asks Taras, who until now has written only the client, for help: "Find out why after the deploy the bot answers,
but subscribers get no notifications." Taras opens `steps/12_ci_cd` and sees 43 Python files, a `docker-compose.yml` with
seven services and an `api.py` two thousand lines long. Where to start?

??? question "Think: which file would you start with if you were Taras: `notify.py` (the "notifications" are there) or something else?"
    You can start with `notify.py`, but you will soon get stuck: it says **how** to send a message, but not **who** calls
    this function and **when**, in which process and with what configuration. A bug that appears "after the deploy"
    almost always sits exactly there: in a process that did not start, in a variable that is missing, in the startup
    order.

    So it is better to start from the top: which processes exist → what lives in each → how the code is split → what the
    configuration switches on. This page goes in exactly this order. (The answer for Taras is at the end of the section
    [What lives inside `api`](#inside-api).)

So there are three questions, and we check every answer with the code, not from memory:

1. **Which processes are running** and how they are connected (Compose, networks, ports, startup order).
2. **How the code is split**: layers, modules, who imports whom.
3. **What the configuration switches on**: which environment variables exist, and what happens without them or with a bad
   value.

## Processes and services { #services }

Imagine a restaurant. A guest does not walk into the kitchen: they talk to the waiter at the entrance. The waiter passes
the order to the cooks, and the cooks take food from the fridge and the pantry. Early in the morning the storekeeper
accepts the delivery once and goes home. Everyone has their own role and their own door.

| Restaurant | News Hub |
|---|---|
| the waiter at the entrance, the only door for guests | `nginx`: the only service with a port open to the outside |
| the kitchen, where everything is cooked | `api`: the whole HTTP API, background tasks, the bot (webhook), the schedule |
| the fridge and the pantry | `postgres` (long-term) and `redis` (fast, with an expiry date, the TTL) |
| the storekeeper who comes once in the morning | `migrate`: applies the migrations and exits |
| a courier who works separately but takes dishes from the kitchen | `bot` (the `polling` profile): calls `api` over HTTP |

`docker compose up -d --build --wait` ([step 11](../tutorials/11_compose_deploy/index.md)) starts five services; two more
start only with a profile:

| Service | Image / command | What it does | Networks | Ports to the outside |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | the database; data is in the `pgdata` volume | `backend` | none |
| `redis` | `redis:7-alpine` | cache, limit counters, job status, breaker, the bot's FSM states, the live update channel | `backend` | none |
| `migrate` | `news_hub:12`, `alembic upgrade head` | applies the migrations once and exits | `backend` | none |
| `api` | `news_hub:12`, the image's CMD (`uvicorn news_hub.api:app`) | HTTP API, background tasks, the bot in webhook mode, the schedule, the WebSocket | `backend`, `edge` | none |
| `nginx` | `nginx:1.27-alpine` + `nginx/nginx.conf` | the only entrance from outside; overwrites `X-Forwarded-For`; `server_tokens off` | `edge` (address `${NGINX_IP:-172.28.0.10}`) | `${HTTP_PORT:-80}:80` |
| `bot` (profile `polling`) | `news_hub:12`, `python -m news_hub.bot` | the bot in polling mode, a separate process, a **client** of `api` (`API_URL: http://api:8000`) | `backend` | none |
| `twin` (profile `twin`) | `news_hub:12`, `python -m tests.telegram_twin` | a twin of the Telegram Bot API for local checks | `backend`, `edge` | `127.0.0.1:8081` |

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    OUT["internet<br>client · Telegram"] -->|":80"| NG
    subgraph EDGE["edge network · by default 172.28.0.0/24"]
        NG["nginx<br>by default 172.28.0.10"]
    end
    subgraph BACK["backend network"]
        API["api<br>:8000"]
        PG[("postgres<br>:5432")]
        RD[("redis<br>:6379")]
        MIG["migrate<br>once"]
        BOT["bot<br>polling profile"]
    end
    NG -->|"api:8000"| API
    API --> PG
    API --> RD
    MIG --> PG
    BOT -->|"HTTP API_URL"| API
    BOT -->|"limit · FSM"| RD

    class OUT,BOT step
    class NG,API decision
    class PG,RD success
    class MIG warning
```

Two things on this diagram are worth noticing.

First: `api` is the only service in two networks. nginx sees only it, and the database and Redis do not see nginx. The
database and Redis have no ports open to the outside at all, and the last line of `scripts/smoke.sh` checks this
(`check "база й Redis без портів назовні"`, that is, "database and Redis without ports to the outside"). For development
`docker-compose.dev.yml` opens them, and only on `127.0.0.1`.

Second: there is **no** arrow from `bot` to `postgres`.

??? question "Think: the bot shows news, subscriptions and chat settings, and all of this is in the database. How does it manage without a connection to PostgreSQL?"
    It asks `api` for the data. The `bot` service has `API_URL: http://api:8000`, and every button is an HTTP request:
    `GET /api/news`, `POST /api/subscriptions/{chat_id}` and so on. The bot needs Redis only for two things that concern
    the bot itself: the limit on messages from a person (`rate:bot:tg<id>`) and the state of an unfinished FSM form
    ("write a word to subscribe to" → we wait for the next message).

    This is a decision from step 9 ([bot structure](../tutorials/09_telegram_bot/bot_structure.md#bot-api)): one source
    of rules. If the bot wrote to the database itself, every rule (the subscription limit, the word check, who is an
    admin) would have to be kept in two places, and sooner or later they would drift apart. How exactly the bot calls the
    API is [below](#bot-client).

The startup order is set by `depends_on` with conditions, and it means not "start this first" but "first wait for a
state":

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    PG["postgres<br>pg_isready"] -->|"service_healthy"| MIG["migrate<br>alembic upgrade head"]
    MIG -->|"service_completed_successfully"| API["api<br>GET /health/ready"]
    RD["redis<br>redis-cli ping"] -->|"service_healthy"| API
    API -->|"service_healthy"| NG["nginx<br>GET /nginx-health"]
    API -->|"service_healthy"| BOT["bot<br>polling profile"]
    RD -->|"service_healthy"| BOT

    class PG,RD,MIG step
    class API decision
    class NG,BOT success
```

??? question "Think: why does `bot` wait for `api: service_healthy` and not for `migrate` or `postgres`?"
    Because the bot knows nothing about the database: it only needs a working API. And `api` becomes "healthy" when
    `/health/ready` sees both the database and Redis, which means the migrations are already applied, because `api` itself
    waited for `migrate: service_completed_successfully`. The chain gives the same guarantee, and the bot does not need
    to know about services it does not talk to.

| Health check | Where | What it asks | Why exactly this way |
|---|---|---|---|
| the image's `HEALTHCHECK` | `Dockerfile` | `GET /health`: the process is alive | does not touch the database: if PostgreSQL goes down, the container does not become "unhealthy" ([step 10](../tutorials/10_docker/health_shutdown.md)) |
| `healthcheck` of the `api` service | `docker-compose.yml` | `GET /health/ready`: the database and Redis answer | nginx and the bot start when the API can really answer ([step 11](../tutorials/11_compose_deploy/startup_order.md)) |
| `migrate`, `bot`, `twin` | `docker-compose.yml` | `healthcheck: disable: true` | they do not listen on port 8000, so the image's HEALTHCHECK would always be "unhealthy" |

## What lives inside the `api` process { #inside-api }

There is no separate worker process. Everything that runs "in the background" runs in the same uvicorn process, in the
same event loop as the endpoints. These are five different kinds of work, and each has its own "alarm clock":

| What | Where in the code | When it runs |
|---|---|---|
| HTTP and WebSocket endpoints | `news_hub/api.py` | on every request |
| background collection and analysis | `jobs.py`: `run_scrape_job`, `run_analyze_job` through `BackgroundTasks` | **after** the response to the client |
| what to do with new news | `NewsFanout` (`api.py:364`): events → Redis channel → word subscribers → topic subscribers | after the collection's COMMIT: as a background task of the request, from background collection or from the collector |
| the bot (webhook mode) | `POST /api/telegram/webhook` → `dispatcher.feed_update` through `BackgroundTasks` (`api.py:1464`) | after answering Telegram `{"ok": true}` |
| registering the bot in Telegram | `register_bot` (`api.py:185`): `asyncio.create_task` | in the background from startup, with retries after 1, 2, 5, 10, 30 s |
| the listener of the live update channel | `live.listen` (`live.py:96`): `asyncio.create_task` in `lifespan` | the whole time the process runs |
| the schedule loop | `run_schedule` (`collector.py:294`): `Collector` (if `SCRAPE_INTERVAL_MINUTES`) and `MorningDigest` (if there is a bot) | every minute (`TICK = 60`); the task itself decides whether it is time |

A consequence worth knowing: a task from `BackgroundTasks` lives only in the memory of the process. If the `api` container
restarts in the middle of a collection, the status `job:<id>` in Redis stays `running`: there is no code that picks up
unfinished tasks; the key disappears by itself after a day (`JOB_TTL`, `jobs.py:32`). For a learning aggregator this is
deliberately simpler than a task queue; when there are many tasks or they become long, this is the first place for a
separate worker ([task queues](../06_middleware_cache_jobs/background_jobs.md#queue)).

`lifespan` (`api.py:131`) assembles everything needed for the whole life of the process and puts it in `app.state`:

```mermaid
sequenceDiagram
    participant U as uvicorn
    participant L as lifespan
    participant S as app.state
    participant T as Telegram
    U->>L: startup
    L->>L: setup_logging()
    L->>S: admin, webhook_secret
    L->>S: redis = make_redis(), llm = make_llm()
    L->>S: live (WebSocket clients), live_origins, webapp_url, web_fetch
    L->>L: create_task(live.listen) — listen to news:live
    L->>S: start_bot: bot, dispatcher, bot_client (only with BOT_TOKEN)
    L-->>T: bot_setup = create_task(register_bot) — we do not wait
    L->>L: create_task(run_schedule) — if there are tasks
    L-->>U: yield — we accept requests
    U->>L: shutdown (SIGTERM)
    L->>L: cancel: schedule, listener and bot_setup.cancel()
    L->>L: bot_client.aclose(), bot.session.close()
    L->>L: llm.aclose(), redis.aclose(), engine.dispose()
```

The bot's webhook is **not** removed on shutdown (the comment at `api.py:154`): during a restart the new process may
already have set it. The database engine is not in `app.state`: it is a variable of the `db.py` module, like
`SessionFactory`.

??? question "Think: in step 1 the news storage became a lifespan dependency, `Depends(get_store, scope="lifespan")`. So why do Redis, the LLM client and the bot sit in `app.state` in the final version, and not in dependencies like that?"
    Because FastAPI resolves `Depends` only when it **handles an endpoint**. But Redis is also needed by things that are
    not endpoints:

    - the middleware `rate_limit` and `invalidate_cache` (`get_redis(request)` takes `request.app.state.redis`):
      middleware runs before routing, there is no `Depends` there;
    - the listener `live.listen` and the schedule loop: `lifespan` itself starts them with `asyncio.create_task`, outside
      any request;
    - background tasks after the response (`run_scrape_job`, `NewsFanout`) get Redis as a parameter.

    A resource shared by endpoints, middleware and background tasks has one place to live: `app.state`, created once in
    `lifespan`. Endpoints get it through a thin dependency (`RedisDep = Annotated[Redis, Depends(get_redis)]`), so tests
    can still replace it. The storage of step 2 was needed only by endpoints, so a lifespan dependency is simpler there.
    Both ways: [Dependencies and lifespan](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps), and in tests
    [resources in `app.state`](../07_testing/testing_fastapi.md#app-state-resources).

And now the answer for Taras. The mailing is done by `NewsFanout`, and it exists **only in the `api` process**, both in
webhook mode and in polling mode. A polling bot is a separate client without mailing. So "the bot answers, but there are
no notifications" most often means that `BOT_TOKEN` is set for the `bot` service but not for the `api` service, and
`notifier_for` (`api.py:357`) returns `None`, because `app.state.bot` in `api` is empty. The comment in
`bot/__main__.py` warns exactly about this: notifications to subscribers, scheduled collection and the morning digest are
done by the API, so they need `BOT_TOKEN` in the API's environment too.

### The bot is a client of the API { #bot-client }

The bot has no SQL and no logic of its own: every button is a request to the same FastAPI that Swagger, Postman and the
Mini App use (`bot/client.py`). The modes differ only in **how** the request reaches the API:

| Mode | Where the bot lives | How the request gets there | `transport` in `NewsHubClient` |
|---|---|---|---|
| webhook (`TELEGRAM_WEBHOOK_URL`) | in the `api` process (`start_bot`, `api.py:162`) | `httpx.ASGITransport(app)`: into the same application, through all middleware, **without a network** | `ASGITransport` |
| polling (`python -m news_hub.bot`) | a separate process (the `bot` service) | real HTTP to `API_URL` | the ordinary one |
| tests | in the test process | `ASGITransport` over the test database (the `telegram` fixture) | `ASGITransport` |

??? question "Think: a bot in webhook mode already lives in the API process. Why does it need an HTTP client to call itself? Why not call `NewsRepository` directly?"
    Because then the bot would bypass everything that stands **between** the client and the data: the token check, the
    limits, body validation, the cache, cache invalidation after a write, the security headers. Every rule would have to
    be repeated in the bot, and a repeated rule sooner or later drifts away from the original.

    `ASGITransport` passes the request to the application as an ASGI call: without a socket, without nginx and without a
    "request to itself" over the network. But for FastAPI it is an ordinary request: middleware, `Depends`,
    `require_bot`, everything works. The price is a few tenths of a millisecond for turning JSON there and back. The bot
    does not get noticeably slower from this, and the rules live in one place.

Who is the bot for the API? It does not know the admin's password. It signs short JWTs itself with the `JWT_SECRET` key
(`TokenSigner`, `security.py:183`, a token lives 10 minutes):

| Token role | For whom | What it opens | How the API counts the limit |
|---|---|---|---|
| `bot` | any person in the bot; their id is in the `X-Bot-User` header | the bot's service endpoints (`require_bot`: subscriptions, topics, chat settings) and actions with the model (`require_reader`) | per person: `rate_client` (`middleware.py`) takes `tg<X-Bot-User>`, but **only** with a verified token of role `bot` |
| `admin` | only people from `BOT_ADMIN_IDS` | the same as the admin in Swagger: collection, sources | per person |

A run ([`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py)): an
**admin** token on a bot service endpoint gets `403`, and the same `NewsHubClient` that the bot uses gets `201` and `200`
(the message `лише для Telegram-бота` means "only for the Telegram bot", `бот` means "bot"):

```text
t25    GET    /api/subscriptions/1001                  → 403
       {"detail":"лише для Telegram-бота"}
t26    бот: subscribe(1001, 'бюджет') → id=1 keyword='бюджет' created=True
t27    бот: subscriptions(1001) → [Subscription(id=1, keyword='бюджет')]
```

```text
12:35:44 INFO news_hub: t25 GET /api/subscriptions/1001 → 403 3.1 ms
12:35:44 INFO news_hub: 3a2149a2 POST /api/subscriptions/1001 → 201 30.6 ms
12:35:44 INFO news_hub: f0534276 GET /api/subscriptions/1001 → 200 2.9 ms
```

The bot's requests went through the same `request_context` as `curl`'s requests: a log line, `X-Request-ID`, the time.
The state of the bot's unfinished forms (FSM: "write a word" → we wait for the answer) is in Redis (`RedisStorage`,
`bot/factory.py:54`, `FSM_TTL = 3600`): it survives a restart and is the same for all processes. Details:
[step 9, bot structure](../tutorials/09_telegram_bot/bot_structure.md#client) and
[polling and webhook](../tutorials/09_telegram_bot/polling_webhook.md).

## Code layers { #layers }

Let's go back to the restaurant. The cook does not come out to the guests, the waiter does not stand at the stove, the
storekeeper does not know the menu. Everyone knows **their own** part, and that is exactly why you can replace one of
them without retraining the rest.

The code is split in the same way: by **what a module knows**. A higher layer calls a lower one, never the other way
around:

| Layer | Modules | Knows | Does not know |
|---|---|---|---|
| **Entry**: HTTP, WebSocket, Telegram | `api.py`, `middleware.py`, `security.py` (dependencies), `live.py` (`serve`), `bot/*` | the request, headers, statuses, `Depends`, a Telegram update | SQL, how the LLM providers work; the bot does not know the database at all |
| **Use cases**: what the app does | `api.collect`, `analysis.analyze_news`, `jobs.run_*`, `collector.Collector`, `notify.Notifier` / `MorningDigest`, `events.EventGrouper`, `topics.TopicNotifier`, `assist.*`, `describe.py`, `digest.build_digest`, `analytics.py` | the order of steps: collect → check → save → group into events → notify | HTTP (none of them imports FastAPI; the exception is `api.collect`, which lives next to the endpoints in `api.py`) |
| **Trust boundary**: data checks | `models.py` (`NewsItem`, `validate_news`), `analysis.NewsAnalysis`, the models of model answers in `assist.py`, the request models in `api.py`, `webhooks.verify_signature`, `webapp_auth.verify_init_data`, `safe_fetch.check_url` | the rules: domains, lengths, scheme, signature | where the data came from |
| **Data and state** | `repository.py`, `cache.NewsCache`, `analysis.AnalysisCache`, `jobs.JobStore`, `llm.CircuitBreaker`, `middleware.RateLimiter`, `security.LoginGuard`, `webhooks.claim_delivery` | SQL, Redis keys | who called them and why |
| **Infrastructure and sources** | `db.py`, `tables.py`, `parser.py`, `rss.py`, `scraper.py`, `snapshot.py`, `lead.py`, `sites.py`, `search.py`, `websearch.py`, `safe_fetch.safe_fetch`, `llm.GeminiClient` / `AnthropicClient` / `FakeLLM` | drivers, SDKs, HTML, RSS | business rules |

You can check the split with one `grep`: who imports the frameworks.

| Library | Modules that import it |
|---|---|
| `fastapi` | `api.py`, `cache.py` (only `Request` in `get_redis`), `middleware.py`, `security.py` |
| `starlette` | `live.py` (`WebSocket`), `middleware.py` (pure ASGI) |
| `aiogram` | `api.py`, `notify.py`, `topics.py`, `bot/factory.py`, `bot/handlers.py`, `bot/keyboards.py`, `bot/middlewares.py`, `bot/views.py` |
| `sqlalchemy` | `analytics.py`, `api.py`, `collector.py`, `db.py`, `events.py`, `jobs.py`, `notify.py`, `repository.py`, `tables.py`, `topics.py`: **not one** file from `bot/` |
| `aiohttp` | `llm.py`, `safe_fetch.py`, `scraper.py` |
| `httpx` | `api.py` (`ASGITransport` for the bot), `bot/client.py`, `llm.py` |

??? question "Think: `notify.py` and `topics.py` import `aiogram` but lie outside `bot/`. Does this break the layers?"
    No, and the reason is interesting. The mailing sends messages to Telegram (`bot.send_message`), so it cannot do
    without `aiogram`. But it is called **not by the bot** but by the collection in the `api` process, after every COMMIT
    of new news. If the mailing lay in `bot/`, the bot package would have to know the database (whom to send to is SQL).
    This way the boundary is clean: `bot/` is only a client of the API without a database, and the mailing is a use case
    of the API that uses `aiogram` as a "postman".

`analysis.py`, `jobs.py`, `models.py`, `repository.py`, `collector.py` do not know FastAPI, so the same `analyze_news` and
`NewsRepository` are called by an endpoint, by a background task and by the scheduled collector. Layers are an agreement:
the project has no test that would forbid, say, `import fastapi` in `repository.py` (the Django book has one,
`tests_architecture.py`). You can borrow the idea: see [How to Add New Code](extending.md#architecture-test).

## Who imports whom { #imports }

The table of layers is how it was **meant**. The import graph is how it **is**. It was taken from the code, not drawn from
memory: the script [`examples/deep_dive/imports.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/imports.py)
parses every file of `news_hub/` with the `ast` module (without importing it, so without side effects) and collects the
internal imports (`from .x import …`, `from . import x`, `from news_hub.x import …`).

```python title="examples/deep_dive/imports.py (main part)"
def internal(p: Path) -> list[str]:
    me = modname(p)
    pkg = me if p.name == "__init__.py" else me.rsplit(".", 1)[0]
    out = set()
    for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:                                         # from .x / from ..x / from . import x
                base = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                if node.module:
                    out.add(".".join(base + [node.module]))
                else:
                    out.update(".".join(base + [alias.name]) for alias in node.names)
            elif node.module and node.module.startswith("news_hub"):
                out.add(node.module)
    return sorted(o for o in out if o.startswith("news_hub") and o != me)
```

```text
$ python examples/deep_dive/imports.py steps/12_ci_cd
news_hub ->
news_hub.analysis -> llm
news_hub.analytics -> sites, tables
news_hub.api -> analysis, analytics, assist, bot.client, bot.factory, bot.formatting, bot.settings, cache, collector, db, digest, events, jobs, lead, live, llm, middleware, models, notify, repository, rss, safe_fetch, scraper, search, security, sites, snapshot, tables, topics, webapp_auth, webhooks, websearch
news_hub.assist -> analysis, llm, sites, tables, websearch
news_hub.bot ->
news_hub.bot.__main__ -> bot.client, bot.factory, bot.settings, cache, security
news_hub.bot.client -> digest, middleware, security
news_hub.bot.factory -> bot.client, bot.handlers, bot.middlewares
news_hub.bot.formatting -> lead
news_hub.bot.handlers -> bot.client, bot.formatting, bot.keyboards, bot.parsing, bot.views, sites
news_hub.bot.keyboards ->
news_hub.bot.middlewares -> bot.client, middleware
news_hub.bot.parsing ->
news_hub.bot.settings -> bot.client
news_hub.bot.views -> bot.client, bot.formatting, bot.keyboards, digest, sites
news_hub.cache ->
news_hub.collector -> analysis, analytics, assist, cache, describe, events, lead, llm, middleware, models, parser, repository, rss, safe_fetch, scraper, sites, tables
news_hub.db ->
news_hub.describe -> assist, lead, llm, search
news_hub.digest -> repository
news_hub.events -> llm, repository, sites, tables
news_hub.jobs -> analysis, cache, llm, models, repository, scraper
news_hub.lead -> safe_fetch, search
news_hub.live -> repository
news_hub.llm ->
news_hub.middleware -> cache, security
news_hub.models -> lead, parser, sites
news_hub.notify -> bot.formatting, bot.views, digest, events, llm, repository
news_hub.parser ->
news_hub.repository -> analysis, db, models, search, sites, tables
news_hub.rss -> parser
news_hub.safe_fetch ->
news_hub.scraper -> parser
news_hub.search -> llm
news_hub.security ->
news_hub.sites ->
news_hub.snapshot -> parser
news_hub.tables -> db
news_hub.topics -> assist, bot.formatting, events, llm, repository, tables
news_hub.webapp_auth ->
news_hub.webhooks ->
news_hub.websearch -> lead, safe_fetch, search
```

`api.py` imports 32 of the 42 other modules of the package: it is the place where everything is assembled, so it is not in
the graph below (otherwise every node would have an arrow from it). The full graph with `collector.py` (17 imports) is
also unreadable, so below there is only the bot package and what it relies on. The arrow `A → B` means "A imports B":

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    BMAIN["bot.__main__<br>polling"] --> BFAC["bot.factory"]
    BMAIN --> BCLI["bot.client<br>NewsHubClient"]
    BMAIN --> BSET["bot.settings"]
    BMAIN --> CACHE["cache"]
    BMAIN --> SEC["security"]
    BFAC --> BHAND["bot.handlers"]
    BFAC --> BMW["bot.middlewares"]
    BFAC --> BCLI
    BHAND --> BCLI
    BHAND --> BVIEW["bot.views"]
    BHAND --> BKB["bot.keyboards"]
    BHAND --> BPAR["bot.parsing"]
    BHAND --> BFMT["bot.formatting"]
    BHAND --> SITES["sites"]
    BVIEW --> BCLI
    BVIEW --> BKB
    BVIEW --> BFMT
    BVIEW --> DIG["digest"]
    BVIEW --> SITES
    BMW --> BCLI
    BMW --> MW["middleware<br>RateLimiter"]
    BSET --> BCLI
    BCLI --> DIG
    BCLI --> MW
    BCLI --> SEC
    BFMT --> LEAD["lead"]
    DIG --> REPO["repository"]

    class BMAIN,BFAC,BHAND,BMW,BVIEW,BKB,BPAR,BSET decision
    class BCLI success
    class MW,SEC,CACHE,SITES,BFMT,LEAD step
    class DIG,REPO warning
```

What the graph shows (and what is easy to miss when you read the files one by one):

| Observation | Why it matters |
|---|---|
| There are no cycles; nobody imports `api.py` | a change in `api.py` cannot break the imports of other modules; tests import `app` from there |
| 13 modules have no internal imports: `parser`, `db`, `cache`, `llm`, `safe_fetch`, `security`, `sites`, `webhooks`, `webapp_auth`, `bot.keyboards`, `bot.parsing` (and the empty `news_hub`, `bot`) | these are the "leaves": they are tested in isolation (`tests/unit/`), without a database or Redis |
| there are no arrows from `bot.*` to `db`, `tables`, `api`; to `repository` only through `digest` | the bot is a client of the API. `digest.py` imports `NewsRepository` for `build_digest`, which only the API calls; the bot takes only the response model `Digest` from `digest.py` to parse the JSON of `GET /api/digest`, and runs no SQL ([How to Add New Code → the layer test](extending.md#architecture-test) checks exactly this) |
| `bot.client → middleware`, `bot.middlewares → middleware` | the client takes the header name `X-Bot-User` from the same place where `rate_client` reads it; the bot's message limit is the same `RateLimiter` as the HTTP rate limit: one algorithm, two entrances |
| `notify → bot.formatting, bot.views`; `topics → bot.formatting` | the API calls the mailing after a collection, but builds the HTML for Telegram with the same `esc` / `link` as the bot: one escaping rule |
| `repository → analysis → llm` | the repository takes the type `NewsAnalysis` from `analysis.py`, which takes `LLMClient` from `llm.py`: importing `repository` pulls in the google-genai and anthropic SDKs. If a light import of the repository is ever needed, `NewsAnalysis` moves to a separate module of models |
| `collector` imports 17 modules | the collector is the second "entry" after `api`: it walks the whole collection path itself (pages, RSS, lead, description, events, analysis, analytics snapshots) without an HTTP request |

## Module map { #modules }

Now every file of `news_hub/`: what it is responsible for, in which step it appeared (the step is the first `steps/`
folder that has the file) and who calls it. The table is long: it is a reference, not a text to read straight through.

| File | Step | Responsibility | Main names | Who calls it |
|---|---|---|---|---|
| `parser.py` | 1 | rbc.ua HTML → `list[RawNews]`, only strings, without checks | `RawNews`, `parse_rbc_news` | `scraper.py`, `snapshot.py`, `rss.py`, tests |
| `models.py` | 1 (changed in 5, 6, 9) | the trust boundary: `RawNews` → `NewsItem`; the domains come from the registry `sites.py` | `NewsItem`, `validate_news`, `is_rbc_host`, `is_allowed_host` | `api.py`, `jobs.py`, `collector.py`, `repository.py` |
| `snapshot.py` | 1 | a snapshot of the feed: `data/rbc_news_snapshot.json` (168 news) → `list[RawNews]` | `load_snapshot` | `api.collect` (`source: snapshot`) |
| `scraper.py` | 1 | rbc.ua pages through aiohttp, together or one by one | `scrape_all_async`, `scrape_sequential`, `PageResult`, `ScrapeOutcome` | `api.get_scrapers`, `collector.py` |
| `api.py` | 2 (grows up to 12) | the FastAPI application: `lifespan`, middleware, dependencies, 48 endpoints and the WebSocket | `app`, `SessionDep`, `RepoDep`, `RedisDep`, `LLMDep`, `NewsFanout` | uvicorn, `fastapi dev`, tests |
| `db.py` | 3 | engine, `SessionFactory`, `Base`, a session per request | `make_engine`, `get_db` | `api.py`, `repository.py`, `migrations/env.py` |
| `tables.py` | 3 (7, 8, 9) | six SQLAlchemy tables | `NewsRow`, `SourceRow`, `SubscriptionRow`, `ChatSettingsRow`, `TopicRow`, `AnalyticsDayRow` | `repository.py`, Alembic |
| `repository.py` | 3 (7, 8, 9) | all the SQL | `NewsRepository`, `SourceRepository`, `SubscriptionRepository`, `ChatSettingsRepository`, `TopicRepository`, `NewNews` | `api.py`, `jobs.py`, `collector.py`, `notify.py`, `events.py`, `topics.py` |
| `cache.py` | 4 | the Redis client, the feed cache with a version | `make_redis`, `get_redis`, `NewsCache` | `api.py`, `middleware.py`, `jobs.py`, `collector.py`, `bot/__main__.py` |
| `middleware.py` | 4 (7, 8, 9) | `X-Request-ID`, the log, security headers, rate limit, cache invalidation, the per-person limit key | `request_context`, `SecurityHeadersMiddleware`, `rate_limit`, `invalidate_cache`, `RateLimiter`, `LIMITS`, `rate_client` | `api.py`, `collector.py`, `bot/middlewares.py`, `bot/client.py` |
| `jobs.py` | 4 (7) | background tasks and their status in Redis | `JobStore`, `JobStatus`, `run_scrape_job`, `run_analyze_job` | `api.py` |
| `rss.py` | 6 | the RSS of "Українська правда" (Ukrainska Pravda) → `list[RawNews]` (written by AI against tests as a specification) | `parse_pravda_rss`, `parse_feed` | `api.fetch_source`, `collector.py` |
| `llm.py` | 7 (9) | a common interface of providers, the breaker | `LLMClient`, `GeminiClient`, `AnthropicClient`, `FakeLLM`, `CircuitBreaker`, `GuardedLLM`, `make_llm`, `is_real_llm` | `api.py`, `analysis.py`, `collector.py`, use cases of step 9 |
| `analysis.py` | 7 | the prompt, checking the answer, a cache by text hash | `NewsAnalysis`, `analyze_news`, `AnalysisCache`, `PROMPT_VERSION` | `api.analyze`, `jobs.run_analyze_job`, `collector.py` |
| `security.py` | 8 (9) | the admin password, JWT, the roles `admin` / `bot` / `user`, a limit on failed logins per name, Telegram admins | `AdminDep`, `BotDep`, `ReaderDep`, `load_admin_settings`, `LoginGuard`, `TokenSigner`, `decode_token` | `api.py`, `middleware.py`, `bot/client.py`, `bot/__main__.py`; `python -m news_hub.security` |
| `safe_fetch.py` | 8 | downloading someone else's URL without SSRF | `safe_fetch`, `check_url`, `FetchPolicy` | `api.py`, `collector.py`, `lead.py`, `websearch.py` |
| `webhooks.py` | 8 (9) | HMAC signature (time + delivery id + body), protection from replay, the Telegram secret | `verify_signature`, `claim_delivery`, `sign`, `verify_secret_token` | `api.scrape_webhook`, `api.telegram_webhook` |
| `notify.py` | 9 | new news → to word subscribers; the morning digest | `Notifier`, `notify_subscribers`, `MorningDigest` | `api.NewsFanout`, the schedule loop |
| `collector.py` | 9 | the scheduled collector and the schedule loop in `lifespan` | `Collector`, `run_schedule`, `load_collect_interval` | `api.scheduled_tasks` |
| `events.py` | 9 | "one event, one card": similarity of headlines, the "main right now" ranking | `EventGrouper`, `rank`, `one_per_event` | `api.NewsFanout`, `api.top_events`, `collector.py` |
| `topics.py` | 9 | subscribing to a topic in your own words: a filter without the model → the model only for candidates | `TopicNotifier`, `topic_keywords` | `api.NewsFanout`, `api.create_topic` |
| `live.py` | 9 | the WebSocket `/ws/news` through Redis pub/sub | `ConnectionManager`, `publish_news`, `listen`, `serve` | `api.lifespan`, `api.NewsFanout` |
| `assist.py` | 9 | the LLM for people: "explain it more simply", "ask", event analysis, summary of the day | `explain`, `ask`, `analyze_event`, `EventAnalysis` | `api.py`, `collector.py` |
| `describe.py` | 9 | a one-sentence description and translation of a headline, in a batch | `describe_news` | `collector.py` |
| `lead.py` | 9 | a short description without the model (a "lead") from RSS or the article page | `make_lead`, `article_fetcher` | `models.py`, `collector.py`, `api.py` |
| `digest.py` | 9 | the "main by topics" digest: one for the API, the bot and the morning mailing | `Digest`, `build_digest` | `api.digest`, `notify.MorningDigest`, `bot/client.py` (the type) |
| `analytics.py` | 9 | "📊 Analytics": the state of the information field from the database, without the model | `Analytics`, `save_snapshots` | `api.get_analytics`, `collector.py` |
| `search.py` | 9 | search that ignores the case of Cyrillic letters, word stems, spelling variants | `expand`, `fold`, `llm_variants` | `api.py`, `repository.py`, `lead.py` |
| `websearch.py` | 9 | search on the web (Google News RSS) when the database has too little | `web_search`, `web_fetcher`, `WEB_THRESHOLD` | `api.search`, `api.ask_news` |
| `sites.py` | 9 | the registry of source sites: domain, language, group, feed | `SITES`, `ALLOWED_DOMAINS`, `site_of`, `GROUPS` | `models.py`, `collector.py`, `api.py`, the bot |
| `webapp_auth.py` | 9 | checking the Mini App's `initData` (HMAC with the bot token) | `verify_init_data` | `api.webapp_auth` |
| `webapp/index.html` | 9 | the Mini App page | — | `GET /app` |
| `bot/settings.py` | 9 | bot settings from env (admins are in `security.py`) | `BotSettings`, `load_bot_settings`, `load_webapp_url` | `api.start_bot`, `bot/__main__.py` |
| `bot/client.py` | 9 | the HTTP client of the API with response models | `NewsHubClient`, `UserApi`, `ApiError` | all handlers through `InjectMiddleware` |
| `bot/factory.py` | 9 | `Bot`, `Dispatcher` with `RedisStorage`, middleware, profile | `create_bot`, `create_dispatcher`, `setup_bot_profile` | `api.start_bot`, `bot/__main__.py`, tests |
| `bot/handlers.py` | 9 | what to do with a message or a button | `build_router`, `cmd_*`, `on_*`, FSM forms | `bot/factory.py` |
| `bot/views.py` | 9 | screens: data from the API → HTML text + buttons | `Screen`, `news_page`, … | `bot/handlers.py`, `notify.py` |
| `bot/keyboards.py` | 9 | button data (`CallbackData`) | `Nav`, `Card`, `Unsub`, … | `bot/handlers.py`, `bot/views.py` |
| `bot/parsing.py` | 9 | text → action: `/news 3`, `новини 5` ("news 5"), `📰 Новини` ("📰 News") are one and the same | `parse_input`, `news_count` | `bot/handlers.py` |
| `bot/middlewares.py` | 9 | the message limit, "Depends for the bot" (`api` on behalf of a person) | `RateLimitMiddleware`, `InjectMiddleware` | `bot/factory.py` |
| `bot/formatting.py` | 9 | HTML for Telegram, splitting into ≤ 4096, keywords | `esc`, `link`, `split_message`, `normalize_keyword`, `matches` | `bot/handlers.py`, `bot/views.py`, `notify.py`, `topics.py` |
| `bot/__main__.py` | 9 | polling: `python -m news_hub.bot` | `main` | the `bot` service (profile `polling`) |

Outside `news_hub/`:

| File | Step | What it is |
|---|---|---|
| `migrations/env.py`, `migrations/versions/0001…0010` | 3, 7, 8, 9 | Alembic; the database address comes from `news_hub.db.DATABASE_URL` ([The Data Model](data_model.md#migrations)) |
| `Dockerfile`, `.dockerignore` | 10 (12) | the image: dependencies in a separate layer, from `requirements.lock` with `--require-hashes`, the user `app`, `HEALTHCHECK`, CMD in exec form |
| `requirements.txt`, `requirements.lock`, `requirements-dev.txt` | 1 → 12 | the `>=` ranges the project supports; exact versions with sha256 for the image (69 entries, step 12); test tools and `fastapi[standard]` for `fastapi dev` |
| `pyproject.toml` | 1 | `[tool.fastapi] entrypoint = "news_hub.api:app"`: where `fastapi dev` takes the application from |
| `docker-compose.yml`, `docker-compose.dev.yml`, `nginx/nginx.conf` | 3 → 11 | the Compose file appeared in step 3 (database only); the whole system from step 11 |
| `scripts/backup.sh`, `scripts/restore.sh` | 11 | `pg_dump` from the container and restore |
| `scripts/make_env.py`, `scripts/smoke.sh` | 12 | `.env` with random secrets; a smoke test of the stack through nginx (12 checks, including the WebSocket and the Mini App) |
| `.gitleaks.toml` (repository root) | 12 | the default gitleaks rules + exceptions for learning values |
| `tests/` | 3 → 12 | [FastAPI Test Suite Example: What 617 Tests Really Check](test_map.md) |
| `CLAUDE.md`, `.claude/` | 6 | rules for the AI assistant, permissions, the `pytest -m unit` hook, the `/add-news-source` skill |

## Configuration { #config }

All configuration is environment variables; there are no settings files in the code. More important than the list is
**what happens without a variable**: some switch on a part of the app (without them there is `503` or "switched off"),
some with a bad value do not let the app start.

??? question "Think: an admin forgot to set `WEBHOOK_SECRET`. Another admin set `JWT_SECRET=secret` (six characters). Should these two mistakes end the same way?"
    No. The first is "a part is not configured": there is no external scheduler, and that is normal. The app works, and
    `POST /api/webhooks/scrape` honestly answers `503 webhook вимкнено` ("webhook switched off").

    The second is "configured, but badly": a six-character JWT secret can be guessed by brute force. Working with such a
    secret is worse than not working at all: every issued token can be forged. That is why `load_admin_settings` raises
    `RuntimeError` at startup, and the log says `Application startup failed` at once, instead of a hole that someone
    notices a month later.

| Variable | Where it is read | Default | Missing | Bad value |
|---|---|---|---|---|
| `DATABASE_URL` | `db.py:21` (at import) | `sqlite+aiosqlite:///news_hub.db`; in the image `sqlite+aiosqlite:////data/news_hub.db` (`Dockerfile`) | an SQLite file | connection error → `/health/ready` = 503 |
| `REDIS_URL` | `cache.py:30` | `redis://localhost:6379/0`; `fakeredis://` means in memory | — | `/health/ready` = 503, the feed gives 500 ([The Data Model](data_model.md#redis-down)) |
| `JWT_SECRET`, `ADMIN_PASSWORD_HASH` | `security.py:79` `load_admin_settings` (`lifespan`) | — | both empty → writing, the bot and actions with the model give `503` | secret < 32 characters or not a bcrypt hash → `RuntimeError`, startup stops |
| `ADMIN_USERNAME`, `JWT_EXPIRE_MINUTES` | same place | `admin`, `30` | — | — |
| `BOT_ADMIN_IDS` | same place (`parse_telegram_ids`) | empty | admin actions in the bot are for nobody | not numbers separated by commas → `RuntimeError`; set without `JWT_SECRET` and the hash → `RuntimeError` |
| `LOGIN_FAIL_LIMIT`, `LOGIN_FAIL_WINDOW` | `security.py:58` (import) | `20`, `900` | — | not a number → import error |
| `WEBHOOK_SECRET` | `webhooks.py:47` (`lifespan`) | — | `POST /api/webhooks/scrape` → `503` | < 32 characters → `RuntimeError` |
| `LLM_PROVIDER` | `llm.py:404` `make_llm` (`lifespan`) | `gemini` | — | not `gemini` / `claude` / `anthropic` / `fake` → `ValueError`, startup stops |
| `GEMINI_API_KEY`, `GEMINI_MODELS` | same place | the `MODEL_POOL` pool | `make_llm()` → `None`: analysis → `503`, "simpler", questions and the digest → `analysis: false` with an explanation | — |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_EFFORT` | same place (`LLM_PROVIDER=claude`) | `claude-haiku-5-5` | `None`, as above | `CLAUDE_EFFORT` not among the allowed values → `ValueError` |
| `ANTHROPIC_MODEL` | same place (`LLM_PROVIDER=anthropic`, as in step 7) | — | `None` | — |
| `LLM_TIMEOUT`, `LLM_MAX_TOKENS` | `llm.py:50` (import) | `30`, `2048` | — | not a number → import error |
| `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW` | `middleware.py:51` (import) | `5`, `60` | — | not a number → import error |
| `ANALYZE_RATE_LIMIT`, `WEB_RATE_LIMIT` | `middleware.py:53`, `:57` | `10`, `10` | — | the same |
| `LOGIN_RATE_LIMIT`, `LOGIN_RATE_WINDOW` | `middleware.py:54` | `5`, `300` | — | the same |
| `BOT_TOKEN` | `bot/settings.py:31` `load_bot_settings` (`lifespan`) | — | no bot, mailing or morning digest, the API works as before | wrong token → `401` in the log, the API works |
| `TELEGRAM_WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET` | same place | — | the bot only through polling, `POST /api/telegram/webhook` → `503` | URL not `https://` (without `TELEGRAM_API_URL`) or secret not 32–256 characters `A-Z a-z 0-9 _ -` → `RuntimeError` |
| `TELEGRAM_API_URL` | same place | api.telegram.org | — | — |
| `API_URL` | same place (polling only) | `http://127.0.0.1:8000`; in Compose `http://api:8000` | — | — |
| `WEBAPP_URL` | `bot/settings.py:24` `load_webapp_url` | — | no Mini App button | not `https://` → `RuntimeError` |
| `SCRAPE_INTERVAL_MINUTES` | `collector.py:77` (`lifespan`) | switched off (in Compose `0`) | no collector | not a whole number or less than 5 → `RuntimeError` |
| `FOREIGN_FEEDS` | `collector.py:89` | `on` | — | not `on` / `off` → `RuntimeError` |
| `WEB_SEARCH` | `api.py:221` | `on` | — | `0` / `false` / `no` / `off` → search only in the database |
| `LIVE_ALLOWED_ORIGINS`, `LIVE_MAX_CONNECTIONS` | `live.py:36`, `:33` | own host; `200` | a browser from another site cannot connect to `/ws/news` | — |
| `DOCS_ENABLED` | `api.py:227` (import) | `true`; in Compose `${DOCS_ENABLED:-false}` | — | `0` / `false` / `no` / `off` → `/docs`, `/redoc`, `/openapi.json` return `404` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `docker-compose.yml` | `news_hub`, `news`, — | `POSTGRES_PASSWORD` has `:?`, Compose does not start | — |
| `HTTP_PORT` | `docker-compose.yml` | `80` | — | — |
| `FORWARDED_ALLOW_IPS` | uvicorn (set in `docker-compose.yml`) | `${NGINX_IP:-172.28.0.10}`, the address of nginx | — | — |
| `EDGE_SUBNET`, `NGINX_IP` | `docker-compose.yml` (the `edge` network, the `ipv4_address` of nginx, `FORWARDED_ALLOW_IPS`) | `172.28.0.0/24`, `172.28.0.10` | — | subnet taken → `Pool overlaps with other one on this address space`; set both together |

There are two strategies, and both are deliberate:

- **An optional part is switched off, the rest works.** With no LLM key, bot token or webhook secret the app starts, and
  the matching endpoint honestly says `503` with an explanation (or `analysis: false`, like `/api/features`). So Compose
  does not fall "in a loop" because of a service that is not needed today
  ([step 11](../tutorials/11_compose_deploy/external_services.md)).
- **Set, but badly: we do not start at all (fail-fast).** A short `JWT_SECRET` or a cut-off password hash (a typical
  mistake of an `.env` without quotes, step 11) is not "switched off" but a hole, or a 500 on every login. It is better to
  see `Application startup failed` in the log at once than to guess later.

The details of each check: [Patterns in the Code → Fail-fast](patterns.md#fail-fast).

## Architecture rules and who guards them { #rules }

The `CLAUDE.md` of step 12 lists the rules of the project. A rule that nobody checks turns into a wish over time.
So some of them are checked not by a person but by a test or CI:

| Rule | Who checks it |
|---|---|
| a new write endpoint has `dependencies=[AdminDep]`; the public ones are listed in `PUBLIC` | `tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin`: walks all routes and looks for `require_admin`, `require_bot` or `require_reader` in the dependency tree |
| any source returns `list[RawNews]`, only `NewsItem` checks it | `tests/unit/test_pipeline.py`, `tests/unit/test_pravda.py::test_pipeline_rss_to_model` |
| domains: an exact match or a subdomain, never `endswith(d)` | `tests/unit/test_models.py`, `tests/unit/test_pravda.py::test_allowed_hosts` |
| tests do not go to the network | `FakeLLM`, the Telegram twin, HTML and RSS fixtures (`tests/fixtures/feeds/`); `tests/unit/test_pravda.py::test_parser_does_not_touch_network` |
| other people's URLs only through `safe_fetch` | `tests/integration/test_sources_ssrf.py`, `tests/unit/test_safe_fetch.py` |
| everything from outside goes into the bot's HTML through `esc` / `link` | the Telegram twin rejects invalid HTML like the real one: `tests/unit/test_bot_formatting.py`, `tests/integration/test_bot.py` |
| the lower bounds in `requirements.txt` are real | the `min-versions` job in CI (`uv --resolution lowest-direct`) |
| the image installs exact versions with hashes; `requirements.lock` matches `requirements.txt`; the dependencies have no known vulnerabilities; the git history has no secrets | `Dockerfile` (`pip install --require-hashes -r requirements.lock`) and the `supply-chain` job in CI ([What the Tests Check → CI](test_map.md#ci)) |
| every response has the security headers | `tests/integration/test_admin_api.py::test_security_headers_on_every_answer`; through nginx, `scripts/smoke.sh` |
| the image has no dev dependencies, `.env` or tests | `tests/docker/test_image.py` |
| the models match the migrations | `alembic check` in the `postgres` job |

Review holds the other rules (the bot has no SQL of its own, `PROMPT_VERSION` changes after a prompt change, comments in
Ukrainian, `logging` instead of `print`). How to write code so that these checks stay green, and how to turn the rule
"the bot is only a client of the API" into a test: [How to Add an Endpoint, Migration or Bot Button in FastAPI](extending.md).

## Reference { #reference }

| Question | Answer |
|---|---|
| how many processes | 5 services + 2 in profiles; `migrate` exits after the migrations |
| where the background work is | in the `api` process: `BackgroundTasks`, `NewsFanout`, `register_bot`, `live.listen`, `run_schedule` |
| the bot and the database | the bot is a client of the API (`NewsHubClient`); webhook: `ASGITransport(app)`, polling: HTTP to `API_URL` |
| why `app.state` | endpoints, middleware, background tasks and the schedule share the resource; `Depends` exists only in endpoints |
| import graph | `python examples/deep_dive/imports.py steps/12_ci_cd` |
| not configured / configured badly | `503` or "switched off" / `RuntimeError` at startup |

## What's next { #next }

[FastAPI Request Lifecycle: from nginx to COMMIT and Back](request_lifecycle.md): the same application, but in motion: one request from nginx to the
response, with a log of a run.

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files; [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — application startup and shutdown; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) — `Depends` and `Annotated` aliases.
