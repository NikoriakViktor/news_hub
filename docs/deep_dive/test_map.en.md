---
title: "FastAPI Test Suite Example: What 617 Tests Really Check"
description: "A FastAPI application's 617 tests explained: unit, integration, docker and llm, what is real and what is replaced, what each file catches and where it runs."
---

# FastAPI Test Suite Example: What 617 Tests Really Check

**In short.** Green tests guarantee only what they really check. So for every group ask what is replaced in it: with SQLite you know nothing about PostgreSQL, with a fake model nothing about the real API. Here there are 321 fast unit tests, 288 integration tests and 8 more that are run separately.

> News Hub Deep Dive · page 5 of 6. Code: [`steps/12_ci_cd/tests/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/tests),
> [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/pytest.ini),
> [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml).
> Theory: [Part VII. Testing an API](../07_testing/README.md), [step 5](../tutorials/05_api_testing/index.md).

> **What you will take away from this page.** You will know what is real and what is replaced in the 617 tests, and therefore what the tests
> **do not see**; what each of the 39 test files catches; which doubles stand in for the network, the model and Telegram; which
> tests are worth knowing by name; and where exactly the tests run, locally and in each of the seven CI jobs.

## The Task { #task }

Friday evening. Dmytro has changed one function in `events.py`: the way the weight of an event is calculated for
«Головне зараз» ("Top right now"). Local `pytest` is green. But Dmytro wants to know: did **at least one** test really check his change? And
did he break the bot that shows these same events?

617 tests in 39 files are too many to keep in your head. This page answers three questions:

1. **What is real in the tests and what is replaced**, and so what the tests do not see.
2. **What each file catches** and which modules it covers.
3. **Where the tests run**: locally and in each CI job.

??? question "Think: "all tests are green". What exactly does this guarantee, and what not?"
    It guarantees exactly what the tests **check**, and on the data and replacements they work with. If all
    tests talk to SQLite, a green `pytest` says nothing about PostgreSQL. If the model is `FakeLLM`, it says
    nothing about whether Gemini accepts our request format. If the test database is created with `create_all`, it says
    nothing about migrations.

    That is why the question "what is covered" always goes together with "what is it replaced with". For Dmytro the answer is
    [below](#modules): four test files import `events.py` directly, among them `test_event_rank.py`, which is exactly
    about the weight of an event.

## The Numbers { #numbers }

Everything comes from runs on the final code (the times are from one laptop, CI has different ones):

| Command | Result |
|---|---|
| `pytest --collect-only -m ""` | 617 tests: unit 321, integration 288, docker 6, llm 2 |
| `pytest -q` | `609 passed, 8 deselected in 42.24s` |
| `pytest -m unit -q` | `321 passed, 296 deselected in 4.43s` |
| `pytest -m integration -q` | `288 passed, 329 deselected in 40.13s` |
| `mypy --strict news_hub` | `Success: no issues found in 43 source files` |
| `pytest -m docker`, `pytest -m llm`, PostgreSQL, `supply-chain` | **not rerun** for this page; what they check is described [below](#ci) |

`8 deselected` in an ordinary run means 6 image tests and 2 real LLM calls: `pytest.ini` turns them off
by default (`addopts = -m "not llm and not docker"`).

??? question "Think: there are more unit tests than integration tests (321 against 288), but the unit tests pass in 4 s and the integration tests in 40. Where does such a difference come from?"
    A unit test calls one function: no application, no database, no HTTP. An integration test starts FastAPI with
    `lifespan`, creates tables, sends a request through all the middleware, writes to and reads from SQLite, and the bot tests also run
    aiogram through the Telegram double and the real API. On average, each such test is about ten times more expensive.

    Hence the order in CI: first `pytest -m unit` (it fails within seconds if something basic is broken), then everything.
    And hence the rule for new tests: logic that can be checked with a function should be checked with a function
    ([Unit and Integration Tests](../tutorials/05_api_testing/test_layers.md)).

## How the Tests Are Divided { #layers }

The marker is set by the **folder**, not by a decorator in every file (`tests/conftest.py`):

```python title="tests/conftest.py (fragment)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """The marker comes from the folder name: no need to remember @pytest.mark.unit in every file."""
    for item in items:
        for layer in ("unit", "integration", "docker"):
            if f"{Path('tests') / layer}" in str(item.path):
                item.add_marker(getattr(pytest.mark, layer))
```

The tests in `tests/live/` set the `llm` marker themselves. How this came about: [step 5](../tutorials/05_api_testing/test_layers.md).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    U["unit · 321<br>a function or a class"] --> I["integration · 288<br>API + database + Redis + bot"]
    I --> D["docker · 6<br>image and container"]
    I --> L["live · 2<br>a real model"]
    CI["CI: smoke.sh<br>the whole stack through nginx"] -.-> D

    class U success
    class I step
    class D,CI decision
    class L warning
```

### What Is Real and What Is Replaced { #what-is-real }

A test is like a rehearsal of a play. The scenery may be made of cardboard, but if an actor forgets the lines, you see it at once.
It is important to know what is **cardboard** at the rehearsal: that is exactly where the premiere can go wrong.

| Layer | Real | Replaced | What it therefore does not see |
|---|---|---|---|
| `unit` | the code of one function or class; `fakeredis` in the breaker and cache tests | the network (a mock of `session.get`), the database, `FakeLLM`, pages are HTML and RSS fixtures | SQL, the order of middleware, `Depends` |
| `integration` | the whole FastAPI application: middleware, `Depends`, `lifespan`, SQL on SQLite (or PostgreSQL), aiohttp against local servers, aiogram against the double, the bot through the real API, WebSocket | the database is in-memory SQLite with `create_all`, Redis is fakeredis, the LLM is `FakeLLM`, Telegram is the double, rbc.ua is `fake_scraper`, world feeds and Google News are saved responses | migrations, nginx, the image, real providers |
| `docker` | `docker build`, `docker run`, `docker stop`, `alembic upgrade head` on a volume | nothing is replaced, but there is no PostgreSQL or nginx | Compose, networks, nginx |
| `live` | a real Gemini (or Anthropic) | — | — (this is what we pay for) |
| CI `smoke.sh` | the whole Compose stack through nginx: PostgreSQL, Redis, `migrate`, `api`, `nginx`, WebSocket, Mini App | `.env` with random secrets | Telegram, LLM |

The main boundary: **the tests do not apply migrations**. The test database is created by `Base.metadata.create_all`
([Data Model](data_model.md#migrations)). Migrations are caught by `alembic check` in CI, `test_migrations_run_on_a_volume`
and `migrate` in the smoke test.

## Fixtures and Doubles { #fixtures }

`tests/integration/conftest.py` is the heart of the integration tests. It sets the environment variables **before** importing
the application (`REDIS_URL`, `JWT_SECRET`, `ADMIN_PASSWORD_HASH` with 4 bcrypt rounds instead of 12, `WEBHOOK_SECRET`) and
replaces three dependencies (`TestDatabase.install`). The default database is in-memory `sqlite+aiosqlite://` with
`StaticPool` (one connection per test: in-memory SQLite lives as long as the connection is open).

| Fixture | What it gives | What it replaces |
|---|---|---|
| `html` (`tests/conftest.py`) | `html("demo_newsline")` → the contents of `tests/fixtures/demo_newsline.html` | the network for the parser |
| `anon` | a `TestClient` **without** a token: "anyone on the internet" | `get_db` → the test database, `get_session_factory` → the same database for background jobs, `get_scrapers` → `fake_scraper`; `app.state.llm = FakeLLM()`; `flushdb` |
| `client` | the same `TestClient`, but with `Authorization: Bearer <admin token>` | — |
| `aclient` | `httpx.AsyncClient` + `ASGITransport`, admin; `lifespan` is started by hand | the same as `anon` |
| `fake_llm` | a `FakeLLM` with a script: `fake_llm.replies.extend([...])`, the prompts are in `fake_llm.calls` | `get_llm_client` |
| `twin` | a double of the Telegram Bot API on `127.0.0.1` | api.telegram.org |
| `telegram` | `BotHarness`: the real bot dispatcher; the data comes from **the same API** through `NewsHubClient` + `ASGITransport` over the test database; `say("/news")` is a message, `press(...)` is a button press | `app.state.bot` is a bot on the double (notifications after a scrape go there) |
| `bot_api` | `aclient` with the bot enabled on the double, as after `lifespan` with `BOT_TOKEN` and a webhook | `app.state.bot`, `dispatcher`, `telegram` |

??? question "Think: the `telegram` fixture could simply give the bot a test database session, which is simpler and faster. Why run every button through an HTTP client?"
    Because this is how the bot really works: it is an [API client](architecture.md#bot-client). A test that gave the bot a session
    directly would check code that does not exist in production. This way, every bot test also checks the endpoint,
    the token with the `bot` role, the per-person limit, and the response models in `bot/client.py`. For example,
    `test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` is possible only because `/scrape` in the bot really
    goes through the API's `rate_limit`.

### Doubles Instead of Mocks { #doubles }

A mock is a mannequin: it stands where it is needed and says what you wrote for it. A double is an understudy who knows the rules
of the game: it answers a wrong move the same way the real player would.

| Double | Where | What it reproduces | What it catches that a mock would not |
|---|---|---|---|
| `FakeLLM` | `news_hub/llm.py:295` | a script of replies and exceptions, `demo_reply` from the title; with `name ≠ "fake"` the API treats it as a real model | how many times and with what prompt the model was called (`test_analysis.py::test_injection_does_not_change_instructions`) |
| Telegram double | `tests/telegram_twin.py` | the Bot API format, `401`, `403 bot was blocked`, `429 retry_after`, HTML rules, 4096 characters, webhook delivery with the secret header | invalid HTML in a bot reply (`test_bot_formatting.py::test_twin_follows_html_rules`), a cut in the middle of a tag (`test_old_split_cuts_inside_markup`) |
| local aiohttp server | `tests/integration/test_scraper_server.py`, `test_search_world.py` | real connections, statuses, timeouts, bytes | a page with one broken UTF-8 byte brought down the whole scrape (`test_undecodable_page_does_not_kill_scrape`): a mock of `text()` does no decoding |
| local RSS server + `FetchPolicy` | `tests/integration/test_sources_ssrf.py` | redirects, content types, size | a redirect to an internal address is checked again (`test_redirect_is_checked_again`) |
| saved responses of live sites | `tests/fixtures/feeds/` (captured 10.12.2026) | RSS/Atom of world feeds, Google News results | parsing of real markup rather than invented markup |
| fakeredis | `REDIS_URL=fakeredis://` | Redis commands in the process memory, pub/sub | — but **not** race conditions: fakeredis does not give control back to the event loop |

The limit of fakeredis is documented in the test itself: `test_async_api.py::test_concurrent_requests_hit_rate_limit_exactly`
sends 10 requests at once and expects exactly 5 × `422` + 5 × `429`. A "naive" counter (`GET`, then `SET`) would
also pass on fakeredis; only a real Redis (`TEST_REDIS_URL`) catches it.

## What Each File Catches { #files }

The counts come from `pytest --collect-only` (parametrized tests are counted separately). The step is where the file first appeared.
This table is a reference: look up your module in it rather than reading it straight through.

### `tests/unit/` — 321 { #unit }

| File | Tests | Step | What it catches |
|---|---|---|---|
| `test_parser.py` | 9 | 5 | the two strategies of `parse_rbc_news` (containers, links), the real rbc.ua markup, what the parser skips |
| `test_models.py` | 28 | 5 | `NewsItem`: fields from the URL, time formats, invalid values, `is_rbc_host` (`fakerbc.ua`), `frozen`, the snapshot is valid |
| `test_pipeline.py` | 2 | 5 | the "parser → model" pipeline on both fixtures: every parsed news item passes `NewsItem` |
| `test_scraper.py` | 6 | 5 | `fetch_one` under a mock: network errors → page error, merging pages without duplicates, `patch` where it is used |
| `test_pravda.py` | 18 | 6 | the specification for the AI: RSS in feed order, clean fields, Kyiv time, no network, boundary domains |
| `test_pravda_review.py` | 3 | 6 | what the review of the AI's code found: the category "2026", an empty `pubDate`, the time zone database on Windows |
| `test_llm.py` | 46 | 7 | the Gemini pool (next model, 4xx means stop at once, network), Anthropic and Claude, `FakeLLM`, breaker (threshold, closing, simultaneous failures, without Redis), `make_llm` from env |
| `test_analysis.py` | 20 | 7 | `NewsAnalysis`, one retry (× 7 invalid replies), tokens of both attempts, an injection in the title, cache and `PROMPT_VERSION` |
| `test_security.py` | 25 | 8 | bcrypt, a token there and back, expired, forged, settings from env, a truncated hash at startup, `LoginGuard`, Telegram admins and a startup error for a bad `BOT_ADMIN_IDS` |
| `test_safe_fetch.py` | 35 | 8 | `is_public_ip`, dangerous URLs, IPv4 inside IPv6, an explicit `FetchPolicy` |
| `test_webhooks.py` | 15 | 8 | the HMAC signature returns the delivery id, rejected signatures, `claim_delivery` accepts the same delivery once, the Telegram secret |
| `test_bot_formatting.py` | 33 | 9 | `esc`, `link`, `split_message`, `normalize_keyword`, `matches`, the double's HTML rules, `BotSettings` |
| `test_bot_input.py` | 38 | 9 | pure functions of the bot front end: text parsing (`/news 3` = «новини 3» ("news 3") = the button), «15 хв тому» ("15 min ago") in Kyiv time, the Mini App `initData` signature, `Origin` for WebSocket, environment variables of the new features |
| `test_search_sources.py` | 28 | 9 | the site registry, the `en` language, generic RSS/Atom parsing, search query expansion |
| `test_lead.py` | 12 | 9 | the lead from a site feed or an article page: pure functions, no network |
| `test_event_rank.py` | 3 | 9 | «Головне зараз» ("Top right now"): the weight of an event (`events.score`, `events.rank`) on in-memory `NewsRow` rows, without a database |

### `tests/integration/` — 288 { #integration }

| File | Tests | Step | What it catches |
|---|---|---|---|
| `test_api.py` | 18 | 5 | the list and filters, `422`, scraping a snapshot, a repeated scrape adds nothing, OpenAPI; a body that is too large → `413` (step 8) |
| `test_crud.py` | 9 | 5 | `201` with fields from the URL, `409` for the same url, `PATCH` of only the fields sent, case-insensitive and literal search, `GROUP BY`, **a failed COMMIT is `500`, not `200`** |
| `test_db.py` | 4 | 5 | the **real** `get_db` (not a copy from conftest): COMMIT, ROLLBACK; the PostgreSQL branch in `make_engine` |
| `test_redis.py` | 17 | 5 | `X-Request-ID`, MISS → HIT, a write clears the cache, `409` does not, `429` with `Retry-After`, a limit key without TTL "heals", a background job done / failed; Redis unavailable: the feed and writes go to the database, the scrape limit is fail-open, admin login is `503`, `/health/ready` is `503`; `500` with `X-Request-ID` |
| `test_async_api.py` | 3 | 5 | the same API through `httpx.AsyncClient`, simultaneous requests and the rate limit |
| `test_scraper_server.py` | 5 | 5 | a real aiohttp against a local server: `gather` is parallel, the queue is not, `403`, timeout, a broken byte |
| `test_analyze_api.py` | 16 | 7 | analysis through the API: `db` / `cache` / `llm`, `force`, `502`, `503` without a key, breaker `503` with `Retry-After`, a batch job, the analysis limit |
| `test_admin_api.py` | 49 | 8 | **every** route outside `PUBLIC` requires a token; anonymous → `401`, `403` for another role, an expired and an unsigned token, password guessing → `429`, `LoginGuard`, `Cache-Control: no-store`, security headers on every response, `DOCS_ENABLED`, `503` without settings |
| `test_sources_ssrf.py` | 14 | 8 | RSS sources: dangerous addresses are not saved, redirects are checked again, not RSS → `502`, names that resolve to the inside |
| `test_webhooks_api.py` | 9 | 8 | a signed webhook without JWT, rejected ones, an exact repeat → `200` with the same `job_id`, a resent delivery with a new signature does not start a second scrape, the signature is checked **before** JSON |
| `test_bot.py` | 41 | 9 | real aiogram, "Telegram" is the double, the data is the API through `ASGITransport`: commands and buttons, FSM forms, subscriptions, `/scrape` only for the admin and with the same scrape limit as the API, escaping, the rate limit answers once |
| `test_bot_api.py` | 12 | 9 | token roles, `X-Bot-User` splits the limit only with the bot token, subscriptions, chat settings, honest answers without a model, "simpler", questions, the digest, Mini App (`initData`), the collector once per interval and with the scrape limit, the schedule survives a failed job |
| `test_notify.py` | 6 | 9 | fresh news goes to subscribers once, `403` → subscriptions deleted, `429` → retry, many matches give several valid messages |
| `test_telegram_webhook.py` | 10 | 9 | `lifespan` sets the webhook and does not delete it, a wrong secret is `401`, not an update is `400`, **the API starts while Telegram is down** |
| `test_topics_events.py` | 13 | 9 | "Silence instead of a flood" (topics in your own words) and "One event, one card": `insert_new` → COMMIT → `fanout_for`, the same path as in a scrape |
| `test_events_top.py` | 13 | 9 | Mini App: «Головне зараз» ("Top right now"), the timeline of an event, «🔍 Що кажуть джерела» ("What the sources say") |
| `test_search_world.py` | 22 | 9 | search («біткоїн» → «Біткоїну» (forms of "bitcoin"), bitcoin, the network) and world feeds with translation, on saved responses; web search without Redis has no limit |
| `test_descriptions.py` | 8 | 9 | a short description in the feed: the lead, a description from the model during a scrape, backfilling old news, display in the bot |
| `test_analytics.py` | 9 | 9 | «📊 Аналітика» ("Analytics"): fixed data → exact numbers, the endpoint, the cache, daily snapshots, checking the numbers in the model's text |
| `test_live.py` | 7 | 9 | WebSocket `/ws/news`: after a scrape the clients receive the news, a disconnected client does not break the broadcast, nothing new means nothing sent, a foreign `Origin` is rejected, the connection limit |
| `test_health.py` | 3 | 10 | `/health/ready`: the database and Redis answer; the database is down → `503`, but the process is alive; Redis is down → `503` |

### `tests/docker/` and `tests/live/` { #docker-live }

| File | Tests | Step | What it catches |
|---|---|---|---|
| `docker/test_image.py` | 6 | 10 | the image has no `.env`, `.venv`, database or cache; no dev dependencies; the user is not root and cannot change the code; the healthcheck is `healthy`; `docker stop` shuts down correctly; migrations on a volume |
| `live/test_llm_live.py` | 2 | 7 | a real model accepts the request format and returns a valid `NewsAnalysis` |

Outside these folders there are `tests/telegram_twin.py` (the double, step 9; it also runs on its own, `python -m tests.telegram_twin`,
the `twin` service in Compose) and `tests/factories.py`.

## Module → Tests { #modules }

Which test files import each module **directly**: the output of
[`examples/deep_dive/test_imports.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/test_imports.py)
(the `ast` module, like the graph on the [Project Architecture](architecture.md#imports) page):

```text
$ python examples/deep_dive/test_imports.py steps/12_ci_cd
analysis          4  test_analysis, test_llm, test_llm_live, test_search_world
analytics         2  test_analytics, test_events_top
api              21  conftest, test_admin_api, test_analytics, test_analyze_api, test_api, test_async_api, test_bot, test_bot_api, test_crud, test_db, test_descriptions, test_events_top, test_health, test_live, test_notify, test_redis, test_search_world, test_sources_ssrf, test_telegram_webhook, test_topics_events, test_webhooks_api
assist            2  test_analytics, test_events_top
bot.__main__      0  —
bot.client        3  conftest, test_bot, test_descriptions
bot.factory       3  conftest, test_bot, test_bot_api
bot.formatting    4  test_bot, test_bot_formatting, test_bot_input, test_descriptions
bot.handlers      1  test_bot
bot.keyboards     0  —
bot.middlewares   0  —
bot.parsing       1  test_bot_input
bot.settings      4  conftest, test_bot_api, test_bot_formatting, test_bot_input
bot.views         1  test_descriptions
cache             1  test_health
collector         5  test_bot_api, test_bot_input, test_descriptions, test_events_top, test_search_world
db                4  conftest, test_crud, test_db, test_health
describe          1  test_search_world
digest            0  —
events            4  test_bot_input, test_event_rank, test_events_top, test_topics_events
jobs              0  —
lead              2  test_descriptions, test_lead
live              1  test_bot_input
llm              12  conftest, test_analysis, test_analytics, test_analyze_api, test_bot, test_bot_api, test_descriptions, test_events_top, test_llm, test_llm_live, test_search_world, test_topics_events
middleware        8  test_admin_api, test_analyze_api, test_async_api, test_bot, test_bot_api, test_events_top, test_redis, test_search_world
models           13  test_analysis, test_bot, test_bot_api, test_bot_input, test_descriptions, test_lead, test_models, test_pipeline, test_pravda, test_pravda_review, test_search_sources, test_search_world, test_topics_events
notify            5  test_bot, test_bot_api, test_bot_formatting, test_descriptions, test_notify
parser            4  conftest, factories, test_parser, test_pipeline
repository        8  test_bot, test_bot_api, test_bot_formatting, test_bot_input, test_descriptions, test_notify, test_search_world, test_topics_events
rss               5  test_lead, test_pravda, test_pravda_review, test_search_sources, test_sources_ssrf
safe_fetch        4  test_lead, test_safe_fetch, test_search_world, test_sources_ssrf
scraper           5  conftest, test_api, test_redis, test_scraper, test_scraper_server
search            2  test_search_sources, test_search_world
security          6  conftest, test_admin_api, test_bot_api, test_search_world, test_security, test_topics_events
sites             2  test_search_sources, test_search_world
snapshot          4  test_analysis, test_bot, test_llm_live, test_models
tables            5  test_analytics, test_db, test_event_rank, test_events_top, test_topics_events
topics            1  test_topics_events
webapp_auth       2  test_bot_api, test_bot_input
webhooks          2  test_webhooks, test_webhooks_api
websearch         3  test_lead, test_search_sources, test_search_world
```

??? question "Think: `jobs`, `digest`, `bot.middlewares`, `bot.keyboards` have zero direct imports. So are they not tested?"
    They are tested **through the API or the bot**. Nobody imports `jobs.py`, but `POST /api/scrape/jobs` in
    `test_redis.py`, `test_analyze_api.py`, `test_webhooks_api.py` runs exactly `run_scrape_job` and
    `run_analyze_job`. `bot.middlewares` and `bot.keyboards` work in every test of `test_bot.py` (the dispatcher
    is assembled by `create_dispatcher`). `digest.py` is used in `GET /api/digest` and in the digest button of the bot.

    This output shows only **direct** imports: it is the lower bound of coverage, not the full picture. The full one would come from
    `pytest --cov` (not set up in the project). The only module that no test really runs is
    `bot/__main__.py`: it only puts together what is tested separately (`create_bot`, `create_dispatcher`, `make_redis`,
    `load_admin_settings`) and calls `dp.start_polling`. It is checked by hand on the double.

## Tests That Catch What You Cannot See { #notable }

A few tests are worth knowing by name: each one appeared after a real bug or to prevent one:

| Test | What it catches |
|---|---|
| `test_crud.py::test_failed_commit_is_500_not_200` | without `scope="function"`, the COMMIT would happen **after** the response: the client would get `200`, and there would be no data |
| `test_admin_api.py::test_every_other_endpoint_requires_admin` | goes through all the routes in `app.routes`; a new endpoint without `require_admin` / `require_bot` / `require_reader` and without an entry in `PUBLIC` is a red test |
| `test_redis.py::test_rate_limit_key_without_ttl_heals` | a limit key without TTL (the process crashed between `INCR` and `EXPIRE`) does not block the client forever |
| `test_redis.py::test_failed_write_keeps_cache` | `409` does not clear the cache |
| `test_async_api.py::test_concurrent_requests_hit_rate_limit_exactly` | a race on the counter, only on a real Redis |
| `test_security.py::test_truncated_hash_fails_at_startup` | a `$2b$12` truncated by an unquoted `.env` is an error at startup, not a `500` at login |
| `test_telegram_webhook.py::test_api_starts_while_telegram_is_down` | an unavailable Telegram does not stop the API from starting (step 11) |
| `test_scraper_server.py::test_undecodable_page_does_not_kill_scrape` | one broken UTF-8 byte does not lose the news of the other pages |
| `test_bot_formatting.py::test_old_split_cuts_inside_markup` | the old "every N characters" split cut `<b>…</b>` in half: Telegram would reject both parts |
| `test_pravda_review.py::test_item_without_category_is_not_named_after_year` | the AI's code took the second URL segment for pravda.com.ua too → the category "2026" |
| `test_admin_api.py::test_login_lockout_counts_failures_per_name_from_any_address` | a per-address limit does not see guessing from a thousand addresses: 20 failures for one name close the login even with the correct password, but not for another name |
| `test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice` | the old protection (the key was the signature) let through a repeat with a new time: the scrape ran twice |
| `test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` | `/scrape` in the bot does not get around the API's scrape limit |
| `test_bot_api.py::test_bot_user_header_splits_the_limit_only_with_bot_token` | `X-Bot-User` without the bot token is ignored, otherwise anyone could get around the limit by inventing ids |

## The Same Tests on Real Servers { #real-servers }

The integration tests can work both with SQLite + fakeredis and with PostgreSQL + Redis: the addresses are taken from
`TEST_DATABASE_URL` and `TEST_REDIS_URL`:

```bash
docker run -d --rm --name pg -e POSTGRES_DB=news_hub_test -e POSTGRES_USER=news -e POSTGRES_PASSWORD=news \
    -p 127.0.0.1:5432:5432 postgres:16-alpine
docker run -d --rm --name redis -p 127.0.0.1:6379:6379 redis:7-alpine
export TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test
export TEST_REDIS_URL=redis://localhost:6379/15            # database 15 is flushed before every test
DATABASE_URL=$TEST_DATABASE_URL alembic upgrade head && DATABASE_URL=$TEST_DATABASE_URL alembic check
pytest -q
```

This is how the `postgres` job works in CI. The run on PostgreSQL was not repeated for this edition of the page: here are only
the commands, CI gives the result.

!!! warning "The machine clock and `401 недійсний токен`"
    On a previous version of the project, tests with a token occasionally failed on PostgreSQL with `{'detail': 'недійсний токен'}` ("invalid token"):
    a different test each time, while each one passed on its own. The cause was not in the code but in the clock: under WSL2 the system time
    jumped backwards, and PyJWT rejected a token whose `iat` (time of issue) was "in the future"
    (`ImmatureSignatureError`, a subclass of `InvalidTokenError`). The code now takes this into account: `decode_token`
    (`security.py:203`) passes `leeway=CLOCK_SKEW_SECONDS` (10 s), and the comment at `security.py:51` explains why:
    a bot in another container or a process on another core may have a clock that is slightly behind. If `401` still
    appears, compare `time.time()` with `time.monotonic()` in a loop.

## CI: Which Tests Run Where { #ci }

`.github/workflows/news_hub.yml` runs on every PR that changes `steps/12_ci_cd/**`, the workflow itself or
`.gitleaks.toml`, and on a push to `main`. There are seven jobs, and each answers **its own** question:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    T["tests<br>Python 3.11 · 3.13"] --> D["docker<br>image + smoke"]
    T --> P["publish<br>ghcr.io"]
    M["min-versions<br>uv lowest-direct"] --> P
    PG["postgres<br>Alembic + PostgreSQL"] --> P
    TY["types<br>mypy --strict"] --> P
    SC["supply-chain<br>lock · pip-audit · gitleaks"] --> P
    D --> P
    P --> MAIN{"push to main?"}
    MAIN -->|"yes"| IMG["image<br>sha + latest"]
    MAIN -->|"no"| SKIP["skipped<br>PR"]

    class T,M,PG,TY,SC step
    class D decision
    class P success
    class MAIN decision
    class IMG success
    class SKIP warning
```

| Job | What it runs | Which tests | What it catches that the others do not |
|---|---|---|---|
| `tests` (matrix 3.11, 3.13) | `pytest -m unit -q`, then `pytest -q` | 321, then 609 | syntax and behavior on the oldest and the newest Python |
| `min-versions` | `uv pip install --resolution lowest-direct -r requirements-dev.txt`, `pytest -q` | 609 | the lower bounds in `requirements.txt` are untrue (this is how, in step 5, a defect of `parser.py` with `beautifulsoup4 4.12` was found) |
| `postgres` | `alembic upgrade head`, `alembic check`, `pytest -q` with `TEST_DATABASE_URL` / `TEST_REDIS_URL` | 609 | migrations, PostgreSQL SQL, races on a real Redis |
| `types` | `mypy --strict news_hub` | — | types (43 files) |
| `supply-chain` («залежності й секрети», "dependencies and secrets") | `uv pip compile … --generate-hashes` + a check that `requirements.lock` has not changed; `uvx pip-audit==2.10.1 -r requirements.lock --require-hashes`; gitleaks v8.30.1 (in Docker) over the **whole** git history with `.gitleaks.toml` | — | `requirements.lock` has drifted from `requirements.txt`; a known vulnerability in any of the 69 packages of the image; a secret in any commit, even one deleted by the next commit |
| `docker` (`needs: tests`) | `pytest -m docker -q`, `scripts/make_env.py`, `scripts/smoke.sh` | 6 + smoke | the image, Compose, nginx, `migrate`, ports open to the outside, WebSocket through nginx |
| `publish` (`needs:` all six, only on a push to `main`) | `docker/build-push-action` → `ghcr.io/<owner>/<repository>/news_hub` | — | — |

??? question "Think: `tests` and `postgres` run the same 609 tests. Is that not double work?"
    The tests are the same, but the **world** is different. `tests` uses in-memory SQLite and fakeredis: it is fast and checks the logic on two
    versions of Python. `postgres` uses a real PostgreSQL 16 and Redis 7: it catches what SQLite does not see (a different
    `ON CONFLICT` dialect, time types with a time zone, a race on the counter that fakeredis does not reproduce), and it applies
    the migrations before the tests. One set of tests, two databases: a cheap way to check that the code really does not depend on the database.

`smoke.sh` is another 12 checks on top of the tests: readiness through nginx, `/nginx-health`, admin login, a write without a token
→ `401`, scraping a snapshot → `news_saved: 168`, `{"count":168}` in PostgreSQL, `/docs` → `404` (`DOCS_ENABLED=false`),
`X-Content-Type-Options: nosniff` through nginx, `Server: nginx` without a version, WebSocket `/ws/news` through nginx →
`101`, Mini App `/app` → `200`, the database and Redis without ports open to the outside.

`.gitleaks.toml` holds the default gitleaks rules plus exceptions for teaching values. Each exception is
a specific value, not a whole folder: gitleaks will still find a real secret in `tests/` or `docs/`. Why the jobs are exactly these
and in this order: [step 12](../tutorials/12_ci_cd/what_to_check.md),
[GitHub Actions needs: Job Order and Parallel Jobs](../tutorials/12_ci_cd/order_and_parallel.md).

## Reference { #reference }

| Question | Answer |
|---|---|
| how many tests | 617: unit 321, integration 288, docker 6, llm 2; an ordinary run gives `609 passed, 8 deselected` |
| what is replaced in the integration tests | in-memory SQLite, fakeredis, `FakeLLM`, the Telegram double, `fake_scraper`, saved feeds |
| what the tests do not see | migrations (CI catches them), nginx, real providers |
| who tests the bot | `test_bot.py` through `BotHarness`: aiogram + the double + the real API |
| CI | 7 jobs; `publish` only after the other six and only on a push to `main` |

## What Next { #next }

[How to Add an Endpoint, Migration or Bot Button in FastAPI](extending.md): which of these tests your change will touch and which ones you need to add.

**Official documentation:** [Testing](https://fastapi.tiangolo.com/tutorial/testing/): `TestClient`; [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/): `dependency_overrides`; [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html): preparing data.
