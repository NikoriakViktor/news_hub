---
title: "FastAPI Startup Fails on an External Service: How to Fix"
description: "Why an exception in lifespan stops the whole API when Telegram is down, and how to move the connection to an asyncio background task with retries."
---

# FastAPI Startup Fails on an External Service: How to Fix

**In short.** An exception in `lifespan` stops the whole application, so an unavailable Telegram can take the site down. Only the database and Redis are required at start. Connect the rest in a background task with `asyncio.create_task`, retries and pauses, and do not retry a `401` key error but write it to the log.

> Step 11 · section 4 of 6. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/api.py) (`start_bot`, `register_bot`), [`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/integration/test_telegram_webhook.py).
> The bot and the webhook: [step 9](../09_telegram_bot/index.md). Examples to run: [`examples/compose_deploy/background_retry.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/background_retry.py), [`examples/compose_deploy/telegram_lifespan.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/telegram_lifespan.py).

> **What you will take away from this section.** You will tell apart the dependencies without which the application cannot work from those without which it only does less. You will see how an unavailable Telegram in step 10 brings down the startup of the whole API, and you will move the bot registration into a background task with retries. You will check it in plain asyncio, on the real `lifespan`, and in Compose with a Telegram twin that appears later than the API.

## The task { #task }

A bot is configured in `.env`: `BOT_TOKEN`, `TELEGRAM_WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET`. At startup the API registers the webhook with Telegram (`setWebhook`) and the bot profile (commands, description, menu button). But Telegram is unavailable at that moment: a network failure, DNS, a block on the server, or, as in Compose with the twin, the `twin` container has not started yet.

Olena opens the news feed in her browser. Should she get an error because the bot cannot reach Telegram?

??? question "Think: in `lifespan` News Hub creates connections to the database, to Redis and to Telegram. Without which of them can the news API really not answer?"
    Without the database and Redis: the news is in the database, the cache and the limits are in Redis. These are exactly what `/health/ready` checks. And Telegram is needed only by the bot. The news feed, search and analysis do not depend on Telegram. If the whole API does not start because of Telegram, then the unavailability of **someone else's** service takes **ours** away from the users.

## Idea: the restaurant opens even when the supplier does not pick up the phone { #idea }

The restaurant opens at nine. In the morning the manager calls the fish supplier to confirm the delivery. The supplier does not pick up.

- **Bad:** the manager says "until I get through, we do not open". The guests stand at the door, although coffee, salads and desserts have nothing to do with fish.
- **Good:** the restaurant opens on time. An assistant in the back room calls the supplier again: in a minute, in two, in five, less and less often, so as not to be a nuisance. While there is no fish, the menu says "not available today" next to the fish dishes. Once through, the assistant writes it down in the log. And if the supplier answers "we do not work with you", calling back is pointless: the assistant writes that down and stops calling.

In code: "to open" is the `yield` in `lifespan`, after which uvicorn accepts requests. "The assistant in the back room" is the background task `asyncio.create_task(register_bot(…))`. "Less and less often" is the pauses of `1, 2, 5, 10, 30` seconds. "We do not work with you" is a `401` from Telegram, a wrong token.

## First, plain asyncio { #plain-python }

The script [`background_retry.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/background_retry.py) models this without FastAPI and aiogram: "Telegram" appears 1 s after the start, and the "API" answers `GET /api/news` every 0.5 s. Two versions of the startup: waiting for the registration right in the startup, and registering in the background:

```python title="examples/compose_deploy/background_retry.py (main part)"
async def startup_blocking() -> None:
    await register()                                     # an exception here = "Application startup failed"


async def register_with_retries(delays: tuple[float, ...] = (0.2, 0.4, 1.0)) -> bool:
    attempt = 0
    while True:
        try:
            await register()
            print(f"{t()}  бот зареєстрований (спроба {attempt + 1})")
            return True
        except ConnectionError as error:
            delay = delays[min(attempt, len(delays) - 1)]
            print(f"{t()}  Telegram недоступний ({error}): повтор через {delay} с")
            await asyncio.sleep(delay)
            attempt += 1
...
    setup = asyncio.create_task(register_with_retries())   # keep a reference: the task can be cancelled and awaited
    await serve_news(until=1.6)
```

```text
$ python examples/compose_deploy/background_retry.py
--- 1. реєстрація в старті
t=0.0 с  старт не вдався: Cannot connect to host telegram → жодного запиту новин
--- 2. реєстрація у фоні з повторами
t=0.0 с  GET /api/news → 200
t=0.0 с  Telegram недоступний (Cannot connect to host telegram): повтор через 0.2 с
t=0.2 с  Telegram недоступний (Cannot connect to host telegram): повтор через 0.4 с
t=0.5 с  GET /api/news → 200
t=0.6 с  Telegram недоступний (Cannot connect to host telegram): повтор через 1.0 с
t=1.0 с  GET /api/news → 200
t=1.5 с  GET /api/news → 200
t=1.6 с  telegram: setWebhook → ok
t=1.6 с  бот зареєстрований (спроба 4)
t=2.0 с  реєстрація завершилась: True, результат: True
```

In the output, the first part is "registration at startup" and the second "background registration with retries". `старт не вдався` means "startup failed", `жодного запиту новин` "not a single news request", `недоступний … повтор через` "unavailable … retry in", `бот зареєстрований (спроба 4)` "bot registered (attempt 4)".

??? question "Think: in the second version the news is served from the very first millisecond. What is still not thought through in this simple code for a real application?"
    Several things. What to do when the application stops while the registration is still going on (the task has to be cancelled). Which errors to retry and which not: a retry will not fix a wrong token, and `except Exception` would hide a mistake in our code in an endless loop. How not to flood the log and Telegram if the failure lasts an hour (the pauses have to grow up to a sensible limit). And how to test all of this in fractions of a second instead of minutes. The step code answers each of these questions.

## The problem: an exception in `lifespan` means a failed startup { #problem }

In steps 9–10 the registration was right in `lifespan` (in the `start_bot` function that it calls):

```python title="steps/10_docker/news_hub/api.py (fragment of start_bot)"
    if settings.webhook_url:
        await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                              allowed_updates=allowed_updates(dp))
    await setup_bot_profile(bot, settings.webapp_url)
```

A check on the real application: the script [`telegram_lifespan.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/telegram_lifespan.py) runs the `lifespan` of the step with `BOT_TOKEN` and `TELEGRAM_API_URL=http://127.0.0.1:59999` (nobody is listening there), an in-memory SQLite database and `fakeredis`:

```text
$ python examples/compose_deploy/telegram_lifespan.py steps/10_docker
старт не вдався: TelegramNetworkError: HTTP Client says - ClientConnectorError: Cannot connect to host 127.0.0.1:59999 ssl:default [Connect call failed ('127.0.0.1', 59999)]
```

`старт не вдався` in this output means "startup failed". An exception from `lifespan` means "Application startup failed. Exiting." for uvicorn. In Compose this is a chain:

1. the `api` process exits;
2. `restart: unless-stopped` restarts it;
3. the exception again, and so on in a loop;
4. `api` never becomes healthy;
5. nginx, which waits for `service_healthy`, does not start;
6. **`GET /api/news` is unavailable because Telegram is unavailable.**

The news is connected to the bot only in that the bot shows it.

## The change: registration is a background task with retries { #change }

```python title="news_hub/api.py (fragment)"
async def start_bot(app: FastAPI) -> None:
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_client = app.state.bot_setup = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    signer = TokenSigner(app.state.admin) if app.state.admin is not None else None
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    app.state.dispatcher = dp = create_dispatcher(client, app.state.redis, telegram_admin_ids(app.state.admin),
                                                  settings.webapp_url)
    # Step 11: registration with Telegram runs in the background. Before, a network failure to Telegram in lifespan stopped
    # the start of the whole API ("Application startup failed"): the container restarted in a loop, the news was unavailable.
    app.state.bot_setup = asyncio.create_task(register_bot(bot, settings, allowed_updates(dp)))


TELEGRAM_RETRY_DELAYS = (1, 2, 5, 10, 30)       # seconds between attempts; after that, every 30 s


async def register_bot(bot: Bot, settings: BotSettings, updates: list[str]) -> bool:
    """setWebhook (if a URL is set) and the bot profile (commands, description, menu button), with retries until Telegram
    answers. updates: the update types the bot handles; without callback_query the buttons would stay silent.

    A retry will not fix a wrong token (401): only a log record. True means registered.
    """
    for attempt in itertools.count():
        try:
            if settings.webhook_url:
                await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                                      allowed_updates=updates)
            await setup_bot_profile(bot, settings.webapp_url)
            logger.info("Telegram: бот зареєстрований (спроба %s)", attempt + 1)
            return True
        except TelegramUnauthorizedError:
            logger.error("Telegram: BOT_TOKEN не прийнято (401) — бот не працюватиме, API працює")
            return False
        except (TelegramAPIError, OSError) as error:
            delay = TELEGRAM_RETRY_DELAYS[min(attempt, len(TELEGRAM_RETRY_DELAYS) - 1)]
            logger.warning("Telegram недоступний (%s): повтор через %s с", error, delay)
            await asyncio.sleep(delay)
    return False                                  # unreachable: count() is infinite; for mypy
```

And at the end of `lifespan`, stop the task together with the application:

```python title="news_hub/api.py (fragment of lifespan)"
    yield
    ...
    if app.state.bot_setup is not None:
        app.state.bot_setup.cancel()          # still retrying the registration: stop it together with the application
```

Let's go through the decisions one by one.

**`asyncio.create_task(...)`.** `lifespan` does not wait for Telegram: the task starts, the `yield` comes at once, and uvicorn begins to accept requests.

**The task is kept in `app.state.bot_setup`.** There is a reference to it: asyncio keeps only a weak reference to tasks, and a task with no other reference can be removed by the garbage collector in the middle of its work. Besides, you can cancel it at shutdown and wait for it in a test.

??? question "Think: the bot, the dispatcher, the API client and the registration task live in `app.state`. In step 1 we gave the storage to endpoints through `Depends(get_store, scope='lifespan')`. Why `app.state` here?"
    These objects are needed not only by endpoints. The bot and Redis are used by background tasks (the scheduled collector, the morning digest, the Redis listener for WebSocket), by the webhook endpoint and by notifications. `lifespan` itself creates them in a certain order (first Redis, then the dispatcher that uses it) and closes them in reverse. A lifespan dependency suits a resource that is needed **only** by endpoints. For shared resources that background tasks and middleware use, News Hub deliberately keeps one place: `lifespan` and `app.state`.

**Pauses of `1, 2, 5, 10, 30`, then 30 s.** Fast if the failure is short; rare if it is long, so we do not flood the log and Telegram. `min(attempt, len(...) - 1)`: after the fifth attempt the index does not grow any more, and the pause stays 30 s.

**`TelegramUnauthorizedError` → `return False`.** A retry will not fix a wrong token: one `ERROR` record, then silence. Like "we do not work with you" from the supplier.

**`except (TelegramAPIError, OSError)`, not `except Exception`.** We retry only network and server failures. A mistake in our code (`TypeError`, `KeyError`) does not hide in an endless loop: the task ends with an exception, and you can see it.

Step by step, what happens at startup when Telegram is unavailable:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. lifespan"]
        direction LR
        A1["start_bot:<br>create_task(register_bot)"] --> B1["yield<br>API accepts requests"]
    end
    subgraph S2 ["2. attempt"]
        direction LR
        A2["set_webhook<br>setup_bot_profile"] --> B2{"Telegram<br>answer?"}
    end
    subgraph S3 ["3. result"]
        direction LR
        C3["200: INFO<br>return True"]
        D3["401: ERROR<br>return False"]
        E3["network: WARNING<br>sleep 1, 2, 5, 10, 30"]
    end
    S1 --> S2
    B2 -- "yes" --> C3
    B2 -- "401" --> D3
    B2 -- "no" --> E3
    E3 -- "attempt + 1" --> S2

    class A1,A2 step
    class B1,C3 success
    class B2 decision
    class D3 error
    class E3 warning
```

## The result { #result }

The same script, but with the step 11 code and the same dead address:

```text
$ python examples/compose_deploy/telegram_lifespan.py steps/11_compose_deploy
11:18:22 WARNING news_hub: Telegram недоступний (HTTP Client says - ClientConnectorError: Cannot connect to host 127.0.0.1:59999 ssl:default [Connect call failed ('127.0.0.1', 59999)]): повтор через 1 с
11:18:23 WARNING news_hub: Telegram недоступний (…): повтор через 2 с
11:18:25 WARNING news_hub: Telegram недоступний (…): повтор через 5 с
застосунок стартував; реєстрація завершилась: False
```

The log lines say "Telegram unavailable (…): retry in 1 s", and the last line says "the application started; registration finished: False". The application started and ran for 3.5 s, and all that time the registration continued in the background: pauses of 1 and 2 s between attempts, exactly as in `TELEGRAM_RETRY_DELAYS`.

The tests cover the same two cases:

```python title="tests/integration/test_telegram_webhook.py (fragment)"
async def test_api_starts_while_telegram_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    port = free_port()                                                   # nobody is listening here yet
    monkeypatch.setattr("news_hub.api.TELEGRAM_RETRY_DELAYS", (0.05,), raising=False)
    ...
    async with app.router.lifespan_context(app):
        await asyncio.sleep(0.2)                                         # a few failed attempts
        assert not app.state.bot_setup.done()                            # the API works, registration is still going on
        await twin.start(port=port)                                      # "Telegram" has appeared
        try:
            assert await asyncio.wait_for(app.state.bot_setup, 5) is True
            assert twin.webhook_url == "https://news.example/api/telegram/webhook"
        finally:
            await twin.stop()


async def test_wrong_token_does_not_stop_api(twin: TelegramTwin, monkeypatch: pytest.MonkeyPatch) -> None:
    """A retry cannot fix 401: the bot is turned off with a log record, the API keeps working."""
    monkeypatch.setenv("BOT_TOKEN", "999:WRONG")
    monkeypatch.setenv("TELEGRAM_API_URL", twin.url)
    async with app.router.lifespan_context(app):
        assert await asyncio.wait_for(app.state.bot_setup, 5) is False
    assert twin.webhook_url == ""
```

```text
$ pytest -q -k "truncated_hash or telegram_is_down or wrong_token_does_not_stop"
3 passed, 614 deselected in 2.86s
```

(Run on Python 3.12. On Python 3.11.17 with the newest packages `test_wrong_token_does_not_stop_api` hung when this page was checked, see [step 12, matrix](../12_ci_cd/what_to_check.md#matrix).)

??? question "Think: the real pauses are 1, 2, 5 seconds. How does the first test check “several failed attempts, then success” in fractions of a second?"
    `monkeypatch.setattr` replaces `TELEGRAM_RETRY_DELAYS` with `(0.05,)`, pauses of 50 ms. This is why the pauses are a module constant and not numbers written into the loop: a test can replace them. "Telegram" is the twin from step 9, which starts in the middle of the test on the very port the bot is knocking on.

## In Compose: the Telegram twin appears later { #twin }

The Telegram Bot API twin from step 9 (`tests/telegram_twin.py`) is the `twin` service with the `twin` profile in Compose:

```yaml title="docker-compose.yml (fragment)"
  twin:
    image: news_hub:11
    profiles: [twin]
    command: ["python", "-m", "tests.telegram_twin", "--host", "0.0.0.0", "--port", "8081"]
    healthcheck:
      disable: true
    volumes:
      - ./tests:/app/tests:ro      # the image has no tests (.dockerignore): mount them to run pytest in the container
    ports:
      - "127.0.0.1:8081:8081"      # control of the twin from your computer (localhost only)
    networks: [backend, edge]      # backend: the bot calls "Telegram"; edge: "Telegram" sends the webhook to nginx
```

In `.env` for it:

```bash
BOT_TOKEN=123456:TEST-TOKEN
TELEGRAM_API_URL=http://twin:8081
TELEGRAM_WEBHOOK_URL=http://nginx/api/telegram/webhook
TELEGRAM_WEBHOOK_SECRET=<python -c 'import secrets; print(secrets.token_urlsafe(48))'>
```

The real Telegram sends a webhook only to `https://`, and `load_bot_settings` does not accept an `http://` address, except when `TELEGRAM_API_URL` is set (another Bot API server, such as the twin).

A check: the stack with this `.env` but **without** `--profile twin`, so "Telegram" does not exist:

```text
$ time docker compose up -d --wait
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy
real    0m14.400s
$ curl localhost:8091/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}}

$ docker compose logs --no-log-prefix api | grep Telegram
11:19:01 WARNING news_hub: Telegram недоступний (HTTP Client says - ClientConnectorDNSError: Cannot connect to host twin:8081 ssl:default [Name or service not known]): повтор через 1 с
11:19:05 WARNING news_hub: Telegram недоступний (…): повтор через 2 с
11:19:11 WARNING news_hub: Telegram недоступний (…): повтор через 5 с
```

(The stack had already been running before, so `up` took 14 s: only `api` was recreated with the new variables.) `Name or service not known`: there is no `twin` name in the Compose network yet. There is more time between attempts than the pause: looking the name up in Docker DNS also takes a few seconds before it returns "not found". Now "Telegram" appears:

```text
$ docker compose --profile twin up -d twin
 Container nh11book-twin-1  Started
$ docker compose logs --no-log-prefix api | grep Telegram | tail -1
11:19:32 INFO news_hub: Telegram: бот зареєстрований (спроба 5)
```

The log line says "Telegram: bot registered (attempt 5)". The full path of the webhook goes through nginx, as from the real Telegram: the "user" writes to the bot, and the twin sends the update to `http://nginx/api/telegram/webhook`:

```text
$ curl -X POST localhost:8081/_twin/say -d '{"text": "/subscribe бюджет", "chat_id": 2002}'
{"mode": "webhook", "status": 200}
$ curl 'localhost:8081/_twin/sent?chat_id=2002'
["✅ Підписка на «бюджет»"]
$ docker compose logs --no-log-prefix nginx | grep telegram
10.28.0.3 - - [16/Dec/2026:11:19:55 +0000] "POST /api/telegram/webhook HTTP/1.1" 200 11 "-" "Python/3.12 aiohttp/3.14.5" "-"
```

The user sends `/subscribe бюджет` ("subscribe to budget"), and the bot answers "✅ Subscribed to «бюджет»". (The twin returns the `_twin/sent` answer with `\u` escapes; here it is decoded.)

The same principle already works for the LLM ([step 7](../07_llm_api/index.md)): without a key or with the provider down the API starts, and `POST /api/news/{id}/analyze` answers `503`.

## The rule { #rule }

!!! tip "Rule"
    At startup the application waits only for what it **cannot work without** (the database, Redis, and exactly these are what `/health/ready` checks). Third-party services (Telegram, LLM, payment providers) are connected in the background with retries and growing pauses, and their unavailability is a log record and `503` on the corresponding endpoints, not "Application startup failed".

## Summary { #summary }

- An exception in `lifespan` stops the whole application; in Compose it means a restart loop and an unavailable site.
- Required dependencies (the database, Redis) are checked by `/health/ready`; third-party ones (Telegram, LLM) have no right to stop the startup.
- `asyncio.create_task` + a reference in `app.state.bot_setup` + `cancel()` at shutdown give a background registration that is visible, can be cancelled and can be awaited in a test.
- Only network and server failures are retried, with pauses of `1, 2, 5, 10, 30`; a `401` is one `ERROR` and silence.
- The pauses are a module constant, so a test replaces them and passes in fractions of a second.

## Check yourself { #self-check }

1. Telegram is unavailable at startup. What happens to the API in step 10 and in step 11?
2. Why is the registration task kept in `app.state.bot_setup` instead of just calling `asyncio.create_task(...)`?
3. Why does `register_bot` catch `(TelegramAPIError, OSError)` and not `Exception`?
4. Why is there sometimes more time between registration attempts in Compose than the pause from `TELEGRAM_RETRY_DELAYS`?

??? success "Answers"
    1. Step 10: `TelegramNetworkError` in `lifespan` → "Application startup failed" → a restart loop, the news is unavailable. Step 11: `api` is healthy, the registration is a background task with pauses of 1, 2, 5, 10, 30 s; when Telegram appears, you get `бот зареєстрований (спроба N)` ("bot registered (attempt N)"). A wrong token gives one `ERROR`, and the API works.
    2. So that there is a strong reference to the task (otherwise the garbage collector may remove it), so that it can be cancelled when the application stops, and so that a test can wait for it (`asyncio.wait_for(app.state.bot_setup, 5)`).
    3. It makes sense to retry only network and Telegram failures. A retry will not fix a mistake in our code, and `except Exception` would hide it in an endless loop.
    4. The pause is counted after a failed attempt, and the attempt itself takes time too: looking up the name `twin` in Docker DNS takes a few seconds before it returns "Name or service not known".

**Next:** [Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates](deploy.md): how this stack moves to a real machine.

**Official documentation:** [Compose file reference](https://docs.docker.com/reference/compose-file/services/): `depends_on`, `healthcheck`; [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/): `root_path` and proxy headers.
