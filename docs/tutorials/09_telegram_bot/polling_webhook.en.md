---
title: "Telegram Webhook vs Polling: aiogram with FastAPI"
description: "How polling differs from a webhook in a Telegram bot and how to run both: a separate process at home, an aiogram webhook in FastAPI, the secret and HTTPS."
---

# Telegram Webhook vs Polling: aiogram with FastAPI

**In short.** With polling the bot itself asks Telegram for new messages; no public address is needed, so it is convenient at home. With a webhook Telegram sends messages to your `https` address, and the bot lives inside FastAPI. For a webhook set a secret and check the header, because anyone can call the address.

> Step 9 · chapter 5 of 5. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`start_bot`, `POST /api/telegram/webhook`), [`news_hub/bot/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/settings.py), [`news_hub/bot/__main__.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/__main__.py), [`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_telegram_webhook.py).
> Example: [`examples/telegram_bot/settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py).
> Theory: [Part IX. Integrations](../../09_integrations/README.md), [Part VIII. API Security](../../08_security/README.md).

> **What you will take from this chapter.** You will learn two ways Telegram delivers messages to a bot, and when to choose which. You will run the bot as a separate process on your machine, and then inside FastAPI on a server, and see how to protect a public address that anyone can knock on. All of it live, against the Telegram double, with a real log.

## The Task { #task }

Bring an update from Telegram to the `Dispatcher` from [chapter 1](bot_structure.md). A developer's machine has no public address, a server has one. So two modes are needed, both with the same bot:

- **development:** start with one command, without https;
- **server:** the bot is part of the FastAPI application, an update comes as an HTTP request, and that request is protected just like the webhook of step 8.

## The Idea: Poste Restante and a Courier { #idea }

Imagine you are waiting for letters. There are two ways to get them.

**Poste restante.** You go to the post office yourself and ask: "Is there anything for me?" If there is nothing, you wait and ask again. You need no address: it is enough to know where the post office is. But you have to keep going.

**A courier.** You give the post office your address, and a courier brings every letter as soon as it has arrived. You do not have to go anywhere, but you need an address the courier can find, and a door that does not open to anyone who calls themselves a courier.

And one rule of the post office: **either poste restante or a courier.** Once you have given an address, the letters no longer lie at the counter.

| Post office | Telegram |
|---|---|
| poste restante: "anything?" | **polling**: the bot calls `getUpdates` |
| a courier to your address | **webhook**: Telegram does a `POST` to our URL |
| an address that can be found | a public address with `https://` |
| the courier's password at the door | the secret header `X-Telegram-Bot-Api-Secret-Token` |
| "either, or" | while a webhook is on, `getUpdates` → `409 Conflict` |

## Two Ways of Delivery { #modes }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"is there a public address<br>with https?"} -- no --> P["polling:<br>python -m news_hub.bot"]
    Q1 -- yes --> Q2{"is the bot part of<br>a web application?"}
    Q2 -- yes --> W["webhook in FastAPI:<br>POST /api/telegram/webhook"]
    Q2 -- no --> P2["polling or a separate<br>webhook service"]
    P --> N1["the bot asks getUpdates;<br>data over HTTP to API_URL"]
    W --> N2["Telegram sends the update itself;<br>the bot calls the API without the network"]

    class Q1,Q2 decision
    class P,P2,W success
    class N1,N2 warning
```

??? question "Think: polling is simpler and does not need https. Why a webhook at all then?"
    Polling is constant asking. The bot asks Telegram "anything new?" again and again, and almost every time hears "no". On one server that is a trifle. But the polling process has to run **always** and separately from the API, so it is one more service to start, restart and monitor.

    A webhook is built into the application that already runs on a server with https: there is no separate process, an update arrives instantly, and the bot goes to the API without the network (`ASGITransport`). The price is a public address anyone can knock on. So it has to be protected.

One more difference, specific to News Hub: **where the bot lives and how it gets data**.

- **Polling** — a separate process `python -m news_hub.bot`. It does not open the database; it fetches data with HTTP requests to `API_URL` (by default `http://127.0.0.1:8000`).
- **Webhook** — the bot is inside the API process. The same `NewsHubClient` goes to the same application through `httpx.ASGITransport(app)` ([chapter 1](bot_structure.md#client)).

And the sending, the scheduled collector and the morning digest **always** live in the API, in any mode. So the API process needs `BOT_TOKEN` too, even if the bot works through polling.

## Change 1: Settings from Environment Variables { #settings }

```python title="news_hub/bot/settings.py"
# Telegram accepts a secret_token only of these characters, 1–256 (https://core.telegram.org/bots/api#setwebhook)
SECRET_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")


@dataclass(frozen=True)
class BotSettings:
    token: str
    api_url: str | None = None            # the double or a local Bot API server; None means api.telegram.org
    webhook_url: str | None = None        # set: webhook; not set: polling (python -m news_hub.bot)
    webhook_secret: str | None = None
    news_api_url: str = DEFAULT_API_URL   # API_URL: where the bot in polling mode fetches data (our FastAPI)
    webapp_url: str | None = None         # WEBAPP_URL: the Mini App address (https:// only)
    # Who is an admin in the bot (BOT_ADMIN_IDS) is not here but in AdminSettings (security.py): one rule for the API and the bot


def load_bot_settings(env: Mapping[str, str] = os.environ) -> BotSettings | None:
    token = env.get("BOT_TOKEN", "")
    if not token:
        return None
    webhook_url = env.get("TELEGRAM_WEBHOOK_URL") or None
    secret = env.get("TELEGRAM_WEBHOOK_SECRET") or None
    if webhook_url:
        if not webhook_url.startswith("https://") and not env.get("TELEGRAM_API_URL"):
            raise RuntimeError("TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://")
        if secret is None or not SECRET_TOKEN.fullmatch(secret):
            raise RuntimeError("TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - "
                               "(згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')")
    return BotSettings(token=token, api_url=env.get("TELEGRAM_API_URL") or None, webhook_url=webhook_url,
                       webhook_secret=secret, news_api_url=env.get("API_URL") or DEFAULT_API_URL,
                       webapp_url=load_webapp_url(env))
```

Let us read it line by line:

- **no `BOT_TOKEN` → `None`.** There is no bot, the API works as in step 8;
- **`TELEGRAM_WEBHOOK_URL` set → webhook mode.** Then the address must be `https://` (the exception is when `TELEGRAM_API_URL` leads to the double) and a secret is required;
- **`API_URL`** — where the polling bot fetches data from;
- **`WEBAPP_URL`** — the Mini App address, `https://` only.

The output of [`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py) (in square brackets, which variables are set):

```text
--- load_bot_settings
[]
    None
['BOT_TOKEN']
    BotSettings(token='1:x', api_url=None, webhook_url=None, webhook_secret=None, news_api_url='http://127.0.0.1:8000', webapp_url=None)
['API_URL', 'BOT_TOKEN', 'WEBAPP_URL']
    BotSettings(token='1:x', api_url=None, webhook_url=None, webhook_secret=None, news_api_url='http://api:8000', webapp_url='https://news.example/app')
['BOT_TOKEN', 'WEBAPP_URL']
    RuntimeError: WEBAPP_URL: Telegram відкриває Mini App лише за https:// (наприклад https://news.example/app)
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - (згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - (згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')
```

The last two cases are with no secret at all and with the secret `short`: the same error. `secrets.token_urlsafe(48)` gives 64 characters from the required set.

The Ukrainian error messages in this output mean: Telegram opens a Mini App only over `https://`; Telegram sends a webhook only to `https://`; the webhook secret must be 32–256 characters (generate one with the shown command).

??? question "Think: Telegram itself allows a `secret_token` from 1 character long. Why does `news_hub` require at least 32?"
    A secret of one or two characters is guessed by brute force in minutes: it is only a few thousand variants. And a webhook is a public address without a JWT; the secret is the only thing that tells Telegram from anyone else. So the rule is the same as for `JWT_SECRET` in step 8: long and random.

    And the check is **at startup**, not on the first update: better an application that does not start and explains why than a bot that stays silent.

| Variable | Default | What it does |
|---|---|---|
| `BOT_TOKEN` | — | the bot token from @BotFather; without it there is no bot, the API works as in step 8 |
| `TELEGRAM_WEBHOOK_URL` | — | if set, webhook mode; only `https://`, except with `TELEGRAM_API_URL` |
| `TELEGRAM_WEBHOOK_SECRET` | — | required with a webhook: 32–256 characters `A-Z a-z 0-9 _ -` |
| `TELEGRAM_API_URL` | api.telegram.org | another Bot API server: the double or a local Bot API server |
| `API_URL` | `http://127.0.0.1:8000` | where the polling bot fetches data from |
| `WEBAPP_URL` | — | the Mini App address (`https://` only); then the menu button opens it |
| `BOT_ADMIN_IDS` | — | `user_id`s separated by commas: who may use `/scrape` and «🛠 Адмін» (Admin); read by `load_admin_settings` (below) |

### Who Is an Admin in the Bot Is Decided Where the API Admin Is { #bot-admins }

**Before.** The first version of the step read `BOT_ADMIN_IDS` in `load_bot_settings` and put it into `BotSettings.admin_ids`. That produced two independent rules of "who is an admin": the API admin from `AdminSettings` (step 8), the bot admin from its own list. A bot with `BOT_ADMIN_IDS=1001` allowed `/scrape` even when admin access of the API was not configured at all (writing to the API gives `503`). And `BOT_ADMIN_IDS=1001,@olena` failed at startup with a bare `ValueError: invalid literal for int() with base 10: '@olena'`.

**Now.** `BOT_ADMIN_IDS` is a field of the same `AdminSettings` as the name and the password hash:

```python title="news_hub/security.py (fragment)"
@dataclass(frozen=True)
class AdminSettings:
    jwt_secret: str
    username: str
    password_hash: str
    expire_minutes: int = 30
    telegram_ids: frozenset[int] = frozenset()     # admins in the bot: /scrape (step 9)


def parse_telegram_ids(raw: str) -> frozenset[int]:
    """BOT_ADMIN_IDS=1001, 2002 → {1001, 2002}. Not a number is an error at startup, not "there is no admin"."""
    items = [item for item in raw.replace(" ", "").split(",") if item]
    if not all(item.isascii() and item.isdecimal() for item in items):
        raise RuntimeError("BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002")
    return frozenset(int(item) for item in items)


def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    telegram_ids = parse_telegram_ids(env.get("BOT_ADMIN_IDS", ""))
    if not secret and not password_hash:
        if telegram_ids:
            # Earlier the bot had its own admin list and worked without API admin access: two rules of "who is an admin".
            raise RuntimeError("BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                               "(адмін один для API і бота)")
        return None
    ...                                            # checks of the secret and the hash, as in step 8
    return AdminSettings(..., telegram_ids=telegram_ids)


def telegram_admin_ids(settings: AdminSettings | None) -> frozenset[int]:
    """Who may use /scrape in the bot: nobody if admin access is not configured."""
    return settings.telegram_ids if settings is not None else frozenset()
```

The check (`settings_demo.py`): admins with access configured, without `BOT_ADMIN_IDS`, without admin access at all; then three errors: `BOT_ADMIN_IDS` without admin access, `1001,@olena` and the full-width digits `１００１`:

```text
--- хто адмін у боті: AdminSettings.telegram_ids
frozenset({1001, 2002})
frozenset()
frozenset()
RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
```

The error messages mean: `BOT_ADMIN_IDS` is set but admin access is not (one admin for the API and the bot); `BOT_ADMIN_IDS` must be numeric Telegram ids separated by commas.

`１００１` are "full-width" digits: `isdecimal()` is `True` for them, so `isascii()` is also needed (the same trap as with `²` in the webhook time, [step 8](../08_security/webhooks.md#change)). The tests are `test_bot_admins_are_part_of_admin_settings` and `test_bad_bot_admins_fail_at_start` (3 cases) in `tests/unit/test_security.py`. The rule is the same as for secrets in step 8: badly configured, the application does not start; admin access not configured, there is no admin **anywhere**, neither in the API nor in the bot.

??? question "Think: in step 9 the bot needs admin access not only for `/scrape`. Why does a polling bot need `JWT_SECRET` even if it has no admins?"
    To sign requests to the API. A chat's subscriptions are endpoints with the `bot` role ([chapter 3](subscriptions_notify.md#subscriptions)), and the bot signs a token of this role itself with the `JWT_SECRET` key (`TokenSigner`). Without the key the bot could not even show Olena her subscriptions.

    So `python -m news_hub.bot` without admin access does not start at all, with an explanation ([change 2](#polling)).

## Change 2: Polling for Development { #polling }

```python title="news_hub/bot/__main__.py (fragment)"
async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_bot_settings()
    if settings is None:
        raise SystemExit("Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL")
    admin = load_admin_settings()
    if admin is None:
        raise SystemExit("Бот підписує запити до API ключем JWT_SECRET: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                         "(ті самі, що й для API)")
    redis = make_redis()
    client = NewsHubClient(settings.news_api_url, TokenSigner(admin))
    bot = create_bot(settings.token, settings.api_url)
    dp = create_dispatcher(client, redis, telegram_admin_ids(admin), settings.webapp_url)
    try:
        await bot.delete_webhook()
        await setup_bot_profile(bot, settings.webapp_url)
        await dp.start_polling(bot, allowed_updates=allowed_updates(dp))
    finally:
        await bot.session.close()
        await client.aclose()
        await redis.aclose()
```

Step by step:

1. **bot and admin settings** — without them it stops with an explanation (`SystemExit`);
2. **the API client** — real HTTP to `API_URL` with a `TokenSigner` (in a webhook it is `ASGITransport`);
3. **`delete_webhook()` first.** Telegram does not give updates both ways at once: while a webhook hangs on the bot (for example, from the server), `getUpdates` gets `409`;
4. **`setup_bot_profile`** — the command menu, the description, the menu button;
5. **`start_polling(..., allowed_updates=allowed_updates(dp))`** — which kinds of update to ask for. `allowed_updates(dp)` asks the dispatcher itself what it has handlers for: `message` and `callback_query`;
6. **`finally`** — close everything that was opened, even after Ctrl+C.

??? question "Think: why `allowed_updates`? Does Telegram not send everything anyway?"
    Telegram **remembers** the last `allowed_updates` list. If once the bot asked only for `["message"]`, and later inline buttons appeared, presses (`callback_query`) simply will not arrive, and the buttons will be "silent" without any error.

    So we do not write the list by hand but take it from the dispatcher: you added a button handler, and `callback_query` appeared in the list by itself. The test `test_profile_and_allowed_updates` checks that both `message` and `callback_query` are there.

### Live: the API, the Bot and the Double { #polling-run }

Four terminals from the step folder. The database is an SQLite file after `alembic upgrade head`, Redis is `fakeredis://`. `JWT_SECRET` and `ADMIN_PASSWORD_HASH` come from `python -m news_hub.security` ([step 8](../08_security/admin_jwt.md#bcrypt)), the same for the API and the bot:

```bash
python -m tests.telegram_twin --port 18081
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…' REDIS_URL=fakeredis://
uvicorn news_hub.api:app --port 18047
API_URL=http://127.0.0.1:18047 BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:18081 \
    BOT_ADMIN_IDS=1001 python -m news_hub.bot
```

In the fourth terminal, "user" 1001 (who is also the admin):

```bash
curl -X POST localhost:18081/_twin/say -d '{"text": "/news", "chat_id": 1001}'
curl -X POST localhost:18081/_twin/say -d '{"text": "/scrape snapshot", "chat_id": 1001}'
curl -X POST localhost:18081/_twin/say -d '{"text": "/news 2", "chat_id": 1001}'
curl 'localhost:18081/_twin/sent?chat_id=1001'
```

Every `/_twin/say` answers `{"mode": "polling", "queued": 1}`: the update waits in a queue until the bot takes it. `/_twin/sent` returns a JSON list; here, one line per message:

```text
'📰 <b>Свіжі новини</b>\n\nНовин поки немає — зазирни трохи згодом.'
'Зібрано: 168, нових: 168, відхилено: 0'
'📰 <b>Свіжі новини</b> · 1–2\n\n<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>\n<i>rbc.ua · щойно</i>\n\n<b>2.</b> <b><a href="https://www.rbc.ua/rus/news/bilshe-9-travnya-k-ukrayina-zminila-format-1778170522.html">Більше не "9 травня": як Україна змінила формат вшанування перемоги над нацизмом</a></b>\n<i>rbc.ua · щойно</i>'
```

The most interesting part is in the **bot's** log: every update is HTTP requests to our API:

```text
2026-12-16 11:39:33,806 INFO aiogram.dispatcher: Start polling
2026-12-16 11:39:33,807 INFO aiogram.dispatcher: Run polling for bot @news_hub_bot id=123456 - 'news_hub'
2026-12-16 11:39:34,867 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/events?skip=0&limit=6&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:39:34,879 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:39:34,883 INFO aiogram.event: Update id=1 is handled. Duration 67 ms by bot id=123456
2026-12-16 11:39:36,886 INFO httpx: HTTP Request: POST http://127.0.0.1:18047/api/scrape "HTTP/1.1 200 OK"
2026-12-16 11:39:36,887 INFO aiogram.event: Update id=3 is handled. Duration 57 ms by bot id=123456
2026-12-16 11:39:38,856 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/events?skip=0&limit=3&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:39:38,863 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:39:38,865 INFO aiogram.event: Update id=5 is handled. Duration 20 ms by bot id=123456
```

And in the **API** log, the same requests from its side:

```text
11:39:34 INFO news_hub: 9616b662 GET /api/events → 200 22.2 ms
11:39:34 INFO news_hub: 890e6e59 GET /api/news/stats → 200 9.8 ms
11:39:36 INFO news_hub: 3d4cb47b POST /api/scrape → 200 52.8 ms
11:39:38 INFO news_hub: 999b9d97 GET /api/events → 200 8.8 ms
11:39:38 INFO news_hub: cd3447c5 GET /api/news/stats → 200 5.4 ms
```

??? question "Think: `/news 2` asks for two news items, but the bot requests `limit=3` from the API. `/news` (5 items) gives `limit=6`. Where does the “extra” item come from?"
    To know whether to show the «Старіші ➡️» (Older) button. If the API returned one item more than has to be shown, there is something further. That is cheaper than a separate request "how many news items are there in total". `news_page` in `views.py` shows `size` items, and the "extra" one only switches the button on.

Without settings the bot does not start, and every refusal explains what to do:

```text
Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL
Бот підписує запити до API ключем JWT_SECRET: задай JWT_SECRET і ADMIN_PASSWORD_HASH (ті самі, що й для API)
RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
```

The lines say: set `BOT_TOKEN` (from @BotFather), plus `TELEGRAM_API_URL` for the double; the bot signs requests to the API with `JWT_SECRET`, so set `JWT_SECRET` and `ADMIN_PASSWORD_HASH` (the same as for the API); `BOT_ADMIN_IDS` is set but admin access is not.

## Change 3: Webhook in FastAPI { #webhook }

With `BOT_TOKEN` the application builds the bot in `lifespan`, and with `TELEGRAM_WEBHOOK_URL` it also registers the webhook:

```python title="news_hub/api.py (fragment)"
async def start_bot(app: FastAPI) -> None:
    """Step 9: the bot in the API process. Notifications, the collector and the morning digest are here in any mode.

    In webhook mode updates are processed here too: the bot calls this same application through `httpx.ASGITransport(app)`,
    the same API client as in polling, with all the middleware, but without the network and without a request "to itself".
    """
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_client = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    signer = TokenSigner(app.state.admin) if app.state.admin is not None else None
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    app.state.dispatcher = dp = create_dispatcher(client, app.state.redis, telegram_admin_ids(app.state.admin),
                                                  settings.webapp_url)
    if settings.webhook_url:
        await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                              allowed_updates=allowed_updates(dp))
    await setup_bot_profile(bot, settings.webapp_url)
```

And on shutdown (`lifespan` after `yield`):

```python title="news_hub/api.py (fragment lifespan)"
    if app.state.bot_client is not None:
        await app.state.bot_client.aclose()
    if app.state.bot is not None:
        await app.state.bot.session.close()   # we do NOT delete the webhook: during a restart it may already have been
```

??? question "Think: the bot, the client and the dispatcher lie in `app.state`. Why not `Depends(..., scope="lifespan")`, as with the store in step 1?"
    Because not only endpoints use them. The dispatcher processes an update **in a background task** after the webhook response, `Notifier` sends messages from a background task after a collection, and the collector from the schedule loop that `lifespan` itself starts. None of these places is an endpoint, so `Depends` does not reach there. Objects shared by requests and by code outside requests are created once in `lifespan` and live in `app.state` ([Scheduled Task](scheduled_collector.md#app-state)).

The endpoint itself:

```python title="news_hub/api.py (fragment)"
TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@app.post("/api/telegram/webhook", tags=["telegram"], summary="Update від Telegram", description=TELEGRAM_WEBHOOK_DOC,
          responses={400: error_doc("Тіло запиту — не update Telegram.", "це не update Telegram"),
                     401: error_doc("Секретний заголовок `X-Telegram-Bot-Api-Secret-Token` не збігається.",
                                    "неправильний секрет webhook"),
                     413: BODY_TOO_LARGE,
                     503: error_doc("Бот вимкнений або працює в режимі polling.",
                                    "бот вимкнений або працює через polling")})
async def telegram_webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    bot, dispatcher, settings = request.app.state.bot, request.app.state.dispatcher, request.app.state.telegram
    if bot is None or dispatcher is None or settings is None or settings.webhook_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="бот вимкнений або працює через polling")
    if not verify_secret_token(settings.webhook_secret.encode(), request.headers.get(TELEGRAM_SECRET_HEADER)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильний секрет webhook")
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except (ValueError, ValidationError) as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="це не update Telegram") from error
    background.add_task(dispatcher.feed_update, bot, update)
    return {"ok": True}
```

```python title="news_hub/webhooks.py (fragment)"
def verify_secret_token(expected: bytes, received: str | None) -> bool:
    """For Telegram (step 9): the X-Telegram-Bot-Api-Secret-Token header, compared without a timing leak."""
    return received is not None and hmac.compare_digest(received.encode(), expected)
```

The path of one request, step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. is the bot on in webhook mode?"]
        direction LR
        a1{"bot, dispatcher<br>and webhook_secret present?"} -- no --> a2["503 the bot is off<br>or works through polling"]
    end
    subgraph S2 ["2. the secret header"]
        direction LR
        b1{"verify_secret_token<br>compare_digest"} -- no --> b2["401 wrong<br>webhook secret"]
    end
    subgraph S3 ["3. is the body an update?"]
        direction LR
        c1{"Update.model_validate"} -- no --> c2["400 this is not<br>a Telegram update"]
    end
    subgraph S4 ["4. response and processing"]
        direction LR
        d1["200 ok: true"] --> d2["after the response:<br>dispatcher.feed_update"]
    end
    S1 -- yes --> S2
    S2 -- yes --> S3
    S3 -- yes --> S4

    class a1,b1,c1 decision
    class a2,b2,c2 error
    class d1 success
    class d2 warning
```

??? question "Think: why the secret first and then parsing the body? Does it matter in which order you refuse?"
    It does. Parsing somebody else's JSON is work that anyone can order: a large or cleverly nested document makes the server spend CPU and memory. The secret is checked in microseconds and does not depend on the body. So we **do not parse** a stranger's body **at all**, just like the webhook of step 8, where the HMAC signature is checked before `json.loads`.

??? question "Think: why `200` at once and the processing in `BackgroundTasks`? The bot will answer the person anyway."
    Telegram does not wait long for the response to a webhook. If it gets none, it considers the delivery failed and **sends the same update again**. If processing `/news` takes longer (an API request, the model), the bot would answer the person twice. A quick `200` tells Telegram "received", and all the work goes on afterwards.

    The consequence: the order of replies is not guaranteed. Two quick updates may be processed in parallel.

A few more decisions of this endpoint:

- **the secret is in a header, the path has no secret**: the path gets into access logs (uvicorn, nginx);
- **`compare_digest`, not `==`**: `==` stops at the first mismatch, and the secret can be guessed character by character from the response time;
- **no `AdminDep`**: Telegram does not have our JWT; the protection is the secret header. So the path was added to `PUBLIC` in the test `test_admin_api.py` with an explanation;
- **the webhook is not deleted on shutdown**: during a restart the new process has already set the webhook; the old one, by removing it, would leave the bot without updates.

The step 8 test `test_every_other_endpoint_requires_admin` worked as it should: the new `POST` without `AdminDep` turned it red until the path was added to `PUBLIC`, deliberately, with a comment:

```python title="tests/integration/test_admin_api.py (fragment)"
    ("POST", "/api/telegram/webhook"),              # step 9: its own protection, the Telegram secret header
```

### Time in a Request { #sequence }

```mermaid
sequenceDiagram
    participant U as user in Telegram
    participant T as Telegram Bot API
    participant A as news_hub (FastAPI)
    participant D as Dispatcher (aiogram)
    participant C as NewsHubClient

    Note over A,T: startup: setWebhook(url, secret_token, allowed_updates)
    U->>T: /news 1
    T->>A: POST /api/telegram/webhook<br/>X-Telegram-Bot-Api-Secret-Token
    A->>A: verify_secret_token → Update.model_validate
    A-->>T: 200 {"ok": true}
    A->>D: feed_update (after the response)
    D->>C: api.news(0, 1)
    C->>A: GET /api/events (ASGITransport, no network)
    A-->>C: 200 [...]
    D->>T: sendMessage(chat_id, HTML)
    T-->>U: 📰 Свіжі новини · 1–1
```

## The Result: the Webhook Live { #webhook-run }

uvicorn with the bot, "Telegram" is the double. `TELEGRAM_WEBHOOK_URL` on `http://` is allowed only because `TELEGRAM_API_URL` is set:

```bash
python -m tests.telegram_twin --port 18081
export REDIS_URL=fakeredis:// BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:18081
export TELEGRAM_WEBHOOK_URL=http://127.0.0.1:18047/api/telegram/webhook
export TELEGRAM_WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn news_hub.api:app --port 18047
```

`lifespan` registered the webhook, and `/_twin/say` now does not queue the update but sends it to our address:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo
{"ok": true, "result": {"url": "http://127.0.0.1:18047/api/telegram/webhook", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/news 1", "chat_id": 2002}'
{"mode": "webhook", "status": 200}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/start", "chat_id": 2002, "first_name": "<Олена & Ко>"}'
{"mode": "webhook", "status": 200}
```

What chat 2002 received (the first 160 characters of each message):

```text
"Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋\nЯ — бот новинного агрегатора news_hub: збираю свіжі новини з українських сайтів, показую головне й пишу сам, коли з'явл"
'📰 <b>Свіжі новини</b> · 1–1\n\n<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки кошт'
```

The uvicorn log:

```text
11:39:59 INFO news_hub: 09da533a POST /api/telegram/webhook → 200 7.3 ms
11:39:59 INFO news_hub: 0633c754 POST /api/telegram/webhook → 200 1.0 ms
11:39:59 INFO news_hub: fe6b63d4 GET /api/events → 200 15.1 ms
11:39:59 INFO news_hub: bb92088b GET /api/news/stats → 200 8.4 ms
```

What you can see here:

- **`200` in a few milliseconds**: processing happens after the response.
- **`GET /api/events` and `GET /api/news/stats` come after both `200`.** This is the bot in a background task going to the API through `ASGITransport`: the request passes the log middleware like any other, but without the network. There are no uvicorn lines `INFO: 127.0.0.1… "GET …"` for them: uvicorn did not see them.
- **The greeting arrived first**, although `/start` was sent second: `/start` does not go to the API, and `/news 1` does. The order of replies is not guaranteed.

Strangers' requests, past the double, directly:

```text
$ curl -s -w ' %{http_code}\n' -X POST localhost:18047/api/telegram/webhook -H 'Content-Type: application/json' -d '{"update_id": 1}'
{"detail":"неправильний секрет webhook"} 401
$ curl -s -w ' %{http_code}\n' -X POST localhost:18047/api/telegram/webhook -H "X-Telegram-Bot-Api-Secret-Token: $TELEGRAM_WEBHOOK_SECRET" -H 'Content-Type: application/json' -d '{"hello": "world"}'
{"detail":"це не update Telegram"} 400
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getUpdates
{"ok": false, "error_code": 409, "description": "Conflict: can't use getUpdates method while webhook is active"}
```

The `detail` texts mean "wrong webhook secret" and "this is not a Telegram update".

```text
11:40:01 INFO news_hub: 34382c40 POST /api/telegram/webhook → 401 0.4 ms
11:40:01 INFO news_hub: fa9740f9 POST /api/telegram/webhook → 400 0.5 ms
```

Stop uvicorn, and the webhook stays:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo
{"ok": true, "result": {"url": "http://127.0.0.1:18047/api/telegram/webhook", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/help", "chat_id": 2002}'
{"mode": "webhook", "error": "ClientConnectorError: Cannot connect to host 127.0.0.1:18047 ssl:default [Connect call failed ('127.0.0.1', 18047)]"}
```

A new process that starts in place of the old one will get the next updates. To switch to polling, run `python -m news_hub.bot`: it calls `deleteWebhook` itself. The API is switched off at this point, and the bot says so honestly:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo      # після старту python -m news_hub.bot
{"ok": true, "result": {"url": "", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/news 1", "chat_id": 3003}'
{"mode": "polling", "queued": 1}
```

```text
2026-12-16 11:40:07,923 INFO news_hub: API відповів 0: API недоступний: ConnectError
2026-12-16 11:40:07,926 INFO aiogram.event: Update id=6 is handled. Duration 16 ms by bot id=123456
```

The log says the API answered 0: unavailable. Chat 3003 got `'😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.'` (The news server is unavailable right now. Try a bit later): the error handler from [chapter 1](bot_structure.md#errors).

On a server it is the same without `TELEGRAM_API_URL` and with `TELEGRAM_WEBHOOK_URL=https://<твій домен>/api/telegram/webhook` (your domain): Telegram sends a webhook only to `https://`.

## Tests { #tests }

```python title="tests/integration/test_telegram_webhook.py (fragment)"
@pytest.mark.parametrize("headers", [{}, {"X-Telegram-Bot-Api-Secret-Token": "guess"},
                                     {"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET[:-1]}])
async def test_wrong_secret_is_401(bot_api: httpx.AsyncClient, twin: TelegramTwin, headers: dict[str, str]) -> None:
    """An admin JWT in the webhook client does not help: Telegram has no token, only the secret header."""
    response = await bot_api.post(URL, json=twin.make_update("/scrape snapshot"), headers=headers)
    assert response.status_code == 401
    assert twin.sent() == []                                             # the update did not reach the bot


async def test_lifespan_sets_webhook_and_keeps_it(twin: TelegramTwin, monkeypatch: pytest.MonkeyPatch) -> None:
    """With BOT_TOKEN + TELEGRAM_WEBHOOK_URL the application registers the webhook with the secret itself and does not delete it on
    shutdown: during a restart the new process has already set its webhook."""
    monkeypatch.setenv("BOT_TOKEN", twin.token)
    monkeypatch.setenv("TELEGRAM_API_URL", twin.url)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_URL", "https://news.example/api/telegram/webhook")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", WEBHOOK_SECRET)
    async with app.router.lifespan_context(app):
        assert (twin.webhook_url, twin.webhook_secret) == ("https://news.example/api/telegram/webhook", WEBHOOK_SECRET)
        assert [method for method, _ in twin.calls] == ["setWebhook", "setMyCommands", "setMyDescription",
                                                        "setMyShortDescription", "setChatMenuButton"]
        assert set(twin.allowed_updates) == {"message", "callback_query"}   # otherwise the buttons stay silent
    assert twin.webhook_url                                              # the webhook is in place after shutdown
```

`bot_api` is an admin client with a JWT, so the first test also checks that the JWT gives nothing here. A secret without its last character (`WEBHOOK_SECRET[:-1]`) is also `401`. The file also has: a reply to `/help` with the secret, a press of the «Старіші ➡️» button through the webhook (`editMessageText` of the same message), `400` on a foreign body and `503` without a bot.

```text
$ pytest -q tests/integration/test_telegram_webhook.py
8 passed in 1.94s
```

## Where It Came From { #origin }

The base is the webhook from a starter template of a bot backend (`backend/api/webhook.py`, `backend/app.py`). What changed:

- **a secret in the path `/webhook/{SECRET}` + a header, compared with `!=`** → a path without a secret; the `X-Telegram-Bot-Api-Secret-Token` header through `verify_secret_token` of step 8. The path gets into logs, and `compare_digest` compares in constant time;
- **`await dp.feed_update(...)` before the response** → a `200` response at once, processing in `BackgroundTasks`: Telegram, not getting a response in time, sends the update again;
- **`await bot.delete_webhook()` on shutdown** → the webhook stays: otherwise a restart would leave the bot without updates;
- **the bot is always created, `settings.validate()` requires `BOT_TOKEN`** → without `BOT_TOKEN` there is no bot, the API works as in step 8;
- **a bot with its own database access** → the bot is an API client: in a webhook through `ASGITransport`, in polling through `API_URL`;
- **`TELEGRAM_WEBHOOK_SECRET` without a check** → 32–256 characters `A-Z a-z 0-9 _ -`, otherwise the application does not start.

In depth: Bot API — [getUpdates](https://core.telegram.org/bots/api#getupdates), [setWebhook](https://core.telegram.org/bots/api#setwebhook), [Marvin's Patent Pending Guide to All Things Webhook](https://core.telegram.org/bots/webhooks); aiogram — [webhook](https://docs.aiogram.dev/en/latest/dispatcher/webhook.html).

## The Rule { #rule }

!!! tip "The rule"
    Polling is for development, a webhook for a server, never both at once. A webhook is a public endpoint without a JWT, so its protection is a secret in a header, compared with `compare_digest`, and it is checked **before** the body is parsed. Answer `200` at once, process after the response, and do not delete the webhook on shutdown. Take `allowed_updates` from the dispatcher instead of writing it by hand.

## Summary { #summary }

1. **Polling**: the bot asks `getUpdates`, a separate process, data over HTTP to `API_URL`.
2. **Webhook**: Telegram does a `POST`, the bot is in the API process, data through `ASGITransport`.
3. **Settings are checked at startup**: `https://`, a secret of 32–256 characters, `WEBAPP_URL`, `BOT_ADMIN_IDS` only with admin access.
4. **The webhook endpoint**: `503` → `401` → `400` → `200` and processing after the response.
5. **The webhook is not deleted on shutdown**; polling calls `deleteWebhook` itself.

## Reference { #reference }

| | Polling | Webhook |
|---|---|---|
| Who initiates | the bot asks Telegram `getUpdates` ("anything new?") | Telegram does a `POST` to our address |
| What is needed | only outgoing internet access | a public address with `https://` |
| Where in `news_hub` | `python -m news_hub.bot` | `POST /api/telegram/webhook` in FastAPI |
| How the bot gets data | HTTP to `API_URL` | `httpx.ASGITransport(app)` |
| Both at once | no: while a webhook is on, `getUpdates` → `409 Conflict` | |

| Endpoint response | When |
|---|---|
| `503` | there is no bot (`BOT_TOKEN` not set) or it is in polling mode |
| `401` | the secret header is missing or does not match |
| `400` | the body is not a Telegram update |
| `200 {"ok": true}` | the update is accepted, processing after the response |

## Check Yourself { #check }

1. You started `python -m news_hub.bot` on your laptop while an API with a webhook runs on the server. What happens to the bot on the server?
2. Why is `TELEGRAM_WEBHOOK_URL=http://…` allowed only when `TELEGRAM_API_URL` is set?
3. Somebody sent a real update to `/api/telegram/webhook`, but without the header. What do they get, and does the update reach the bot?

??? success "Answers"

    1. The polling bot calls `deleteWebhook` at startup, and the server stops receiving updates: Telegram now gives them only through `getUpdates`, that is, to the laptop. To get them back, restart the API (it calls `setWebhook` again). So one token, one mode; for development it is better to have a separate bot from @BotFather.
    2. The real Telegram sends a webhook only to `https://`. `TELEGRAM_API_URL` means "not the real Telegram" (the double or a local Bot API server), and there `http://` is allowed for local checking.
    3. `401 неправильний секрет webhook` (wrong webhook secret). The body is not even parsed, the update does not reach the bot: `test_wrong_secret_is_401` checks that (`twin.sent() == []`).

**Next:** [Checkpoint](checkpoint.md) — the step's tests, practice, self-check.
