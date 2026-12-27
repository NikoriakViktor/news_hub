---
title: "aiogram Exercises: Follow an Inline Button Step by Step"
description: "Telegram bot practice with aiogram: checking the project without a token, a button press followed to the database, two deliberate breaks and your own button."
---

# aiogram Exercises: Follow an Inline Button Step by Step

**In short.** To practise aiogram, follow one button from the press to the record in the database, then break the bot in two ways and see which tests notice. After that add your own "Unsubscribe" button under a notification. No token is needed for the exercises.

> **What you will check.** That the step really works: tests, mypy, the bot against the double. Then you will take one button apart from the press to the database, break the bot in two ways and see which tests catch it, and finally add an "unsubscribe" button under a notification yourself.

## Check That the Step Works { #check }

From the folder `steps/09_telegram_bot`:

```text
$ pytest -q -p no:cacheprovider
...
600 passed, 2 deselected in 41.87s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

`2 deselected` are the live LLM tests (`tests/live/`, only `pytest -m llm`). Step 8 had 322 tests; 278 were added. Here is where:

| File | What it checks | Tests |
|---|---|---|
| `tests/unit/test_bot_formatting.py` | the HTML rules of the double; escaping; `link` with quotes in a URL; splitting between lines (and that cutting every N characters breaks the markup); subscription words; matches; bot settings | 33 |
| `tests/unit/test_bot_input.py` | `parse_input`: command, button, word; `news_count`; the time «15 хв тому» (15 min ago) | 38 |
| `tests/integration/test_bot.py` | screens and buttons through `dp.feed_update`: a name with `<` and `&`, the feed and paging in the same message, subscriptions and the form, the limit of 10, rate limit, `/scrape` for the admin only and under the API limit, an unavailable API, the bot profile and `allowed_updates` | 41 |
| `tests/integration/test_notify.py` | through the API: a notification once, a blocked chat (403) loses its subscriptions, 429 → `retry_after`, splitting into parts, a background task, nothing breaks without a bot | 6 |
| `tests/integration/test_telegram_webhook.py` | webhook: the secret, 401 (also with an admin JWT), 400, 503 without a bot, a button through the webhook; `lifespan` sets the webhook and does not delete it | 8 |
| `tests/integration/test_bot_api.py` | the `bot`/`admin` roles on service endpoints, `X-Bot-User`, the scheduled collector and the schedule loop | 12 |
| `tests/unit/test_security.py` (+4) | `BOT_ADMIN_IDS` is part of `AdminSettings`; without API admin access, not a number, non-ASCII digits → an error at startup | 22 |
| `test_admin_api.py` (+13), `test_search_world.py`, `test_events_top.py`, `test_topics_events.py`, `test_analytics.py`, `test_descriptions.py`, `test_live.py`, `test_search_sources.py`, `test_lead.py`, `test_event_rank.py`, `test_models.py` (+6), `test_llm.py` (+2) | search, events, topics, analytics, descriptions, WebSocket, Mini App | the rest |

The same tests on PostgreSQL and Redis: `TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test TEST_REDIS_URL=redis://localhost:6379/15 pytest` (as in step 8). Only there is the group `chat_id` (`-1001234567890`) checked on a real `BIGINT`: SQLite stores any integer.

## Checklist { #checklist }

- [ ] The double, the API and `python -m news_hub.bot` with `API_URL`, `BOT_TOKEN=123456:TEST-TOKEN`, `TELEGRAM_API_URL`: `/news` through `/_twin/say` → `📰 <b>Свіжі новини</b>` and «Новин поки немає — зазирни трохи згодом.» (No news yet, look in a bit later) ([chapter 5](polling_webhook.md#polling-run)).
- [ ] The bot without `JWT_SECRET` and `ADMIN_PASSWORD_HASH` does not start: «Бот підписує запити до API ключем JWT_SECRET…» (The bot signs API requests with the JWT_SECRET key).
- [ ] `/scrape snapshot` from an admin (`BOT_ADMIN_IDS`) → `Зібрано: 168, нових: 168, відхилено: 0` (collected, new, rejected); from others → `Ця команда — лише для адміністратора.` (This command is for the administrator only).
- [ ] In the bot's log every screen is HTTP requests to the API (`GET /api/events`, `GET /api/news/stats`).
- [ ] `/start` with `first_name` `<Олена & Ко>` → `Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋`, the double accepted the message.
- [ ] `/subscribe Зеленськ`, then `POST /api/scrape` with the snapshot → one notification `🔔 Нові новини за підписками (зеленськ):`; a repeated collection → no new notification.
- [ ] `GET /api/subscriptions/{chat_id}` without a token → `401`, with an admin token → `403`.
- [ ] `SCRAPE_INTERVAL_MINUTES=2` → the API does not start; `15` → the collector works once per interval.
- [ ] uvicorn with `TELEGRAM_WEBHOOK_URL` and `TELEGRAM_WEBHOOK_SECRET`: `getWebhookInfo` shows the address; a request without the header → `401`; after shutdown the webhook stays.
- [ ] You can explain why the webhook answers `200` before the bot has processed the update.

## Common Mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| `Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL`, exit code 1 | `python -m news_hub.bot` without `BOT_TOKEN` | set the token; without the network, the double and `TELEGRAM_API_URL` |
| `Бот підписує запити до API ключем JWT_SECRET: …` | a polling bot without admin access | the same `JWT_SECRET` and `ADMIN_PASSWORD_HASH` as in the API |
| the bot answers «😕 Сервер новин зараз недоступний» (The news server is unavailable), the log says `API відповів 0: API недоступний: ConnectError` | the API is not running or `API_URL` points elsewhere | start the API; in containers `API_URL=http://api:8000`, not `127.0.0.1` |
| `RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://`, then `Application startup failed. Exiting.` | a webhook on `http://` without `TELEGRAM_API_URL` | `https://` on a server; `http://` only with the double or a local Bot API server |
| `RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів …` | there is no secret, it is short or contains a space | `python -c 'import secrets; print(secrets.token_urlsafe(48))'` |
| `RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні` | bot admins are set but `JWT_SECRET` and `ADMIN_PASSWORD_HASH` are not | `python -m news_hub.security` and both lines into the environment; one admin for the API and the bot |
| `RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому` | a `@username` or another non-numeric entry in the list | the numeric `user_id` (the log `/scrape від не-адміна …` shows it, for example) |
| `RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв` | an interval of less than 5 minutes | 5 or more; 0 or empty switches the collector off |
| the bot is silent, the log says `TelegramBadRequest: … can't parse entities` | somebody else's text got into HTML without `esc` | `esc` / `link` for everything that came from outside ([chapter 2](html_replies.md)) |
| `RuntimeError: Router is already attached to <Dispatcher …>` | the router is a module variable and there are two dispatchers (the API and a test) | a new router for every dispatcher: `build_router()` |
| the bot answers «🤔 Не зрозумів» (I did not understand) to every command | `F.text` is registered before the actions | `F.text` last in `build_router()` ([practice](#modify)) |
| inline buttons are "silent", a clock spins on them | `allowed_updates` has no `callback_query` or the handler does not call `answerCallbackQuery` | `allowed_updates(dp)` from the dispatcher; `show` always calls `event.answer` |
| `POST /api/telegram/webhook` → `503 бот вимкнений або працює через polling` | there is no `BOT_TOKEN` or `TELEGRAM_WEBHOOK_URL` / secret | this is not an error: the endpoint works only in webhook mode |
| `getUpdates` → `409 Conflict: can't use getUpdates method while webhook is active` | the webhook is on and somebody is polling | `python -m news_hub.bot` deletes the webhook itself; on a server you then have to restart the application so that `lifespan` sets the webhook again |
| the server stopped receiving updates after somebody started polling with the same token | polling called `deleteWebhook` | one token, one mode; for development a separate test bot from @BotFather |

## Practice { #practice }

### A Worked Example: the "❌ word" Button on the Subscriptions Screen { #worked-example }

The task: a person sees their subscriptions and removes one by pressing a button, without the `/unsubscribe бюджет` command. This button is already in the code; let us take apart how it works from the press to the database.

**1. What the button carries.** `callback_data` holds up to 64 bytes. You cannot put the word there: 40 Cyrillic letters are 80 bytes. So the button carries only the **subscription id**:

```python title="news_hub/bot/keyboards.py (fragment)"
class Unsub(CallbackData, prefix="un"):
    id: int
```

`Unsub(id=3).pack()` gives `un:3`.

**2. Where the button appears.** The subscriptions screen in `views.py` builds a button for each subscription from `GET /api/subscriptions/{chat_id}`:

```python title="news_hub/bot/views.py (fragment subscriptions_view)"
    buttons = [button(f"❌ {s.keyword}", Unsub(id=s.id)) for s in subs]
```

**3. What the press does.** The handler receives an already parsed `callback_data: Unsub`, checks that such a subscription of **this chat** still exists, and deletes it through the API:

```python title="news_hub/bot/handlers.py (fragment)"
async def on_unsubscribe(callback: CallbackQuery, callback_data: Unsub, api: UserApi) -> None:
    chat_id = chat_of(callback)
    found = [s for s in await api.subscriptions(chat_id) if s.id == callback_data.id]
    if not found:
        await show(callback, await subs_screen(api, chat_id), "Цієї підписки вже немає")
        return
    await api.unsubscribe(chat_id, callback_data.id)
    await show(callback, await subs_screen(api, chat_id), f"Підписку на «{found[0].keyword}» скасовано")
```

- `chat_of(callback)` — the chat **where** the button was pressed. This chat cannot delete somebody else's subscription with the same id: the API looks for a subscription only among the subscriptions of its own `chat_id` and answers `404`;
- the button could have "gone stale" (the person already removed the subscription with a command), so there is a check first, not a `DELETE` at once;
- `show` changes the same message and answers the press with a pop-up text.

**4. Registration** is among the callback handlers in `build_router()`: `router.callback_query(Unsub.filter())(on_unsubscribe)`.

The output of [`unsubscribe_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/unsubscribe_demo.py):

```text
['✅ Підписка на «бюджет»']
"🔔 <b>Підписки</b>\nНапишу сам, щойно з'явиться новина з цими словами:\n• бюджет"
[('❌ бюджет', 'un:1'), ('➕ Додати', 'nav:sub_add'), ('➕ Тема своїми словами', 'nav:topic_add'), ('⬅️ Меню', 'nav:menu')]
answer: Підписку на «бюджет» скасовано
'🔔 <b>Підписки</b>\nПоки жодної. Натисни «➕ Додати» і напиши слово — наприклад, «бюджет».'
```

The lines show: the reply to the subscription, the subscriptions screen, its buttons, the answer to the press (`Підписку на «бюджет» скасовано`, the subscription to the word was cancelled) and the empty screen afterwards.

The subscription tests (`test_subscription_commands`, `test_subscription_buttons_and_form`, `test_subscription_limit`):

```text
$ pytest -q tests/integration/test_bot.py -k subscription
3 passed, 38 deselected in 1.46s
```

### Change the Example { #modify }

1. In `build_router()` move `router.message(F.text)(unknown)` to the very beginning, right after `router = Router(...)`. What will the bot answer to `/help`, `/subscribe бюджет`, «📰 Новини»? How many tests of `test_bot.py` will fail?
2. In `show` (`handlers.py`) remove the last line `await event.answer(toast)`. Press «Старіші ➡️» (Older) under the feed. What will the person see, and what will the tests say?

??? success "What the run shows"

    1. A hint to all three, no action fired:

        ```text
        '/help'                → ['🤔 Не зрозумів «/help».']
        '/subscribe бюджет'    → ['🤔 Не зрозумів «/subscribe бюджет».']
        '📰 Новини'             → ['🤔 Не зрозумів «📰 Новини».']
        ```

        `F.text` lets through any text, including commands and menu buttons, and aiogram takes the **first** handler whose filter matched. In `test_bot.py`: `37 failed, 4 passed`.

    2. The message changes (`editMessageText` works), but Telegram does not get `answerCallbackQuery`, and a clock spins on the button until the timeout passes. The test `BotHarness.press` catches this at once:

        ```text
        AssertionError: на натискання має бути рівно одна відповідь: []
        ```

        The assertion says there must be exactly one answer to a press.

        Integration tests: `21 failed, 261 passed`; every test that presses a button fails, including `test_button_press_through_webhook`. In the unchanged code the double records for the same press `{'sendMessage': 2, 'editMessageText': 1, 'answerCallbackQuery': 1}`.

### Try It Yourself: an "Unsubscribe" Button Under a Notification { #unsubscribe-button }

The «❌ слово» (❌ word) button on the subscriptions screen already exists (the worked example above). But under a **notification** `🔔 Нові новини за підписками (бюджет):` there are no buttons: to unsubscribe, the person has to go to the menu. Add an inline button `Відписатися від «бюджет»` (Unsubscribe from the word) under the notification.

**Hints:**

- the notification is sent not by the bot but by the API (`notify.py`, `_send`): `build_messages` returns only text. You will have to pass the buttons into `bot.send_message(..., reply_markup=...)`, and only under the **last** part, as in `answer_lines`;
- `notify_subscribers` knows the `chat_id` and the words, but not the subscription ids: think whether to take the id from `SubscriptionRepository` or to use the ready `Unsub`.

**Acceptance criteria:**

- `callback_data` is no longer than 64 bytes; it holds an id, not a word;
- a press from **another** chat does not delete somebody else's subscription (`chat_of(callback)`);
- the button is handled by the same `on_unsubscribe`, without a copy of the logic;
- the double receives `answerCallbackQuery`;
- a test in `tests/integration/test_notify.py`: collection → notification with a button → `press` → the subscription is gone, a repeated collection does not notify.

### Find the Bug { #find-bug }

A greeting handler and its test (the test is green):

```python
async def cmd_start(message: Message) -> None:
    user = message.from_user
    await message.answer(f"Привіт, <b>{user.first_name}</b>!\n\nПросто напиши своє запитання.")


async def test_start_greets_user(telegram: BotHarness) -> None:
    [reply] = await telegram.say("/start", first_name="Олена")
    assert "Привіт, <b>Олена</b>!" in reply
```

Whom will the bot never answer? The output of such a greeting against the double ([`html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py)):

```text
'Олена'       : надіслано
'<Олена>'     : TelegramBadRequest: Bad Request: can't parse entities: unexpected character at byte offset 11
'Tom & Jerry' : TelegramBadRequest: Bad Request: can't parse entities: unsupported entity at byte offset 15
```

??? success "Answer"

    The name is inserted into HTML without escaping. For Telegram, `<` and `&` outside a tag are broken markup, and it rejects the whole message. The bot is silent, and the user does not understand why. The test checked only an "ordinary" name: there was no data in it that breaks the markup.

    The fix is `esc(name)` (`html.escape`) for everything that came from outside; in `news_hub` this is done by `greeting` in `views.py`. The test is `test_start_shows_menu_and_escapes_user_name`: the name is `<Олена & Ко>`, and the double, like Telegram, will not let invalid markup through.

    The second problem: `message.from_user` may be `None` (a message on behalf of a channel), and then `user.first_name` is an `AttributeError`. In `news_hub` there is `user_name(message)`: `message.from_user.first_name if message.from_user else "друже"` (friend); `mypy --strict` would not let through a version without the check.

## Summary { #summary }

| Concept | What to remember |
|---|---|
| The bot is an API client | no SQL in `bot/`; `UserApi` on behalf of a person, tokens of the `bot`/`admin` roles, `X-Bot-User` |
| `Bot` / `Dispatcher` / `Router` | Bot API client / routing of updates / a set of handlers; a new router for every dispatcher (`build_router()`) |
| Order of handlers | FSM states → actions (`Act`) → `F.text`; the first whose filter matched |
| Middleware | outer before routing (limit of 20 per 60 s), inner before the handler (`api`, `is_admin`) |
| Buttons | `CallbackData` with an id, ≤ 64 bytes; a press means `editMessageText` of the same message + `answerCallbackQuery` |
| HTML | everything from outside goes through `esc` / `link`; divide between lines, ≤ 4096 |
| Notifications | only new news (`insert_new` + `RETURNING`); after COMMIT, in the background; 403 → delete subscriptions; 429 → `retry_after` |
| Collector | `run_schedule` in `lifespan`; the slot `SET collector:slot NX EX`; `SCRAPE_INTERVAL_MINUTES` ≥ 5 |
| Polling / webhook | development / server; never both (`409`); webhook: `https`, a secret in a header, `compare_digest`, `200` at once |
| Tests | the Bot API double: records calls, reproduces the rules; no real token needed |

## Self-Check { #self-check }

1. Why is `F.text` registered last, while the order of the other actions does not matter?
2. What happens to an update if the webhook answers Telegram after 2 minutes?
3. Why does the sending need `insert_new` if there is `add_many`?
4. A user blocked the bot. What happens after the next collection, and what after one more?
5. Why does the bot in webhook mode not delete the webhook on shutdown?
6. Why is `POST /api/telegram/webhook` in `PUBLIC` and not under `AdminDep`? What protects it?
7. What does the Telegram double check, and what can it not check?
8. Why is `BOT_ADMIN_IDS` read by `load_admin_settings` and not by `load_bot_settings`?
9. Why does the bot not open the database, while the scheduled collector does?

??? success "Answers"

    1. aiogram takes the first handler whose filter matches. `F.text` matches any text, including `/start` and menu buttons. The action filters (`Act`) do not overlap, so their order does not matter.
    2. Telegram will consider the delivery failed and send the update again: the bot would answer several times. So `200` at once, and the processing in the background (`BackgroundTasks`).
    3. `add_many` returns only a count. The sending needs to know **exactly which** news items are new, otherwise a repeated collection of the same news would notify everyone again.
    4. The first collection: `sendMessage` → `403` → the chat's subscriptions are deleted (`remove_chat`). The second: the chat is not among the subscriptions, there are no requests to it.
    5. During a restart the new process has already registered the webhook. The old one, deleting it on shutdown, would leave the bot without updates.
    6. Telegram does not have our JWT. The protection is the secret header `X-Telegram-Bot-Api-Secret-Token`, which we passed in `setWebhook` ourselves; the comparison is `compare_digest`, before the body is parsed. The test `test_wrong_secret_is_401` checks that an admin JWT gives nothing here.
    7. It checks the format of the bot's calls: the method, chat, text, HTML by the documented rules, the 4096 limit, buttons, `editMessageText` and "message is not modified", the reaction to `401` / `403` / `429` / `409`. It does not check the real behaviour of Telegram beyond these rules: delivery to devices, real limits, new API changes. For that you need a real token and a separate test bot.
    8. So that there is one rule of "who is an admin". When the bot had its own list, `/scrape` worked even without API admin access (where writing is `503`), and a mistake in the list showed only as a `ValueError`. Now if admin access is not configured there are no admins anywhere; `BOT_ADMIN_IDS` without it or with a non-numeric id is a `RuntimeError` at startup.
    9. The bot is a separate entrance, like Swagger or Postman: it needs the same limits, rights and errors as other clients, so it goes through the API. The collector is part of the API itself, lives in its process and uses the same functions (`validate_news`, `insert_new`, `NewsFanout`, `LIMITS["scrape"]`) directly.

## What Is Next { #next }

**Growth point.** The bot writes on its own while Dmytro's laptop is on. Try to run everything on another computer: it needs the same version of Python, the same libraries, a dozen variables and the migrations. Any small thing may be different.

[Step 10. The Docker Image](../10_docker/index.md): `news_hub` in an image: the API, the bot and migrations run the same way on any machine, while `BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` and other secrets come as environment variables, not from the image.

**Official documentation:** [aiogram](https://docs.aiogram.dev/en/latest/) — handlers and routers; [Telegram Bot API](https://core.telegram.org/bots/api) — all the methods of a bot.
