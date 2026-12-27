---
title: "Telegram News Bot in Python: Subscriptions and a Digest"
description: "A Telegram bot project in Python: news, a keyword subscription, notifications, scheduled collection, polling and a webhook in FastAPI. Step 9."
---

# Telegram News Bot in Python: Subscriptions and a Digest

**In short.** A news bot writes to a person by itself when news on their topic appears. It has no database of its own: it takes all data from the FastAPI API, like an ordinary client. So the checks, limits and cache stay in one place. The bot can be tested without a token, on a local replacement for Telegram.

> **Code of the step:** [`steps/09_telegram_bot`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/09_telegram_bot).
>
> **Prerequisites:** [Step 8. Security: JWT, SSRF, Webhooks](../08_security/index.md) — only the admin can write, webhook secrets are compared with `compare_digest`.

!!! tip "Interactive diagram"
    [Telegram bot: subscribing to a word and a notification about a new news item](../../interactive/telegram_bot_flow.html){ target=_blank }

## Where We Are Now { #where }

After step 8 the aggregator collects news from rbc.ua and RSS sources, saves it in the database, analyses it with a model (topic, sentiment) and lets only an admin with a JWT write. An external scheduler starts the collection with a signed webhook.

This is the step Dmytro started everything for. His mum, Olena, lives in another city and reads the news at night: she refreshes channels, runs into a scary headline with no source and calls her son at two. Dmytro cannot remove the war from his mum's phone. But he can remove the noise: instead of refreshing at night, a few words that Mum subscribed to herself, and a digest of "the main things by topic" at an hour she chose.

Mum cares about the budget, for example. To find out what is new, right now she has to open `GET /api/news` in a browser or in Swagger, and for her that is a foreign language. A news item about the budget appeared in the database at 14:19, and Olena will see it only when Dmytro forwards her the link. Usually in the evening, when nobody needs the news any more.

!!! warning "The bot is not an alert system"
    Official air raid alert apps take care of safety. The News Hub bot only reduces information noise: fewer duplicates, your own topics, a digest at a convenient time.

??? question "Think: Olena has everything she needs to read the news, a public API. Why is that not enough for her?"
    Because an API **answers** but does not **speak** on its own. HTTP is "request → response": the server is silent until somebody asks it. To find out about a new news item, Olena has to ask again and again, and almost every time she hears "nothing new".

    She needs a channel where the news **comes by itself**, preferably where she already spends her day: in a messenger.

## The Problem { #problem }

We need an entrance to News Hub that is comfortable to use from a phone and that writes first when there is something interesting. A Telegram bot fits: Mum is in Telegram every day anyway. Olena presses «📰 Новини» (News) and sees fresh headlines right in the chat, «🧭 Дайджест» (Digest) shows the main things by topic, and after `/subscribe бюджет` (budget) a new news item about the budget arrives as soon as the aggregator collects it.

But a bot is one more program with access to our data. So the requirements for it are as strict as for the API:

- **the bot has no SQL and no logic of its own.** It is a **client** of the same HTTP API as Swagger or Postman. Then the bot gets the same checks, cache, limits and errors, and not a copy of them that will one day drift apart from the original;
- **somebody else's text does not break the bot.** A user name or a news headline with `<` or `&` must not make the bot mute;
- **we respect Telegram's limits and other people's decisions.** The bot does not knock on a chat that has blocked it, and it waits when Telegram says "wait";
- **we accept an update from Telegram as carefully as the webhook of step 8:** a secret, `compare_digest`, a quick response;
- **everything is tested without the network and without a real token.**

And one more requirement, without which subscriptions are worth nothing: news must appear in the database **by itself**, on a schedule, and not only when the admin pressed "collect".

What you will need from the previous steps: an HTTP request and JSON ([Part I](../../01_http_and_rest/README.md)); `async`/`await` ([Part IV](../../04_async/README.md)); `Depends` and `lifespan` (step 1); `BackgroundTasks` and a rate limit on Redis (step 4); tests with a local aiohttp server (step 5); `analyze_news` (step 7); JWT, the webhook secret and `compare_digest` (step 8).

## The Idea: the Bot Is One More Window of the Same Kitchen { #idea }

Picture a restaurant. There is a dining room with waiters (our HTTP API), and now the restaurant opens a **delivery window** (the bot). People order differently through the window: with buttons in an app, not by talking to a waiter. But there is one kitchen. The window does not cook its own borscht: it passes the order to that same kitchen and hands out what the kitchen has cooked.

If the window had its own little kitchen, the borscht in the dining room and in delivery would one day start to differ: salt was added in one place and forgotten in the other. So the rule is simple: **the window only takes orders and hands out dishes, the kitchen cooks**.

In News Hub this means:

- the bot receives messages and button presses from Telegram;
- every screen of the bot is an HTTP request to our API (`GET /api/events`, `POST /api/subscriptions/{chat_id}`…);
- the bot turns the API response into HTML text with buttons.

??? question "Think: the admin changed the collection limit in the API from 5 to 3 per minute. What will have to change in the bot?"
    Nothing. The `/scrape` command in the bot is `POST /api/scrape`, and the limit is checked by the API middleware. The bot gets `429` just like Postman and shows the person «⏳ Забагато запитів — спробуй через 60 с.» (Too many requests, try again in 60 s). The test `test_scrape_uses_the_same_rate_limit_as_api` checks this ([chapter 1](bot_structure.md#admin)).

## What We Add { #what }

This step is big: the bot has become a full frontend of News Hub. Here is what it has and where to read about it.

**The bot itself** takes four chapters:

1. [The bot on top of `news_hub`](bot_structure.md): `Bot`, `Dispatcher`, the router, middleware, the API client (`bot/client.py`), buttons and dialogues of several steps. A Telegram double for the tests.
2. [A response in HTML](html_replies.md): `esc`, `link`, `split_message` — why the bot goes silent on `<Олена>` and how to prevent that.
3. [Telegram Bot Broadcast Message: Handle 429 and 403](subscriptions_notify.md): the `subscriptions` table, endpoints with the `bot` role, sending after a collection; 403 and 429.
4. [Polling and webhook](polling_webhook.md): how an update gets to the bot in development and on a server.

**News by itself:** [FastAPI Scheduled Tasks without Celery or APScheduler](scheduled_collector.md) — a schedule loop in `lifespan` and a slot in Redis, so that the collection runs once per interval, however many API processes there are.

**What else appeared in the code of the step** but is only mentioned in these chapters: the morning digest (`MorningDigest`), subscriptions to topics in your own words (`topics.py`), "one event, one card" (`events.py`, `GET /api/events`), search that ignores the case of Cyrillic letters, also on the web (`search.py`, `websearch.py`), world feeds (`sites.py`), answers to questions and explanations from the model (`assist.py`, `POST /api/ask`, `POST /api/news/{id}/explain`), analytics (`analytics.py`) and a Mini App with updates over WebSocket (`webapp/index.html`, `webapp_auth.py`, `live.py`). Their code is in the same folder of the step, the tests are in `tests/integration/test_search_world.py`, `test_events_top.py`, `test_topics_events.py`, `test_analytics.py`, `test_bot_api.py`.

### The Barometer: What the Tone of the News Can Measure { #barometer }

When a few weeks of news with a topic and a sentiment from the model have piled up in the database, Dmytro notices that the same rows show how the **tone** of the news changes by topic. He wants more, to "feel the state of society": has today become harder than a week ago? This is how «📊 Аналітика» (Analytics) appears (`analytics.py`, `GET /api/analytics?period=today` or `7d`): a mood index, the tone by topic (`tone_by_topic`) and by group of sites (`tone_by_group`), what is rising in the agenda and what is disappearing.

But the limit has to be named honestly. **The tone of the news is not the mood of people.** Every source has its own emphases and chooses what to write about; the model that sets the sentiment makes mistakes (step 7). So the "barometer" measures the media space, the agenda of the collected sites, and not society. That is why the bot signs its trends screen: «Стан інформаційного поля за заголовками N джерел — це не соцопитування» (The state of the information field by the headlines of N sources; this is not an opinion poll).

## Architecture: Before → After { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 8: HTTP API only"]
        direction LR
        C0["client with JWT<br>Swagger, Postman"] --> A0["api.py<br>AdminDep, webhook HMAC"] --> R0["NewsRepository"] --> D0["database"]
    end
    subgraph NEW ["step 9: the bot is one more API client"]
        direction LR
        TG["Telegram Bot API"] -- "update" --> DP["Dispatcher<br>RateLimit → Router → Inject"]
        DP --> H["handlers<br>screens and buttons"]
        H -- "HTTP: UserApi<br>bot role token" --> A["api.py<br>the same endpoints"]
        A --> R["repositories"] --> D["database"]
        S["schedule loop<br>Collector"] --> A2["collection<br>insert_new"]
        A2 -- "new news" --> N["Notifier"]
        H -- "sendMessage" --> TG
        N -- "sendMessage" --> TG
    end
    OLD --> NEW

    class C0,A0,R0 step
    class A,A2 warning
    class DP,H,N,S decision
    class R step
    class D0,D,TG success
```

- **One application, several entrances.** Swagger, Postman, the bot and the Mini App all go to one API. The `news_hub/bot/` folder has not a single SQLAlchemy import: `grep -rn "sqlalchemy" news_hub/bot` finds nothing.
- **The bot is switched on by an environment variable.** Without `BOT_TOKEN` there is no bot, and the API works as in step 8. The test `test_without_bot_nothing_breaks` checks this.
- **A notification is a consequence of a collection.** Every collection path (`POST /api/scrape`, `/api/scrape/jobs`, the signed webhook of step 8, `/api/sources/{id}/fetch`, the scheduled collector) passes the newly inserted news to `NewsFanout`, and that passes it to the subscribers.

## Files of the Step { #files }

The main files of the bot, the sending and the collector:

| File | What is in it | New? |
|---|---|---|
| [`news_hub/bot/factory.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/factory.py) | `create_bot` (with `TELEGRAM_API_URL`), `create_dispatcher`, FSM in Redis, the bot profile, a limit of 20 messages per 60 s | new |
| [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py) | `NewsHubClient` and `UserApi`: the bot as a client of the HTTP API, tokens of the `bot` and `admin` roles | new |
| [`news_hub/bot/handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py) | what the bot does on messages and buttons; FSM states; API errors; `build_router()` | new |
| [`news_hub/bot/parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py) | `parse_input`: a command, a menu button and a word are one action | new |
| [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py), [`keyboards.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/keyboards.py) | screens (`Screen`) and buttons (`CallbackData`) | new |
| [`news_hub/bot/middlewares.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/middlewares.py) | `RateLimitMiddleware` (outer), `InjectMiddleware` (inner: `api` on behalf of the person) | new |
| [`news_hub/bot/formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/formatting.py) | `esc`, `link`, `split_message`, `MAX_MESSAGE = 4096`, `normalize_keyword`, `matches`, the time «15 хв тому» (15 min ago) | new |
| [`news_hub/bot/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/settings.py), [`__main__.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/__main__.py) | `BOT_TOKEN`, `TELEGRAM_*`, `API_URL`, `WEBAPP_URL`; polling mode | new |
| [`news_hub/notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/notify.py) | `build_messages`, `notify_subscribers` (403, 429), `Notifier`, `MorningDigest` | new |
| [`news_hub/collector.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/collector.py) | `Collector`, `run_schedule`, `SCRAPE_INTERVAL_MINUTES` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) | `start_bot` in `lifespan`, `NewsFanout` after a collection, `POST /api/telegram/webhook`, endpoints with the `bot` role | changed |
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/security.py) | the `bot` and `user` roles, `TokenSigner`, `require_bot`, `BOT_ADMIN_IDS` → `AdminSettings.telegram_ids` | changed |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/tables.py) | `insert_new` → `list[NewNews]`, `SubscriptionRepository`, `ChatSettingsRepository`, `TopicRepository` | changed |
| `migrations/versions/0004_…` – `0010_…` | subscriptions, chat settings, topics, events, search, descriptions, analytics | new |
| [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/telegram_twin.py) | a double of the Telegram Bot API on aiohttp: records calls, HTML rules, 401 / 403 / 429 / 409, buttons | new |
| `tests/unit/test_bot_formatting.py`, `test_bot_input.py` | 33 + 38 tests: HTML, splitting, words, settings, `parse_input`, time | new |
| `tests/integration/test_bot.py`, `test_notify.py`, `test_telegram_webhook.py`, `test_bot_api.py` | 41 + 6 + 8 + 12 tests: screens and buttons, sending, webhook, roles, collector | new |
| `requirements.txt` | `aiogram>=3.32` | changed |

## Reading Order { #reading-order }

1. [aiogram 3 Project Structure: Router and Middleware](bot_structure.md) — what the bot consists of and how it gets data.
2. [Telegram Bot HTML: Escaping Text and the 4096 Limit](html_replies.md) — why the bot goes silent on `<Олена>` and how to prevent that.
3. [Telegram Bot Broadcast Message: Handle 429 and 403](subscriptions_notify.md) — who gets what after a collection; 403 and 429.
4. [FastAPI Scheduled Tasks without Celery or APScheduler](scheduled_collector.md) — news appears by itself, one collection per interval.
5. [Telegram Webhook vs Polling: aiogram with FastAPI](polling_webhook.md) — how an update gets to the bot in development and on a server.
6. [Checkpoint](checkpoint.md) — tests, practice, self-check.

The theory for the step is [Part IX. Integrations](../../09_integrations/README.md) and [FastAPI Depends: Dependency Injection with Examples](../../03_fastapi_core/dependencies.md).

## Running It { #run }

From the step folder `steps/09_telegram_bot`:

```bash
pip install -r requirements.txt
pytest -q                           # 600 passed, 2 deselected
mypy --strict news_hub              # Success: no issues found in 43 source files
alembic upgrade head                # … Running upgrade 0009 -> 0010, analytics_days — …
```

Without the network and a token, the bot works against the Telegram double. The bot takes its data from the API, so you need four terminals: the double, the API, the bot and the "user":

```bash
python -m tests.telegram_twin --port 8081                   # "Telegram" on 127.0.0.1:8081
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'         # from python -m news_hub.security (step 8)
REDIS_URL=fakeredis:// fastapi dev                          # API on 127.0.0.1:8000: the bot takes its data from here
REDIS_URL=fakeredis:// BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:8081 \
    BOT_ADMIN_IDS=1001 python -m news_hub.bot               # the bot in polling mode
curl -X POST localhost:8081/_twin/say -d '{"text": "/news", "chat_id": 1001}'   # the "user" writes to the bot
curl 'localhost:8081/_twin/sent?chat_id=1001'                                   # what the bot replied
```

With a real bot, put the token from @BotFather (`/newbot`) into `BOT_TOKEN`, without `TELEGRAM_API_URL`. The token is a secret: only in environment variables, never in code or git. Webhook mode on a server is in the chapter [Polling and webhook](polling_webhook.md#webhook-run).

All the examples from the chapters of the step are in [`examples/telegram_bot/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/telegram_bot) and run from the step folder: `python ../../examples/telegram_bot/bot_demo.py`.

## Comparison with Step 8 { #diff }

```bash
git diff --no-index --stat steps/08_security steps/09_telegram_bot
git diff --no-index steps/08_security/news_hub steps/09_telegram_bot/news_hub
```

`--no-index` compares folders on disk, not in git, so if you have already run the tests or mypy, `--stat` will also include `__pycache__/*.pyc` files and `.mypy_cache`; you can skip them. Without them: 79 files, `+11422 −145`. The biggest changes in the application code are `api.py` (+1126), `webapp/index.html` (977 lines), `bot/handlers.py` (694), `bot/views.py` (413), `analytics.py` (405), `bot/client.py` (398), `assist.py` (346), `collector.py` (309). There are now 600 tests instead of 322.

## What Is Next { #next }

Start with the chapter [aiogram 3 Bot Structure](bot_structure.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 10. The Docker Image](../10_docker/index.md): the application now has an API, a database, Redis, a bot and a collector, and all of it starts with a few commands and a dozen environment variables. Step 10 packs `news_hub` into an image, while `BOT_TOKEN` and the secrets stay environment variables, not part of the image.

**Official documentation:** [aiogram](https://docs.aiogram.dev/en/latest/) — handlers and routers; [Telegram Bot API](https://core.telegram.org/bots/api) — all the methods of a bot.
