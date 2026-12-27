---
title: "FastAPI Scheduled Tasks without Celery or APScheduler"
description: "How to run a function every few minutes in FastAPI: an asyncio loop in lifespan, errors that do not stop it, SET NX EX in Redis for a single worker."
---

# FastAPI Scheduled Tasks without Celery or APScheduler

**In short.** For a simple schedule an `asyncio` loop in `lifespan` is enough: wait, run, repeat. Put every run into `try`, otherwise the first error stops the schedule forever. If there are several workers, take a slot in Redis with `SET … NX EX` before running: then only one of them does the task.

> Step 9 · chapter 4 of 5. Code: [`news_hub/collector.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/collector.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`lifespan`, `scheduled_tasks`), [`tests/integration/test_bot_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_bot_api.py).
> Example: [`examples/telegram_bot/collector_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/collector_demo.py).
> Theory: [Background Tasks and Queues: in News Hub](../../06_middleware_cache_jobs/background_jobs.md#news-hub) (the "schedule" row), [FastAPI Depends: Dependency Injection with Examples](../../03_fastapi_core/dependencies.md).

> **What you will take from this chapter.** The subscriptions from [chapter 3](subscriptions_notify.md) stay silent until somebody presses "collect". You will teach the API to collect news **by itself**, once every few minutes. You will see how to start an endless loop inside `lifespan`, why one failed task must not stop the loop, and how to agree through one Redis line that only one of four API processes collects.

## The Task { #task }

Olena subscribed to `бюджет` (budget) at 9:00. At 14:19 rbc.ua publishes `Уряд ухвалив бюджет на рік` (The government passed the budget for the year). When will Olena find out?

Before this chapter the answer was: **when somebody starts a collection.** News appears in the database only in three ways: the admin pressed "collect" (`POST /api/scrape` or `/scrape` in the bot), the admin started a background collection, or an external scheduler sent a signed webhook ([step 8](../08_security/webhooks.md)). If the admin went to lunch and there is no scheduler, Olena finds out in the evening.

The collection has to go **by itself**:

- once every `SCRAPE_INTERVAL_MINUTES` minutes, without a person and without an external cron;
- no more often than once every 5 minutes: we visit other people's sites;
- exactly **one** collection per interval, even if the API runs in several processes (`--workers 4`) or on several servers;
- with the same result as a manual collection: the `NewsItem` check, `insert_new`, clearing the cache, notifications;
- a failure of one collection (a site does not answer, Redis blinked) does not stop the next ones.

??? question "Think: the server has a system `cron`. Why not add the line `*/15 * * * * curl -X POST …/api/scrape` and write no code at all?"
    You can, and it is even described in [step 8](../08_security/webhooks.md): a signed webhook. But there is a price:

    - **one more thing to set up and not forget.** `cron` lives outside the repository: the server moved, the schedule got lost, and the API knows nothing about it;
    - **a secret for cron.** `POST /api/scrape` is for the admin only, so cron has to keep a token or a webhook secret;
    - **locally and in tests there is no schedule.** A developer runs `fastapi dev` and does not see subscriptions receive new news.

    Our own loop in the API process is switched on with one environment variable and lives where the database, Redis, the model and the bot already are. An external scheduler stays possible: both ways lead to the same `insert_new` and the same `NewsFanout`.

## The Idea: a Person on Duty with an Alarm Clock and a Sign on the Door { #idea }

Picture a newsroom where several people are on duty (API processes). Each has an alarm clock that rings every minute. When it rings, the person goes to the shared door of the archive and looks at the sign:

- **the sign is hanging**: somebody has already collected news in this interval. The person goes back to their work;
- **there is no sign**: the person hangs their own ("busy for 15 minutes") and goes to collect.

The sign is made of ice: after 15 minutes it melts by itself. Then the next person whose alarm rings hangs a new one.

Two details make this system reliable:

- **a sign can be hung only on an empty door.** If two people come at the same time, only one of them can hang it: the door guarantees that;
- **nobody takes the sign down by hand.** If a person fell in the middle of a collection, the sign will still melt on time, and the system will not get stuck.

| Newsroom | News Hub |
|---|---|
| a person on duty | an API process (uvicorn worker) |
| the alarm every minute | the `run_schedule` loop in `lifespan`, step `TICK = 60` seconds |
| the archive door | Redis, shared by all processes |
| "hang only if empty" | `SET collector:slot 1 NX` |
| the ice sign | `EX <interval in seconds>`: the key expires by itself |
| collecting news | `Collector.__call__` |

## First, Plain Python { #plain-python }

The simplest schedule on pure `asyncio` looks like this:

```python
async def every(minutes: int, job) -> None:
    while True:
        await job()
        await asyncio.sleep(minutes * 60)
```

And the start in `lifespan`: `asyncio.create_task(every(15, collect))`. Ten lines. What is wrong with it?

??? question "Think: name three problems of this loop that you will see on a real server."
    1. **One exception and there is no schedule any more.** rbc.ua did not answer → `job()` raised an exception → `while True` was broken → the task died silently. No collection will ever happen again until the API is restarted. The log will perhaps have one "Task exception was never retrieved".
    2. **Four workers, four collections.** `uvicorn --workers 4` starts four processes, and each has its own `lifespan` and its own loop. Every 15 minutes rbc.ua gets four identical collections, and the limit `LIMITS["scrape"]` is used up four times faster.
    3. **A collection right at startup.** `job()` stands before `sleep`. Every restart of the API (a deploy, a test with `lifespan`, a container check) starts a collection, even if the previous one was a minute ago. And a test that simply opens the application suddenly goes to the network.

    There is also a fourth, subtler one: a collection takes, say, 40 seconds, and the loop "15 minutes + collection time" gradually drifts. But that is a trifle compared with the first three.

## Change 1: a Loop That Does Not Die { #schedule }

```python title="news_hub/collector.py"
async def run_schedule(tasks: Sequence[Task], tick: float = TICK) -> None:
    """The schedule loop in the API lifespan: every `tick` seconds, each task (collector, morning digest).

    The task itself decides whether it is time (a slot in Redis, an hour in the database). An error in one task does not stop the loop.
    It is stopped by cancelling (`task.cancel()` on API shutdown).

    The first run is `tick` after the start, not at once: first the API starts fully, and a short run
    (a test with lifespan, a container check) has no time to touch the database from a background task.
    """
    while True:
        await asyncio.sleep(tick)
        for task in tasks:
            try:
                await task()
            except Exception:
                logger.exception("розклад: задача %s впала", type(task).__name__)
```

Let us read it line by line:

- `await asyncio.sleep(tick)` — sleep **first**, then work. The first collection is a minute after the start, not at the moment of the start.
- `for task in tasks` — there are several tasks: the collector and the morning digest. There is one loop.
- `try / except Exception` — **around each task separately**. The collector failed, the digest still runs, and the next tick still comes. `logger.exception` writes the full traceback to the log.
- `except Exception`, not a bare `except:` — `asyncio.CancelledError` is not a subclass of `Exception`, so `task.cancel()` on API shutdown passes through the loop and stops it.

??? question "Think: the loop wakes up every minute, but you need to collect once every 15 minutes. Who decides that “it is time”?"
    **The task itself.** `run_schedule` knows nothing about intervals: it only regularly asks each task "is there something for you to do?". The collector answers through a slot in Redis (change 2), the morning digest through the database (`claim_due`: for which chats it is 9:00 right now).

    This way the loop stays simple, and the rule of "when" lives next to the task that knows it. The price is one request to Redis per task every minute. That is cheap.

The output ([`collector_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/collector_demo.py)): two tasks, `bad` always raises `RuntimeError`, `tick=0.01`:

```text
--- run_schedule: одна задача падає, цикл живе
    перші 6 викликів: ['bad', 'good', 'bad', 'good', 'bad', 'good']
```

The output says: "one task fails, the loop lives; the first 6 calls".

`bad` fails on every tick, and `good` is still called, and the loop goes on. The test `test_schedule_survives_a_failing_task` checks the same.

How the loop gets into the application:

```python title="news_hub/api.py (fragment lifespan)"
    background = [asyncio.create_task(live.listen(app.state.redis, app.state.live))]
    await start_bot(app)                 # step 9: without BOT_TOKEN there is no bot, the API works as before
    if (schedule := scheduled_tasks(app)):
        background.append(asyncio.create_task(run_schedule(schedule)))
    yield
    for task in background:                                 # the schedule and the Redis listener live together with the application
        task.cancel()
    await asyncio.gather(*background, return_exceptions=True)
```

```python title="news_hub/api.py"
def scheduled_tasks(app: FastAPI) -> list[Callable[[], Awaitable[object]]]:
    """What the schedule loop does: the collector (if SCRAPE_INTERVAL_MINUTES) and the morning digest (if there is a bot)."""
    tasks: list[Callable[[], Awaitable[object]]] = []
    if (interval := load_collect_interval()) is not None:
        tasks.append(Collector(SessionFactory, app.state.redis, interval,
                               notify=fanout_for(app, app.state.redis, SessionFactory), llm=app.state.llm,
                               foreign=load_foreign_feeds(), fetch_article=article_fetcher()))
    if app.state.bot is not None:
        tasks.append(MorningDigest(app.state.bot, SessionFactory, app.state.llm))
    return tasks
```

- without `SCRAPE_INTERVAL_MINUTES` and without a bot there are no tasks, and there is no loop at all;
- on API shutdown `task.cancel()` interrupts the loop in the middle of `sleep`, and `gather(..., return_exceptions=True)` waits until it really finishes.

### Why Redis Here Comes from `app.state` and Not from `Depends` { #app-state }

In [step 1](../01_fastapi_basics/depends_and_lifespan.md) the store moved from `app.state` into a lifespan dependency `Depends(get_store, scope="lifespan")`. So why is it `Collector(SessionFactory, app.state.redis, …)` here, a direct access to `app.state`?

??? question "Think: who calls `Collector.__call__`? Is there a request there in which FastAPI could resolve `Depends`?"
    No. FastAPI resolves `Depends` when it **handles a request**: it takes the parameters of the endpoint function and calls the dependency for each. The schedule loop is started by `lifespan` itself through `asyncio.create_task`, outside any request. Nobody calls the collector as an endpoint, so there is simply nobody to resolve `Depends` there.

    So everything the collector needs is passed to it **as parameters at creation**: the session factory, Redis, the interval, the distributor `NewsFanout`, the model. And Redis, which is shared by requests (through `RedisDep`), the limit middleware, background tasks and this loop, lives in `app.state`, created once in `lifespan`. More details are in the chapter [Background Tasks and Queues: in News Hub](../../06_middleware_cache_jobs/background_jobs.md#news-hub).

## Change 2: One Collection per Interval — a Slot in Redis { #slot }

Problem 2 of the simple loop: four workers, four collections. The solution is the sign on the door:

```python title="news_hub/collector.py (fragment Collector.__call__)"
    async def __call__(self) -> CollectReport | None:
        """One collection if the slot is free; None means someone else has already collected this interval (or the limit is used up)."""
        if not await self.redis.set(SLOT_KEY, "1", nx=True, ex=self.interval_minutes * 60):
            return None
        limit, window = LIMITS["scrape"]
        allowed, _, ttl = await RateLimiter(self.redis, limit=limit, window=window).hit("collector", "scrape")
        if not allowed:
            logger.warning("збирач: ліміт збору вичерпано, наступна спроба через %s с", ttl)
            return None
        ...
```

`SET collector:slot 1 NX EX 900` is one atomic Redis command:

- **`NX`** ("not exists") — write only if the key does not exist yet. Redis executes commands one at a time, so if four processes sent `SET … NX` at the same moment, exactly one gets success (`True`), and the rest get `None`;
- **`EX 900`** — the key disappears by itself after 900 seconds (15 minutes × 60);
- **the slot is not released after the collection.** If the collector did `DELETE` at the end, another process on the next tick (a minute later) would see a free slot and collect again. The slot means "this **interval** is already taken", not "somebody is collecting now".

You have already seen this technique: `SET … NX EX` in step 8 rejects a repeated delivery of a webhook. And in the collector itself it also marks "once a day" for analytics snapshots (`analytics:snapshot:<date>`).

??? question "Think: what if the process that took the slot fell in the middle of the collection? Is the collection of this interval lost?"
    Yes, this interval will stay without a collection. But only this one: after 15 minutes the key expires by itself, and the next process takes the slot. The system will not get stuck, because nobody needs to "release" the slot by hand.

    This is a deliberate choice: better to skip one collection than to risk two at once. The news will not disappear; the next interval will collect it: site feeds show dozens of the latest news items, and `insert_new` adds those that are not there yet.

The second check is **the same limit** as in `POST /api/scrape`: `LIMITS["scrape"]`, key `collector`. If the admin has already pressed "collect" five times in a minute, the collector yields. The test `test_collector_respects_scrape_limit` sets the limit to `(0, 60)` and checks that the collector returns `None` without even touching the network.

The output of `collector_demo.py`: two "API processes", that is, two `Collector` objects over the same Redis, interval 15 minutes. The rbc.ua pages are `fake_scraper` from the tests, the RSS is the saved file `tests/fixtures/pravda_rss.xml`, subscriber 1001 is subscribed to `бюджет`:

```text
--- процес 1, перший тік
    RSS: https://www.pravda.com.ua/rss/view_news/
    CollectReport(found=6, saved=4, rejected=2, analyzed=0, notified=1, described=0, leads=0, insights=0, snapshots=0, errors=[])
--- процес 2, той самий інтервал
    None
--- слот у Redis: 1 | живе ще 900 с
--- інтервал минув (ключ згорів) → процес 2
    RSS: https://www.pravda.com.ua/rss/view_news/
    знайдено 6 | нових 0
--- що отримав підписник 1001:
    🔔 Нові новини за підписками (бюджет): (повідомлень: 1)
```

The labels mean: "process 1, first tick"; "process 2, the same interval"; "slot in Redis: 1, lives another 900 s"; "the interval passed (the key expired) → process 2"; "found 6, new 0"; "what subscriber 1001 got".

And the log of the same run:

```text
INFO news_hub: сповіщення: чатів 1, повідомлень 1, заблокували 0, помилок 0
INFO news_hub: збирач: знайдено 6, нових 4, відхилено 2, проаналізовано 0, помилок 0
INFO news_hub: збирач: знайдено 6, нових 0, відхилено 2, проаналізовано 0, помилок 0
```

The log lines say: notifications: 1 chat, 1 message, 0 blocked, 0 errors; collector: found, new, rejected, analysed, errors.

What you can see here:

- **Process 2 got `None` in the same interval** and collected nothing: it did not even open the RSS.
- **The slot lives 900 seconds**, exactly the interval.
- **After the "expiry" process 2 collected the same 6 news items, but 0 new ones.** `insert_new` inserted no duplicates, so the subscriber still has **one** message.
- **The RSS is `Українська правда`** (Ukrainska Pravda), because the admin has not added any source (`DEFAULT_RSS`). As soon as your own source appears in the `sources` table, the collector takes only the admin's sources. The second half of `test_collector_runs_once_per_interval` checks this.

## Change 3: What One Collection Does { #collect }

The collection itself repeats `POST /api/scrape`, only with several sources at once:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T ["run_schedule tick (every minute)"]
        direction LR
        t1{"SET collector:slot<br>NX EX 900?"} -- no --> t2["None<br>interval taken"]
        t1 -- yes --> t3{"LIMITS scrape<br>allows?"} -- no --> t4["None<br>warning in the log"]
    end
    subgraph C ["collection"]
        direction LR
        c1["rbc.ua<br>COLLECT_PAGES"] --> c2["RSS: sources<br>or DEFAULT_RSS"] --> c3["validate_news"]
    end
    subgraph S ["saving and sending"]
        direction LR
        s1["insert_new<br>COMMIT"] --> s2["NewsCache<br>invalidate"] --> s3["NewsFanout<br>events, live, subscribers"]
    end
    t3 -- yes --> C
    C --> S

    class t1,t3 decision
    class t2 step
    class t4 warning
    class c1,c2,c3,s1,s2 step
    class s3 success
```

- **rbc.ua pages** — `COLLECT_PAGES`: the same `PAGES` as in `POST /api/scrape`, without `/ukr/` addresses (there, judging by a live collection, the texts are in Russian);
- **RSS** — the sources from the `sources` table or `DEFAULT_RSS`. Each source is in its own `try`: one failed, the rest are collected, and the error goes into `report.errors`;
- **world feeds** — if `FOREIGN_FEEDS=on` (the default), the `FOREIGN_PER_FEED = 5` newest from each;
- **`insert_new` and COMMIT**, then **clearing the cache** — after the COMMIT, as in `run_scrape_job` of step 4;
- **`NewsFanout`** — the same distributor as after `POST /api/scrape` ([chapter 3](subscriptions_notify.md#fanout)). So a subscriber got a notification from the collector just as from a manual collection;
- with a real model there is also analysis of up to `COLLECT_ANALYZE = 5` new news items, descriptions and analysis of the main events (`INSIGHT_TOP = 5`). Without a model (`FakeLLM` or no key) these steps are skipped: `analyzed=0` in the report above.

??? question "Think: why does the collector not call `POST /api/scrape` over HTTP, as the bot does?"
    Because the collector is **part of the API**, not an external client. It lives in the same process, has direct access to the database and Redis, and needs neither an admin token nor middleware. The bot is a separate entrance, so it goes through the "front door" with all the checks.

    But the collector respects the same rules: `validate_news`, `insert_new`, the same limit `LIMITS["scrape"]`, the same `NewsFanout`. What is shared is in functions, not copied.

## Change 4: an Environment Variable Checked at Startup { #settings }

```python title="news_hub/collector.py"
MIN_INTERVAL = 5                                             # minutes: we do not bother other people's sites more often


def load_collect_interval(env: Mapping[str, str] = os.environ) -> int | None:
    """SCRAPE_INTERVAL_MINUTES → minutes or None (off). Not a number or less than 5 is an error at startup."""
    raw = env.get("SCRAPE_INTERVAL_MINUTES", "").strip()
    if raw in ("", "0"):
        return None
    if not (raw.isascii() and raw.isdecimal()):
        raise RuntimeError("SCRAPE_INTERVAL_MINUTES — ціле число хвилин (0 або порожньо — вимкнено)")
    if int(raw) < MIN_INTERVAL:
        raise RuntimeError(f"SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на {MIN_INTERVAL} хв")
    return int(raw)
```

```text
--- SCRAPE_INTERVAL_MINUTES
''        → None
'0'       → None
'15'      → 15
'2'       → RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв
"п'ять"   → RuntimeError: SCRAPE_INTERVAL_MINUTES — ціле число хвилин (0 або порожньо — вимкнено)
```

??? question "Think: why is a wrong value an error **at startup**, and not a warning in the log and “switched off”?"
    Because a quiet breakage is worse than a loud one. The admin wrote `SCRAPE_INTERVAL_MINUTES=15хв` (15 min), the API started, and among a hundred lines of the log there is one warning. A week later it turns out that the collector never worked once, and the subscribers got nothing.

    A `RuntimeError` in `lifespan` does not let the API start at all (`Application startup failed`), and the error is seen right at the deploy. It is the same principle as `ADMIN_PASSWORD_HASH` in step 8 and `BOT_ADMIN_IDS` in [chapter 5](polling_webhook.md#bot-admins): **configuration is checked at startup**.

The collector is switched on only in the API process. The bot in polling mode is a separate client process without a database, so there is no collector there: the API collects news for it.

```bash
SCRAPE_INTERVAL_MINUTES=15 fastapi dev      # collection every 15 min, the first one a minute after the start
```

## Tests { #tests }

Three tests in `tests/integration/test_bot_api.py`:

- `test_collector_runs_once_per_interval` — a collection with `DEFAULT_RSS`, a notification to a subscriber, `None` in the same interval, and after the slot is deleted, the admin's source instead of `Українська правда` and `saved == 0`;
- `test_collector_respects_scrape_limit` — the limit `(0, 60)` → `None`, the network is not called;
- `test_schedule_survives_a_failing_task` — `bad` fails, `good` is called at least twice.

```text
$ pytest -q tests/integration/test_bot_api.py -k "collector or schedule"
3 passed, 9 deselected in 0.65s
```

Note: the tests have **no** `asyncio.sleep(60)`. The collector is an ordinary object with `__call__`, so a test calls it directly. The time of `run_schedule` is the `tick` parameter, and the test sets `0.01`. Nobody would run a test that waits a real minute.

## The Rule { #rule }

!!! tip "The rule"
    Run periodic work in the API process with one loop in `lifespan`: sleep first, then the tasks, each in its own `try`. The task itself decides "is it time", and "has another process already done it" is decided by an atomic slot `SET … NX EX <interval>` in Redis, which nobody releases by hand. Pass the loop's dependencies as parameters at creation: `Depends` does not work outside a request.

## Summary { #summary }

1. **A simple `while True` + `sleep`** dies from the first exception, multiplies by the number of workers and collects at every start.
2. **`run_schedule`**: first `sleep(tick)`, each task in its own `try`, stop with `task.cancel()`.
3. **The slot `SET collector:slot 1 NX EX <interval>`** lets through one collection per interval, however many processes there are; the key expires by itself.
4. **The same limit and the same `NewsFanout`** as for a manual collection.
5. **`SCRAPE_INTERVAL_MINUTES`**: empty or 0 means off, less than 5 or not a number is an error at startup.
6. **Redis comes from `app.state`**: the loop is started by `lifespan` outside a request, where there is no `Depends`.

## Reference { #reference }

| Name | Value | What it means |
|---|---|---|
| `SCRAPE_INTERVAL_MINUTES` | empty / `0` / ≥ 5 | off / off / the interval in minutes |
| `MIN_INTERVAL` | 5 | the smallest interval |
| `TICK` | 60 | seconds between ticks of `run_schedule` |
| `SLOT_KEY` | `collector:slot` | the slot key in Redis, `EX` = interval × 60 |
| `DEFAULT_RSS` | pravda.com.ua/rss/view_news/ | the RSS when `sources` is empty |
| `FOREIGN_FEEDS` | `on` / `off` | world and crypto feeds from `sites.py` |
| `FOREIGN_PER_FEED` | 5 | news from a world feed per collection |
| `COLLECT_ANALYZE` | 5 | model analyses per collection |
| `INSIGHT_TOP` | 5 | analyses of main events per collection |

## Check Yourself { #check }

1. The API runs with `--workers 4` and `SCRAPE_INTERVAL_MINUTES=15`. How many collections will there be in an hour?
2. What happens if you add `await self.redis.delete(SLOT_KEY)` at the end of `Collector.__call__`?
3. Why does `run_schedule` catch `Exception` and not everything (`BaseException`)?
4. The admin set `SCRAPE_INTERVAL_MINUTES=3`. What will the person starting the API see?

??? success "Answers"

    1. Four: one per interval. Every worker tries to take the slot each minute, but `SET … NX` succeeds for only one until the key expires.
    2. The slot is freed right after the collection, and on the next tick (a minute later) another process takes it. Collections go every minute instead of every 15 minutes: the limit `LIMITS["scrape"]` (5 per 60 s) will not stop that.
    3. `asyncio.CancelledError` is a subclass of `BaseException`, not of `Exception`. If the loop caught it too, `task.cancel()` on API shutdown could not stop the loop.
    4. The API does not start: `RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв` (no more often than once every 5 min) and `Application startup failed`.

**Next:** [Telegram Webhook vs Polling: aiogram with FastAPI](polling_webhook.md) — how an update from a user gets into the dispatcher.

**Official documentation:** [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — startup and shutdown of an application; [asyncio](https://docs.python.org/3/library/asyncio-task.html) — coroutines and tasks.
