---
title: "Telegram Bot in Python: aiogram 3 Tutorial with FastAPI"
description: "A Telegram bot in Python with aiogram 3: commands, buttons, an FSM dialogue, errors 429 and 403, polling vs a FastAPI webhook, and tests without Telegram."
---

# Telegram Bot in Python: aiogram 3 Tutorial with FastAPI

**In short.** Get a token from @BotFather, install `aiogram`, create a `Bot` and a `Dispatcher`, and write a function with a filter for every command. To start, run the bot with polling: no public address is needed. Use a webhook in FastAPI once you have an `https` address.

> **What you will take away from this chapter.** You will see how a bot receives messages from Telegram and how it answers them. First, a bot in pure Python: an event dictionary, an `if` for every command, manual escaping and manual protection from repeats. Then the aiogram library takes over the same work: a router with filters, middleware, a dialog of several steps (FSM), buttons under a message, exceptions instead of error codes. Finally, a webhook in FastAPI: a secret in a header, repeated delivery and processing after the response, and tests of the bot without Telegram. Code: [`telegram_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_plain_demo.py) (plain Python), [`telegram_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_demo.py) (aiogram and webhook), [`telegram_extra_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_extra_demo.py) (parsing a command and the order of webhook checks), tests in [`test_telegram.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/test_telegram.py). Versions: aiogram 3.34, FastAPI 0.168.1.

## Story: news in Telegram { #story }

Dmytro writes the backend of News Hub, a news aggregator. The feed is already read through the API and the browser. Now Dmytro's mum, Olena, asks for something else: "I don't want to go to the site. Let news about the budget come to me in Telegram by itself."

For this you need a **bot**: a Telegram account run by a program, not a person. A user writes `/subscribe бюджет` ("budget") to the bot, and Dmytro's program has to receive this message and answer it.

In the [previous chapters](websockets.md) the client came to the server's address itself: a browser opened a connection, a mobile app made a `GET`. With a bot it is different.

??? question "Think: the user does not write to Dmytro's server but to Telegram. How will the message get to his program?"
    Through Telegram's servers. The user talks only to Telegram. Telegram is like the **post office**: it accepts a letter for the bot, keeps it in its own branch and delivers it to the bot's program. There are two ways of delivery:

    - the program comes to the post office itself and asks "are there letters for me?": this is **polling**;
    - the post office brings the letter to the program's address: this is a **webhook**: Telegram makes a `POST` to Dmytro's server.

    The answer goes the same way back: the program does not write to the user directly but asks Telegram, calling its API method `sendMessage`. So with a bot the roles are reversed: **Telegram delivers events to you, and you call its API**.

## First, plain Python { #plain-python }

Let's try without libraries. An event from Telegram is JSON. It is called an **`Update`**: a number `update_id` and, for example, a `message` field with text, a chat and an author. In Python it is just a dictionary. The handler reads the text, picks an action with `if` and "sends" an answer: here, instead of a real call to Telegram, the function only writes it into a list:

```python title="telegram_plain_demo.py (fragment)"
SENT: list[dict[str, object]] = []          # what the bot "sent" to Telegram
SEEN: set[int] = set()                      # update_id values already processed
SUBSCRIPTIONS: dict[int, set[str]] = {}


def send_message(chat_id: int, text: str) -> None:
    """A real bot would make POST https://api.telegram.org/bot<TOKEN>/sendMessage."""
    SENT.append({"method": "sendMessage", "chat_id": chat_id, "text": text, "parse_mode": "HTML"})


def handle(update: dict) -> str:
    """One update → one action. Everything by hand: repeats, command parsing, escaping."""
    update_id = update["update_id"]
    if update_id in SEEN:                                   # Telegram may have delivered the same update twice
        return "повтор — пропущено"
    SEEN.add(update_id)
    message = update.get("message")
    if message is None:                                     # button press, edit… we cannot handle these
        return "не message — пропущено"
    chat_id, text = message["chat"]["id"], message.get("text", "")
    name = html.escape(message["from"]["first_name"], quote=False)
    if text == "/start":
        send_message(chat_id, f"Привіт, <b>{name}</b>!")
        return "start"
    if text.startswith("/subscribe"):
        word = text.removeprefix("/subscribe").strip()
        if not word:
            send_message(chat_id, "Яке слово? Напиши /subscribe бюджет")   # we will not link the next message to this
            return "subscribe без слова"
        SUBSCRIPTIONS.setdefault(chat_id, set()).add(word.casefold())
        send_message(chat_id, f"Стежу за «{html.escape(word, quote=False)}»")
        return "subscribe"
    if text.startswith("/"):
        send_message(chat_id, "Невідома команда")
        return "невідома команда"
    return "текст — ніхто не обробив"
```

- `html.escape` replaces `<`, `>` and `&` with `&lt;`, `&gt;`, `&amp;`. The answer goes with `parse_mode` `HTML`: Telegram reads tags such as `<b>`, so a user name with `<` would break the markup. Details are [below](#formatting).
- `SEEN` is a set of the `update_id` values already processed. Why is also [below](#polling-webhook): Telegram sometimes delivers the same update twice.

Seven events that Dmytro's program received (`python telegram_plain_demo.py`):

```text
   41 '/start'                         → start
   42 '/subscribe бюджет'              → subscribe
   42 '/subscribe бюджет'              → повтор — пропущено
   43 '/subscribe'                     → subscribe без слова
   44 'ціни'                           → текст — ніхто не обробив
   45 '/subscribe@NewsHubBot ціни'     → subscribe
   46 'callback_query'                 → не message — пропущено
   надіслано:
     1001 'Привіт, <b>&lt;Олена &amp; Co&gt;</b>!'
     1001 'Стежу за «бюджет»'
     1001 'Яке слово? Напиши /subscribe бюджет'
     1001 'Стежу за «@NewsHubBot ціни»'
   підписки: {1001: {'бюджет', '@newshubbot ціни'}}
```

The output is in Ukrainian: `бюджет` is "budget", `ціни` is "prices", `повтор — пропущено` is "repeat, skipped", `subscribe без слова` is "subscribe without a word", `текст — ніхто не обробив` is "text, nobody handled it", `надіслано` is "sent" and `підписки` is "subscriptions".

??? question "Think: the bot works. What already hurts in this output, and what will hurt when there are twenty commands?"
    - **The dialog does not hold together.** To `/subscribe` without a word the bot asked "Яке слово?" ("Which word?"), Olena answered `ціни` (update 44), and the program does not remember that it was waiting for an answer: "text, nobody handled it".
    - **Parsing the command by hand makes mistakes.** In groups a command is written with the bot's name: `/subscribe@NewsHubBot ціни`. `removeprefix` left `@NewsHubBot` in the word, and the subscriptions now hold `'@newshubbot ціни'`.
    - **A button is not text.** A button press arrives as a separate kind of update (`callback_query`), and our `if message is None` simply throws it away.
    - **Every rule is its own `if`.** Twenty commands mean twenty branches; shared actions (a log, a message limit, a database session) would have to be inserted into each.
    - **Escaping and repeats are on the author's conscience.** Forget `html.escape` in one branch and Telegram rejects the message, and the bot "breaks" silently.
    - **Telegram errors are invisible.** A real `sendMessage` may answer "too many messages" or "the user blocked the bot", and there is nowhere here to handle it.

## The problem { #problem }

A Telegram bot is one more client of your application, but with an unusual scheme. The user does not come to your address. Instead **Telegram** delivers events (messages, button presses) to you, and you answer with calls to **its** API. Hence questions that ordinary REST does not have:

- how to receive events: ask Telegram yourself (polling) or accept its `POST` (webhook);
- how not to process the same event twice when Telegram repeats a delivery;
- how to answer with formatted text if a user's name contains `<` or `&`;
- what to do with `429` ("too many messages") and `403` ("the user blocked the bot");
- how to be sure that the `POST` to your webhook was sent by Telegram and not by anyone else.

And plain Python added its own: a dialog of several steps, commands with the bot's name, buttons, shared actions for all commands.

[Step 9](../tutorials/09_telegram_bot/index.md) builds the News Hub bot on aiogram 3 with a twin of the Bot API for tests. This page is about the Bot API and aiogram in general: what comes from where and where the border lies between Telegram, the library and your code.

## The mental model { #mental-model }

Let's go back to the post office. A user drops a letter into Telegram's mailbox. Telegram brings it to Dmytro's address (webhook). The postman waits for a receipt, the response `200`; without it he will come with the same letter again. Then a **dispatcher** sorts the letter: it looks at the envelope and gives the letter to whoever is responsible for such letters (a **handler**). The handler sends the answer again through the post office, with a Bot API call.

```mermaid
sequenceDiagram
    participant U as user
    participant T as Telegram
    participant F as FastAPI /telegram/webhook
    participant D as aiogram Dispatcher
    participant H as handler

    U->>T: "/subscribe бюджет"
    T->>F: POST Update (update_id 41)<br>X-Telegram-Bot-Api-Secret-Token
    F->>F: secret? update_id seen before?
    F-->>T: 200 at once
    F->>D: feed_update in the background
    D->>D: outer middleware → filters → inner middleware
    D->>H: handler(message, ...)
    H->>T: sendMessage(chat_id, text, parse_mode=HTML)
    T-->>H: {"ok": true, "result": Message}
    T->>U: message from the bot
```

Three parts, three responsibilities:

| Part | What it does | What depends on it |
|---|---|---|
| **Bot API** (`api.telegram.org/bot<TOKEN>/<метод>`) | accepts the bot's calls, delivers `Update` | format, limits, error codes |
| **aiogram** | `Bot` for calling methods; `Dispatcher` and `Router` for delivering an `Update` to a handler | filters, middleware, FSM, exceptions |
| **your code** | handlers, webhook checks, formatting, broadcasts | business rules, security |

In the address above, `<метод>` is the method name.

### How the examples manage without Telegram { #fake-telegram }

The examples on this page are in [`examples/integrations/telegram_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/integrations/telegram_demo.py). Telegram is not called there. aiogram sends every call through a **session** object (it makes the HTTP request). We substituted our own session, `FakeTelegram`: instead of an HTTP request it records the method call and returns JSON in the Bot API format. Turning this JSON into a result or an exception is done by aiogram itself (`BaseSession.check_response`), so the library's behavior is real, and the error texts are set by the fake.

```python title="telegram_demo.py (fragment)"
class FakeTelegram(BaseSession):
    async def make_request(self, bot: Bot, method: Any, timeout: int | None = None) -> Any:
        name = method.__api_method__
        # like the real session: Default(parse_mode) → value from DefaultBotProperties, None is not sent
        params = self.prepare_value(method.model_dump(warnings=False), bot=bot, files={}, _dumps_json=False)
        self.calls.append((name, params))
        if self.errors:
            body = {"ok": False, **self.errors.pop(0)}
            return self.check_response(bot, method, body["error_code"], json.dumps(body)).result
        ...
        return self.check_response(bot, method, 200, json.dumps({"ok": True, "result": result})).result
```

A local twin of the Bot API as a separate HTTP server (with the HTML rules and the 4096 limit) is in the News Hub tests, [step 9](../tutorials/09_telegram_bot/bot_structure.md#twin).

## Bot API: calls and events { #bot-api }

The Bot API is an ordinary HTTP API. Every call is `POST https://api.telegram.org/bot<TOKEN>/<метод>`; the response is always JSON:

```text
{"ok": true, "result": …}
{"ok": false, "error_code": 429, "description": "Too Many Requests: retry after 3", "parameters": {"retry_after": 3}}
```

`ok` says whether it worked; on success the answer is in `result`, on failure there are an error code and a description.

An **`Update`** is an event for the bot. Each has an `update_id`, and of the optional fields **exactly one** is present: `message`, `edited_message`, `callback_query` and so on. That is why in plain Python we asked `update.get("message")`: update 46 did not have it, it had a `callback_query`. The `update_id` values grow sequentially; the documentation directly advises using them to ignore repeated deliveries.

The **token** is the bot's password, issued by @BotFather. It sits in the path of the request. So an address with a token is a secret: it must not get into a proxy access log or into the text of an exception.

## Polling and webhook { #polling-webhook }

The two ways of delivery from the [story](#story), side by side:

| | Long polling (`getUpdates`) | Webhook (`setWebhook`) |
|---|---|---|
| who starts | the bot: "anything new?" | Telegram: `POST` to your address |
| what you need | only outgoing internet | a public `https://` address; ports 443, 80, 88 or 8443 |
| confirmation | `offset` = last `update_id` + 1 | a `2xx` response |
| if the bot did not answer | the update waits for the next `getUpdates` | Telegram repeats the request and gives up after several attempts |
| at the same time | no: while a webhook is set, `getUpdates` does not work | |
| what it is for | development; a bot as a separate process | a bot that is part of a web application |

Both ways keep unread updates on Telegram's server **no longer than 24 hours**.

??? question "Think: "ordinary" polling asks every second. Why is "long" polling better?"
    Long polling keeps the request open until an update appears or `timeout` seconds pass. If there is nothing new, Telegram simply does not answer for some time instead of returning an empty "nothing" every second. An update arrives as soon as it appears, and there are several times fewer requests.

**How `offset` works.** `getUpdates` returns updates starting from the oldest unconfirmed one. An update counts as confirmed as soon as `getUpdates` is called with an `offset` greater than its `update_id`. `timeout` is how many seconds Telegram holds the request if there is nothing new (long polling); the default is `0`, ordinary polling, only for tests. aiogram does all of this itself: `dp.start_polling(bot)` (in 3.31, `polling_timeout=10` seconds, with backoff retries on network failures).

**Webhook and repeats.** Telegram considers a delivery failed if the response is not `2xx` or did not arrive in time, and sends the same update again. This is the same update 42 that came twice in plain Python. Hence two rules: answer `200` **at once** and process after the response; and do not process the same `update_id` twice.

`allowed_updates` (in `setWebhook` and `getUpdates`) is which types of update to send. If you do not list `callback_query`, button presses will not reach the bot, even though the handler is written.

How News Hub picks the mode by environment variables, and why `delete_webhook()` is the first thing polling does, is in [step 9](../tutorials/09_telegram_bot/polling_webhook.md#modes).

## aiogram: `Bot`, `Dispatcher`, `Router` { #aiogram }

aiogram replaces our `handle` with its `if`s. Three objects:

| Object | What it is | How many |
|---|---|---|
| `Bot` | a Bot API client: token, HTTP session, default settings (`parse_mode`) | one per token |
| `Dispatcher` | accepts an `Update`, runs it through middleware, looks for a handler; the root `Router` | one per process (per application) |
| `Router` | a group of handlers with filters; attached to the dispatcher or another router | as many as you like |

A **handler** is a function that processes one kind of event. A **filter** is a condition for calling it; instead of `if text == "/start"` we write `CommandStart()` in the decorator. aiogram checks handlers **from top to bottom** and calls the first one whose filters pass:

```python title="telegram_demo.py (fragment)"
def build_router() -> Router:
    """A new Router on every call: one Router can be attached to only one Dispatcher."""
    router = Router(name="demo")

    @router.message(CommandStart())
    async def start(message: Message) -> None: ...

    @router.message(Command("subscribe"))
    async def subscribe(message: Message, command: CommandObject, state: FSMContext) -> None: ...

    @router.message(Subscribe.waiting_word, F.text)
    async def got_word(message: Message, state: FSMContext) -> None: ...

    @router.callback_query(Unsubscribe.filter())
    async def unsubscribe(query: CallbackQuery, callback_data: Unsubscribe) -> None: ...

    @router.message(F.text.startswith("/"))
    async def unknown_command(message: Message) -> None: ...      # last: "any command"

    return router
```

- **Filters**: `CommandStart()`, `Command("subscribe")`, an FSM state, the "magic" `F` (`F.text`, `F.text.startswith("/")`, `F.chat.type == "private"`).
- **Handler parameters** come not by position but by name: `message`, `command` (the command's arguments), `state` (FSM), `callback_data` (a parsed `CallbackData`) and everything that middleware put into `data`. The same as `Depends` in FastAPI, but by name.
- **"Anything" goes last.** An `F.text` handler placed before `Command(...)` will catch commands too.

??? question "Think: in plain Python, `/subscribe@NewsHubBot ціни` produced a subscription to «@newshubbot ціни». What will the `subscribe` handler get in `command`?"
    A `CommandObject`: the command split into parts. The bot's name (`mention`) is separate from the arguments (`args`). `python telegram_extra_demo.py`:

    ```text
    --- 1. команда з іменем бота: aiogram розбирає її на частини
       '/subscribe бюджет'            command='subscribe' mention=None args='бюджет'
       '/subscribe@NewsHubBot ціни'   command='subscribe' mention='NewsHubBot' args='ціни'
       '/subscribe'                   command='subscribe' mention=None args=None
    ```

    So the handler takes the word from `command.args`, and `None` means "there is no word". The `Command` filter itself also compares `mention` with its own bot's name (`Command.validate_mention` in aiogram's code): it will not let through a command addressed to another bot in a group.

## Text: HTML, escaping, 4096 { #formatting }

`parse_mode=HTML` allows only the tags from the documentation (`<b>`, `<i>`, `<a href>`, `<code>`, `<pre>`, `<blockquote>`…), and **all** `<`, `>` and `&` outside a tag must be replaced with `&lt;`, `&gt;`, `&amp;`. Otherwise Telegram rejects the message with `400 can't parse entities`, and the bot stays silent.

??? question "Think: Olena gave her name as `<Олена & Co>`. What will Telegram see without `html.escape`?"
    A tag `<Олена` that is not on the list, and a bare `&`. The message will not get through: `400 can't parse entities`. That is why in plain Python the name went through `html.escape`.

There are two ways: `html.escape` by hand, or `aiogram.utils.formatting`, which does not put markup into the text at all:

```text
--- 1. ім'я з < і &: html.escape або aiogram.utils.formatting
   sendMessage                        'Привіт, <b>&lt;Олена &amp; Co&gt;</b>!' parse_mode=HTML
   sendMessage                        'Привіт, <Олена & Co>!' entities=[('bold', 8, 12)]
```

In the second line the text is clean, and the boldness is given separately: **entities** are a list of "from which character, how many characters, which style" (`bold`, from the 8th, 12 characters).

| | `html.escape` + `parse_mode=HTML` | `aiogram.utils.formatting` |
|---|---|---|
| how | `f"Привіт, <b>{html.escape(name, quote=False)}</b>!"` | `Text("Привіт, ", Bold(name), "!").as_kwargs()` |
| what goes to Telegram | markup inside the text | clean text + `entities` (offsets and lengths) |
| risk | you forgot `escape` in one place: `400` | no markup in the text, nothing to escape |
| when | templates, ready-made HTML | text built from somebody else's data |

The text limit is **1–4096 characters after the markup is parsed**. A long list is cut into parts between lines, not every N characters: a cut in the middle of `<b>…</b>` or `&amp;` gives two invalid parts. How this is done in News Hub (`esc`, `link`, `split_message`) is in [step 9](../tutorials/09_telegram_bot/html_replies.md).

## Middleware: outer and inner { #middleware }

In plain Python a shared action (a log, a limit) would have to be inserted into every `if` branch. **Middleware** is a function around a handler that is called for many events, like middleware in FastAPI. aiogram has two kinds of it, and the difference is **when** they fire. The demo installs two `Trace` middlewares that only record their name, and runs four messages of one chat:

```text
--- 2. порядок: outer middleware → фільтри → inner middleware → handler
   'просто текст'                     ['outer']
   '/weather'                         ['outer', 'inner', 'handler unknown_command']
   '/subscribe'                       ['outer', 'inner', 'handler subscribe']
   'просто текст'                     ['outer', 'inner', 'handler got_word']
```

??? question "Think: the first and the last messages are the same, «просто текст» (just text). Why did nobody handle the first one, while `got_word` handled the last?"
    Between them came `/subscribe` without a word: the handler set the chat to the state "waiting for a word". The `Subscribe.waiting_word` filter of `got_word` passed only then. The state changed which filters pass: this is FSM, [below](#fsm). This is exactly what plain Python lacked with update 44.

Step by step, the same four messages:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U1["1. 'просто текст', no state"]
        direction LR
        a1["outer"] --> a2{"filters: no<br>handler matched"} --> a3["inner not called<br>no answer"]
    end
    subgraph U2["2. '/weather'"]
        direction LR
        b1["outer"] --> b2{"first match:<br>F.text.startswith('/')"} --> b3["inner"] --> b4["unknown_command"]
    end
    subgraph U3["3. '/subscribe' without a word"]
        direction LR
        c1["outer → inner"] --> c2["subscribe: set_state<br>waiting_word"]
    end
    subgraph U4["4. 'просто текст' in state waiting_word"]
        direction LR
        d1["outer"] --> d2{"state filter<br>passed"} --> d3["inner → got_word"]
    end
    U1 --> U2 --> U3 --> U4

    class a1,b1,c1,d1 step
    class a2,b2,d2 decision
    class a3 warning
    class b3,b4,c2,d3 success
```

| | `dp.message.outer_middleware(...)` | `dp.message.middleware(...)` |
|---|---|---|
| when | for **every** message, before the filters | only when a handler was found, before it |
| what for | rate limit, log, rejecting everything from blocked users | database session, dependencies for the handler |
| cost | runs even for messages that nobody will handle | — |

The answers that the chat received for these four messages:

```text
   відповіді чату 2002                ['Невідома команда. /subscribe &lt;слово&gt;', 'Яке слово відстежувати?', 'Стежу за «просто текст»']
```

In English: "Unknown command. /subscribe <word>", "Which word should I follow?", "Following «just text»". The same message `просто текст` was first handled by nobody (only `outer`), and after `/subscribe` it was handled by `got_word`. How News Hub puts its database session into `data` for every update, and why the rate limit is exactly `outer`, is in [step 9](../tutorials/09_telegram_bot/bot_structure.md#middlewares).

## FSM: a dialog of several steps { #fsm }

A command without an argument (`/subscribe`, but which word?) is a dialog: the bot asks, the next message is the answer. But every update arrives separately, and between two updates you have to remember which step the user is on. This is a **finite state machine** (FSM): every "chat + user" pair has a current state, and a handler can change it.

```python title="telegram_demo.py (fragment)"
class Subscribe(StatesGroup):
    waiting_word = State()


await state.set_state(Subscribe.waiting_word)       # in the /subscribe handler
...
await state.clear()                                 # in got_word, after saving
```

```text
--- 3. FSM: /subscribe без слова → стан → наступне повідомлення
   стан після /subscribe              Subscribe:waiting_word
   стан після «Бюджет»                None
   підписки 3003                      {'бюджет'}
   callback_data кнопки               unsub:бюджет
```

- **State storage** is `MemoryStorage` by default, in the process memory. Restart, and all dialogs are forgotten; two workers, and each has its own state. On a server use `RedisStorage` from `aiogram.fsm.storage.redis`.
- **State is per chat.** The test `test_fsm_state_is_per_chat`: another chat with the word `ціни` does not get into `got_word`.
- **Leaving a dialog.** The user may change their mind and send `/news`. Without `state.clear()` on other commands (or a separate `/cancel`) they will get stuck.

News Hub (from step 9) has FSM: "➕ Додати" ("Add") in subscriptions, search, a question to the AI, a new topic or source are `StatesGroup` dialogs with one state each (`SubscribeForm.keyword`, `SearchForm.query` and so on in [`handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py)). The states live in Redis (`RedisStorage` with `state_ttl`), so they survive a restart and are the same for all processes.

## Inline buttons and `callback_query` { #callbacks }

After a subscription the bot shows an "Unsubscribe" button under the message: this is an **inline button**. The button does not send text: a press arrives as a separate `callback_query` update with the `callback_data` that the bot set (like update 46, which plain Python threw away). aiogram gives a factory with a prefix and typed fields:

```python title="telegram_demo.py (fragment)"
class Unsubscribe(CallbackData, prefix="unsub"):
    word: str


InlineKeyboardButton(text="Відписатися", callback_data=Unsubscribe(word=word.casefold()).pack())

@router.callback_query(Unsubscribe.filter())
async def unsubscribe(query: CallbackQuery, callback_data: Unsubscribe) -> None:
    SUBSCRIPTIONS.get(query.from_user.id, set()).discard(callback_data.word)
    await query.answer(f"Відписано від «{callback_data.word}»")
```

`pack()` turns an object into the string `unsub:бюджет`, and the `Unsubscribe.filter()` filter parses it back into the `callback_data` object.

```text
--- 4. натискання inline-кнопки → callback_query
   handler                            ['handler unsubscribe']
   виклик Bot API                     ('answerCallbackQuery', {'callback_query_id': 'cb9', 'text': 'Відписано від «бюджет»'})
   підписки 3003                      set()
   callback_data > 64 байтів          Resulted callback data is too long! len(…
```

??? question "Think: why does a word of 40 letters «б» not fit into a button if the limit is 64?"
    The limit is 64 **bytes**, not characters. Cyrillic in UTF-8 is two bytes per letter: "unsub:" + 40 letters "б" is 86 bytes, and `pack()` raises `ValueError` before Telegram is even called.

- **`callback_data` is 1–64 bytes.** Long data goes into the database, the button gets its id.
- **`callback_data` comes from the client**: it is input data, like a request body. Check that the chat it was pressed from has the right to this action: `query.from_user.id`, not an id from `callback_data`.
- **`answer()` is required.** Without `answerCallbackQuery` the Telegram client shows a clock on the button.
- `callback_query` has to be in `allowed_updates`.

## Bot API errors: 429, 403, 400 { #errors }

In plain Python `send_message` returned nothing, and we would not have seen Telegram's errors. aiogram turns a `{"ok": false, …}` response into an exception according to the code:

```text
--- 5. помилки Bot API → винятки aiogram
   429                                TelegramRetryAfter, retry_after=3
   403                                TelegramForbiddenError: Forbidden: bot was blocked by the user
   400                                TelegramBadRequest: Bad Request: can't parse entities
```

| Code | aiogram exception | What it means | Action |
|---|---|---|---|
| `429` | `TelegramRetryAfter` (`.retry_after`) | flood control | wait `retry_after` seconds and retry |
| `403` | `TelegramForbiddenError` | the bot is blocked or removed from a group | stop writing to this chat: remove its subscriptions |
| `400` | `TelegramBadRequest` | a wrong request: markup, length, chat | fix the code; a retry will not help |
| `401` | `TelegramUnauthorizedError` | wrong token | stop the bot, check `BOT_TOKEN` |
| `409` | `TelegramConflictError` | `getUpdates` with a webhook set | `delete_webhook()` before polling |
| `5xx` | `TelegramServerError` | Telegram failure | retry with backoff |

This is the same logic as for an LLM provider: a temporary error (`429`, `5xx`) is retried, obeying `retry_after` like `Retry-After`; an error of our request (`400`, `401`) is not retried ([LLM Errors: retries](llm_reliability.md#retry)). `TelegramRetryAfter` is checked **first**: aiogram looks at `parameters.retry_after` before the code. The limits after which `429` arrives, according to the [Telegram FAQ](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this):

- in one chat, no more often than one message per second (short bursts are possible);
- in a group, no more than 20 messages per minute;
- a broadcast, no more than about 30 messages per second (more only with paid broadcasts).

??? question "Think: a news broadcast to a thousand subscribers. What happens if you wrap `send_message` in `except Exception: pass`?"
    Chats that blocked the bot (`403`) will get attempts forever, and a message that got `429` is simply lost. So the exceptions are caught separately: on `TelegramRetryAfter` wait and retry, on `TelegramForbiddenError` remove the chat's subscriptions.

A broadcast to subscribers with a pause, `retry_after` and removing chats after `403` is in [step 9](../tutorials/09_telegram_bot/subscriptions_notify.md#notify).

## Webhook in FastAPI: secret and repeats { #webhook }

Now the bot is part of Dmytro's web application: Telegram sends updates to `POST /telegram/webhook`. But the webhook address is public: anyone can send a `POST` to it. `setWebhook(secret_token=…)` makes Telegram add the header `X-Telegram-Bot-Api-Secret-Token` to every request (1–256 characters `A-Z a-z 0-9 _ -`). The check is the first thing the endpoint does:

```python title="telegram_demo.py (fragment)"
@app.post("/telegram/webhook")
async def webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    got = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    if not hmac.compare_digest(got.encode(), SECRET.encode()):        # constant-time comparison
        raise HTTPException(401, "неправильний секрет")
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except ValueError as error:
        raise HTTPException(400, "це не update") from error
    if update.update_id in SEEN:                                     # Telegram repeats a delivery
        return {"ok": True}
    SEEN.add(update.update_id)
    background.add_task(dp.feed_update, bot, update)                 # 200 at once, processing afterwards
    return {"ok": True}
```

```text
--- 6. webhook: секрет, повтор того самого update, обробка після відповіді
   без секрету                        401 {'detail': 'неправильний секрет'}
   чужий секрет                       401 {'detail': 'неправильний секрет'}
   правильний                         200 {'ok': True}
   той самий update_id                200 {'ok': True}
   не update                          400 {'detail': 'це не update'}
   sendMessage у чат 4004             1
```

??? question "Think: in FastAPI you usually declare the body as a parameter with a model type and check a secret with a dependency. Why is `request.json()` called by hand here?"
    Because FastAPI reads and parses the body **before** calling the function, and even before the turn of the dependency that checks the secret comes. Let's check: an endpoint `def webhook(update: UpdateIn)` with `dependencies=[Depends(check_secret)]`, and the secret is a parameter `Annotated[str, Header()]` in `check_secret`. `python telegram_extra_demo.py`:

    ```text
    --- 2. секрет як залежність, update — параметр тіла: що FastAPI робить першим
       чужий секрет, тіло не JSON   422 [('json_invalid', 'JSON decode error')]; check_secret викликано: False
       чужий секрет, тіло JSON      401 неправильний секрет; check_secret викликано: True
    ```

    A stranger's request with a bad body got `422` with the parsing details, and the secret check was not even called. That is why the endpoint takes `Request`, first compares the header and only then parses the body.

- **The order: secret → body parsing.** A stranger's request should not even reach the parser.
- **`hmac.compare_digest`**, not `==`: the comparison time does not reveal how many first characters matched.
- **A repeat of the same `update_id` gets `200`, not an error**: Telegram has to stop repeating. The user got one answer, not two (`sendMessage у чат 4004` ("to chat 4004") is `1`).
- **`SEEN` in memory is only for the example.** With several workers or after a restart, use `SET NX` in Redis with a TTL (updates live on Telegram's server for up to 24 hours).
- **`BackgroundTasks`** processes after the response. If the handler fails, Telegram will not know about it and will not repeat: the error is visible only in the log.

Step by step, the same requests:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1["1. secret header"]
        direction LR
        a1{"compare_digest<br>matched?"} -- no --> a2["401<br>body not read"]
    end
    subgraph W2["2. body → Update"]
        direction LR
        b1{"Update.model_validate<br>passed?"} -- no --> b2["400 not an update"]
    end
    subgraph W3["3. a repeat?"]
        direction LR
        c1{"update_id<br>in SEEN?"} -- yes --> c2["200<br>do nothing"]
    end
    subgraph W4["4. response and processing"]
        direction LR
        d1["200 at once"] --> d2["feed_update in background<br>sendMessage once"]
    end
    W1 -- yes --> W2
    W2 -- yes --> W3
    W3 -- no --> W4

    class a1,b1,c1 decision
    class a2,b2 error
    class c2 warning
    class d1 step
    class d2 success
```

This same scheme (secret, `401`, `400`, processing in the background) is in [step 9](../tutorials/09_telegram_bot/polling_webhook.md#webhook), and the general rules for any webhook (signature, protection from replay, a fast response) are in [What Kinds of API There Are: webhook](../01_http_and_rest/api_styles.md#webhook).

## Bot tests { #tests }

An update is a dictionary; the bot's answer is an entry in `FakeTelegram.calls`. A test runs an update through a real `Dispatcher`:

```python title="test_telegram.py (fragment)"
@pytest.mark.asyncio
async def test_user_name_is_escaped() -> None:
    bot, dp, session = build()
    await feed(dp, bot, message_update("/start", first_name="<script>"))
    assert session.calls[-1][1]["text"] == "Привіт, <b>&lt;script&gt;</b>!"


@pytest.mark.asyncio
async def test_forbidden_is_an_exception_not_a_silent_failure() -> None:
    bot, _, session = build()
    session.errors = [{"error_code": 403, "description": "Forbidden: bot was blocked by the user"}]
    with pytest.raises(TelegramForbiddenError):
        await bot.send_message(1, "x")
```

| Approach | What it checks | What it does not check |
|---|---|---|
| a replaced session (`FakeTelegram`) | handlers, filters, middleware, FSM, handling of aiogram exceptions | the HTTP level: how aiogram encodes a request, Telegram's error texts |
| a twin of the Bot API as an HTTP server ([step 9](../tutorials/09_telegram_bot/bot_structure.md#twin)) | also aiogram's real HTTP, a live webhook, the HTML rules and 4096 | that Telegram behaves like the twin |
| a real bot with a test token | everything | not automatically in CI: network, limits, token |

!!! tip "Interactive diagram"
    [Telegram bot: subscribing to a word and a notification about new news](../interactive/telegram_bot_flow.html){ target=_blank }

## In News Hub { #news-hub }

| Idea from this page | Where in the code | Walkthrough |
|---|---|---|
| `Bot`, `Dispatcher`, a router from a function | `bot/factory.py`, `handlers.build_router()` | [step 9](../tutorials/09_telegram_bot/bot_structure.md#parts) |
| outer is the rate limit, inner is the database session | `bot/middlewares.py` | [step 9](../tutorials/09_telegram_bot/bot_structure.md#middlewares) |
| bot admins and the `/scrape` limit | `security.py` (`AdminSettings.telegram_ids`), `handlers.cmd_scrape` (`LIMITS["scrape"]`) | [step 9](../tutorials/09_telegram_bot/bot_structure.md#admin) |
| HTML: `esc`, `link`, cutting by lines | `bot/formatting.py` | [step 9](../tutorials/09_telegram_bot/html_replies.md) |
| `429` → `retry_after`, `403` → remove subscriptions | `notify.py` | [step 9](../tutorials/09_telegram_bot/subscriptions_notify.md#notify) |
| polling for development, webhook in FastAPI | `bot/__main__.py`, `POST /api/telegram/webhook` | [step 9](../tutorials/09_telegram_bot/polling_webhook.md) |
| secret: 32–256 characters, `verify_secret_token` | `bot/settings.py`, `api.py` | [step 9](../tutorials/09_telegram_bot/polling_webhook.md#settings) |
| Bot API twin | `tests/telegram_twin.py` | [step 9](../tutorials/09_telegram_bot/bot_structure.md#twin) |

News Hub has had FSM and inline buttons since step 9: dialogs on `StatesGroup` in `RedisStorage`, menus and paging through the feed on `CallbackData` (`Nav`, `NewsPage`, `Unsub` and others in [`keyboards.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/keyboards.py)). What is missing and why: a log of `update_id` values, because a repeated delivery of `/subscribe` breaks nothing (`on_conflict_do_nothing` on the chat + word pair), and a repeated `/news` only sends the feed once more; webhook registration passes `allowed_updates=allowed_updates(dp)`, only the kinds of update that have a handler (`message`, `callback_query`…).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a name or headline in HTML without escaping | `400 can't parse entities`, the bot is silent | `html.escape` or `aiogram.utils.formatting` |
| cutting long text every 4096 characters | invalid HTML in the parts | cut between lines |
| `getUpdates` with a webhook set | `409 Conflict` | `delete_webhook()` before polling |
| long processing before the webhook response | Telegram repeats the update | `200` at once, processing in the background |
| the same `update_id` processed twice | two answers, a double subscription | a log of `update_id` values or idempotent handlers |
| a webhook without `secret_token` | anyone sends an "update" | a secret + `hmac.compare_digest` |
| update as a body parameter, the secret as a dependency | a stranger's request is parsed before the secret check | the header first, then `request.json()` |
| `except Exception` in a broadcast | `403` chats get attempts forever, `429` loses messages | `TelegramForbiddenError`, `TelegramRetryAfter` separately |
| `F.text` above `Command(...)` | "any text" catches the commands | general handlers go last |
| a command argument through `removeprefix` | `/cmd@BotName word` gives "@botname word" | `CommandObject.args` |
| `MemoryStorage` FSM on a server with several workers | the dialog state gets lost | `RedisStorage` |
| `callback_data` with long text | `ValueError` on `pack()` | an id in the button, the data in the database |
| `callback_query` forgotten in `allowed_updates` | the buttons "do not work" | list all the types you need |
| one `Router` in two `Dispatcher`s | an aiogram error on attaching | a router from a function |

## Debugging { #debugging }

- **The bot is silent?** Look for `TelegramBadRequest` in the log: most often it is the markup (`can't parse entities`) or text over 4096 characters.
- **The webhook does not arrive?** `getWebhookInfo` shows the address, the number of updates waiting (`pending_update_count`) and the last delivery error (`last_error_message`).
- **Did the update reach the handler?** An outer middleware with a log shows every message; if outer sees it and the handler does not, no filter matched (or another, higher one, fired).
- **FSM state?** `dp.fsm.get_context(bot, chat_id=…, user_id=…).get_state()`.
- **Locally, without a public address**, use polling; for a webhook, a tunnel or the twin ([step 9](../tutorials/09_telegram_bot/polling_webhook.md#webhook-run)).

## Security { #security }

- **The bot token is a secret.** It is in the path of every request: make sure a URL with the token does not get into a log. If it leaks, reissue the token in @BotFather.
- **A webhook is input data from the internet:** a secret in a header, `hmac.compare_digest`, parsing through a model, and in exactly this order.
- **Everything from a user is untrusted:** text, name, `callback_data`. Escape on output, check rights for every action.
- **A bot is one more entrance into the application.** The "who may change things" rules of the API apply here too, and are written down in one place. In News Hub `/scrape` is allowed only for ids from `BOT_ADMIN_IDS`. This list is part of the same `AdminSettings` as the API admin (`telegram_ids` in `security.py`): without `JWT_SECRET` and `ADMIN_PASSWORD_HASH` there is no admin in the bot either. `BOT_ADMIN_IDS` set without them, or a non-numeric id, stop the startup with a `RuntimeError` ([step 9](../tutorials/09_telegram_bot/bot_structure.md#admin), [before → after](../08_security/authorization.md#news-hub-two-entries)).
- **A rate limit per user**: a bot that calls an LLM on every message is a bill that somebody else can increase. Expensive actions are limited the same way as in the API, not only by the general message limit. In News Hub the general outer limit is 20 messages per minute, and `/scrape` additionally takes the scraping limit from `LIMITS["scrape"]`, the same one as `POST /api/scrape*`. The counter is `rate:scrape:tg<id>`; over the limit the bot answers "Забагато зборів: N за W с; спробуй через T с." ("Too many scrapes: N in W s; try again in T s.").

## Questions { #questions }

1. How does long polling differ from ordinary polling? What does `timeout` in `getUpdates` set?
2. How does Telegram learn that an update has been processed, with polling and with a webhook?
3. Why should a webhook answer `200` before processing, and what happens if the handler fails after the response?
4. How does outer middleware differ from inner? Where would you put a rate limit, and why?
5. Why does `F.text` above `Command("news")` break commands?
6. Where is the FSM state stored by default, and why is that bad on a server?
7. Why can't `callback_data` be trusted, and how much fits into it?
8. What is the difference between `html.escape` + `parse_mode=HTML` and `aiogram.utils.formatting`?
9. What do you do with `TelegramRetryAfter`, and what with `TelegramForbiddenError`, during a broadcast?
10. Why `hmac.compare_digest` for the webhook secret?
11. Why does the webhook endpoint not declare the update as a body parameter?

??? success "Answers"

    1. Long polling keeps the request open until an update appears or `timeout` seconds pass; ordinary polling (`timeout=0`) answers at once, and you have to ask again and again.
    2. With polling, by the next `getUpdates` with an `offset` greater than the `update_id`. With a webhook, by a `2xx` response.
    3. Otherwise Telegram decides the delivery failed and repeats the update. A failure after the response is not seen by Telegram and is not repeated: the error is visible only in the log.
    4. Outer runs for every update before the filters; inner only when a handler was found. A rate limit goes into outer: messages that nobody handles must be counted too.
    5. aiogram checks handlers from top to bottom; `/news` is also text, so the first handler catches it.
    6. `MemoryStorage`, in the process memory: a restart forgets everything, each worker has its own state. On a server use `RedisStorage`.
    7. The client sends it: it is input data that can be forged. 1–64 bytes; Cyrillic takes two bytes per letter.
    8. The first is markup inside the text, and every outside value must be escaped. The second is clean text and `entities` with offsets: nothing to escape.
    9. `TelegramRetryAfter`: wait `retry_after` seconds and retry. `TelegramForbiddenError`: remove the chat's subscriptions and stop writing there.
    10. Ordinary `==` stops at the first different character; from the response time one could guess the secret character by character.
    11. FastAPI parses the body before calling the function and before the dependency that checks the secret: a stranger's request with bad JSON would get `422`, and the secret would not even be checked. So the header comes first, then `request.json()`.

## What's next { #next }

[Claude Code in a Project](ai_dev_tools.md) is the last chapter of this part, and it is about something else: not what your application does but a developer's tool. How an AI agent reads the project rules, what it is allowed to do and how to check its code with tests. In practice: [step 9](../tutorials/09_telegram_bot/index.md), the News Hub bot with subscriptions, broadcasts and a webhook.

**Sources:** Telegram: [Bot API](https://core.telegram.org/bots/api) ([getUpdates](https://core.telegram.org/bots/api#getupdates), [setWebhook](https://core.telegram.org/bots/api#setwebhook), [Update](https://core.telegram.org/bots/api#update), [HTML style](https://core.telegram.org/bots/api#html-style), [Making requests](https://core.telegram.org/bots/api#making-requests)), [Bots FAQ](https://core.telegram.org/bots/faq), [Marvin's Marvellous Guide to All Things Webhook](https://core.telegram.org/bots/webhooks); aiogram 3: [Dispatcher](https://docs.aiogram.dev/en/latest/dispatcher/dispatcher.html), [Router](https://docs.aiogram.dev/en/latest/dispatcher/router.html), [Middlewares](https://docs.aiogram.dev/en/latest/dispatcher/middlewares.html), [Finite State Machine](https://docs.aiogram.dev/en/latest/dispatcher/finite_state_machine/index.html), [Callback Data Factory](https://docs.aiogram.dev/en/latest/dispatcher/filters/callback_data.html), [Formatting](https://docs.aiogram.dev/en/latest/utils/formatting.html); FastAPI: [Using the Request Directly](https://fastapi.tiangolo.com/advanced/using-request-directly/); Python: [`hmac.compare_digest`](https://docs.python.org/3/library/hmac.html#hmac.compare_digest), [`html.escape`](https://docs.python.org/3/library/html.html#html.escape).
