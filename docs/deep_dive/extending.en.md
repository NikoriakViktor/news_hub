---
title: "How to Add an Endpoint, Migration or Bot Button in FastAPI"
description: "Recipes for changing a finished FastAPI project: a new source, an endpoint, a bot action, a migration, an environment variable and a layer test."
---

# How to Add an Endpoint, Migration or Bot Button in FastAPI

**In short.** Start any change with a test, then write the code and check the result. For a new endpoint go through the list: a repository method, a model, access rights, route order, the cache and the request limit. A bot button needs an endpoint too, because the bot takes data only from the API.

> News Hub Deep Dive · page 6 of 6. Code: [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd),
> the rules: [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md),
> the skill: [`.claude/skills/add-news-source/SKILL.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/skills/add-news-source/SKILL.md).

> **What you will take away from this page.** Six recipes for the most common changes (a new source, an endpoint, a bot
> action, a migration, an environment variable, a layer test), with the list of files, the order of actions and the tests
> that the change touches. The migration and layer test recipes were walked through on a copy of the final version: all
> the outputs are real.

## The task { #task }

Taras offers to help with the bot. Dmytro gives him a task: "Add a "Pinned news" button to the bot." It looks like one
handler. But a bot button is a request to the API, so an endpoint is needed; a write endpoint means a token, the `PUBLIC`
list in a test, the cache invalidation condition in middleware; the pinning has to be stored somewhere, which is a column
and a migration. One line in the task, six files in the code.

??? question "Think: why do you have to change so many places in News Hub for one button? Is this a sign of bad architecture?"
    On the contrary: it is the price of every rule living **in one place**. Only the API checks the rights, so the bot
    cannot "forget" a check. Only middleware resets the cache, so no endpoint can forget to reset it. Only a migration
    changes the database schema, so the server and the tests cannot drift apart.

    Bad architecture is when for one button you have to change **one** place, but then it turns out that the bot has its
    own copy of the rights check, which has drifted away from the API. Here there are more places, but each of them is
    obvious, and each is guarded by a test. The recipes below are exactly this list.

Below are recipes for the most common changes: what to change, in which order, and which tests the change touches (or
should touch). The order in every recipe is the same as in the steps of the book: **test → change → result → rule**.

## A new news source { #news-source }

First decide **what kind** of source it is: the amount of work depends on it. Since step 9 all source sites are described
in one registry, `news_hub/sites.py`:

```python title="news_hub/sites.py (fragment)"
@dataclass(frozen=True)
class Site:
    domain: str                      # without www; subdomains also belong to the site (auto.rbc.ua)
    name: str                        # how to show it to people
    lang: Lang                       # the original language, if the headline itself does not say
    group: Group
    feed: str | None = None          # the RSS/Atom feed that the collector reads (None: the page parser collects)
    category: str | None = None      # one category for the whole site; None: from the section in the address


SITES: tuple[Site, ...] = (
    Site("rbc.ua", "РБК-Україна", "uk", "ua"),
    Site("pravda.com.ua", "Українська правда", "uk", "ua", "https://www.pravda.com.ua/rss/view_news/"),
    …
    Site("bbc.co.uk", "BBC News", "en", "world", "https://feeds.bbci.co.uk/news/world/rss.xml", "Світ"),
    …
)

ALLOWED_DOMAINS: tuple[str, ...] = tuple(site.domain for site in SITES)
FOREIGN_FEEDS: tuple[str, ...] = tuple(site.feed for site in SITES if site.group != "ua" and site.feed)
```

A registry is like the list of suppliers in a restaurant: the cook does not accept food from anyone who knocks on the
door, only from those on the list. Adding a supplier is one line in the list, not a new check in every kitchen. These take
data from it: `NewsItem` (`only_allowed`, `models.py:136`: whether the domain is allowed, the default language and
category), the collector (which feeds to read), the API (the `group` filter) and the bot (the buttons
`🇺🇦 Україна / 🌍 Світ / ₿ Крипто`: Ukraine, World, Crypto).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"RSS 2.0, RSS 1.0<br>or Atom?"}
    Q2{"domain already<br>in SITES?"}
    Q3{"collect through<br>POST /api/scrape?"}
    A["nothing in the code:<br>POST /api/sources + /fetch"]
    B["a Site entry in sites.py<br>+ a saved feed + a test"]
    C["your own parser → list[RawNews]<br>+ fixture + tests"]
    D["ScrapeRequest, collect,<br>only_rbc — a security decision"]

    Q1 -- yes --> Q2
    Q2 -- yes --> A
    Q2 -- no --> B
    B --> A
    Q1 -- no --> C
    C --> Q3
    Q3 -- yes --> D
    Q3 -- no --> B

    class Q1,Q2,Q3 decision
    class A success
    class B,C step
    class D warning
```

### Case 1. One more RSS or Atom feed { #rss }

There is already a parser for it. But there are two different entrances, and you should know both:

- **the scheduled collector** reads `FOREIGN_FEEDS` (all `feed` entries of the registry, except the `ua` group) with the
  general `parse_feed` (`rss.py:98`: RSS 2.0, RSS 1.0, Atom), and the Ukrainian RSS sources from the `sources` table with
  `parse_pravda_rss` (`rss.py:125`);
- **the admin through the API**: `POST /api/sources` + `POST /api/sources/{id}/fetch` (`api.py:1325`): downloading
  through `safe_fetch`, parsing with `parse_pravda_rss`.

A news item from a new domain does not pass `NewsItem`: `only_allowed` (`models.py:136`) rejects it with the reason
`очікуємо новину з rbc.ua, pravda.com.ua, epravda.com.ua або світового сайту з реєстру (sites.py)` ("we expect a news
item from rbc.ua, pravda.com.ua, epravda.com.ua or a world site from the registry (sites.py)"), in the `rejected` part of
the report.

| What | File | What to do |
|---|---|---|
| a sample of the feed | `tests/fixtures/feeds/<site>.xml` | save the real feed: tests do not go to the network (eight world feeds were saved this way on 10.12.2026) |
| a pipeline test | `tests/unit/test_search_sources.py::test_saved_live_feeds_parse_and_validate` | add the name to `parametrize`: fixture → `parse_feed` → `validate_news`, all news valid, language and category from the registry |
| a registry test | `tests/unit/test_search_sources.py::test_registry` | it has `len(FOREIGN_FEEDS) == 8`: a new world site with a feed turns the test **red**, and that is right: update the number consciously |
| border domains | `tests/unit/test_search_sources.py::test_unknown_sites_rejected`, `tests/unit/test_pravda.py::test_allowed_hosts` | `www.<domain>` yes; `fake<domain>`, `<domain>.evil.com` no |
| the entry | `news_hub/sites.py` `SITES` | `Site(domain, name, language, group, feed, category)`; an exact match or a subdomain is already done by `matches_domain` |

After this, `POST /api/scrape` does **not** start accepting the new domain: pages for it are checked by a separate
function, `is_rbc_host`, and this is fixed by the test `test_pravda.py::test_scrape_request_still_accepts_only_rbc_pages`.

??? question "Think: a new site with a feed gets into the collector as soon as it is written into `SITES`. Why is this risky?"
    The collector will read it **every interval** on every server, and may call the model for the new news (description,
    headline translation). A feed with a hundred news is a hundred records in the database at once and a bill for the
    model.

    That is why the collector takes only the `FOREIGN_PER_FEED` newest news from each world feed, and all world feeds are
    switched off with one variable, `FOREIGN_FEEDS=off`. Before adding a feed, check it with a live request through
    `safe_fetch`: that is how the docstring of `sites.py` records how many `<item>` each of the eight gives.

### Case 2. Another format: an HTML page or its own API { #html-source }

This is the recipe of the `/add-news-source` skill (step 6), expanded:

1. **A sample** in `tests/fixtures/`. No sample: stop.
2. **Tests as a specification**, `tests/unit/test_<source>.py`: order and duplicates, clean `RawNews` fields, time
   (local Kyiv time), the pipeline "parser → `validate_news`", border domains. Run them: the tests must **fail** (there is
   no code yet).
3. **A parser** `news_hub/<source>.py`: `def parse_…(text: str) -> list[RawNews]`, checks nothing, broken markup is a
   `ValueError` (like `parse_feed`). Imports only `.parser` (`RawNews`), like `rss.py`.
4. **An entry in the registry**, as in case 1, with `feed=None` (no feed: the page parser collects).
5. **Where to call it.** Here begin decisions that should not be made silently:

| Where to plug in | What changes | Why be careful |
|---|---|---|
| `POST /api/scrape` | `ScrapeRequest.source` (`api.py:501`): a new `Literal`; `collect()` (`api.py:774`): a new branch; the validator `only_rbc` (`api.py:507`) | `only_rbc` is protection from SSRF: the server downloads only rbc.ua. A new site here is a new domain that the server will go to at an admin's request; `test_scrape_request_still_accepts_only_rbc_pages` becomes false, and the project rules forbid changing tests so that they pass: explain the decision first |
| the scheduled collector | `Collector.__call__` (`collector.py:129`): one more source into `raw` | a failure of the source must get into `report.errors`, not stop the collection of the others: `except (FetchError, UnsafeURL, ValueError)`, as for feeds |
| the background task | nothing: `run_scrape_job` gets `collect` from outside | — |
| the bot's `/scrape` | nothing: the bot calls `POST /api/scrape` through the API client | the bot used to call the collector directly, and that was a second place that was easy to forget |

6. `pytest`, `mypy --strict news_hub`, `git diff --stat`.

**Tests the change touches:** `test_models.py`, `test_search_sources.py`, `test_pravda.py::test_allowed_hosts`, the new
`test_<source>.py`; through the API, `test_api.py`, `test_sources_ssrf.py`; the collector, `test_bot_api.py`
(`test_collector_runs_once_per_interval`), `test_search_world.py`.

## A new endpoint { #endpoint }

The example is an imaginary `POST /api/news/{news_id}/pin` (pin a news item) for Taras's task. The files and places it
touches:

| # | What | Where | Why |
|---|---|---|---|
| 1 | a test | `tests/integration/test_<topic>.py` with the fixtures `client` (admin) and `anon` | red first: `201` for the admin, `401` for anonymous, `404` for a news item that does not exist |
| 2 | SQL | a method in `NewsRepository` (`repository.py:107`) | the endpoint writes no SQL; `flush()` yes, `commit()` no (`get_db` does the COMMIT) |
| 3 | models | Pydantic classes of the body and the response in `api.py` (like `NewsPatch`, `NewsOut` at `api.py:453`); parameters are `Annotated[T, Query(...)] = default` | `422` comes from FastAPI, without manual `if`s |
| 4 | the endpoint | `api.py`: `@app.post(..., dependencies=[AdminDep], responses={404: …}, summary=…, description=…)`, parameters `RowDep`, `RepoDep` | who may call it: `AdminDep` (admin), `BotDep` (bot only), `ReaderDep` (a person through the bot or the Mini App) |
| 5 | route order | static paths (`/api/news/search` at `api.py:728`) **before** `/api/news/{news_id}` (`api.py:953`) | otherwise `search` gets into `news_id` and receives `422` |
| 6 | cache | `invalidate_cache` (`middleware.py:232`) | resets the cache only for the paths `/api/news…`, `/api/scrape` and `/api/sources/…/fetch`; a write elsewhere (for example `/api/pins`) will **not** reset the feed cache |
| 7 | rate limit | `limited_action` (`middleware.py:159`) and the table `LIMITS` (`middleware.py:61`) | an expensive action (network, LLM) is a new action in `limited_action` and its limit in `LIMITS`; the bot and the Mini App get a per-person limit by themselves, through `rate_client` |
| 8 | LLM errors | nothing: `llm_error_handler` (`api.py:429`) is shared | — |
| 9 | security headers | nothing: `SecurityHeadersMiddleware` adds them to **every** response | an endpoint that serves an HTML page with its own scripts is broken by the CSP `default-src 'none'`: such a path must be added to `DOCS_PATHS` or `FRAMEABLE_PATHS` (`middleware.py:74–75`), like `/docs` and `/app` |
| 10 | Postman and smoke | `postman/news_hub.postman_collection.json`; `scripts/smoke.sh`, if this is a user path | `CLAUDE.md`: a new check goes both into CI and into `smoke.sh` |

An endpoint **without** a token is a conscious decision: add `("POST", "/api/…")` to `PUBLIC`
(`tests/integration/test_admin_api.py`) with a comment about what protects it instead of a JWT (as a webhook is protected
by a signature). Otherwise `test_every_other_endpoint_requires_admin` is red, and that is right.

??? question "Think: `POST /api/news/{id}/pin`: the path starts with `/api/news`. Will it reset the feed cache, and is that what we need?"
    Yes, it will: `invalidate_cache` looks at `path.startswith("/api/news")`, a write method and a status `< 400`. And
    that is exactly what we need: if the feed shows pinned news first, its cache is out of date after pinning.

    But if Taras had named the path `/api/pins`, the cache would **not** have been reset, and for a minute (TTL 60 s) users
    would see the old feed. So the choice of the path is an architectural decision here too, and a test for it belongs in
    the new file (as `test_redis.py` checks that a write resets the cache).

**Tests the change touches:** the new file; `test_admin_api.py` (automatically); `test_api.py::test_openapi_lists_endpoints`,
if the list in it changes; `test_redis.py`, if the cache is affected.

## A new bot action { #bot-command }

The bot is a [client of the API](architecture.md#bot-client): it has no database, so a new action almost always means
**two** changes: an endpoint in the API (the recipe above) and a button or command in the bot that calls it. The path of a
message in the bot (the text in the limit node, `Забагато запитів`, means "Too many requests"):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1["1 · RateLimitMiddleware (outer)"]
        direction LR
        A1["rate:bot:tg&lt;id&gt;"] --> A2{"limit<br>left?"}
    end
    subgraph M2["2 · router: filters from top to bottom"]
        direction LR
        B1["FSM states"] --> B2["Act(action)<br>parse_input"]
        B2 --> B3["F.text<br>unknown"]
    end
    subgraph M3["3 · InjectMiddleware (inner)"]
        direction LR
        C1["api = client.for_user(id)"] --> C2["is_admin, webapp_url"]
    end
    subgraph M4["4 · handler"]
        direction LR
        D1["await api.pins()"] --> D2["Screen → show()"]
    end
    A2 -->|"yes"| M2
    A2 -->|"no"| R429["«Забагато запитів»<br>once per window"]
    M2 --> M3 --> M4

    class A1,B1,B2,B3,C1,C2,D1 step
    class A2 decision
    class D2 success
    class R429 error
```

| # | What | Where | Details |
|---|---|---|---|
| 1 | a test | `tests/integration/test_bot.py` with the `telegram` fixture | `await telegram.say("закріплені")` ("pinned") or `press(...)` → what the bot answered; the twin rejects invalid HTML, like Telegram |
| 2 | the endpoint | `api.py`: the recipe [above](#endpoint); for the bot, `dependencies=[BotDep]` or `ReaderDep` | the bot has no SQL: data comes only through the API |
| 3 | a client method | `bot/client.py`: a response model (`class Pin(Model)`) and a method of `UserApi` | like `subscriptions` (`bot/client.py:347`): `await self._call("GET", "/api/…", "bot")`, the response goes through `Model.model_validate`; the client checks `"admin"` access itself and gives `ApiError(403)` |
| 4 | words and a command | `ALIASES` (`bot/parsing.py:18`): `"/pins": ("pins", False), "закріплені": ("pins", False)` | `parse_input` turns a command, a menu button (`📌 Закріплені`, "Pinned"; the emoji is dropped) and a word into one action; the second element says whether the action takes an argument |
| 5 | a handler | `bot/handlers.py`: `async def cmd_pins(message: Message, api: UserApi) -> None` | `InjectMiddleware` fills in the parameters by **name**: `api`, `is_admin`, `admin_ids`, `webapp_url` (`bot/middlewares.py:44`); aiogram gives `state`, `bot`; the `Act` filter gives `args` |
| 6 | registration | `build_router()` (`bot/handlers.py:651`): `router.message(Act("pins"))(cmd_pins)`, **after** the FSM states and **before** `router.message(F.text)(unknown)` | aiogram checks handlers from top to bottom; after "any text" the action will never fire |
| 7 | text | everything from outside goes through `esc` / `link` (`bot/formatting.py:23`, `:28`); long text through `answer_lines` (`bot/handlers.py:87`); a screen with buttons is a `Screen` in `bot/views.py` | `split_message` cuts only between lines, ≤ 4096 |
| 8 | help and menu | `HELP` (`bot/views.py:35`), `COMMANDS` (`bot/factory.py:31`) | the menu (the ☰ button) does not affect processing; it has 8 commands now |
| 9 | errors | nothing: `on_api_error` catches `ApiError` from the API, the text is `api_error_text` (`bot/handlers.py:609`) | `429` → "Too many requests, try again in N s" (in Ukrainian), `401` / `403` → the text from the API, `502` / `503` → without internal reasons |

??? question "Think: an admin button can be hidden from the menu for a non-admin. So why also check `is_admin` in the handler and the token role in the API?"
    Because a menu is a **hint**, not protection. Anyone can type `/scrape` by hand. `is_admin` in the handler is
    politeness: the person sees "only for the administrator" at once, without a request. The real lock is in the API: the
    client signs a token of role `admin` only for people from `BOT_ADMIN_IDS`, and `require_admin` checks it on the server.

    If someone bypassed the bot and sent a request with another token role, they would get `403`, like `t25` in the
    [run](request_lifecycle.md#run). There are three levels, and only the last one really protects.

**Tests the change touches:** `test_bot.py`; `test_bot_input.py`, if `parse_input` changes; a new test of the endpoint;
`test_admin_api.py` (automatically: a new route must have a token).

## A new migration { #migration }

The example: a column `image_url` in `news`. This is how the recipe went on a copy of the final version (SQLite); all the
outputs are real.

**1. Change the model**, `tables.py`:

```python title="news_hub/tables.py (fragment)"
    brief: Mapped[str | None] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(String(500))
```

**2. Make sure the database is behind the model** (the migration description in the output, in Ukrainian, means
"analytics_days: totals of «📊 Аналітика» for past days (step 9)"):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
$ alembic check
FAILED: New upgrade operations detected: [('add_column', None, 'news', Column('image_url', String(length=500), table=<news>))]
```

(only the last line of the `upgrade head` output is shown; the full one is in
[The Data Model → migrations](data_model.md#migrations)).

**3. Generate the migration**, with a number in the project's style (`--rev-id`), so that there is no random hash:

```text
$ alembic revision --autogenerate --rev-id 0011 -m "news image_url"
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.schemas
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.tables
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.types
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.constraints
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.defaults
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.comments
INFO  [alembic.autogenerate.compare.tables] Detected added column 'news.image_url'
Generating …/migrations/versions/0011_news_image_url.py ...  done
```

```python title="migrations/versions/0011_news_image_url.py (generated)"
revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'


def upgrade() -> None:
    """Upgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('image_url', sa.String(length=500), nullable=True))

    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.drop_column('image_url')

    # ### end Alembic commands ###
```

**4. Read it through with your own eyes** (`CLAUDE.md`: "read the migration through with your own eyes"). What to look for
is what has already been fixed in `0001`–`0010`:

| What | Why |
|---|---|
| `server_default=sa.text('now()')` or `'(CURRENT_TIMESTAMP)'` | works in only one database → `sa.func.now()` |
| `nullable=False` in a new column of a table with data | existing rows have no value, so the migration fails on PostgreSQL; either `nullable=True` or a `server_default` (like `search_text` in `0008`) |
| `Integer` for an id from Telegram | `BigInteger` (like `chat_id` in `0004`–`0006`) |
| new indexes | `index=True` in the model ↔ `create_index` in the migration |
| filling existing rows | only with a pure function, like `search_text_of` in `0008`; a model call or the network, no ([The Data Model](data_model.md#migrations)) |
| `downgrade()` | must roll back exactly `upgrade()` |
| the migration's docstring | in the project every migration explains "why" and "checked against the models", like `0005`–`0010` |

`batch_alter_table` is here because `env.py` switches on `render_as_batch` for SQLite; in PostgreSQL it is an ordinary
`ALTER TABLE`.

**5. Apply, check, roll back, apply again** (the `alembic.runtime.plugins` lines in `alembic check` are left out: they are
the same as above):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, news image_url
$ alembic check
No new upgrade operations detected.
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Running downgrade 0011 -> 0010, news image_url
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, news image_url
```

**6. Tests**, and here is a trap. After changing the model and the migration, `pytest` on the copy gave
`630 passed, 8 deselected` (609 tests of the project + 21 layer tests from the section [below](#architecture-test)): the
test database is created with `Base.metadata.create_all`, so tests see the **model**, not the migration. A green `pytest`
does not prove that the migration is correct. These prove it:

- `alembic upgrade head` + `alembic check` on **PostgreSQL**: the `postgres` job in CI, or locally
  ([What the Tests Check](test_map.md#real-servers));
- `pytest -m docker`: `test_migrations_run_on_a_volume`;
- `scripts/smoke.sh`: the `migrate` service on a clean database.

??? question "Think: why run `alembic downgrade -1` and `upgrade` again if we never roll back on the server?"
    "Never" lasts until the first failed deploy. When a new version breaks and you have to bring back the old one, the old
    code expects the old schema. If `downgrade()` does not work, you can only go back through a database backup, losing
    everything written after it.

    The cycle "upgrade → downgrade → upgrade" proves two things in seconds: that the rollback really rolls back, and that
    after the rollback the migration can be applied again (it left no "garbage" behind: an index, a table, a type).

**7. Then go through the layers:** a field in `NewsOut` (`api.py:453`), if the client must see it; a field in `NewNews` and
in the `RETURNING` of `insert_new`, if the mailing or the WebSocket needs it; the model in `bot/client.py`, if the bot
shows it; a test in `test_crud.py`.

## A new environment variable { #env-var }

| # | What | Where |
|---|---|---|
| 1 | a decision: optional (missing → a part is switched off, `503` or `analysis: false`) or required with a check (bad → `RuntimeError` at startup) | [Patterns in the Code → Fail-fast](patterns.md#fail-fast) |
| 2 | reading it, in a function `load_…(env: Mapping[str, str] = os.environ)`, like `load_admin_settings` (`security.py:79`), `load_collect_interval` (`collector.py:77`) | a test passes a dictionary instead of changing `os.environ` (`test_security.py::test_settings_from_env`) |
| 3 | the call in `lifespan` (`api.py:131`), the result in `app.state`, access through a dependency | this way a test can replace it; why `app.state` and not `Depends(..., scope="lifespan")` when middleware or background tasks also need the value: [Project Architecture](architecture.md#inside-api) |
| 4 | `.env.example` | required for Compose; values with `$` in single quotes |
| 5 | `docker-compose.yml` | nothing, if the variable is in `.env`: `env_file: .env` (the `x-app` anchor) passes it to the services that take `<<: *app`; service addresses are by name (`postgres`, `redis`, `api`), not `localhost`. A different default on the server goes into the service's `environment:`, like `DOCS_ENABLED: ${DOCS_ENABLED:-false}` in `api` |
| 6 | `tests/integration/conftest.py` | an explicit test value **before** `news_hub` is imported, if integration tests need the variable |
| 7 | the table of variables | the README of the step and [Project Architecture → configuration](architecture.md#config) |

Constants that are read at import time (`RATE_LIMIT_REQUESTS` in `middleware.py:51`, `LLM_TIMEOUT` in `llm.py:50`) are
simpler, but a test cannot change them without restarting the interpreter: for new settings `load_…` is better.

## A layer test { #architecture-test }

The layers in News Hub are an agreement ([Project Architecture](architecture.md#layers)): the project has no test that would
forbid, say, `import fastapi` in `repository.py` or `import sqlalchemy` in the bot. And the agreement "the bot is only a
client of the API" is the easiest to break: one `from ..db import SessionFactory` in `bot/views.py`, and the bot goes to
the database again, past all the rules of the API.

??? question "Think: the import graph on the "Architecture" page already shows that the bot does not import `db`. Why a test as well?"
    The graph shows how things are **today**. A test says how they must **always** be. In six months someone will be in a
    hurry and add one import "temporarily", and nobody will redraw the graph. The test fails the same minute, in the hook
    after the edit and in CI, with the file name and the list of forbidden imports.

    A rule that a machine checks is a rule. A rule in documentation is a wish.

You can add it with `ast`, without new dependencies. Here is such a test, checked on a copy of the final version:

```python title="tests/unit/test_architecture.py (a proposal, the project does not have it)"
"""Layers as a test, not an agreement: which news_hub module has no right to import what."""
import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "news_hub"

# module → libraries that must not be in it
FORBIDDEN = {
    "parser.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "models.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "rss.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "sites.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "repository.py": {"fastapi", "aiogram", "redis"},
    "analysis.py": {"fastapi", "sqlalchemy", "aiogram"},
    "jobs.py": {"fastapi", "aiogram"},
    "collector.py": {"fastapi", "aiogram"},
    "llm.py": {"fastapi", "sqlalchemy", "aiogram"},
}
# the bot is a client of the API: no SQL, no database
BOT_FORBIDDEN = {"sqlalchemy", "fastapi"}
BOT_FORBIDDEN_INTERNAL = {"db", "tables", "repository", "api"}


def imported(path: Path) -> tuple[set[str], set[str]]:
    """(external libraries, internal news_hub modules), from the parse tree, without importing the file."""
    roots: set[str] = set()
    internal: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
            elif node.module:
                internal.add(node.module.split(".")[-1])
    return roots, internal


@pytest.mark.parametrize(("module", "forbidden"), sorted(FORBIDDEN.items()))
def test_layer_does_not_import(module: str, forbidden: set[str]) -> None:
    roots, _ = imported(PACKAGE / module)
    assert not roots & forbidden


@pytest.mark.parametrize("path", sorted((PACKAGE / "bot").glob("*.py")), ids=lambda p: p.name)
def test_bot_is_only_an_api_client(path: Path) -> None:
    roots, internal = imported(path)
    assert not roots & BOT_FORBIDDEN
    assert not internal & BOT_FORBIDDEN_INTERNAL


def test_nobody_imports_api() -> None:
    """api.py is the place of assembly: if another module imports it, the layers are mixed up."""
    for path in PACKAGE.rglob("*.py"):
        if path.name == "api.py":
            continue
        _, internal = imported(path)
        assert "api" not in internal, path
```

```text
$ pytest -q tests/unit/test_architecture.py
21 passed in 0.12s
```

21 tests: 9 modules from `FORBIDDEN`, 11 files of the `bot/` package and one `test_nobody_imports_api`. And a check that
the test really catches a violation: the line `from ..db import SessionFactory` at the top of `bot/views.py` gives

```text
>       assert not internal & BOT_FORBIDDEN_INTERNAL
E       AssertionError: assert not ({'client', 'db', 'digest', 'formatting', 'keyboards', 'sites'} & {'api', 'db', 'repository', 'tables'})
FAILED tests/unit/test_architecture.py::test_bot_is_only_an_api_client[views.py]
1 failed, 20 passed in 0.13s
```

The message says everything: which file, what it imports and which of it is forbidden (`db`). After removing the line it
is `21 passed` again. The test lies in `tests/unit/`, so it gets the `unit` marker from the folder, and the hook
`.claude/hooks/unit_tests.py` runs it after every edit.

## Before a commit { #checklist }

| What you changed | What to run |
|---|---|
| anything in `news_hub/` | `pytest -m unit` (seconds), `pytest`, `mypy --strict news_hub` |
| `tables.py`, migrations | `alembic upgrade head`, `alembic check`, `alembic downgrade -1` and `upgrade` again; preferably on PostgreSQL with `TEST_DATABASE_URL` |
| `bot/` | `pytest tests/integration/test_bot.py tests/unit/test_bot_input.py tests/unit/test_bot_formatting.py` |
| `sites.py` | `pytest tests/unit/test_search_sources.py tests/integration/test_search_world.py` |
| `requirements.txt` | regenerate the lock: `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` (otherwise the `supply-chain` job fails); `uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip`; `pytest -m docker` |
| `Dockerfile`, `.dockerignore`, `requirements.lock` | `pytest -m docker`: the image installs dependencies with `--require-hashes` |
| a learning value that looks like a secret (a token in a test, an `.env` example) | run gitleaks locally with the same command as in CI; if it really is a learning value, list the exact line in `.gitleaks.toml`, not a folder |
| `docker-compose.yml`, `nginx/`, `.env.example` | `docker compose config`, `ADMIN_PASSWORD=… ./scripts/smoke.sh` |
| the lower bound of a dependency | the `min-versions` job in CI, or locally `uv pip install --resolution lowest-direct -r requirements-dev.txt` |
| a prompt or an LLM response model | `PROMPT_VERSION` + 1 in the prompt's module (`analysis.py:31`, `assist.py:28`, `describe.py:44`); `pytest -m llm` only if you were asked to (it spends quota) |

The full list of jobs: [What the Tests Check → CI](test_map.md#ci).

## Reference { #reference }

| Change | Main files |
|---|---|
| a new source | `sites.py` (+ a feed in `tests/fixtures/feeds/`, `test_search_sources.py`) |
| a new endpoint | `repository.py` → `api.py` (+ `PUBLIC` or a token, `invalidate_cache`, `LIMITS`) |
| a new bot action | endpoint → `bot/client.py` → `bot/parsing.py` `ALIASES` → `bot/handlers.py` (before `unknown`) |
| a new migration | `tables.py` → `alembic revision --autogenerate --rev-id 00NN` → read it through → upgrade/downgrade/upgrade |
| a new variable | `load_…` → `lifespan` → `app.state` → dependency; `.env.example` |
| a layer test | `tests/unit/test_architecture.py` (`ast`, 21 tests) |

## What's next { #next }

This is the last page of the section. To go back to the map, see the [Deep Dive overview](README.md); to walk the way from
the start, [Zero to Hero](../tutorials/README.md).

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) — `Depends` and `Annotated` aliases.
