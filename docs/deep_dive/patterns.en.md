---
title: "FastAPI Design Patterns: Examples from a Real Project"
description: "Python design patterns in finished FastAPI code: Repository, Strategy, Adapter, Decorator, Factory, Unit of Work, Pub/Sub, their cost and when to skip them."
---

# FastAPI Design Patterns: Examples from a Real Project

**In short.** A pattern is a name for a solution that repeats. Repository keeps SQL in one place, Strategy lets you change the provider, Decorator adds behaviour around a call. Take a pattern when the problem has already appeared, not in advance: in this project each one came in the step where it was needed.

> News Hub Deep Dive · page 4 of 6. Code: [`steps/12_ci_cd/news_hub/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/news_hub).
> The same ideas in Django: [part VI of the Django book](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/).

> **What you will take away from this page.** You will learn to recognize twenty-odd recurring
> solutions in the News Hub code, from Repository to Pub/Sub, and for each one you will know: what problem it solves, where exactly it sits (file and
> line of step 12), in which step it appeared and what it costs. And also when a pattern is **unnecessary** and where to put new code.

## The Task { #task }

Code review. Taras writes in a comment on a pull request: "Why `GuardedLLM`? You could just
check the breaker at the start of `analyze_news`." Dmytro answers in one line: "It is a decorator: it
works for any provider and any call, not only for `analyze_news`." Taras agrees within a
second, because the name "decorator" says at once **what shape** the solution has and **why** it is that way.

That is a pattern: **a name for a solution that repeats**: "a problem of this kind is solved with this shape
of code". The name does not make the code better. It helps with two things: explaining a solution quickly and recognizing it in
someone else's code.

??? question "Think: if patterns are so useful, why not start a project with them and put in Repository, Factory, Strategy, Unit of Work right away?"
    Because a pattern is an answer to a **problem**, and at the start of a project there are no problems yet. A Strategy for the LLM without a second
    provider is an extra layer you have to read to understand the code. A Factory with one implementation is the same.

    In News Hub not a single pattern appeared "just in case". Each came in the step where it solved a concrete pain:
    Repository, when SQL began to spread over the endpoints (step 3); Strategy, when a second LLM provider appeared
    and the tests needed a third one (step 7); Pub/Sub, when there could be several API processes and the WebSocket clients
    sat in different ones (step 9). Here we only name them and show where each one stands.

## The Catalog { #catalogue }

| Pattern | What problem it solves | Where in News Hub | Step |
|---|---|---|---|
| [Layers](#layers) | a change in one place does not break others | `api.py` → `analysis.py` / `jobs.py` / `collector.py` → `repository.py` → `tables.py` | 2–3, 9 |
| [Repository](#repository) | all SQL in one place; the endpoint does not know SQL | `repository.py:37` `BaseRepository`, `:107` `NewsRepository` and four more | 3 |
| [Unit of Work: a session per request](#unit-of-work) | several changes: all or none | `db.py:49` `get_db`, `api.py:329` `SessionDep` | 3 |
| [Dependency Injection](#di) | a dependency comes from outside → it can be replaced | `api.py:329–446`, `dependency_overrides` in tests; `InjectMiddleware` in the bot | 2, 3, 7, 8, 9 |
| [Strategy through `Protocol`](#strategy) | several interchangeable implementations of one role | `llm.py:108` `LLMClient` | 7 |
| [Adapter](#adapter) | a foreign interface → ours | `llm.py:126` `GeminiClient`, `:215` `AnthropicClient` | 7 |
| [Decorator / Proxy](#decorator) | add behavior without changing the object and its interface | `llm.py:371` `GuardedLLM` | 7 |
| [Circuit breaker](#circuit-breaker) | do not keep hammering a provider that is down | `llm.py:329` `CircuitBreaker` | 7 |
| [Factory](#factory) | choosing an implementation by configuration, in one place | `llm.py:404` `make_llm`, `db.py:24`, `cache.py:34`, `bot/factory.py` | 3, 4, 7, 9 |
| [Cache-aside with a version](#cache-aside) | fast reads without stale data after a write | `cache.py:51` `NewsCache`, `middleware.py:232` | 4 |
| [Middleware: a chain of handlers](#middleware) | one rule for all requests | `api.py:316–319`, `middleware.py:61` `LIMITS`, `bot/factory.py:58–59` | 4, 9 |
| [A limit on the target, not only on the source](#login-guard) | password guessing from many addresses | `security.py:133` `LoginGuard` | 8 |
| [Trust boundary](#trust-boundary) | foreign data is checked once, at the entrance | `models.py` `validate_news`, `analysis.py:43` `NewsAnalysis` | 2, 7 |
| [Fail-fast and a switched-off part](#fail-fast) | bad configuration is an error at startup, missing is `503` | `security.py:79`, `webhooks.py:47`, `bot/settings.py:31`, `llm.py:404`, `collector.py:77` | 8, 9, 11 |
| [A background job with a status](#background-job) | a long action does not hold the HTTP request | `jobs.py:59` `JobStore`, `:85`, `:110` | 4, 7 |
| [Idempotency](#idempotency) | repeating the same request breaks nothing | `repository.py:114`, `:301`, `webhooks.py:79`, `collector.py:131` | 3, 8, 9 |
| [Retry with a pause](#retry) | a temporary failure is no reason to give up | `api.py:185` `register_bot`, `analysis.py:106`, `notify.py:66`, `llm.py:54` | 7, 9, 11 |
| [Liveness and readiness](#health) | "the process is alive" ≠ "it can answer" | `api.py:612` `/health`, `:632` `/health/ready` | 10 |
| [Test doubles](#test-doubles) | a test without the network, a key or a real Telegram | `FakeLLM` (`llm.py:295`), `tests/telegram_twin.py`, fakeredis | 5, 7, 9 |
| [An API client instead of a shared database](#api-client) | one source of rules for the API, the bot and the Mini App | `bot/client.py:229` `NewsHubClient`, `api.py:174` `ASGITransport` | 9 |
| [Publish/Subscribe](#pub-sub) | an event from one process to the clients in all processes | `live.py:60` `publish_news`, `:96` `listen` | 9 |
| [A schedule loop and a slot](#scheduler) | periodic work without cron and without duplicates | `collector.py:294` `run_schedule`, `:129` `Collector` | 9 |

How they are connected: who calls whom and where each pattern stands:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    BOT["bot<br>NewsHubClient"] -->|"HTTP / ASGI"| MW
    MW["middleware<br>chain"] --> API["api.py<br>endpoints"]
    API -- "Depends — DI" --> REPO["NewsRepository<br>Repository"]
    API -- "Depends — DI" --> GUARD["GuardedLLM<br>Decorator + breaker"]
    API --> AN["analyze_news<br>use case"]
    API --> JOB["run_scrape_job<br>background job"]
    SCH["run_schedule<br>schedule loop"] --> COL["Collector<br>slot in Redis"]
    COL --> REPO
    COL --> FAN["NewsFanout<br>Pub/Sub"]
    API --> FAN
    AN --> P["LLMClient<br>Strategy, Protocol"]
    GUARD --> P
    P -.-> G["GeminiClient<br>Adapter"]
    P -.-> A["AnthropicClient<br>Adapter"]
    P -.-> F["FakeLLM<br>double"]
    MK["make_llm()<br>Factory"] --> G
    MK --> A
    MK --> F
    REPO --> DB["get_db<br>Unit of Work"]
    JOB --> REPO
    API --> C["NewsCache<br>Cache-aside"]

    class BOT,MW,API,AN,JOB,SCH step
    class REPO,C,DB,COL,FAN success
    class P decision
    class GUARD,MK warning
    class G,A,F step
```

## Layers { #layers }

The restaurant from [Project Architecture](architecture.md#layers): the cook does not come out to the guests, the waiter does not stand at the stove.
Each knows their own job, so one can be replaced without retraining the rest.

**Where:** the split into modules is in [Project Architecture → layers](architecture.md#layers); the import graph is [there too](architecture.md#imports).

**Why:** `analyze_news` (`analysis.py:106`) does not know HTTP, so three different entrances call it: the endpoint
`POST /api/news/{id}/analyze` (`api.py:1049`), the background job `run_analyze_job` (`jobs.py:127`) and the scheduled
collector (`collector.py`). The same goes for `NewsRepository`: endpoints, jobs, the collector and the mailing work with the database
in the same way.

??? question "Think: the bot once called `analyze_news` and `NewsRepository` itself, directly. Now it does not. Did the layers get worse because of this?"
    On the contrary, the boundary became cleaner. Before, the "entry layer" had two different entrances to the same logic, HTTP and
    Telegram, and each opened a session itself, checked permissions itself, counted the limit itself. Now the bot has only
    one layer: turn a message into an HTTP request and the response into a screen. All the logic is behind the API. How exactly:
    [An API client instead of a shared database](#api-client).

**Step:** the core is step 1 (FastAPI on top of the parser), the data layer is step 3, the use cases are steps 4, 7, 9.

## Repository { #repository }

A librarian. You say "give me the detective stories of 2020", not "go to the third shelving unit, the second shelf". How exactly
the books are arranged is the librarian's business. If they rearrange them, you will not notice.

**Where:** `repository.py:37` `BaseRepository`: `get`, `add`, `delete`, `count` for any model;
`:107` `NewsRepository`, `:286` `SourceRepository`, `:297` `SubscriptionRepository`, `:345`
`ChatSettingsRepository`, `:377` `TopicRepository`.

**Why:** all SQL is in one file. The endpoint writes `await repo.find(lang="uk")`, not `select(...)`. When
`insert_new` had to return exactly the new news (step 9, for notifications), and later also `lang`, `source`,
`lead`, `brief` (for WebSocket and cards), one method changed, and the callers (API, job, collector) got the
extended `RETURNING` for free.

```python title="news_hub/repository.py (fragment)"
async def insert_new(self, items: Iterable[NewsItem]) -> list[NewNews]:
    """The same, but returns exactly the new news (RETURNING of the inserted rows only), for notifications."""
    rows = [news_values(item) for item in items]
    if not rows:
        return []
    dialect = self._session.get_bind().dialect.name
    stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
        .values(rows).on_conflict_do_nothing(index_elements=["url"]) \
        .returning(NewsRow.id, NewsRow.title, NewsRow.url, NewsRow.lang, NewsRow.source, NewsRow.lead,
                   NewsRow.brief)
    return [NewNews(id=row.id, title=row.title, url=row.url, lang=row.lang, source=row.source, lead=row.lead,
                    brief=row.brief)
            for row in await self._session.execute(stmt)]
```

??? question "Think: a classic Repository has an abstract interface (`AbstractNewsRepository`) and an in-memory fake for tests. News Hub has neither. Why?"
    Because an in-memory fake would not check the most important thing, the **real SQL**: `ON CONFLICT`, `RETURNING`,
    `coalesce(event_id, id)` for events, `LIKE` over `search_text`, `GROUP BY` in statistics. A mistake in any of
    them would pass the tests with a fake and fail on the server.

    The tests talk to a real database: SQLite (in memory or a temporary file), and in CI also PostgreSQL. That is cheaper than a
    second implementation: 609 tests pass in about 42 s. The price is that the tests are integration tests, not unit tests; where
    speed without a database is needed, the logic is moved out of the repository (`validate_news`, `analyze_news`, `events.rank`) and
    tested in `tests/unit/`.

**Step:** 3, [the repository](../tutorials/03_sqlalchemy_alembic/repository.md). The analysis methods are step 7,
`SourceRepository` is step 8, the other repositories, `insert_new` and the event methods are step 9.

## Unit of Work: a Session per Request { #unit-of-work }

A shopping cart in an online store. You put goods in, take them out, change the quantity, and nothing is charged until
you press "Pay". Either everything is paid for or nothing.

**Where:** `db.py:49` `get_db`; `api.py:329` `SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]`.

```python title="news_hub/db.py (fragment)"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: one session (and one transaction) per HTTP request."""
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

**Why:** SQLAlchemy's `AsyncSession` already is a Unit of Work: it collects changes and writes them in one transaction.
`get_db` only draws the boundary: one transaction = one HTTP request. The repository does `flush()` (SQL now, to
get the `id` and constraint errors) but never `commit()`: the COMMIT is done by whoever opened the session. That is why
`POST /api/scrape` (inserting 168 news items + `count()`) is all or nothing. There is no separate `UnitOfWork` class with
`commit()` / `rollback()` on top of the session: it would duplicate `AsyncSession`.

**The same boundary at the other entrances**, and this is where it is easiest to make a mistake:

| Entrance | Who opens the session | Where the COMMIT is |
|---|---|---|
| HTTP request (and the bot, which is an HTTP request too) | `get_db` (`db.py:49`) | after the endpoint, before the response (`scope="function"`) |
| background scrape | `run_scrape_job`: `session_factory()` (`jobs.py:94`) | `jobs.py:96`, one for the whole scrape |
| background analysis | `run_analyze_job` (`jobs.py:121`) | `jobs.py:135`: **after each news item**: a failure on the 30th does not undo 29 analyses already paid for |
| mailing | `Notifier` (`notify.py:100`), its own `session_factory()` | `notify.py:108`: deleted subscriptions of blocked chats |
| morning digest | `MorningDigest` (`notify.py:113`) | right after `claim_due`: "sent today" is written before the mailing |
| scheduled collector | `Collector` (`collector.py:118`), its own sessions | after each stage of the scrape |

??? question "Think: `MorningDigest` commits "sent today" **before** it has sent the digest. And if the mailing crashes halfway, will some chats never get the digest?"
    Yes, and this is a deliberate choice between two bad options.

    - Commit **after** the mailing: if the process crashes halfway, the next minute of the schedule will again find these chats
      "not processed", and those who already got it will get it a second time. And if there are two API processes, both will send
      the digest to the same people.
    - Commit **before**: each chat is taken by exactly one process (`UPDATE … RETURNING` is atomic), there will never be a
      duplicate. The price is a rare miss on a crash.

    For a morning digest, "sometimes it did not come" is better than "sometimes it came twice". For money the choice would be
    the opposite, and you would need a queue with delivery confirmation.

**Step:** 3, [a session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md); `scope="function"` is
there too, [#scope](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope).

## Dependency Injection { #di }

A power socket. A lamp has no power station of its own: it asks for current through a standard connector. So the lamp can be
tested on a battery rather than on the city grid.

**Where:** `api.py:329–446`: `SessionDep`, `RepoDep`, `RedisDep`, `CacheDep`, `SessionFactoryDep`, `NotifierDep`,
`LLMDep`, `RowDep`; `api.py:1172` `get_fetch_policy`; `security.py` `AdminDep`, `BotDep`, `ReaderDep`. In the bot,
`InjectMiddleware` (`bot/middlewares.py:44`): "Depends for aiogram", it puts into the handler parameters `api` (the
API client on behalf of this person), `is_admin`, `admin_ids`, `webapp_url`.

**Why:** the endpoint does not create a dependency, it **asks** for it. So a test replaces one function, and the whole chain
takes the test version:

```python title="tests/integration/conftest.py (fragment)"
def install(self) -> None:
    app.dependency_overrides[get_db] = self.get_db
    app.dependency_overrides[get_session_factory] = lambda: self.factory   # background jobs go to the test database too
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
```

| What the tests replace | Dependency | Why it is a separate function |
|---|---|---|
| the database | `get_db` | SQLite or `TEST_DATABASE_URL` |
| the session of background jobs | `get_session_factory` (`api.py:348`) | a job opens its own session, and it has to open it in the test database |
| the page scraper | `get_scrapers` (`api.py:336`) | no network |
| the LLM client | `get_llm_client` (`api.py:410`) | a `FakeLLM` with a script; `get_llm` (`api.py:420`) still wraps it in the breaker |
| what may be downloaded | `get_fetch_policy` (`api.py:1172`) | a local test server is allowed **explicitly**, not through an environment variable |

`InjectMiddleware` does for the bot what `Depends` does for FastAPI, and for the same reason: a handler does not create a
client but receives a ready one, already "signed" on behalf of the person (`client.for_user(user_id, admin=is_admin)`).
The bot test passes to the dispatcher a client with `ASGITransport` over the test database, and the handlers do not even know that this is a
test.

??? question "Think: why did Redis, the LLM and the bot not become `Depends(..., scope="lifespan")`, like the storage in step 1? Then `app.state` would not be needed either."
    Because `Depends` exists only where FastAPI processes an **endpoint**. But Redis is also needed by middleware (`rate_limit`,
    `invalidate_cache`, before routing), by background jobs after the response, by the schedule loop and by the listener
    `live.listen`, which `lifespan` itself starts. Nobody will resolve `Depends` for them.

    That is why resources shared by endpoints and "non-endpoints" live in `app.state`, and the endpoints get them through a thin
    dependency (`get_redis`, `get_llm_client`), and the tests still replace them through `dependency_overrides`.
    In detail: [Project Architecture → what lives in `api`](architecture.md#inside-api) and
    [Dependencies and lifespan](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

**Step:** 1 (`NewsStore` through `Depends`), then in every step where a new dependency appeared.

## Strategy Through `Protocol` { #strategy }

A taxi. You do not care who is driving, a novice or an experienced driver, a Toyota or a Škoda. What matters is that the driver can "take you from
A to B". That is the role; the particular driver is the strategy.

**Where:** `llm.py:108`.

```python title="news_hub/llm.py (fragment)"
class LLMClient(Protocol):
    """Any provider: prompt + system instruction + response schema → JSON text."""

    name: str

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       …) -> LLMReply: ...

    async def aclose(self) -> None:
        """Close the client's HTTP connections (lifespan, when the application stops)."""
```

**Why:** `analyze_news` calls `llm.generate(...)` and does not know who answers: Gemini, Anthropic or
`FakeLLM`. A `Protocol`, not a base class: the implementations inherit from nothing, and mypy checks that they have
`name`, `generate` and `aclose` with the right types (`mypy --strict`: `Success: no issues found in 43 source files`).

**Step:** 7, [a common LLM interface](../tutorials/07_llm_api/llm_client.md#protocol).

## Adapter { #adapter }

A travel plug adapter: a British plug, a Ukrainian socket. You change neither the plug nor the socket,
you only put a small thing between them that translates one shape into the other.

**Where:** `GeminiClient` (`llm.py:126`), `AnthropicClient` (`llm.py:215`). In the bot, `create_bot(token, api_url)`
(`bot/factory.py:47`): `TelegramAPIServer.from_base(api_url)` points the same `Bot` at the double.

**Why:** the two SDKs have different calls, different errors, different token fields. The adapter reduces them to `LLMReply`
(`text`, `model`, `input_tokens`, `output_tokens`) and to our exceptions:

| SDK | Call | SDK error → ours | Tokens |
|---|---|---|---|
| google-genai | `client.aio.models.generate_content` | `APIError` with a code outside `RETRY_NEXT_MODEL` (400, 401, 403…) → `LLMUnavailable` at once; 404, 408, 429, 500, 502, 503, 504 (`llm.py:54`) and network failures → the next model of the pool | `prompt_token_count`; output = `candidates_token_count + thoughts_token_count` |
| anthropic | `client.messages.create` | any `anthropic.APIError` → `LLMUnavailable` | `usage.input_tokens`, `usage.output_tokens` |

The rest of the application sees only `LLMUnavailable`, `InvalidLLMOutput` and `CircuitOpen`, and `llm_error_handler`
(`api.py:429`) turns them into `502` and `503`.

**Step:** 7, [the Gemini model pool](../tutorials/07_llm_api/gemini_pool.md), [JSON Schema](../tutorials/07_llm_api/json_schema.md).

## Decorator / Proxy { #decorator }

A phone case. The phone is the same, it rings the same way, but now it does not break when it falls. The case adds
behavior without changing the phone.

**Where:** `llm.py:371` `GuardedLLM`; it is assembled in `get_llm` (`api.py:420`), in `explain_news` and in the collector.

**Why:** **any** provider needs a breaker. `GuardedLLM` has the same `LLMClient` interface, so
the calling code does not change, and the behavior is added by a wrapper: check the breaker → call the real
client → record success or failure. The provider knows nothing about the breaker. This is the answer to Taras from the [start of the page](#task).

**Step:** 7, [the breaker as a wrapper](../tutorials/07_llm_api/circuit_breaker.md#guarded).

## Circuit breaker { #circuit-breaker }

A circuit breaker in the fuse box. A short circuit, and it trips instead of letting the wires burn. After a while
you can switch it on again and check whether all is well.

**Where:** `llm.py:329` `CircuitBreaker`: `threshold=5`, `window=300`, `cooldown=300`; the keys `cb:llm:failures`,
`cb:llm:open`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1["1 · before the call"]
        direction LR
        A1["TTL cb:llm:open"] --> A2{"> 0?"}
    end
    subgraph B2["2 · the call"]
        direction LR
        C1["inner.generate()"] --> C2{"LLMUnavailable?"}
    end
    subgraph B3["3 · failure"]
        direction LR
        D1["INCR cb:llm:failures<br>EXPIRE 300 NX"] --> D2{">= 5?"}
    end
    subgraph B4["4 · open"]
        direction LR
        E1["SET cb:llm:open 1<br>EX 300"] --> E2["DEL failures"]
    end
    subgraph B5["5 · success"]
        direction LR
        F1["DEL cb:llm:failures"] --> F2["response"]
    end
    B1 --> B2
    A2 -->|"yes"| R503["CircuitOpen<br>503 + Retry-After"]
    C2 -->|"yes"| B3
    C2 -->|"no"| B5
    D2 -->|"yes"| B4
    D2 -->|"no"| R502["LLMUnavailable<br>502"]
    E2 --> R502

    class A1,C1,D1,E1,E2,F1 step
    class A2,C2,D2 decision
    class F2 success
    class R503,R502 error
```

**Why:** Gemini went down: fifty requests in a row would each wait for a 30 s timeout and get `502`. After five
failures the breaker "opens": for five minutes we do not call the provider at all, and the answer is an immediate `503` with
`Retry-After`. The state is in Redis, not in memory: it is shared by all `api` processes and survives a restart. If Redis
is unavailable, the breaker considers itself closed (`llm.py:346`, `:361`, `:367`: `except RedisError`): we do not switch
the LLM off because of that.

The background analysis job stops completely on `CircuitOpen` (`jobs.py:128`): the rest of the news would get `503` anyway.

**Step:** 7, [circuit breaker](../tutorials/07_llm_api/circuit_breaker.md).

## Factory { #factory }

**Where:**

| Factory | What it chooses | By what |
|---|---|---|
| `make_llm()` (`llm.py:404`) | `GeminiClient`, `AnthropicClient`, `FakeLLM` or `None` | `LLM_PROVIDER` and keys |
| `make_engine()` (`db.py:24`) | a PostgreSQL pool or SQLite with `_unicode_lower` | the start of `DATABASE_URL` |
| `make_redis()` (`cache.py:34`) | `Redis.from_url` or `fakeredis.FakeAsyncRedis` | `REDIS_URL` (`fakeredis://`) |
| `create_bot()`, `create_dispatcher()` (`bot/factory.py:47`, `:52`) | a bot on api.telegram.org or on the double; a dispatcher with `RedisStorage`, middleware and a router | parameters, not a global `config` |
| `build_router()` (`bot/handlers.py:651`) | a **new** `Router` for every dispatcher | aiogram does not let you connect one `Router` to two `Dispatcher` objects |

**Why:** the choice of implementation is in one place. The code that uses the result has no `if provider == …`.
The bot factories with parameters (rather than a global `config`) assemble the bot the same way for a webhook in FastAPI, for polling
and for tests.

**Step:** 3 (`make_engine`), 4 (`make_redis`), 7 (`make_llm`), 9 (the bot).

## Cache-aside with a Version { #cache-aside }

A cheat sheet by the phone with the numbers you dial often. First you look at the sheet; if the number is not there, you look it up in the
directory and add it. If someone changed a number, it is easier to throw the whole sheet away and start a new one than to look for the line.

**Where:** `cache.py:51` `NewsCache`; used in `api.py:691` `list_news`, `api.py:761` `news_stats`, analytics;
invalidation in `middleware.py:232` `invalidate_cache`, `jobs.py:97`, `jobs.py:145`, the collector. Other caches of the same
kind are keyed by a hash of the text and `PROMPT_VERSION`: `AnalysisCache` (`analysis.py:77`), `assist.py` (explanations, questions,
event analysis, day summary), `describe.py`, `search.py`, `websearch.py`.

**Why:** reading the feed is the most frequent request; the database is needed only on a miss. Invalidation is not a search for keys but
a new version: `INCR news:version` after the COMMIT. Why exactly after the COMMIT and exactly in middleware: [step 4](../tutorials/04_middleware_redis/cache.md#commit).
The MISS → HIT → new version trace: [The Path of a Request → cache](request_lifecycle.md#cache); all the keys:
[Data Model → Redis](data_model.md#redis).

`PROMPT_VERSION` is the same idea for the cache of model responses: change the prompt or the response model, and there is a new version in the
hash, so old responses are no longer read (`test_analysis.py::test_cache_key_depends_on_prompt_version`).

??? question "Think: Redis is down. The feed cache, the analysis cache and the limits: what should happen to each, and why not the same thing?"
    Caches miss: `NewsCache` and `AnalysisCache` catch `RedisError`, write a `WARNING`, and the data comes from the database
    (or from the model), more slowly but correctly. A cache is a copy, not the source of truth; a `500` for readers because of an
    unavailable copy protects nothing. The price is visible too: without the cache the database gets all the feed traffic, so the failure
    must be noticeable: a `WARNING` in the log and an honest `503` on `/health/ready`, which Compose sees
    ([Data Model → Redis is down](data_model.md#redis-down)).

    Limits are a different question: "let everyone through" switches the protection off. So the policy is chosen explicitly for each action: scrape,
    analysis and web search are fail-open with a `WARNING` (the limit is against abuse, not a condition for working), login is
    fail-closed, `503` (`FAIL_CLOSED_ACTIONS`): without a counter of attempts, a password can be guessed by brute force.

**Step:** 4 (the feed), 7 (analysis), 9 (the caches of `assist`, `describe`, search).

## Middleware: a Chain of Handlers { #middleware }

Checkpoints at an airport: check-in, passport control, baggage screening. Each point either lets you through
or stops you itself, and none of them knows where you are flying.

**Where:** HTTP, `api.py:316–319`: `request_context` → `SecurityHeadersMiddleware` → `rate_limit` →
`invalidate_cache`. Bot, `bot/factory.py:58–59`: `RateLimitMiddleware` (outer) → router filters →
`InjectMiddleware` (inner) → handler.

**Why:** rules that concern **all** requests (log, security headers, limit, cache) are not copied into
every endpoint. Each handler either passes the request on (`call_next` / `handler(event, data)`) or answers itself,
like `rate_limit` with `429`. The security headers layer is a different kind of middleware: pure ASGI that only wraps `send`;
why it is not one more function with `call_next`: [The Path of a Request → pure ASGI](request_lifecycle.md#pure-asgi).

`RateLimiter` (`middleware.py:139`) is shared by all entrances, and the limits are one table `LIMITS`
(`middleware.py:61`): action → (requests, seconds). HTTP counts `rate:<action>:<client>`; the bot has a general message
limit `rate:bot:tg<user_id>` in its own middleware. And `/scrape` in the bot is just `POST /api/scrape` through the
API client: the same API `rate_limit` counts it, with the key `rate:scrape:tg<user_id>` (`rate_client` sees a
verified token with the `bot` role and `X-Bot-User`). There is no separate "copy" of the limit for the bot anymore: the test
`test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` rests exactly on this.

??? question "Think: why is the bot's `RateLimitMiddleware` outer and `InjectMiddleware` inner?"
    An outer middleware of aiogram runs **before** the router filters, an inner one only when a handler has already been found. The limit
    has to count **every** message from a person, even one that has no handler (spam of random text),
    hence outer. And preparing the API client, `is_admin` and `webapp_url` makes sense only for a message that someone will really
    handle, hence inner. The same logic as in FastAPI: the limit stands before anything that costs work.

**Step:** 4, [Request Log and Request ID](../tutorials/04_middleware_redis/middleware.md); the bot is 9,
[bot structure](../tutorials/09_telegram_bot/bot_structure.md).

## A Limit on the Target, Not Only on the Source { #login-guard }

**Where:** `security.py:133` `LoginGuard`, called in `admin_token` (`api.py:1147–1164`).

**Before → after.** The admin login had one counter, `rate:login:<address>`, 5 attempts per 300 s. It counts **where**
an attempt came from. An attack on the only admin from a thousand addresses goes unnoticed: each address makes its own 5 attempts.
`LoginGuard` counts **what** the attempts are aimed at: only failed logins to one name, from all addresses together.

| | `rate_limit` (middleware) | `LoginGuard` |
|---|---|---|
| key | `rate:login:<address>` | `login:fail:<sha256(name.casefold())[:32]>` |
| what it counts | every attempt | only a failed one |
| limit | 5 per 300 s (`LOGIN_RATE_*`) | 20 per 900 s (`LOGIN_FAIL_*`) |
| over the limit | `429` before the endpoint | `429` with `Retry-After`, **bcrypt is not run** |
| successful login | nothing | `DEL`: the counter starts from zero |

**The price.** An attacker can close the login for the real admin too for 15 minutes. This is a deliberate trade: for a single
admin, a temporary lockout is better than unlimited guessing. The name in the key is a hash: an arbitrary string from a client does not
get into Redis, and the answer for someone else's name is the same, so the name cannot be guessed that way.

Next to it are two more changes of the same endpoint: bcrypt (~0.17 s in the [run](request_lifecycle.md#run), `t02`, `t22`)
goes to `run_in_threadpool` (`api.py:1159`), otherwise every login attempt would stop the event loop for all requests;
the response with a token has `Cache-Control: no-store`.

**Test:** `test_admin_api.py::test_login_lockout_counts_failures_per_name_from_any_address`,
`test_security.py::test_login_guard_counts_per_name_and_resets_on_success`.

**Step:** 8.

## Trust Boundary { #trust-boundary }

Customs at a border. Luggage is checked **once**, on entering the country, not in every city. Inside,
everything is considered checked.

**Where:** `models.py` `validate_news`: any source (`parse_rbc_news`, `parse_pravda_rss`, `parse_feed`,
`load_snapshot`) returns `list[RawNews]`, and only `NewsItem` decides what gets into the database; the rejected go to
`rejected`, with a reason. The LLM response is the same: `analysis.py:43` `NewsAnalysis` with `extra="forbid"`, one repeated
attempt with the error text (`analysis.py:120–132`), then `InvalidLLMOutput` → `502`. Other boundaries: the webhook signature
(`webhooks.verify_signature`), the Mini App `initData` (`webapp_auth.verify_init_data`), the source address
(`safe_fetch.check_url`), the API response in the bot (the models of `bot/client.py`).

**Why:** a check in one place instead of `if` all over the code. The parser checks nothing, so a new parser
(RSS in step 6, world feeds in step 9) could not "forget" the domain check. The data we do not trust: HTML
of someone else's site, RSS, the model's response, the request body, a news title in a prompt (between `<news>` and `</news>`).

**Step:** 2, [trust boundary](../tutorials/02_typing_pydantic/trust_boundary.md); the LLM is 7,
[prompt injection](../tutorials/07_llm_api/prompt_injection.md).

## Fail-fast and a Switched-off Part { #fail-fast }

**Where:**

| Function | Nothing is set | Set badly |
|---|---|---|
| `load_admin_settings` (`security.py:79`) | `None` → writes, the bot and model actions give `503` (`security.py:217`) | `JWT_SECRET` < 32 characters or not a bcrypt hash → `RuntimeError` at startup; `BOT_ADMIN_IDS` not numbers, or set without the admin → `RuntimeError` |
| `load_webhook_secret` (`webhooks.py:47`) | `None` → `503` (`api.py:1354`) | < 32 characters → `RuntimeError` |
| `load_bot_settings` (`bot/settings.py:31`) | `None` → there is no bot | a webhook that is not `https://`, a bad secret → `RuntimeError` |
| `load_webapp_url` (`bot/settings.py:24`) | there is no Mini App button | not `https://` → `RuntimeError` |
| `make_llm` (`llm.py:404`) | `None` → analysis `503` (`api.py:414`), actions "for people" give `analysis: false` | unknown `LLM_PROVIDER` → `ValueError` |
| `load_collect_interval` (`collector.py:77`) | there is no collector | not an integer or < 5 minutes → `RuntimeError` |
| `docs_enabled` (`api.py:227`) | `true`: `/docs` is there | `0` / `false` / `no` / `off` → `/docs`, `/redoc`, `/openapi.json` are off (`404`); in Compose the default is `false` |

**Why:** "not configured" and "configured badly" are different situations. The first is a normal state (there is no LLM key,
the rest works). The second is a mistake that is better seen at once in the startup log than as a `500` on every login
in the middle of the night. The real log of both cases: [Overview → running without the admin](README.md#run).

The second rule is **one place for one decision**: "who is an admin" used to be decided twice: the bot read
`BOT_ADMIN_IDS` itself and worked even without the API admin. Now the list is part of `AdminSettings`, and `BOT_ADMIN_IDS`
without `JWT_SECRET` and the hash is a startup error (`test_security.py::test_bad_bot_admins_fail_at_start`). The best
example is the regular expression `BCRYPT_HASH` (`security.py:56`): Compose substituted `$12` from an unquoted hash, and the
truncated string `$2b$12` used to pass the check "starts with `$2`"
(`test_security.py::test_truncated_hash_fails_at_startup`).

??? question "Think: an unavailable Telegram at startup: is that "not configured" or "configured badly"? Should the API crash?"
    Neither: it is a **temporary failure of an external service**. The token is correct, it is just that the network to Telegram
    is down right now. If the API crashes, Compose will restart it over and over, and the news will be unavailable to everyone, although
    it does not depend on Telegram. That is how it was before step 11.

    So `register_bot` runs as a background task with retries (`api.py:185`), and the API starts at once. The only exception is
    `401`: a retry will not fix a wrong token, so there is only a log entry and the bot is off. Fail-fast is for
    **our** configuration mistake; for someone else's unavailability, a retry with a pause ([below](#retry)).

**Step:** 8 (admin, webhook), 9 (bot, collector, Mini App), 11 (full hash check, Telegram in the background).

## A Background Job with a Status { #background-job }

A dry cleaner's ticket. You hand in your jacket, get a number and leave. Later you ask by the number: "is it ready?", and you do not
stand at the counter while the jacket is being cleaned.

**Where:** `jobs.py:59` `JobStore`: a hash `job:<id>` with a TTL of a day; `run_scrape_job` (`jobs.py:85`), `run_analyze_job`
(`jobs.py:110`); the endpoints `POST /api/scrape/jobs` → `202` + `job_id`, `GET /api/scrape/jobs/{id}`.

**Why:** scraping a site or analyzing two hundred news items must not hold an HTTP request. The answer is an immediate `202 Accepted`
with the status `queued`; the client polls the status. An error inside the job is not lost: `status: failed` and the error
text. The limit of the solution is that the job lives in the process memory ([Project Architecture](architecture.md#inside-api)).

**Step:** 4, [background jobs](../tutorials/04_middleware_redis/background_jobs.md); analysis is 7.

## Idempotency { #idempotency }

The elevator call button. You pressed it once, and the elevator is coming. You pressed it five more times out of impatience, and the elevator still comes
once.

**Where:**

| What repeats | Why nothing breaks | Where |
|---|---|---|
| scraping the same news | `INSERT … ON CONFLICT (url) DO NOTHING`: in the log of `t17`: `news_saved: 0` | `repository.py:114` |
| subscribing to the same word | `ON CONFLICT (chat_id, keyword) DO NOTHING` → «Підписка … уже є» ("The subscription … already exists") | `repository.py:301` |
| the same webhook delivery, both an exact repeat and one resent with a new time and signature | `SET webhook:delivery:<id> <job_id> NX EX 600` → the repeat gets `200` with **the same** job, the scrape does not start a second time | `webhooks.py:79`, `api.py:1410` |
| a repeated analysis | `analyzed_at` is already there → `"source":"db"`, the model is not called | `api.py:1045` |
| a Telegram update sent again | the answer is an immediate `{"ok": true}`, processing comes after, so Telegram has no reason to repeat | `api.py:1464` |
| the collector in several processes | `SET collector:slot 1 NX EX <interval>`: only one gets the slot | `collector.py:131` |
| the morning digest in several processes | `UPDATE … WHERE last_digest_on < today RETURNING chat_id`: each chat is taken by one process | `repository.py:359` |

The webhook is the best "before → after" example. Before, the key of a repeat was the signature, and the answer was `409`. But
a sender that did not get an answer in time repeats the delivery with a **new** time, hence with a new signature, and the scrape
ran a second time; and an exact repeat got `409`, and the sender considered the delivery failed. Now the sender
sends a delivery id (`X-Webhook-Delivery`, like `X-GitHub-Delivery`), the id is part of the signature, and the key of a repeat is the id.
An idempotent answer is **the same** answer, not an error: `t20` and `t21` in the
[run](request_lifecycle.md#webhook-replay) returned the `job_id` from `t19`. `409` remained only for the race "the second
delivery arrived while the first had not created the job yet"
(`test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice`,
`test_webhooks_api.py::test_exact_replay_returns_same_job`).

**Step:** 3 (`ON CONFLICT`), 8 (webhook), 9 (subscriptions, the collector slot, digest).

## Retry with a Pause { #retry }

**Where:**

| What | How many times | Pause | Where |
|---|---|---|---|
| registering the bot in Telegram | endlessly, until it answers (except `401`) | 1, 2, 5, 10, 30, then 30 s (`TELEGRAM_RETRY_DELAYS`) | `api.py:182–206` |
| an invalid model response | 1 retry, with the error text in the prompt | — | `analysis.py:120–132` |
| Gemini: the next model of the pool | to the end of the pool; only for the `RETRY_NEXT_MODEL` codes and network failures | — | `llm.py:141–200` |
| Anthropic | the SDK itself: `max_retries=2` | SDK | `llm.py:229` |
| `429` from Telegram in a mailing | 1 retry | `retry_after` from the Telegram response | `notify.py:66–67` |
| collector, the schedule loop | every minute (`TICK`); a failure of one task does not stop the loop | 60 s | `collector.py:294` |

**Why:** a temporary failure (network, quota) is no reason to return an error. But retrying without limit wastes money
(LLM) or slows things down (mailing). So every retry is limited, and where it is endless (registering the bot, the schedule),
it is in the background and does not block the API.

## Liveness and Readiness { #health }

**Where:** `api.py:612` `GET /health`: `{"status": "ok"}` without the database; `api.py:632` `GET /health/ready`: `SELECT 1` and
`PING`, otherwise `503`.

**Why:** the image's `HEALTHCHECK` asks `/health`: if PostgreSQL is down, restarting the API will not help, so the
container must not become "unhealthy". Compose (`depends_on: service_healthy`) asks `/health/ready`: nginx and the bot
have to start when the API can really answer. To the outside goes only `"ok"` or the name of the exception; the database address and
the error text are in the log. The answer without Redis is `503 {"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}}`
([Data Model](data_model.md#redis-down)).

**Step:** 10, [Docker Healthcheck without curl and Graceful Shutdown](../tutorials/10_docker/health_shutdown.md).

## Test Doubles { #test-doubles }

A stunt performer in a film. The scene is the same, the fall is real, but the star actor is not put at risk. And the double has to
behave like the actor, otherwise the scene comes out false.

**Where:** `FakeLLM` (`llm.py:295`) answers by a script (`FakeLLM(['{…}', LLMUnavailable('…')])`) and
remembers the prompts; `tests/telegram_twin.py` is a double of the Telegram Bot API with HTML rules, `403`, `429`;
fakeredis; `fake_scraper` (`tests/integration/conftest.py`); `FetchPolicy` with an explicit permission for a local server;
the `telegram` fixture (`BotHarness`) is the real bot dispatcher over the real API through `ASGITransport`.

**Why:** 609 tests without the network, a key or a real Telegram. A double is not a mock: it rejects invalid HTML
just like Telegram (`can't parse entities`), so a test catches a real escaping bug. In detail:
[What the Tests Check](test_map.md#doubles).

**Step:** 5 (fake servers), 7 (`FakeLLM`), 9 (the Telegram double).

## An API Client Instead of a Shared Database { #api-client }

A bank branch and a mobile app. Both show the same account, but the app has no key to the
vault: it asks the bank for data. The rules (transfer limit, identity check) are in one place, and the app
cannot "forget" them.

**Where:** `bot/client.py:229` `NewsHubClient` is an HTTP client with response models; `UserApi` (`bot/client.py:270`)
makes requests on behalf of a particular person; `TokenSigner` (`security.py:183`): the bot itself signs short JWTs with the
`bot` or `admin` role; `X-Bot-User` is the person's id. Webhook: `NewsHubClient("http://news_hub", signer,
transport=httpx.ASGITransport(app=app))` (`api.py:174`), polling: real HTTP to `API_URL`.

**Why:** in step 9 the bot at first worked with the database directly, and every API rule (limits, word check, who
is an admin) would have had to be duplicated in the bot. Now the bot is a client like the Mini App or Postman. This is the idea of **BFF**
(Backend for Frontend) turned inside out: not a separate backend for a client, but one backend and a thin client that only
translates "buttons" into HTTP. A run: an admin token on a service endpoint of the bot gives `403`, the bot's
client gives `201` ([Project Architecture → the bot](architecture.md#bot-client)).

??? question "Think: every button is now a JSON serialization there and back, although in webhook mode the bot lives in the same process. Is that not wasteful?"
    The waste is microseconds on JSON. The gain is **one** place for rules and checks, and also: the bot can be
    moved into a separate process (polling, the `bot` service) **without a single change in the code**, only by changing the transport. And the bot
    tests check the API at the same time: `BotHarness` runs real requests through all the middleware.

    The limit of this solution is speed, when there are very many requests, and complex transactions across several endpoints. A
    news bot is threatened by neither. An architecture test that will not let the bot import the database again:
    [How to Add New Code](extending.md#architecture-test).

**Step:** 9, [bot structure → the API client](../tutorials/09_telegram_bot/bot_structure.md#bot-api).

## Publish/Subscribe { #pub-sub }

A radio station. The announcer speaks into the microphone once, and all the receivers tuned to the wavelength hear it. The announcer does not
know how many there are or where they are. And if a receiver is off, the message for it is simply gone.

**Where:** `live.py:60` `publish_news`: `PUBLISH news:live <JSON>`; `live.py:96` `listen`, a background task of
`lifespan` in **every** API process: `SUBSCRIBE news:live` → `ConnectionManager.broadcast` to all the WebSocket clients
of that process. `NewsFanout` publishes after every scrape.

**Why:** the WebSocket connection of the Mini App lives in the memory of one process. If there are two API processes and the scrape happened
in the first, the clients of the second would learn nothing. A Redis channel connects the processes: whoever scraped publishes,
everyone who listens receives. In the [run](request_lifecycle.md#background) a `/ws/news` client received `type=news items=168`
right after `t03`.

??? question "Think: Redis Pub/Sub does not store messages: whoever was not listening at the moment of publishing missed it. Will the Mini App lose news?"
    It will lose a message, yes, but not news. The news is in the database; the channel only says "something new appeared, refresh
    the screen". A Mini App that reconnected after a break simply rereads `GET /api/news`. So the "fire and
    forget" of Pub/Sub is enough here.

    If every message were valuable in itself (a payment, an order), you would need **Redis Streams** or a
    queue with acknowledgement: the message stays until the receiver says "got it". In detail:
    [WebSocket → hub](../09_integrations/websockets.md#hub).

**Step:** 9.

## A Schedule Loop and a Slot { #scheduler }

An alarm clock and an "occupied" sign on a meeting room door. The alarm rings every minute, but you go to the
meeting room only if it is time and the sign is free. Whoever goes in hangs up the sign for an hour.

**Where:** `collector.py:294` `run_schedule` is a background task of `lifespan`: every `TICK = 60` s it calls each task
(`Collector`, `MorningDigest`). The task itself decides whether it is time: the collector by the slot `SET collector:slot NX EX`
(`collector.py:131`), the digest by `UPDATE … RETURNING` in the database (`ChatSettingsRepository.claim_due`).

**Why:** periodic scraping without a separate cron container and without Celery beat. And without duplicates, even when
there are several API processes: "it is time" is decided not by the clock of a process but by an atomic operation in Redis or the database. A failure of one
task does not stop the loop (`except Exception` + `logger.exception`).

??? question "Think: why is the first run `TICK` after the start and not immediately?"
    The comment at `collector.py:294` explains: first the API has to start completely. And a short run, a test with
    `lifespan` or a container check in CI, must not manage to touch the database from a background task. Otherwise a test
    that just starts the application and checks `/health` would suddenly begin collecting news from the network.

**Step:** 9, [FastAPI Scheduled Tasks without Celery or APScheduler](../tutorials/09_telegram_bot/scheduled_collector.md).

## When a Pattern Is Unnecessary { #when-not }

Every pattern is one more layer you have to read to understand the code. It pays off when it solves
an **existing** problem. News Hub deliberately does not use several "classic" solutions:

| What is missing | Why |
|---|---|
| an abstract `AbstractNewsRepository` + an in-memory fake | one implementation; tests on SQLite are fast and check real SQL |
| a separate `UnitOfWork` class | `AsyncSession` already is one; `get_db` draws the transaction boundary |
| a `services/` service layer for every action | most endpoints are "repository + check"; a use case is moved out when it gets a second caller (`analyze_news` has three entrances) |
| a task queue (Celery, RQ, arq) | the jobs are short, there is one process; `BackgroundTasks` + a status in Redis + the schedule loop are enough; the limit is described in [Project Architecture](architecture.md#inside-api) |
| an interface "for the future" with one implementation | `LLMClient` is justified: there really are two providers, and the tests need a third one, `FakeLLM` |
| a separate message broker (Kafka, RabbitMQ) | Redis Pub/Sub covers "refresh the screen"; Redis is already there |

## Where to Put New Code { #where }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0{"is it an action<br>in the bot?"}
    Q1{"does it know about HTTP:<br>request, status?"}
    Q2{"does it concern<br>every request?"}
    Q3{"does it write or read<br>the database?"}
    Q4{"does it check foreign<br>data?"}
    Q5{"does it parse a news<br>source?"}
    BT["bot/handlers.py + bot/client.py<br>and an endpoint in api.py"]
    EP["api.py<br>thin: parse, call, respond"]
    MWN["middleware.py"]
    RP["repository.py<br>a repository method"]
    MD["models.py · analysis.py<br>a Pydantic model"]
    PR["a new module<br>→ list[RawNews]"]
    SC["a use case function<br>without FastAPI: analysis, jobs, notify"]

    Q0 -- yes --> BT
    Q0 -- no --> Q1
    Q1 -- yes --> Q2
    Q2 -- yes --> MWN
    Q2 -- no --> EP
    Q1 -- no --> Q3
    Q3 -- yes --> RP
    Q3 -- no --> Q4
    Q4 -- yes --> MD
    Q4 -- no --> Q5
    Q5 -- yes --> PR
    Q5 -- no --> SC

    class Q0,Q1,Q2,Q3,Q4,Q5 decision
    class BT,EP,MWN step
    class RP,MD,PR,SC success
```

Concrete recipes with a list of files and tests: [How to Add an Endpoint, Migration or Bot Button in FastAPI](extending.md).

## What Next { #next }

[FastAPI Test Suite Example: What 617 Tests Really Check](test_map.md): how each of these patterns is checked and what is real in the tests.

**Official documentation:** [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends` and `Annotated` aliases; [Advanced Dependencies](https://fastapi.tiangolo.com/advanced/advanced-dependencies/): `scope`, `max_concurrency`; [SQLAlchemy: Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html): `commit`, `rollback`, `flush`.
