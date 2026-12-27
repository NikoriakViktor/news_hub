---
title: "aiogram 3 Project Structure: Router and Middleware"
description: "How to structure an aiogram 3 bot: Bot, Dispatcher, Router, filters, a rate limit middleware, handler order, FSM and why the bot calls an API, not a database."
---

# aiogram 3 Project Structure: Router and Middleware

**In short.** In aiogram 3 `Bot` sends messages, `Dispatcher` receives events, and `Router` holds handler functions with filters. The first handler whose filter matches runs, so put dialogues above general text. Move shared checks, such as a request limit, into middleware.

> Step 9 · chapter 1 of 5. Code: [`news_hub/bot/factory.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/factory.py), [`client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py), [`handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py), [`parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py), [`middlewares.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/middlewares.py), [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/telegram_twin.py).
> Examples: [`examples/telegram_bot/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/telegram_bot) — `plain_bot.py`, `parsing_demo.py`, `bot_demo.py`.
> Theory: [Part IX. Integrations](../../09_integrations/README.md), [FastAPI Depends: Dependency Injection with Examples](../../03_fastapi_core/dependencies.md).

> **What you will take from this chapter.** You will write the simplest bot in bare Python and see where it breaks. Then you will take apart what a bot on aiogram 3 consists of: `Bot`, `Dispatcher`, `Router`, middleware. Most importantly, you will understand why the News Hub bot does not open the database but goes to our own API, like any other client. And you will check all of this without the network and without a real token, against a Telegram "double".

## The Task { #task }

Dmytro's mum, Olena, wants to see news in Telegram, where she spends her day anyway, not in Swagger. Dmytro wants to give her a bot that:

- shows fresh news, the digest, search and subscriptions, with buttons and commands;
- takes data from the same database as the API, **and by the same rules**: the same limits, the same admin rights, the same errors;
- is built by one factory for three cases: a webhook in FastAPI, polling from the console, and tests;
- is tested without the network and without a real token.

## How Telegram Talks to a Bot { #bot-api }

A bot is an ordinary program. It receives an **update** from Telegram, a JSON with what the person did (wrote a message or pressed a button), and answers with calls to the Telegram HTTP API: `https://api.telegram.org/bot<TOKEN>/sendMessage`. A Bot API response always has the same format, like HTTP API errors from [Part I](../../01_http_and_rest/README.md): whether it succeeded, and what exactly.

```json
{"ok": true, "result": {...}}
{"ok": false, "error_code": 403, "description": "Forbidden: bot was blocked by the user"}
```

An update with a command looks like this (this is exactly what the double builds in `make_update`):

```json
{"update_id": 9, "message": {"message_id": 9, "date": 1794431595, "text": "/news 1",
  "chat": {"id": 2002, "type": "private", "first_name": "Tom & Jerry"},
  "from": {"id": 2002, "is_bot": false, "first_name": "Tom & Jerry", "username": "olena"},
  "entities": [{"type": "bot_command", "offset": 0, "length": 5}]}}
```

How an update gets to the bot (Telegram sends it itself, a webhook, or the bot asks "anything new?", polling) is in [chapter 5](polling_webhook.md). Here it is enough to know that an update arrives **somehow**, and the bot has to answer it.

## "Telegram" Without Telegram: a Double of the Bot API { #twin }

Tests must not go to the network (a project rule from step 5), and there is no real token in CI. So all the bot tests and all the examples of this step work against a **double**: `tests/telegram_twin.py`. It is an aiohttp server, like the local servers of step 5: it answers in the Bot API format and records every call.

??? question "Think: the bot sends messages to `https://api.telegram.org/...`. How can you make it go to our local server without changing the bot's code?"
    Make the server address a **parameter**. aiogram can go to another Bot API server; the official local Bot API server works that way too. The bot factory accepts this address and takes it from the `TELEGRAM_API_URL` variable:

    ```python title="news_hub/bot/factory.py"
    def create_bot(token: str, api_url: str | None = None) -> Bot:
        session = AiohttpSession(api=TelegramAPIServer.from_base(api_url)) if api_url else None
        return Bot(token=token, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    ```

    Without `api_url`, `session=None`, and aiogram goes to api.telegram.org. The bot code is the same; only the address changes.

`parse_mode=HTML` applies to all the bot's messages: [chapter 2](html_replies.md) is about that.

The double is **not** Telegram. It reproduces only the documented rules that the tests need:

- a wrong token → `401 Unauthorized`;
- a chat in `twin.blocked` → `403 Forbidden: bot was blocked by the user`;
- `twin.retry_after = N` → the next N `sendMessage` calls get `429` with `parameters.retry_after`;
- `parse_mode=HTML`: only the allowed tags, and `<`, `>`, `&` outside a tag → `400 Bad Request: can't parse entities: …`;
- text longer than 4096 characters → `400 Bad Request: message is too long`;
- `getUpdates` while a webhook is on → `409 Conflict: can't use getUpdates method while webhook is active`;
- `setWebhook` remembers `url`, `secret_token` and `allowed_updates`; then the double sends updates there with the `X-Telegram-Bot-Api-Secret-Token` header;
- buttons: every message is stored together with its keyboard; `editMessageText` with the same text and buttons → `400 message is not modified`; `answerCallbackQuery` is recorded.

Plus some "service" routes that Telegram does not have: `POST /_twin/say` ("the user writes to the bot"), `GET /_twin/sent?chat_id=…` (what the bot sent), `POST /_twin/press` ("the user pressed a button").

```text
$ python -m tests.telegram_twin --port 8081
Двійник Telegram Bot API: http://127.0.0.1:8081  (TELEGRAM_API_URL=http://127.0.0.1:8081, BOT_TOKEN=123456:TEST-TOKEN)
$ curl -s localhost:8081/botWRONG/getMe
{"ok": false, "error_code": 401, "description": "Unauthorized"}
```

The line in this output that starts with `Двійник` means "Telegram Bot API double".

## First, Plain Python { #plain-python }

Before taking a library, let us write a bot on the standard library: `urllib` and a loop. That way you can see what the library does for us. The full file is [`examples/telegram_bot/plain_bot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/plain_bot.py); it starts the double on port 18091 itself.

```python title="examples/telegram_bot/plain_bot.py (fragment)"
def call(method: str, **params: object) -> dict:
    """One Bot API call: POST with form parameters → JSON {"ok": ..., "result" | "description": ...}."""
    data = urllib.parse.urlencode({key: str(value) for key, value in params.items()}).encode()
    request = urllib.request.Request(f"{API}/{method}", data=data)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:                 # 4xx: Telegram answers with JSON too
        return json.load(error)


def handle(update: dict) -> None:
    """All the "logic" of the bot: if/elif on the text."""
    message = update["message"]
    chat_id, text, name = message["chat"]["id"], message.get("text", ""), message["from"]["first_name"]
    if text == "/start":
        reply = f"Привіт, <b>{name}</b>!"
    elif text.startswith("/news"):
        reply = "Новин поки немає."                      # where do the news come from? own SQL? an API request?
    else:
        reply = "Не знаю такої команди"
    result = call("sendMessage", chat_id=chat_id, text=reply, parse_mode="HTML")
    ...

offset = 0
for _ in range(2):                                      # a real bot spins this loop forever
    updates = call("getUpdates", offset=offset, timeout=0)["result"]
    for update in updates:
        handle(update)
        offset = update["update_id"] + 1                # "I have already seen these"
```

Olena (1001) writes `/start` and `/news 3`, and a user named `Tom & Jerry` (2002) writes `/start` and `привіт` (hello). Output:

```text
$ python ../../examples/telegram_bot/plain_bot.py
getMe → news_hub_bot
цикл polling:
  '/start'     від 'Олена'         → ok=True 
  '/news 3'    від 'Олена'         → ok=True 
  '/start'     від 'Tom & Jerry'   → ok=False Bad Request: can't parse entities: unsupported entity at byte offset 15
  'привіт'     від 'Tom & Jerry'   → ok=True 
що отримала 2002: ['Не знаю такої команди']
```

It works! Thirty lines, and the bot replies. But look carefully at the third line.

??? question "Think: what hurts in this bot? Name at least four things you would have to add to release it to people."
    1. **The name `Tom & Jerry` broke the greeting.** Telegram rejected the message, and the person got nothing. [Chapter 2](html_replies.md) is devoted to this.
    2. **Where do the news come from?** If we write SQL right in `handle`, we get two copies of the logic: one in the API, the other in the bot. Limits, admin rights and the cache would have to be repeated.
    3. **`if/elif` grows with every command.** Ten commands, buttons, "write a word" dialogues, and `handle` becomes a wall of conditions. There is no place to put the shared things: a message limit, an admin check, "get the data".
    4. **There is no conversation state.** The bot asks "which word?", the person answers `бюджет` (budget). How will the bot know that `бюджет` is an answer to its question and not a new command?
    5. **There are no tests.** To check a reply, you have to start the double and look with your own eyes.

## The Problem { #problem }

The simple bot showed five sore points: somebody else's text breaks the HTML; data has to be taken in a way that does not duplicate the API logic; an `if/elif` chain has no place for shared checks; there is no conversation state; there are no convenient tests.

The aiogram 3 library covers the third, fourth and fifth: routing, middleware, states (FSM) and feeding an update directly in tests. HTML is a matter for our code ([chapter 2](html_replies.md)). And the second sore point is the most important architectural one: change 2 is about it.

## The Idea: a Taxi Dispatch Office { #idea }

Picture a taxi dispatch office. A call (update) comes to the switchboard. The **dispatcher** (`Dispatcher`) does not drive: they look at what the order is and pass it to the driver whose rule fits: "airport, the minivan driver; railway station, the sedan driver; the rest, whoever is free". The list of these rules is the **route book** (`Router`). At the entrance of the office stands a **guard** (outer middleware): "you have already called twenty times today, wait". And before the driver sets off, a **mechanic** (inner middleware) gives them the car keys and a trip sheet (the data needed for the ride).

And most importantly: a driver does not have their own petrol. They fill up at the company's **shared petrol station**, our API. So all the cars have the same petrol, the same prices and the same accounting.

| Dispatch office | News Hub bot |
|---|---|
| a call | an update from Telegram |
| the phone line | `Bot`: the Telegram HTTP client (`send_message`, `edit_message_text`) |
| the dispatcher | `Dispatcher`: accepts an update and leads it through the middleware to the right handler |
| the route book | `Router`: handlers with filters |
| the guard at the entrance | `RateLimitMiddleware` (outer): 20 messages per 60 s |
| the mechanic with keys | `InjectMiddleware` (inner): gives the handler `api`, a client of our API on behalf of this person |
| the shared petrol station | our HTTP API: `NewsHubClient` / `UserApi` |

## Change 1: `Bot`, `Dispatcher`, `Router` { #parts }

A bot with aiogram 3 has three parts, and each has a counterpart in FastAPI:

- **`Bot`** — an HTTP client of the Bot API: `send_message`, `edit_message_text`, `set_webhook`, `set_my_commands`. The counterpart is an `httpx` client, only for Telegram.
- **`Dispatcher`** — receives an update and leads it through the middleware to the right handler. The counterpart is the `app` application with middleware.
- **`Router`** — a set of handlers with filters (`F.text`, `StateFilter(...)`, our `Act("news")`). The counterpart is `APIRouter` with routes.

The dispatcher factory receives **all** the dependencies as parameters: the API client, Redis, the admins, the Mini App address:

```python title="news_hub/bot/factory.py"
BOT_RATE_LIMIT, BOT_RATE_WINDOW = 20, 60           # messages and presses from one user per minute
FSM_TTL = 3600                                     # an unfinished form (waiting for a word) lives an hour


def create_dispatcher(client: NewsHubClient, redis: Redis, admin_ids: frozenset[int] = frozenset(),
                      webapp_url: str | None = None) -> Dispatcher:
    dp = Dispatcher(storage=RedisStorage(redis, state_ttl=FSM_TTL, data_ttl=FSM_TTL))
    limiter = RateLimitMiddleware(redis, BOT_RATE_LIMIT, BOT_RATE_WINDOW)
    inject = InjectMiddleware(client, admin_ids, webapp_url)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(limiter)
        observer.middleware(inject)
    dp.include_router(handlers.build_router())
    return dp
```

Let us read it line by line:

- `Dispatcher(storage=RedisStorage(...))` — where to keep the conversation state ("the bot is waiting for a word for a subscription"). In Redis the state survives a restart of the bot and is the same for all processes; it lives for an hour (`FSM_TTL`).
- `observer.outer_middleware(limiter)` and `observer.middleware(inject)` — for two kinds of update: messages (`dp.message`) and button presses (`dp.callback_query`).
- `dp.include_router(handlers.build_router())` — the route book, a new one every time (why is in change 4).

??? question "Think: why pass `client` and `redis` as parameters instead of taking them from global module variables?"
    Because three different places call the same factory, and each has its own dependencies:

    - `start_bot` in the FastAPI `lifespan` (webhook): the API client goes to **the same process** through `httpx.ASGITransport(app)`, Redis is `app.state.redis`;
    - `python -m news_hub.bot` (polling): the client goes over real HTTP to `API_URL`, Redis is `make_redis()`;
    - the tests (`BotHarness` in `tests/integration/conftest.py`): the client is `ASGITransport` over a test database, Redis is `fakeredis`.

    With global variables a test could not substitute its own, and webhook and polling would share the same thing. It is the same principle as `Depends` in FastAPI: **a function declares what it needs, and somebody from outside provides it**.

## Change 2: the Bot Is a Client of Our API { #client }

This is the main decision of the step. In the simple bot we tripped over the question "where do the news come from?". There are two ways:

1. The bot opens the database itself: `NewsRepository(session).latest(5)`.
2. The bot asks our API: `GET /api/events?limit=5`.

??? question "Think: the first way is shorter and faster, with no HTTP. What would we lose if the bot went to the database directly?"
    Everything the API does **around** the database:

    - **limits** (`rate_limit` from step 4): `/scrape` in the bot could be pressed as many times as you like;
    - **rights** (`AdminDep` from step 8): the "who is an admin" check would have to be written a second time;
    - **the cache** (step 4) and its invalidation;
    - **identical errors**: `404`, `409`, `503 LLM не налаштовано` (LLM is not configured): the bot would have its own texts for the same situations;
    - **one contract**: rename a news field in the API, and Swagger, Postman and the Mini App would see the change, while the bot would break quietly.

    Every rule would exist in two copies, and sooner or later the copies would drift apart. So the News Hub bot is a **client** of the API, like Swagger or Postman.

The client is `NewsHubClient`: one `httpx.AsyncClient` per bot process. And `UserApi` decides "on whose behalf" the request goes:

```python title="news_hub/bot/client.py (fragment)"
class NewsHubClient:
    """One httpx.AsyncClient per bot process; `for_user` is a "session" on behalf of a specific person."""

    def __init__(self, base_url: str = DEFAULT_API_URL, signer: TokenSigner | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, timeout: float = 30.0) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, transport=transport, timeout=timeout)
        self._signer = signer

    def for_user(self, user_id: int, admin: bool = False) -> "UserApi":
        return UserApi(self, user_id, admin)

    def _headers(self, access: Access, user_id: int) -> dict[str, str]:
        if access == "public":
            return {}
        if self._signer is None:
            raise ApiError(503, "бот не може підписати запит: на сервері не задано JWT_SECRET і ADMIN_PASSWORD_HASH")
        role: Role = "admin" if access == "admin" else "bot"
        subject = f"tg{user_id}" if access == "admin" else "bot"
        return {"Authorization": f"Bearer {self._signer.token(subject, role)}", BOT_USER_HEADER: str(user_id)}
```

Let us take apart three things: `access`, `TokenSigner`, `X-Bot-User`.

**`access` — which doors we open.** Every `UserApi` method knows whether it is public, a service one or an admin one:

```python title="news_hub/bot/client.py (fragment UserApi)"
    async def news(self, offset: int, limit: int, topic: str = "", group: str = "") -> list[NewsCard]:
        ...
        return [NewsCard.model_validate(item) for item in await self._call("GET", "/api/events", params=params)]

    async def subscribe(self, chat_id: int, keyword: str) -> SubscribeOut:
        data = await self._call("POST", f"/api/subscriptions/{chat_id}", "bot", json={"keyword": keyword})
        return SubscribeOut.model_validate(data)

    async def scrape(self, source: Literal["live", "snapshot"] = "live") -> ScrapeOut:
        return ScrapeOut.model_validate(await self._call("POST", "/api/scrape", "admin", json={"source": source}))
```

- anyone can read news (`"public"`), without a token;
- a chat's subscriptions only the bot (`"bot"`): these endpoints in the API are marked `dependencies=[BotDep]`;
- collection only an admin (`"admin"`), and `UserApi._call` refuses even before the request if the person is not in `BOT_ADMIN_IDS`: `ApiError(403, "ця дія — лише для адміністратора")` (this action is for the administrator only).

**`TokenSigner` — the bot signs tokens itself.** The bot does not know the admin password. Instead it has the same `JWT_SECRET` as the API and signs short tokens (10 minutes) with the `bot` or `admin` role. The API checks them with the same `require_bot` / `require_admin` from step 8. A ready token is cached in memory and renewed a minute before it expires.

**`X-Bot-User` — on behalf of which person.** Without this header all the bot's requests would have one address, and the API limit (10 model analyses, 10 web searches per minute) would be shared by all the bot's users together. The API middleware (`rate_client`) first checks the token and only for the `bot` role counts the limit on `tg<person id>`:

```python title="news_hub/middleware.py (fragment rate_client)"
    try:
        payload = decode_token(settings, authorization.removeprefix("Bearer "))
    except jwt.InvalidTokenError:
        return address                               # the endpoint will reject an invalid token; here it is just the address
    user = request.headers.get(BOT_USER_HEADER, "")
    if payload["role"] == "bot" and user.isascii() and user.lstrip("-").isdecimal():
        return f"tg{user}"
```

The API does not believe the header without a verified bot token: somebody from outside cannot substitute someone else's id for themselves. And requests with an `admin` role token (collection) are counted by address, as in step 8.

The bot reads the API response with its own small Pydantic models with `extra="ignore"`: `NewsCard`, `Stats`, `SubscribeOut`… The bot describes only the fields it reads. The API added a new field, and the bot does not break.

??? question "Think: in webhook mode the bot lives in the same process as the API. Does it really make an HTTP request “to itself” over the network?"
    No. In `start_bot` the client is created with `transport=httpx.ASGITransport(app=app)`:

    ```python title="news_hub/api.py (fragment start_bot)"
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    ```

    `ASGITransport` calls the FastAPI application right in memory, just like `httpx.AsyncClient` in the tests of step 5. The request passes through all the middleware (limits, log, security headers), but without the network, without DNS and without nginx. In polling mode the same client goes over real HTTP to `API_URL`. The bot code is identical in both cases.

The bot, the client and the Redis connection come from `lifespan` and are kept in `app.state`, not as a lifespan dependency `Depends(..., scope="lifespan")` from [step 1](../01_fastapi_basics/depends_and_lifespan.md). The reason: not only endpoints use them but also code outside a request: the schedule loop, sending in a background task, processing an update after the webhook response. `Depends` does not reach there.

## Change 3: One Action — a Command, a Button or a Word { #parsing }

The simple bot understood only the exact text `/start`. People do not write like that: someone presses the «📰 Новини» button, someone writes `новини 5` (news 5), someone `/news/3`. All of this is one wish.

So between the text and the handler stands the pure function `parse_input` (without aiogram, tested directly):

```python title="news_hub/bot/parsing.py (fragment)"
def parse_input(text: str) -> tuple[str, str]:
    """Message text → (action, argument). Button emoji and letter case do not matter."""
    clean = LEADING_SYMBOLS.sub("", text.strip())
    if match := NEWS.match(clean):
        ...
    if match := COMMAND.match(clean):
        key = (match.group(1) + match.group(2)).casefold()
        ...
        if key in ALIASES:
            ...
    if clean.startswith("/"):
        return "unknown", text.strip()
    if text.strip().endswith("?"):
        return "ask", text.strip()
    return "unknown", text.strip()
```

News have their own regular expression `NEWS`: it understands `/news 3`, `/news/3`, `/news3`, `новини 5`. The rest is the `ALIASES` dictionary "word or command → (action, whether it takes an argument)": `"/search"`, `"пошук"` (search), `"знайти"` (find) → `("search", True)`; `"/stats"`, `"статистика"` (statistics) → `("stats", False)`; and so on. `LEADING_SYMBOLS` removes emoji at the start, so the button «📰 Новини» is simply `Новини`.

??? question "Think: what will `parse_input` return for `newsletter`? And for `Що з бюджетом?` (What about the budget?)"
    Let us check ([`parsing_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/parsing_demo.py)):

    ```text
    '/news 3'                → ('news', '3')
    '/news/3'                → ('news', '3')
    '/news3'                 → ('news', '3')
    '/news@news_hub_bot 3'   → ('news', '3')
    'новини 5'               → ('news', '5')
    '📰 Новини'               → ('news', '')
    'newsletter'             → ('unknown', 'newsletter')
    'пошук бюджет'           → ('search', 'бюджет')
    '🔔 Підписки'             → ('subs', '')
    '/subscribe Бюджет'      → ('subscribe', 'Бюджет')
    '/START'                 → ('start', '')
    'Що з бюджетом?'         → ('ask', 'Що з бюджетом?')
    'привіт'                 → ('unknown', 'привіт')
    '/foo'                   → ('unknown', '/foo')
    ```

    `newsletter` starts with "news", but it is **not** a command: the `NEWS` regular expression requires that no letter follows the word. And a text with a question mark at the end is a question about the news (`ask`).

In the router, `parse_input` is used by the `Act` filter: the handler `cmd_news` fires on any text that `parse_input` recognised as `news`, and receives the argument in the `args` parameter:

```python title="news_hub/bot/handlers.py (fragment)"
class Act(Filter):
    """The "the person wants this action" filter: a command, a menu button or a word (parse_input). The argument is in `args`."""

    def __init__(self, *actions: str) -> None:
        self.actions = actions

    async def __call__(self, message: Message) -> bool | dict[str, Any]:
        if message.text is None:
            return False
        action, args = parse_input(message.text)
        return {"args": args} if action in self.actions else False
```

A filter in aiogram can return not only `True`/`False` but also a dictionary. Then these values become parameters of the handler, just as FastAPI passes values from `Query` or `Depends` into an endpoint.

`news_count` decides how many news items to show: empty is 5, `0` is 1, `99` is 10, and `²` or `три` (three) is `None` (a hint):

```text
''     → 5
'3'    → 3
'0'    → 1
'99'   → 10
'²'    → None
'три'  → None
```

`"²".isdigit()` in Python is `True`, but `int("²")` fails with `ValueError`. So `news_count` checks `isascii() and isdecimal()`. The same trap happened with the webhook time in [step 8](../08_security/webhooks.md#change).

## Change 4: a New Router for Every Dispatcher { #router }

A handler is an ordinary async function. They are registered by the function `build_router()`, not by a decorator over a module variable:

```python title="news_hub/bot/handlers.py (fragment build_router)"
def build_router() -> Router:
    """A new Router with all the handlers. Registration order = check order."""
    router = Router(name="news_hub")
    # 1. FSM states: the bot is waiting for an answer to its question
    router.message(StateFilter(SearchForm.query), F.text)(search_input)
    router.message(StateFilter(SubscribeForm.keyword), F.text)(subscribe_input)
    ...
    # 2. actions: a command, a menu button or a word are the same thing
    router.message(Act("start"))(cmd_start)
    router.message(Act("news"))(cmd_news)
    router.message(Act("subscribe"))(cmd_subscribe)
    router.message(Act("scrape"))(cmd_scrape)
    ...
    router.message(F.text.endswith("?"))(ask_text)
    # 3. the rest: a hint and the menu
    router.message(F.text)(unknown)
    router.message()(not_text)
    # buttons under messages
    router.callback_query(Nav.filter())(on_nav)
    router.callback_query(NewsPage.filter())(on_page)
    ...
    router.callback_query()(stale_button)
    # errors of any handler above
    router.errors(ExceptionTypeFilter(ApiError))(on_api_error)
    router.errors()(on_unexpected_error)
    return router
```

??? question "Think: why not the usual notation from the aiogram documentation, `router = Router()` at module level and `@router.message(...)` above each function?"
    Because aiogram attaches a Router to only **one** Dispatcher, and there can be several dispatchers in one process: the API and each test. Output ([`parsing_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/parsing_demo.py)):

    ```text
    --- той самий Router у двох диспетчерах
    RuntimeError: Router is already attached to <Dispatcher …>
    --- build_router(): новий роутер на кожен диспетчер
    два диспетчери — без помилки
    ```

    The function builds a new router every time, so each dispatcher gets its own. (The Ukrainian lines in the output say: "the same Router in two dispatchers", "build_router(): a new router for every dispatcher", "two dispatchers, no error".)

**Order matters.** aiogram checks handlers from top to bottom and stops at the first whose filter matched. So:

- **FSM states first.** The bot asked "which word?", the person answered `бюджет`. If actions came first, `бюджет` would go to `unknown`, and the bot would say «🤔 Не зрозумів» (I did not understand);
- **then actions**: their filters do not overlap, so the order between them does not matter;
- **`F.text` ("any text") last.** It also lets commands through. What happens if you put it first is in the [practice](checkpoint.md#modify).

## Change 5: Middleware — "`Depends` for the Bot" { #middlewares }

Dependencies reach a handler through its **parameters**. aiogram "injects" values from the `data` dictionary by parameter name, just as FastAPI passes the values of `Depends`:

```python title="news_hub/bot/handlers.py (fragment)"
async def cmd_news(message: Message, args: str, api: UserApi) -> None:
    count = news_count(args, NEWS_DEFAULT, NEWS_MAX)
    if count is None:
        await message.answer(f"Напиши, скільки новин показати: /news 5 (від 1 до {NEWS_MAX}).")
        return
    await show(message, await news_screen(api, 0, count))
```

`message` is given by aiogram itself, `args` by the `Act` filter, and `api` is put into `data` by middleware:

```python title="news_hub/bot/middlewares.py"
class InjectMiddleware(BaseMiddleware):
    def __init__(self, client: NewsHubClient, admin_ids: frozenset[int], webapp_url: str | None) -> None:
        self._client, self._admin_ids, self._webapp_url = client, admin_ids, webapp_url

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = event.from_user if isinstance(event, (Message, CallbackQuery)) else None
        user_id = user.id if user is not None else 0
        is_admin = user_id in self._admin_ids
        data["api"] = self._client.for_user(user_id, admin=is_admin)
        data["is_admin"] = is_admin
        data["admin_ids"] = self._admin_ids
        data["webapp_url"] = self._webapp_url
        return await handler(event, data)
```

Every update gets its own `UserApi` on behalf of exactly this person. The handler does not think about tokens, headers or admins: it simply says `api.news(...)` or `api.scrape(...)`.

Next to it is the **outer** limit middleware. Outer runs **before** routing, for every update; inner (`observer.middleware`) only when a handler has been found, right before it:

```python title="news_hub/bot/middlewares.py"
class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, limit: int, window: int) -> None:
        self._limiter = RateLimiter(redis, limit=limit, window=window)

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if not isinstance(event, (Message, CallbackQuery)) or event.from_user is None:
            return await handler(event, data)
        allowed, count, ttl = await self._limiter.hit(f"tg{event.from_user.id}", "bot")
        if allowed:
            return await handler(event, data)
        text = f"⏳ Забагато запитів: {self._limiter.limit} за {self._limiter.window} с. Спробуй через {ttl} с."
        if isinstance(event, CallbackQuery):
            await event.answer(text if count == self._limiter.limit + 1 else None)
        elif count == self._limiter.limit + 1:             # only the first overrun; after that we stay silent
            await event.answer(text)
        return None
```

`RateLimiter` is the same one that limits the API in step 4 (Redis `INCR` + `EXPIRE NX`); the key is `rate:bot:tg<user_id>`.

??? question "Think: why does the bot answer the message about the limit only once per window, but answer a button press every time?"
    Messages: if the bot answered "too many requests" to each of a hundred messages, it would flood the chat itself and spend its own Telegram limit. One warning is enough.

    A button: for every press Telegram waits for `answerCallbackQuery`. Without an answer a "clock" keeps spinning on the button in Telegram. So the bot always answers, only after the first time without text (`event.answer(None)`).

## Change 6: Screens, Buttons and a Conversation in Several Steps { #buttons }

The bot replies not only with text but with **screens**: HTML text plus buttons. A screen is `Screen(text, markup)` from `views.py`: a pure function "data from the API → text and buttons", without the network. A handler either sends a screen as a new message or, if a button was pressed, **changes that same message** (`editMessageText`), the `show` function:

```python title="news_hub/bot/handlers.py (fragment)"
async def show(event: Message | CallbackQuery, screen: Screen, toast: str | None = None) -> None:
    """Message → a new message; button → change the same message and answer the press."""
    if isinstance(event, Message):
        await answer_lines(event, screen.text.split("\n"), screen.markup)
        return
    message = event.message
    if isinstance(message, Message) and len(screen.text) <= MAX_MESSAGE:
        try:
            await message.edit_text(screen.text, reply_markup=screen.markup, disable_web_page_preview=True)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
            toast = toast or "Нового поки немає"           # the same text and buttons: Telegram refuses (400)
    ...
    await event.answer(toast)
```

There are two kinds of buttons (`keyboards.py`):

- **a reply keyboard** (`ReplyKeyboardMarkup`) — the main menu at the bottom of the screen instead of the usual phone keyboard. A press is an ordinary text message «📰 Новини», so the same `Act("news")` catches it;
- **inline buttons** under a specific message. A press arrives as a `callback_query` update with a `callback_data` string of up to 64 bytes.

`callback_data` is not an arbitrary string but aiogram's `CallbackData`: `NewsPage(offset=5, size=5).pack()` gives `"pg:5:5::"`, and the handler receives an already parsed object with types. The data contains only ids and numbers: a word of 40 Cyrillic letters takes 80 bytes, more than the Telegram limit.

**A conversation in several steps** uses FSM states (*finite state machine*). A person presses «➕ Додати» (Add) in subscriptions, the bot sets the state `SubscribeForm.keyword` and writes "write one word". The next message is caught by a handler with `StateFilter(SubscribeForm.keyword)`, which stands first in the router. The state lives in Redis (`RedisStorage`), so it survives a restart of the bot.

??? question "Think: the bot is waiting for a word for a subscription, but the person changed their mind and pressed «📰 Новини». What should happen?"
    The person must not get stuck in the form. Every state handler first calls `leave_state_on_menu`: if the text is a menu button or a command (`is_menu_input`), the state is cleared and the message is handed to the ordinary handlers (`raise SkipHandler()`). «📰 Новини» will show the feed and not «Це не схоже на одне слово» (This does not look like one word). The test is `test_menu_button_leaves_the_form`.

## API Errors — One Polite Reply { #errors }

The bot goes to the network, and the network sometimes does not answer. The API sometimes says `429`, `404` or `503`. Writing `try/except` in every handler is the same `if/elif` chain, only with exceptions.

Instead, `UserApi` turns any response ≥ 400 into `ApiError(status, detail, retry_after)`, and an unavailable API into `ApiError(0, "API недоступний: …")` (API unavailable). The router has an error handler `router.errors(ExceptionTypeFilter(ApiError))(on_api_error)` that translates the status into human language (`api_error_text`):

- `429` → «⏳ Забагато запитів — спробуй через 60 с.» (Too many requests, try again in 60 s);
- `0` → «😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.» (The news server is unavailable right now. Try a bit later);
- `401`/`403` → «🔒 …» with an explanation from the API;
- `404` → «🤷 Не знайшов: …» (Not found);
- `503` → «⏸ Тимчасово недоступно — спробуй за хвилину.» (Temporarily unavailable, try in a minute), `502` → «😕 Сервіс зараз не відповідає — спробуй за хвилину.» (The service is not responding, try in a minute): the internal reasons (the model provider, codes) stay in the log.

Any other exception is caught by `on_unexpected_error`: the full traceback goes to the log, and the person gets «😕 Щось пішло не так. Спробуй ще раз трохи пізніше.» (Something went wrong. Try again a bit later).

Live: the bot in polling mode, and the API is switched off. A person writes `/news 1`, the bot replies ([chapter 5](polling_webhook.md#webhook-run)):

```text
INFO news_hub: API відповів 0: API недоступний: ConnectError
'😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.'
```

## The Path of One Update { #trace }

Two messages from chat 2002 through the dispatcher, step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U1 ["update 1: «/subscribe Бюджет» from 2002"]
        direction LR
        a1{"RateLimit<br>rate:bot:tg2002 = 1 ≤ 20?"} -- yes --> a2["FSM states: no<br>Act: subscribe"]
        a2 --> a3["Inject:<br>api = UserApi(2002)"]
        a3 --> a4["cmd_subscribe<br>POST /api/subscriptions/2002"] --> a5["API: BotDep,<br>INSERT, COMMIT"] --> a6["✅ Subscribed<br>to «бюджет»"]
    end
    subgraph U2 ["update 2: «привіт» from 2002"]
        direction LR
        b1{"RateLimit<br>2 ≤ 20?"} -- yes --> b2["no action<br>matched"] --> b3{"F.text?"} -- yes --> b4["unknown()<br>Did not understand + menu"]
    end
    U1 --> U2

    class a1,b1,b3 decision
    class a2,b2 step
    class a3,a4,a5 warning
    class a6,b4 success
```

## The Result: the Bot Against the Double { #result }

[`bot_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/bot_demo.py) assembles the bot the same way as the `telegram` fixture in the tests: the double, the API over SQLite in memory, `fakeredis`, `FakeLLM`. `BotHarness.say` feeds an update through `dp.feed_update`, as the webhook and polling do; `press` is a button press. The admin is 1001. The output:

```text
$ python ../../examples/telegram_bot/bot_demo.py
--- 1. стрічка порожня, збір — лише адміну
/news (1001)            → ['📰 <b>Свіжі новини</b>\n\nНовин поки немає — зазирни трохи згодом.']
/scrape snapshot (2002) → ['Ця команда — лише для адміністратора.']
/scrape snapshot (1001) → ['Зібрано: 168, нових: 168, відхилено: 0']
--- 2. той самий екран — командою, словом, кнопкою
'/news 2'    → ['📰 <b>Свіжі новини</b> · 1–2']
'/news/2'    → ['📰 <b>Свіжі новини</b> · 1–2']
'новини 2'   → ['📰 <b>Свіжі новини</b> · 1–2']
'📰 Новини'   → ['📰 <b>Свіжі новини</b> · 1–5']
--- 3. кнопки під стрічкою «📰 Новини»
['1', '2', '3', '4', '5', 'Старіші ➡️', '🇺🇦 Україна', '🌍 Світ', '₿ Крипто', '🔄 Оновити', '⬅️ Меню']
Старіші ➡️ → нових повідомлень: 0 | те саме повідомлення: 📰 <b>Свіжі новини</b> · 6–10
'/news багато' → ['Напиши, скільки новин показати: /news 5 (від 1 до 10).']
--- 4. незнайомий текст
'привіт' → ['🤔 Не зрозумів «привіт».']
--- 4а. перша картка стрічки повністю
📰 <b>Свіжі новини</b> · 1–1

<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · щойно</i>
--- 5. виклики, які бот зробив у «Telegram»
{'sendMessage': 10, 'editMessageText': 1, 'answerCallbackQuery': 1}
--- 6. ліміт: 22 повідомлення поспіль від 4004
1 ['<b>Що я вмію</b>']
20 ['<b>Що я вмію</b>']
21 ['⏳ Забагато запитів: 20 за 60 с. Спробуй через 60 с.']
22 []
інший користувач (3003) у той самий час → ['<b>Що я вмію</b>']
```

(For shorter output, some replies are cut to the first line by the `short` function.)

The headings in the output mean: 1. the feed is empty, collection is for the admin only; 2. the same screen by a command, a word and a button; 3. the buttons under the «📰 Новини» feed; 4. an unfamiliar text; "4а" (4a) the first card of the feed in full; 5. the calls the bot made to "Telegram"; 6. the limit: 22 messages in a row from 4004, and another user (3003) at the same time.

What you can see here:

- **«Старіші ➡️» (Older) does not send a new message**: `editMessageText` changes the same one, and `answerCallbackQuery` answers the press. A wall of ten pages does not appear in the chat.
- **The limit is per person.** 4004 has used up their 20, while 3003 gets a reply in that same second.
- **Every screen is requests to the API.** In the log of the example every `/news` gives two lines: `GET /api/events → 200` and `GET /api/news/stats → 200` (the topics for the filter buttons).

## `/scrape` — Admin Only { #admin }

The bot is one more entrance into the application, and the rule of step 8 "only an admin can change things" holds here too. Telegram has no JWT, so the admins are a list of `user_id` in `BOT_ADMIN_IDS`. The list is read not by the bot but by `load_admin_settings` (`AdminSettings.telegram_ids`): without admin access in the API there are no admins in the bot either ([Polling and webhook](polling_webhook.md#bot-admins)).

```python title="news_hub/bot/handlers.py (fragment)"
async def cmd_scrape(message: Message, args: str, api: UserApi, is_admin: bool) -> None:
    """Admin command: collect news (`/scrape snapshot` uses the snapshot) through `POST /api/scrape`.

    The API sends notifications to subscribers after a collection, just as for any other client.
    """
    if not is_admin:
        logger.warning("/scrape від не-адміна %s", message.from_user.id if message.from_user else None)
        await message.answer("Ця команда — лише для адміністратора.")
        return
    report = await api.scrape("snapshot" if args.strip() == "snapshot" else "live")
    await message.answer(f"Зібрано: {report.news_found}, нових: {report.news_saved}, "
                         f"відхилено: {report.news_found - report.news_valid}")
```

The check here is double. The bot checks `is_admin` to answer the person clearly at once. And the API once more checks a token of the `admin` role, which the bot signs only for people in `BOT_ADMIN_IDS`. A non-admin's attempt goes into the log: `/scrape від не-адміна 2002` (/scrape from a non-admin), like a failed login to the API.

??? question "Think: an admin (or someone who stole their phone) presses `/scrape` ten times a minute. Who will stop them?"
    The API. `/scrape` in the bot is `POST /api/scrape`, and the `rate_limit` middleware from step 4 limits it with `LIMITS["scrape"]` (5 per 60 s). The bot gets `429` and shows «⏳ Забагато запитів — спробуй через 60 с.» (Too many requests, try again in 60 s).

    The test `test_scrape_uses_the_same_rate_limit_as_api` lowers the limit to 1 and checks that the second `/scrape` already gets this reply:

    ```text
    $ pytest -q tests/integration/test_bot.py -k scrape_uses
    1 passed, 40 deselected in 1.56s
    ```

    There was no need to write a separate limit for the bot: one table of limits, one place where you change "how many collections are allowed".

## Where It Came From { #origin }

The bot was not written from scratch. The base is a starter template of a bot on aiogram 3 (`app/bot.py`, `app/handlers/commands.py`, `app/middlewares/`): factories, a router, outer and inner middleware. What changed when it was moved into `news_hub`:

- **`create_dispatcher(redis)` read a global `config`** → dependencies as parameters: the API client, Redis, the admins. The same factories build the bot for webhook, polling and tests.
- **`router = Router(...)`, a module variable** → `build_router()`: aiogram attaches a Router to only one Dispatcher.
- **`InjectMiddleware` put a shared repository over Redis into `data`** → it would have put a database session, but the bot does not open the database at all: for every update there is a `UserApi` on behalf of the person.
- **`RateLimitMiddleware` on its own limit repository** → the same `RateLimiter` (`INCR` + `EXPIRE NX`) as in the API; one reply about the limit per window.
- **exact commands `Command("news")`** → `parse_input` and the `Act` filter: a command, a button and a word are one action.
- **`Bot(token=...)` only to api.telegram.org** → `TelegramAPIServer.from_base(api_url)`: the double in tests, a local Bot API server on a server.

The bot profile is set by `setup_bot_profile(bot, webapp_url)`: the command menu (the ☰ button), the description "What can this bot do?" before `/start`, the short description and the menu button (commands or the Mini App). The menu does not affect command handling: `/unsubscribe` and `/scrape` work although they are not in the menu.

In depth: aiogram — [Router](https://docs.aiogram.dev/en/latest/dispatcher/router.html), [Middlewares](https://docs.aiogram.dev/en/latest/dispatcher/middlewares.html), [Dependency injection](https://docs.aiogram.dev/en/latest/dispatcher/dependency_injection.html), [Finite State Machine](https://docs.aiogram.dev/en/latest/dispatcher/finite_state_machine/index.html).

## The Rule { #rule }

!!! tip "The rule"
    The bot is one more **client** of your API, not a separate application with its own SQL. Pass dependencies (the API client, Redis, the admins) into the factory as parameters, decide on whose behalf the request goes in middleware on every update, build the router with a function, put FSM states first and "any text" last. Then webhook, polling and tests assemble one and the same bot, and the API rules apply to everyone.

## Summary { #summary }

1. **A simple bot on `urllib`** works, but breaks on `&` in a name, and has no place for shared checks, conversation state and tests.
2. **aiogram 3:** `Bot` is the Telegram client, `Dispatcher` is routing with middleware, `Router` is handlers with filters.
3. **The bot is a client of the API.** `NewsHubClient`/`UserApi`; tokens of the `bot` and `admin` roles are signed by `TokenSigner`, the person is named by `X-Bot-User`. In a webhook, `ASGITransport` without the network.
4. **`parse_input` + `Act`**: a command, a button and a word are one action.
5. **Order in the router**: FSM states → actions → `F.text`; a new router for every dispatcher.
6. **Middleware**: outer is the limit of 20 per 60 s per person, inner is `api` on behalf of the person.
7. **API errors**: one error handler with human texts.

## Reference { #reference }

| Part | What it does | Counterpart in FastAPI |
|---|---|---|
| `Bot` | HTTP client of the Bot API | `httpx` client |
| `Dispatcher` | accepts an update, leads it through the middleware to a handler | `app` with middleware |
| `Router` | handlers with filters | `APIRouter` |
| outer middleware | before routing, for every update | application middleware |
| inner middleware | after a handler is chosen, before it | `Depends` |
| `data["api"]` | the `api: UserApi` parameter in a handler | the value of `Depends` |
| `CallbackData` | typed button data, ≤ 64 bytes | a `Path`/`Query` model |
| FSM in Redis | conversation state between messages | — |

| Who calls `create_dispatcher` | API client | Redis |
|---|---|---|
| `start_bot` in `lifespan` (webhook) | `ASGITransport(app)` | `app.state.redis` |
| `python -m news_hub.bot` (polling) | HTTP to `API_URL` | `make_redis()` |
| tests (`BotHarness`) | `ASGITransport(app)` over a test database | `fakeredis` |

## Check Yourself { #check }

1. Why does the bot not open the database, although that is faster?
2. What is `X-Bot-User`, and why does the API trust it only together with a bot token?
3. Why are FSM states registered first in the router?
4. Why does `BotHarness.say` feed an update through `dp.feed_update` instead of calling `cmd_news` directly?

??? success "Answers"

    1. So that the rules are in one place: limits, rights, cache, errors and data format live in the API. A bot that goes to the database would have copies of them, and they would drift apart.
    2. The Telegram id of the person on whose behalf the bot makes a request. The API counts the per-person limit by it. Without a verified `bot` role token anyone could substitute somebody else's id and eat up their limit, so `rate_client` looks at the header only after `decode_token`.
    3. aiogram takes the first handler whose filter matches. Otherwise the answer to the bot's question (`бюджет`) would be intercepted by actions or `F.text`.
    4. That way the update goes through the whole path, as in real work: the outer limit middleware, the router with filters, the inner middleware, the handler, error handling. A direct function call would skip everything except the handler itself.

**Next:** [Telegram Bot HTML: Escaping Text and the 4096 Limit](html_replies.md) — why `esc(name)` and `link(url, title)`, and not just an f-string.
