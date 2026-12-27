---
title: "Telegram Bot Broadcast Message: Handle 429 and 403"
description: "How to send a broadcast from a Telegram bot in Python: a subscriptions table, only new records, waiting retry_after on 429 and removing blocked chats."
---

# Telegram Bot Broadcast Message: Handle 429 and 403

**In short.** For a broadcast keep the `chat_id` of everyone who subscribed in the database and send them only new records. After a `429` answer wait as many seconds as `retry_after` says and repeat. A `403` answer means the person blocked the bot: delete the subscription and do not write again.

> Step 9 · chapter 3 of 5. Code: [`news_hub/notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/notify.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`NewsFanout`, the `/api/subscriptions` endpoints), [`repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/tables.py), [`migrations/versions/0004_subscriptions_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/migrations/versions/0004_subscriptions_table.py), [`tests/integration/test_notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_notify.py).
> Examples: [`examples/telegram_bot/notify_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/notify_demo.py), [`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py).
> Theory: [Part IX. Integrations](../../09_integrations/README.md), [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md).

!!! tip "Interactive diagram"
    [Telegram bot: subscribing to a word and a notification about a new news item](../../interactive/telegram_bot_flow.html){ target=_blank }

> **What you will take from this chapter.** So far the bot has only replied. Now it will write **first** for the first time, without a request from the person. You will see where to keep subscriptions and who may read them, how to find out which news is **really new**, and how to send messages so that Telegram does not block the bot for spam and blocked chats do not get requests forever.

## The Task { #task }

Olena writes `/subscribe бюджет` (budget). An hour later the aggregator collects news, and among it is `Уряд ухвалив бюджет на рік` (The government passed the budget for the year). Olena must get a message by herself, without any command. That is the whole point of the filter: Mum does not need to refresh the feed at night so as not to miss her things; her things come to her on their own.

Requirements:

- the same news item does not arrive twice, even if the collection is started again;
- one message per chat with all the matches, not ten messages for ten news items;
- Telegram limits: a pause between messages; on `429`, wait as long as you were told;
- the user blocked the bot (`403`) → we do not knock on their chat again;
- a failure of the sending does not break the collection: the news is already in the database;
- a chat's subscriptions are personal data: only the bot may read and change them, not the admin and not an anonymous user.

## The Idea: a Mailbox with a Filter { #idea }

Picture a post office that receives hundreds of letters every day. Olena left a note at the post office: "bring me everything that has the word `бюджет` (budget)". The postman does not go round everybody every hour to check whether something has appeared. He looks **only at the fresh mail**: as soon as a sack of new letters arrives, he goes through it, puts everything that matched into one envelope for Olena and takes it to her.

If Olena has moved (blocked the bot), the postman does not carry envelopes to the old address forever; he crosses out her note. And if there is a queue at the post office (Telegram says "wait"), he waits as long as he was told and does not force the door.

Three words from this story will become code:

- **the note** is a row in the `subscriptions` table (chat + word);
- **the sack of fresh mail** is the list of news that has just been inserted into the database (`insert_new`);
- **the postman** is `notify_subscribers`, which every collection starts.

## Change 1: the `subscriptions` Table { #table }

```python title="news_hub/tables.py (fragment)"
class SubscriptionRow(Base):
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("chat_id", "keyword", name="uq_subscription_chat_keyword"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    keyword: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
```

```mermaid
erDiagram
    subscriptions {
        int id PK
        bigint chat_id "index"
        string keyword "up to 40 characters"
        datetime created_at "server_default now()"
    }
```

Four decisions in these few lines:

- **`chat_id` is `BigInteger`.** Telegram group ids such as `-1001234567890` do not fit into 32 bits. SQLite stores any integer, so the difference is visible only on PostgreSQL, where `INTEGER` is 32 bits. The test `test_group_chat_id_fits` subscribes a group with such an id.
- **`UniqueConstraint("chat_id", "keyword")`.** A repeated subscription adds nothing, and the database guarantees that, not an `if` in the code.
- **`index=True` on `chat_id`.** The «🔔 Підписки» (Subscriptions) screen and `for_chat` search by chat.
- **`String(40)`** — as many as `normalize_keyword` allows.

??? question "Think: why a `UniqueConstraint` if the endpoint checks first whether “this subscription already exists”?"
    Because there is a gap in time between the check and the `INSERT`. Olena taps «➕ Додати» (Add) twice quickly → two updates → two requests to the API almost at once. Both check "does it exist?", no, and both insert. Without a constraint in the database two identical subscriptions would appear, and Olena would get every notification twice.

    `UniqueConstraint` closes this race in the place where it cannot be bypassed: in the database itself. `SubscriptionRepository.subscribe` does `INSERT … ON CONFLICT DO NOTHING`, so the second request simply inserts nothing.

Migration `0004` was generated by `alembic revision --autogenerate` and fixed by hand, like `0001` and `0003`: `server_default=sa.func.now()` instead of SQLite syntax. After it six more appeared in this step (chat settings, topics, events, search, descriptions, analytics):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
```

The Ukrainian text after each revision number in this output is the migration's description.

`SubscriptionRepository` in `repository.py` is all the SQL of subscriptions: `subscribe` (`INSERT … ON CONFLICT DO NOTHING RETURNING id` → `True` if the subscription is new), `list_for_chat`, `unsubscribe_id`, `unsubscribe`, `for_chat`, `by_chat` (all subscriptions: chat → words), `remove_chat`.

## Change 2: Subscriptions Through the API, Only for the Bot { #subscriptions }

The bot does not open the database ([chapter 1](bot_structure.md#client)), so it changes subscriptions through the HTTP API too:

| Request | What it does | Responses |
|---|---|---|
| `GET /api/subscriptions/{chat_id}` | the chat's subscriptions in alphabetical order | `200` |
| `POST /api/subscriptions/{chat_id}` | body `{"keyword": "Бюджет"}` | `201` new, `200` already there, `409` over 10, `422` not one word |
| `DELETE /api/subscriptions/{chat_id}/{id}` | cancel your own subscription | `204`, `404` someone else's or non-existent |

All three endpoints have `dependencies=[BotDep]`:

```python title="news_hub/security.py (fragment)"
def require_bot(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
    """Step 9: service endpoints of the bot (subscriptions, chat settings); a `bot` role token only."""
    payload = _payload(settings, credentials)
    if payload["role"] != "bot":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="лише для Telegram-бота")
    subject: str = payload["sub"]
    return subject
```

??? question "Think: an admin can do everything: collect news, add sources. Why does an admin token get `403` here?"
    Because subscriptions are not the application's data but the data of **a specific chat**. The admin does not need to know who subscribed to what in order to run the aggregator. The fewest rights, the smallest risk: if the admin token is stolen, the list of people's subscriptions does not leak.

    The bot is the only one that acts "on behalf of a chat": it received a message from Olena and knows her `chat_id`. So the `bot` role is separate, not "one more admin".

Let us check with all three "keys" ([`notify_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/notify_demo.py), run from the step folder). First the subscriptions by messages to the bot, then the same list through the API:

```text
--- 1. підписки — повідомленнями боту
1001 '/subscribe Зеленськ'    → ['✅ Підписка на «зеленськ»']
2002 '/subscribe погода'      → ['✅ Підписка на «погода»']
3003 '/subscribe зеленськ'    → ['✅ Підписка на «зеленськ»']
3003 '/subscribe україн'      → ['✅ Підписка на «україн»']
1001 '/subscribe зеленськ'    → ['Підписка на «зеленськ» уже є']
1001 '/subscribe два слова'   → ['Використання: /subscribe &lt;слово&gt; — одне слово, 2–40 літер']
--- 2. ті самі дані через API: хто має доступ
GET /api/subscriptions/3003 (анонім) → 401 {"detail":"потрібен токен: Authorization: Bearer <access_token>"}
GET /api/subscriptions/3003 (адмін ) → 403 {"detail":"лише для Telegram-бота"}
GET /api/subscriptions/3003 (бот   ) → 200 [{"id":3,"keyword":"зеленськ"},{"id":4,"keyword":"україн"}]
```

In this output `анонім` is "anonymous", `адмін` is "admin" and `бот` is "bot".

And the API log shows that «✅ Підписка» (Subscribed) and «уже є» (already there) are different statuses of one endpoint:

```text
INFO news_hub: d5dd922e POST /api/subscriptions/1001 → 201 21.0 ms
...
INFO news_hub: 51d353e6 POST /api/subscriptions/1001 → 200 2.9 ms
INFO news_hub: 10ef96d6 GET /api/subscriptions/3003 → 401 4.9 ms
INFO news_hub: 0ef2688d GET /api/subscriptions/3003 → 403 1.1 ms
INFO news_hub: 421f6929 GET /api/subscriptions/3003 → 200 2.9 ms
```

The bot turns statuses into human language (`subscribe` in `handlers.py`): `201` → «✅ Підписка на «…»» (Subscribed to …), `200` → «… уже є» (already there), `409` → «Не більше 10 підписок. Скасуй якусь: /unsubscribe &lt;слово&gt;» (No more than 10 subscriptions. Cancel one).

### Which Word, and What Matches It { #keywords }

A subscription word is one word, 2–40 characters (letters, digits, apostrophe, hyphen), case-insensitive. The same function checks it in the bot (to hint at once) and in the API (so that nobody goes around the bot):

```python title="news_hub/bot/formatting.py"
KEYWORD = re.compile(r"^[\w'’-]{2,40}$")
WORD = re.compile(r"[\w'’-]+")


def normalize_keyword(raw: str) -> str | None:
    """One word of 2–40 characters (letters, digits, apostrophe, hyphen), case-insensitive; otherwise None."""
    word = raw.strip().casefold()
    return word if KEYWORD.fullmatch(word) else None


def matches(keyword: str, title: str) -> bool:
    """A headline word STARTS with the keyword: «бюджет» finds «бюджету» but not «наддбюджет».

    Ukrainian changes word endings, so an exact word match would miss most news, and a substring search
    anywhere («рада» in «зрада») would give false matches.
    """
    return any(word.startswith(keyword) for word in WORD.findall(title.casefold()))
```

The output ([`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py)):

```text
--- normalize_keyword
'Бюджет'        → бюджет
'  НБУ '        → нбу
"кам'янське"    → кам'янське
'covid-19'      → covid-19
'а'             → None
'два слова'     → None
'<b>'           → None
'яяяяяяяяяяяя'  → None
''              → None
```

`None` goes to: one letter, two words, `<b>` (not letters, and at the same time nothing that needs escaping), 41 characters (`"я" * 41`, cut to 12 in the output) and an empty string.

??? question "Think: Olena subscribed to `бюджет` (budget). Should the news `Бюджету бракує 100 млрд` (The budget is 100 billion short) arrive? And `Наддбюджетні витрати` (Over-budget spending)? What is the simplest way to check it, `keyword in title`?"
    The first one, yes (the same word with a different ending), the second, no (it is another word). A simple substring `in` says "yes" to both. Compare with `matches`:

    ```text
    --- matches: слово заголовка починається з ключового
    'бюджет'  'Уряд ухвалив бюджет на рік'     → True   (підрядок: True)
    'бюджет'  'Бюджету бракує 100 млрд'        → True   (підрядок: True)
    'бюджет'  'Наддбюджетні витрати'           → False   (підрядок: True)
    'рада'    'Верховна Рада ухвалила закон'   → True   (підрядок: True)
    'рада'    'Це зрада, кажуть експерти'      → False   (підрядок: True)
    'газ'     'Газета вийшла вранці'           → True   (підрядок: True)
    ```

    In this output `підрядок` means "substring". A match goes by the **start of a word**. The last line is a deliberate compromise: to tell `газ` (gas) from `газета` (newspaper) you need morphology, not a regular expression. For more exact topics the step has subscriptions "in your own words", where a model judges the match (`topics.py`).

## Change 3: When to Notify — Only What Was Just Inserted { #when }

The postman carries only **fresh** mail. So the sending needs to know **exactly which** news items are new.

??? question "Think: `add_many` from step 3 returned the number of added news items, `168`. Why is that not enough for notifications? And why can you not simply take “the news of the last 10 minutes” from the database?"
    The number `168` does not tell **which** news items they are: the sending needs headlines and addresses.

    "The last 10 minutes" breaks from two sides. If a collection ran for 11 minutes, part of the news drops out. If there were two collections within 10 minutes, the news of the first goes out a second time. Time is a bad mark of "what is new".

    There is only one reliable mark: the database **itself** says which rows it has just inserted.

`insert_new` is the same `INSERT … ON CONFLICT (url) DO NOTHING`, but `RETURNING` gives back the inserted rows:

```python title="news_hub/repository.py (fragment)"
    async def add_many(self, items: Iterable[NewsItem]) -> int:
        """INSERT … ON CONFLICT (url) DO NOTHING: the database filters duplicates; returns how many were added."""
        return len(await self.insert_new(items))

    async def insert_new(self, items: Iterable[NewsItem]) -> list[NewNews]:
        """The same, but returns the new news items themselves (RETURNING only inserted rows), for notifications."""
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

The database skipped a duplicate, so it is not in `RETURNING`. So a repeated collection of the same news gives `[]` and notifies nobody a second time.

### What Happens to New News { #fanout }

New news is needed not only by word subscribers. The Mini App wants to update itself (WebSocket), news of one event has to be grouped, and topic subscribers must get theirs. One object does all this, `NewsFanout` (the "distributor"):

```python title="news_hub/api.py (fragment)"
@dataclass
class NewsFanout:
    """Step 9: what happens to new news after any collection.

    0) sorting by events (events.py): the same event from several sites gets one event_id;
    1) into a Redis channel → WebSocket `/ws/news` (the Mini App updates itself); 2) to word subscribers in Telegram;
    3) to subscribers of topics in their own words (topics.py). 2 and 3 only if there is a bot.
    Called after COMMIT: as a background task after the response, from a background collection or from the scheduled collector.
    Each step is separate: a failure of one (Redis, the model) does not stop the others.
    """
    redis: Redis
    notifier: Notifier | None
    events: EventGrouper | None = None
    topics: TopicNotifier | None = None
```

An endpoint gets it through `Depends`, like any other dependency:

```python title="news_hub/api.py (fragment)"
def get_notifier(request: Request, session_factory: SessionFactoryDep, redis: RedisDep) -> NewsFanout:
    return fanout_for(request.app, redis, session_factory)


NotifierDep = Annotated[NewsFanout, Depends(get_notifier)]


async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep, background: BackgroundTasks,
                 notifier: NotifierDep) -> ScrapeReport:
    outcome = await collect(request, scrapers)
    valid, rejected = validate_news(outcome.news)
    new = await repo.insert_new(valid)
    if new:
        background.add_task(notifier, new)              # after the response, that is, already after COMMIT
    ...
```

??? question "Think: why is the sending a background task **after** the response, and not just `await notifier(new)` before `return`?"
    Two reasons.

    1. **COMMIT.** The request's session commits the changes when the endpoint has finished (the `get_db` dependency in `db.py`, step 3). If the sending ran inside the endpoint, a "new news item!" message could go out before the news item was really saved. And if the COMMIT then failed, the person would get a link to a news item that is not in the database.
    2. **Time.** Sending to a thousand chats with a pause of 0.05 s takes about a minute. An admin who pressed "collect" must not wait a minute for the response.

    `BackgroundTasks` from [step 4](../04_middleware_redis/background_jobs.md) starts the task right after the response. Because of that the sending must have its **own** database session: the request's session is already closed by then. So `Notifier` opens it itself:

    ```python title="news_hub/notify.py (fragment)"
    @dataclass
    class Notifier:
        """Sending with its own database session, for background tasks of the API (after the response and the request's COMMIT)."""
        bot: Bot
        session_factory: async_sessionmaker[AsyncSession]

        async def __call__(self, news: Sequence[NewNews]) -> NotifyReport:
            async with self.session_factory() as session:
                report = await notify_subscribers(self.bot, SubscriptionRepository(session), news)
                await session.commit()                          # removed subscriptions of blocked chats
            return report
    ```

**Every** collection path starts the distributor:

| Where the collection comes from | How the sending is started |
|---|---|
| `POST /api/scrape`, `POST /api/sources/{id}/fetch` | `background.add_task(notifier, new)`: after the response, that is, after the COMMIT of the request's session |
| `POST /api/scrape/jobs`, `POST /api/webhooks/scrape` (step 8) | `run_scrape_job(..., notifier)`: after the COMMIT and cache invalidation |
| `/scrape` in the bot (admin) | it is `POST /api/scrape`, the same as the first row |
| the scheduled collector | `Collector` calls the same `NewsFanout` ([FastAPI Scheduled Tasks without Celery or APScheduler](scheduled_collector.md)) |

Note the third row: the bot has **no** sending code of its own. `/scrape` is an ordinary API client, and the API sends the notifications.

## Change 4: Sending — 403, 429 and Limits { #notify }

```python title="news_hub/notify.py (fragment)"
SEND_PAUSE = 0.05            # seconds between messages: ~20 per second, below the Telegram limit
MAX_NEWS_PER_CHAT = 20


def build_messages(keywords: Sequence[str], news: Sequence[NewNews]) -> list[str]:
    """News matching any keyword of the chat → message parts (≤ 4096)."""
    found = [item for item in news if any(matches(keyword, item.title) for keyword in keywords)]
    if not found:
        return []
    groups = one_per_event(found)
    lines = [f"🔔 Нові новини за підписками ({esc(', '.join(keywords))}):", ""]
    for lead, others in groups[:MAX_NEWS_PER_CHAT]:
        more = f" <i>(ще {len(others)} {'джерело' if len(others) == 1 else 'джерела'})</i>" if others else ""
        lines.append(f"• {link(lead.url, lead.title)}{more}{about(lead.brief, lead.lead)}")
    if len(groups) > MAX_NEWS_PER_CHAT:
        lines.append(f"… і ще {len(groups) - MAX_NEWS_PER_CHAT}")
    return split_message(lines)
```

Let us read it line by line:

- `found` — the news items where at least one word of the chat matched (`matches`);
- `one_per_event(found)` — the same event from several sites becomes **one** line with the note «(ще 2 джерела)» (2 more sources);
- `esc` and `link` — headlines from other people's sites ([chapter 2](html_replies.md));
- no more than 20 events, the rest as the line «… і ще N» (and N more);
- `split_message` — parts ≤ 4096.

The sending itself:

```python title="news_hub/notify.py (fragment)"
async def _send(bot: Bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id, text, disable_web_page_preview=True)
    except TelegramRetryAfter as error:                     # 429: Telegram says how long to wait
        await asyncio.sleep(error.retry_after)
        await bot.send_message(chat_id, text, disable_web_page_preview=True)


async def notify_subscribers(bot: Bot, subscriptions: SubscriptionRepository,
                             news: Sequence[NewNews]) -> NotifyReport:
    """Sending after a collection. COMMIT (removing subscriptions of blocked chats) is the caller's job."""
    report = NotifyReport()
    if not news:
        return report
    for chat_id, keywords in (await subscriptions.by_chat()).items():
        messages = build_messages(keywords, news)
        if not messages:
            continue
        report.chats += 1
        try:
            for text in messages:
                await _send(bot, chat_id, text)
                report.sent += 1
                await asyncio.sleep(SEND_PAUSE)
        except TelegramForbiddenError:
            await subscriptions.remove_chat(chat_id)
            report.blocked.append(chat_id)
            logger.info("чат %s заблокував бота — підписки видалено", chat_id)
        except TelegramAPIError as error:
            report.failed[chat_id] = f"{type(error).__name__}: {error}"
            logger.warning("сповіщення в чат %s не надіслано: %s", chat_id, error)
    logger.info("сповіщення: чатів %s, повідомлень %s, заблокували %s, помилок %s",
                report.chats, report.sent, len(report.blocked), len(report.failed))
    return report
```

Four Telegram responses, four different actions:

- **`200`** — `report.sent += 1`, a pause of `SEND_PAUSE` (0.05 s);
- **`429 Too Many Requests`** with `retry_after` (`TelegramRetryAfter`) — we wait `error.retry_after` seconds and try once more (one time);
- **`403 Forbidden: bot was blocked by the user`** (`TelegramForbiddenError`) — `remove_chat(chat_id)`;
- **another Bot API error** (`TelegramAPIError`) — into `report.failed`, the sending to the others goes on.

??? question "Think: a person blocked the bot. What happens if you simply log the error and go on, as the starter template did (`except Exception: logger.warning`)?"
    Every collection will knock again and again on a chat that will never answer. In a year there are thousands of such chats, and every sending spends minutes on requests that are certain to fail. Worse: Telegram sees that the bot keeps writing en masse to those who blocked it, and it looks like spam.

    `403` is not a temporary error but a person's decision. The right answer is to respect it: remove the subscriptions. If the person comes back and writes `/subscribe` again, the subscription appears anew.

??? question "Think: and why only one retry on `429`, not a loop “until it works”?"
    `429` means "you are sending too much". Telegram says how long to wait, and we wait. But if there is a `429` again after the wait, then something is wrong in a wider sense: another process is also sending, or the limit has become stricter. An endless loop could "hang" on one chat forever. One attempt, then the error goes into `report.failed`, and the other chats get their messages.

Step by step: a collection of the snapshot (168 news items), three subscribers, chat 3003 has blocked the bot. The same data as in `notify_demo.py` and the tests in `test_notify.py`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["collection: POST /api/scrape (snapshot)"]
        direction LR
        s1["validate_news<br>168 of 168"] --> s2["insert_new<br>RETURNING 168 new"] --> s3["COMMIT<br>response 200"]
    end
    subgraph S2 ["background task: NewsFanout → Notifier"]
        direction LR
        c1["1001: зеленськ"] ~~~ c2["2002: погода"] ~~~ c3["3003: зеленськ, україн"]
    end
    subgraph S3 ["matches and sending"]
        direction LR
        d1{"1001:<br>any matches?"} -- yes --> d2["sendMessage → 200"]
        d3{"2002:<br>any matches?"} -- no --> d4["nothing"]
        d5{"3003:<br>any matches?"} -- yes --> d6["sendMessage → 403<br>blocked"] --> d7["remove_chat(3003)"]
    end
    subgraph S4 ["repeated collection of the same news"]
        direction LR
        e1["insert_new → []"] --> e2["no sending"]
    end
    S1 --> S2 --> S3 --> S4

    class s1,s2,c1,c2,c3,d4,e1 step
    class s3,d2,e2 success
    class d1,d3,d5 decision
    class d6 error
    class d7 warning
```

## The Result: Sending Through the API { #result }

The continuation of `notify_demo.py`: chat 3003 blocked the bot, then the admin does `POST /api/scrape` with the snapshot twice:

```text
--- 3. два збори знімка; 3003 заблокував бота
збір 1: news_saved=168 {1001: 1, 2002: 0, 3003: 0}
збір 2: news_saved=0 {1001: 1, 2002: 0, 3003: 0}
помилки sendMessage: [('3003', 'Forbidden: bot was blocked by the user')]
підписки 1001 після: [{'id': 1, 'keyword': 'зеленськ'}]
підписки 3003 після: []
```

The labels mean: `збір` is "collection", `помилки sendMessage` is "sendMessage errors", `підписки … після` is "subscriptions … after".

The API log of the same run:

```text
11:34:09 INFO news_hub: 6d0e4e2a POST /api/scrape → 200 49.6 ms
11:34:10 INFO news_hub: чат 3003 заблокував бота — підписки видалено
11:34:10 INFO news_hub: сповіщення: чатів 2, повідомлень 1, заблокували 1, помилок 0
11:34:10 INFO news_hub: теми: 0 тем зі збігами, повідомлень 0, питань моделі 0
11:34:10 INFO news_hub: 79c54d43 POST /api/scrape → 200 31.7 ms
```

The log lines say: chat 3003 blocked the bot and its subscriptions were removed; notifications: 2 chats, 1 message, 1 blocked, 0 errors; topics: 0 topics with matches, 0 messages, 0 questions to the model.

What you can see here:

- **The order of the log lines shows `BackgroundTasks` at work:** the response `POST /api/scrape → 200` is written **before** the sending.
- "2 chats" means there were matches in 1001 and 3003; the snapshot has no word `погода` (weather).
- The subscriptions of 3003 were removed, those of 1001 are in place.
- The repeated collection: `news_saved=0`, and 1001 still has **one** notification.
- The `теми: …` (topics) line is the third step of `NewsFanout` (subscriptions to topics in your own words); there are no topics in this example.

What arrived in chat 1001 (the first lines):

```text
--- 4. що прийшло в чат 1001 (перші 4 рядки)
🔔 Нові новини за підписками (зеленськ):

• <a href="https://www.rbc.ua/rus/news/putina-obrazilisya-dozvil-zelenskogo-provesti-1778272356.html">У Путіна образилися на дозвіл Зеленського провести парад 9 травня</a>
• <a href="https://www.rbc.ua/rus/news/zelenskiy-dozvoliv-provedennya-paradu-moskvi-1778265521.html">Зеленський дозволив проведення параду в Москві 9 травня</a>
рядків з новинами: 11 | символів: 1994
```

**429 and many matches.** The second part of the example has new subscribers: 4004 is subscribed to `в`, `у`, `на`, `і` (in, at, on, and), 5005 to `зеленськ`, and the double was told `twin.retry_after = 1`:

```text
--- 5. 429: виклики sendMessage по черзі
['ok', 'ok', 'ok', 'ok', 'ok', 'Too Many Requests: retry after 1', 'ok', 'ok']
--- 6. багато збігів (в, у, на, і), MAX_NEWS_PER_CHAT = 20
повідомлень: 1 | рядків з новинами: 20 | останній рядок: … і ще 50
```

The first five `ok` are the bot's replies to `/subscribe`. Then the first notification got `429`, the sending waited a second and sent it again (`ok`), and then the second notification (`ok`). The words `в`, `у`, `на`, `і` match dozens of events, but the person got **one** message with 20 lines and the note «… і ще 50» (and 50 more).

The tests of the same:

```python title="tests/integration/test_notify.py (fragment)"
async def test_retry_after_429(bot_api: httpx.AsyncClient, twin: TelegramTwin) -> None:
    await subscribe(1001, "зеленськ")
    twin.retry_after = 1                                                # the first sendMessage → 429, retry_after=1
    await bot_api.post("/api/scrape", json={"source": "snapshot"})
    sends = [params for method, params in twin.calls if method == "sendMessage"]
    assert [p.get("error", "ok")[:17] for p in sends] == ["Too Many Requests", "ok"]
    assert len(twin.sent(1001)) == 1
```

`test_many_matches_split_into_valid_messages` raises `MAX_NEWS_PER_CHAT` to 200: then `build_messages` returns several parts, each ≤ 4096, and the double accepted them all. `test_background_job_notifies_too` checks the same result for the background collection `POST /api/scrape/jobs`, and `test_without_bot_nothing_breaks` that without `BOT_TOKEN` the collection works as in step 8.

```text
$ pytest -q tests/integration/test_notify.py
6 passed in 4.69s
```

## Where It Came From { #origin }

The base is the sending from a starter template of a bot backend (`workers/notifications.py`): `while True` → a query from the database → `bot.send_message` to each → `except Exception: logger.warning`. What changed:

- **a separate `while True` + `sleep(3600)`, a database query every hour** → a call **after a collection**, with the news that has just appeared in the database (`insert_new`): a repeated collection notifies nobody a second time;
- **a message per record** → one message per chat with all the matches (parts ≤ 4096, no more than 20 events);
- **`except Exception: logger.warning`** → `403` removes the chat's subscriptions, `429` waits `retry_after` and retries, other errors go into the report, and the rest of the sending goes on;
- **a subscription as the user's plan** → a subscription as a "chat + word" pair, `UniqueConstraint`;
- **the bot went to the database itself** → subscriptions through the API with the `bot` role, the API sends the notifications.

In depth: Telegram — [sending limits](https://core.telegram.org/bots/faq#my-bot-is-hitting-limits-how-do-i-avoid-this); aiogram — [exceptions](https://docs.aiogram.dev/en/latest/api/exceptions.html).

## The Rule { #rule }

!!! tip "The rule"
    Notify about what has **just** changed (`RETURNING` of the inserted rows), not about what lies in the database: then a repeated collection disturbs nobody a second time. Start the sending after the COMMIT, and handle Telegram's responses by code: `429`, wait `retry_after`; `403`, remove the subscriptions; the rest go into the report, without stopping the sending to others. Open a chat's personal data only to the role that acts on behalf of the chat.

## Summary { #summary }

1. **The `subscriptions` table**: `BigInteger` for `chat_id`, a `UniqueConstraint` against duplicates.
2. **Endpoints with `BotDep`**: anonymous gets `401`, admin `403`, bot `200`/`201`.
3. **`matches`** goes by the start of a word: `бюджет` finds `бюджету` but not `наддбюджетні`.
4. **`insert_new`** returns only the inserted rows: the mark of "what is new" comes from the database, not from the clock.
5. **`NewsFanout`** after every collection, as a background task with its own session.
6. **403** → remove the subscriptions, **429** → wait `retry_after` and retry once.

## Reference { #reference }

| Telegram response | aiogram exception | What we do |
|---|---|---|
| `200` | — | `report.sent += 1`, a pause of `SEND_PAUSE` (0.05 s) |
| `429 Too Many Requests` with `retry_after` | `TelegramRetryAfter` | wait `error.retry_after` seconds and try once more (one time) |
| `403 Forbidden: bot was blocked by the user` | `TelegramForbiddenError` | `remove_chat(chat_id)` |
| another Bot API error | `TelegramAPIError` | into `report.failed`, the sending to the others goes on |

| Who asks `/api/subscriptions/{chat_id}` | Response |
|---|---|
| no token | `401` |
| `admin` role token | `403 лише для Telegram-бота` (for the Telegram bot only) |
| `bot` role token | `200` |

## Check Yourself { #check }

1. Why does a repeated collection of the same news send no notifications?
2. The sending failed halfway (Telegram is unavailable). Is the collected news lost?
3. Why does `Notifier` open its own database session instead of taking the request's session?

??? success "Answers"

    1. `insert_new` returns only the rows the database really inserted. Duplicates are skipped by `ON CONFLICT DO NOTHING`, so the list of new ones is empty.
    2. No. The sending is a background task **after** the response and the COMMIT: the news is already in the database. Telegram errors go into `report.failed` and the log.
    3. Because a background task runs after the response, when the request's session is already closed. Your own session also has to be committed: the removed subscriptions of blocked chats.

**Next:** [FastAPI Scheduled Tasks without Celery or APScheduler](scheduled_collector.md) — news, and with it notifications, appear on their own, without an admin.
