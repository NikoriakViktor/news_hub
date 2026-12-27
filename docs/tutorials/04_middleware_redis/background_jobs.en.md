---
title: "FastAPI Long Running Task: Background Status with 202"
description: "How to handle a long running task in FastAPI: a 202 answer with job_id, BackgroundTasks, the status in Redis, polling and errors in the background."
---

# FastAPI Long Running Task: Background Status with 202

**In short.** If work takes long, answer `202 Accepted` with a `job_id` at once and run the work itself through `BackgroundTasks`. Keep the status in Redis, and the client checks it with a separate request. The background task must open its own database session: the session of the request is already closed by then.

> Step 4 · section 4 of 4. Code: [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/jobs.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py).
> Theory: [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md).

> **What you will take away from this section.** You will learn not to keep the client waiting while long work runs: to answer at once with `202 Accepted` and a task number, and to do the work itself after the response through `BackgroundTasks`. You will save the task status in Redis with a TTL and see how the client **polls** it. And you will understand why a background task cannot take anything from the request, neither a database session nor `Request`, and why an error in the background has to become a status instead of quietly disappearing.

## Story: a spinner instead of news { #task }

A user opens the aggregator page and presses "Refresh news". The page sends `POST /api/scrape` with a live collection and waits for the answer. A second passes, five, ten. A loading icon spins on the screen. The user does not understand whether anything is happening and presses the button again.

A live collection is seven pages of rbc.ua with a timeout of 15 s each (step 2). Keeping an HTTP request open for that long is bad: the client may give up on a timeout, a proxy may cut the connection, and the user of the bot or the page sees a spinner.

A **timeout** is the longest time somebody is ready to wait. A browser has one, the bot's HTTP library has one, the proxy in front of the server has one. If the response did not make it in time, the connection is cut, even if the server was about to finish.

We have to **answer at once** ("accepted"), collect after the response, and give out the result with a separate request.

??? question "Think: the server answered “accepted” and started collecting. A minute later the client wants to know how it ended. What is needed for that?"
    Two things:

    1. **A task number.** The client has to say somehow **which** task it is asking about. The server gives this number together with "accepted".
    2. **A place where the status lives.** The server has to write down "collecting", "done, 168 news items" or "error" somewhere. The response has already been sent, so the status lives separately from the request.

    The client asks from time to time: "how is task number such and such?" This is called **polling**.

## Idea: a receipt from a repair shop { #idea }

!!! tip "Interactive diagram"
    [Background collection: 202, task status in Redis, done / failed](../../interactive/background_jobs_flow.html){ target=_blank }

Picture a shoe repair shop. You bring your boots. The cobbler does not ask you to stand at the counter for two hours. They take the boots, give you a **receipt with a number** and say: "Drop in and ask by the number."

You go about your business. From time to time you drop in and ask: "Receipt 1619, is it ready?" They answer: "accepted", "in progress" or "ready". And if the sole cannot be restored, they will tell you so: "it did not work, here is why". The shop does not keep receipts forever: after a month unclaimed records are thrown away.

| In the shop | In News Hub |
|---|---|
| "we'll take it, come back later" | the response `202 Accepted` |
| the receipt number | `job_id` |
| a record in the shop's book | the hash `job:<id>` in Redis |
| "accepted" / "in progress" / "ready" / "did not work" | `queued` / `running` / `done` / `failed` |
| dropping in and asking by number | `GET /api/scrape/jobs/{job_id}`, polling |
| records are thrown away after a month | the TTL of the status is one day |
| the cobbler works when the customer has already left | `BackgroundTasks`, work after the response |

**`202 Accepted`** is the HTTP code "the request has been accepted for processing, but processing is not finished yet". It says honestly: there is no result yet.

**`BackgroundTasks`** is a FastAPI mechanism: functions added to it in an endpoint run in the same server process **after** the response has been sent to the client.

??? question "Think: the cobbler works on the boots when you are no longer in the shop. What **can't** they do at that time?"
    They cannot ask you anything or take anything from your hands: you are gone. They had to get everything they need while you stood at the counter, or find it themselves.

    It is the same with a task. When it starts, the request is already finished, and everything that lived "within the request" is closed, including the database session. The task has to open its own.

## Change 1: a shared `collect` { #collect }

Where to take the raw news from (the snapshot or the site, all at once or one by one) is now needed in two places: in the ordinary `POST /api/scrape` and in the background task. This part was moved out of the endpoint into a separate function:

```python title="news_hub/api.py (fragment)"
ScrapersDep = Annotated[dict[str, Scraper], Depends(get_scrapers)]


async def collect(request: ScrapeRequest, scrapers: dict[str, Scraper]) -> ScrapeOutcome:
    """A snapshot or pages of the site → raw news (shared by POST /api/scrape and the background collection)."""
    if request.source == "snapshot":
        return ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    pages = [str(url) for url in request.pages] if request.pages else None
    return await scrapers[request.mode](pages)


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC,
          responses={429: SCRAPE_TOO_MANY})
async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep) -> ScrapeReport:
    """Downloads the pages (or the snapshot), checks every news item with the `NewsItem` model, saves the new ones."""
    outcome = await collect(request, scrapers)
    ...
```

- `source == "snapshot"`: news from the snapshot file, without the network.
- Otherwise a live collection by a scraper: `async` (all pages at once) or `sequential` (one by one).
- `ScrapersDep` is a dictionary of scrapers passed through a dependency, so that tests can put in a fake one.

`POST /api/scrape` works as before: the synchronous collection stays for those who need the full report at once.

## Change 2: `202 Accepted` and `BackgroundTasks` { #endpoint }

Now the new endpoint. It creates a task record, schedules the work "for later" and answers at once:

```python title="news_hub/api.py (fragment)"
@app.post("/api/scrape/jobs", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["scrape"],
          summary="Зібрати новини у фоні", description=START_SCRAPE_JOB_DOC, responses={429: SCRAPE_TOO_MANY})
async def start_scrape_job(request: ScrapeRequest, background: BackgroundTasks, redis: RedisDep,
                           scrapers: ScrapersDep,
                           session_factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
                           ) -> JobStatus:
    """Answers at once `202` with a job_id; the collection runs after the response. Status — GET /api/scrape/jobs/{job_id}."""
    job = await JobStore(redis).create(request.source, request.mode)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(request, scrapers), redis, session_factory)
    return job


@app.get("/api/scrape/jobs/{job_id}", response_model=JobStatus, tags=["scrape"], summary="Статус фонового збору",
         description=SCRAPE_JOB_DOC, responses={404: SCRAPE_JOB_NOT_FOUND})
async def get_scrape_job(job_id: Annotated[str, Path(description="job_id з відповіді POST /api/scrape/jobs")],
                         redis: RedisDep) -> JobStatus:
    job = await JobStore(redis).get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі {job_id} немає")
    return job
```

(The Ukrainian strings are shown to API users: "Collect news in the background", "Status of a background collection", "job_id from the response of POST /api/scrape/jobs", "there is no task {job_id}".)

Line by line in `start_scrape_job`:

1. `JobStore(redis).create(...)` makes the "receipt": a record with the status `queued` and a new `job_id`.
2. `background.add_task(...)` writes down what to do **after** the response. Nothing runs now.
3. `return job` is the `202` response with the receipt. Only after it is sent does FastAPI start the task.

`get_scrape_job` is an ordinary read: find the record by `job_id` or `404`.

| Code | What it means |
|---|---|
| `status_code=202` | `202 Accepted` means "taken into work", **not** "done". There is no result in the response yet, only a `job_id` |
| `background: BackgroundTasks` | FastAPI supplies the object itself; everything added to it runs **after** the response has been sent |
| `add_task(func, *args)` | the function and its arguments; you must not call it now, only pass it |
| `lambda: collect(request, scrapers)` | what to collect, passed as a function without arguments: the task calls it when its time comes |
| `get_session_factory` | a factory of database sessions for the task; a dependency, so that tests can put in the test database |

??? question "Think: why is the task given a `session_factory` and not a ready session from `get_db`, as other endpoints are?"
    Because a session from `get_db` lives exactly as long as the request. From step 3 you know: COMMIT and closing the session happen **before** the response. And the task starts **after** the response, when the session is already closed.

    A **session factory** is not a session but "the ability to create a session". The task calls it itself when it starts working and gets a fresh session with its own transaction.

```python title="news_hub/api.py (fragment)"
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """For background tasks: they have their own session (tests replace it with the test database)."""
    return SessionFactory
```

`SessionFactory` is the same factory from which `get_db` opens the sessions of requests. But since it is obtained through a dependency, tests can replace it with a factory of the test database.

## Change 3: the task status in Redis { #job-store }

Where to keep the "book of receipts"? The status is needed for a short time, it is read often, and losing it is not a disaster: it is not news. This is exactly what Redis is good for.

```python title="news_hub/jobs.py (fragment)"
JOB_TTL = 24 * 3600


class JobStatus(BaseModel):
    job_id: str = Field(description="id задачі: для GET …/jobs/{job_id}", examples=["3f2a9c1b7d4e"])
    status: Literal["queued", "running", "done", "failed"] = Field(
        description="queued — у черзі; running — виконується; done — готово; failed — помилка (див. error)")
    source: str = Field(description="live або snapshot")
    mode: str = Field(description="async або sequential")
    news_found: int = Field(default=0, description="скільки новин знайдено")
    news_saved: int = Field(default=0, description="нових новин збережено")
    error: str | None = Field(default=None, description="що пішло не так (лише для failed)")
    created_at: str = Field(description="коли задачу створено, UTC ISO 8601")
    finished_at: str | None = Field(default=None, description="коли задача закінчилась; null — ще працює")


class JobStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def create(self, source: str, mode: str) -> JobStatus:
        job = JobStatus(job_id=uuid.uuid4().hex[:12], status="queued", source=source, mode=mode, created_at=_now())
        await self._save(job.job_id, job.model_dump(exclude_none=True))
        return job

    async def update(self, job_id: str, **fields: str | int) -> None:
        await self._save(job_id, fields)

    async def get(self, job_id: str) -> JobStatus | None:
        data = await self._redis.hgetall(f"job:{job_id}")
        return JobStatus.model_validate(data) if data else None

    async def _save(self, job_id: str, fields: Mapping[str, object]) -> None:
        key = f"job:{job_id}"
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping={name: str(value) for name, value in fields.items()})
            pipe.expire(key, JOB_TTL)
            await pipe.execute()
```

Part by part:

- `JobStatus` is a Pydantic model: which fields a status has. `Literal[...]` allows only four values of `status`. The field descriptions (in Ukrainian) say what each field means, for example `queued` is "in the queue", `running` "being run", `done` "ready", `failed` "an error (see error)".
- `create`: a new `job_id` (the first 12 characters of a random UUID, a unique identifier), the status `queued`, the time of creation.
- `update`: change only the fields passed, for example `status="running"`.
- `get`: read all fields (`HGETALL`) and turn them into a `JobStatus`; if there is no key, `None`.
- `_save`: `HSET` and `EXPIRE` in one transaction, like the counter in the [rate limit](rate_limit.md#limiter).

A **hash** is a Redis data type: one key with several "field → value" pairs in it, like a small dictionary. `HSET` writes fields, `HGETALL` returns all of them.

- **A hash** `job:<id>` is one Redis key with fields (`status`, `news_found`, …). `HSET` updates only the fields passed, so `update(job_id, status="running")` does not erase the rest.
- **A TTL of one day**, renewed with every write. The status is there for the client's convenience, not as an archive; after a day the key disappears, and `GET` gives `404`. Typical starter code kept task statuses in a collection of the main database next to the news, and they would have to be cleaned up by hand.
- **Everything in a hash is a string.** `str(value)` on writing; on reading `JobStatus.model_validate` turns `'168'` back into `168`. `None` fields are not written (`exclude_none=True`) and get default values on reading.

??? question "Think: why is the task status not kept in a Python variable, for example in a dictionary `jobs = {}` at module level?"
    Because there may be several server processes. The request `POST /api/scrape/jobs` is taken by one process, which writes the status into **its own** dictionary. And `GET /api/scrape/jobs/{job_id}` may land in another process, where there is no such task: `404`. The same happens after a restart: the dictionary is empty.

    Redis is shared by all processes, so all of them see the status.

## Change 4: the task itself { #run-job }

Now the function that FastAPI runs after the response:

```python title="news_hub/jobs.py (fragment)"
async def run_scrape_job(job_id: str, collect: Callable[[], Awaitable[ScrapeOutcome]], redis: Redis,
                         session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Runs AFTER the response to the client (BackgroundTasks)."""
    jobs = JobStore(redis)
    await jobs.update(job_id, status="running")
    try:
        outcome = await collect()
        valid, _ = validate_news(outcome.news)
        async with session_factory() as session:          # its own session: the request's session is already closed
            saved = await NewsRepository(session).add_many(valid)
            await session.commit()
        await NewsCache(redis).invalidate()                # after COMMIT
        await jobs.update(job_id, status="done", news_found=len(outcome.news), news_saved=saved,
                          finished_at=_now())
    except Exception as error:                             # nobody waits for the task — record the error in the status
        logger.exception("scrape job %s failed", job_id)
        await jobs.update(job_id, status="failed", error=f"{type(error).__name__}: {error}", finished_at=_now())
```

Line by line:

1. `status="running"`: the receipt is "in progress".
2. `await collect()`: collect the raw news (snapshot or site).
3. `validate_news`: the same `NewsItem` check as in the ordinary collection.
4. `async with session_factory() as session`: **its own** session, `add_many`, its own `commit()`.
5. `NewsCache(redis).invalidate()`: a new cache version, **after** COMMIT ([cache](cache.md#commit)).
6. `status="done"` and the counters.
7. Any exception: the full traceback into the log and the status `failed` with the text of the error.

??? question "Think: why do we need `except Exception` here, although in ordinary endpoints we do not catch exceptions, since FastAPI turns them into a `500` itself?"
    In an ordinary endpoint the client is **waiting** for the response, and the `500` is its news of the error. In the background the client has already got `202` and left. If an exception flies out of the task, the server writes it to the log, and that is all. The status stays `running` forever (until the TTL), and the client polls it endlessly.

    That is why the task catches the error itself and turns it into the status `failed`: this way the client learns what happened.

- **Its own database session.** The request's session (`get_db`) is closed together with the request, before the background task even starts. What happens if you pass the request's repository into the task anyway is shown in ["Find the bug" in the checkpoint](checkpoint.md#find-bug).
- **Its own COMMIT and its own cache invalidation.** The `invalidate_cache` middleware does not fire for `POST /api/scrape/jobs`: at the moment of the response nothing has changed in the database yet. The task itself increases the cache version, after its COMMIT.
- **The error is not lost.** In the background nobody sees an exception: the client has already got `202`. So `except Exception` writes the full traceback to the log (`logger.exception`) and sets the status `failed` with the text of the error.

A **traceback** is the full chain of calls in which the exception happened: which files and lines were running. `logger.exception` writes it, and it is exactly what a developer needs to find the cause.

The states of a task:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph J1 ["1. POST /api/scrape/jobs — in the request"]
        direction LR
        q1["JobStore.create<br>status = queued"] --> q2["202 + job_id"]
    end
    subgraph J2 ["2. after the response — run_scrape_job"]
        direction LR
        r1["status = running"] --> r2["collect()"] --> r3{"exception?"}
    end
    subgraph J3 ["3a. success"]
        direction LR
        d1["own session<br>add_many + COMMIT"] --> d2["INCR news:version"] --> d3["status = done<br>news_found, news_saved"]
    end
    subgraph J4 ["3b. error"]
        direction LR
        f1["logger.exception"] --> f2["status = failed<br>error = text"]
    end
    J1 --> J2
    J2 -- no --> J3
    J2 -- yes --> J4

    class q1,r1,r2,d1,d2,f1 step
    class q2 warning
    class r3 decision
    class d3 success
    class f2 error
```

## How it looks in time { #sequence }

The client, FastAPI, Redis, the task and the database: who says what to whom and in which order:

```mermaid
sequenceDiagram
    participant C as Client
    participant F as FastAPI
    participant R as Redis
    participant T as run_scrape_job
    participant DB as Database

    C->>F: POST /api/scrape/jobs {"source": "snapshot"}
    F->>R: HSET job:1619d39abaab status=queued, EXPIRE 86400
    F-->>C: 202 {"job_id": "1619d39abaab", "status": "queued"}
    F->>T: after the response
    T->>R: HSET status=running
    C->>F: GET /api/scrape/jobs/1619d39abaab
    F-->>C: 200 {"status": "running"}
    T->>DB: own session: INSERT … + COMMIT
    T->>R: INCR news:version
    T->>R: HSET status=done, news_saved=168
    C->>F: GET /api/scrape/jobs/1619d39abaab
    F-->>C: 200 {"status": "done", "news_saved": 168}
```

Notice: the client gets `202` **before** the task has even started. Between it and `done` the client can do anything, and ask for the status as many times as it needs.

## The result: `202`, polling, `done` { #result }

The client **polls** the status until the task is finished. The server of the step with Redis 7; the limit counter from the [previous section](rate_limit.md) is reset, the database is cleared:

```python
import time

api.delete("/api/news")
job = api.post("/api/scrape/jobs", json={"source": "snapshot"})
print(job.status_code, job.json())
job_id = job.json()["job_id"]

seen = []
while (state := api.get(f"/api/scrape/jobs/{job_id}").json())["status"] in ("queued", "running"):
    seen.append(state["status"])
    time.sleep(0.05)
print("поки чекали:", sorted(set(seen)))
print(state)
print("у базі:", api.get("/api/news/count").json())
```

- `api.delete("/api/news")`: clear the database so that all 168 news items are new.
- The `while` loop asks for the status every 50 ms while it is `queued` or `running`, and remembers what it saw.

??? question "Think: what status will be in the `202` response itself? And will we manage to see `running`?"
    In the output `поки чекали` means "while we waited", `у базі` "in the database":

    ```text
    202 {'job_id': '1619d39abaab', 'status': 'queued', 'source': 'snapshot', 'mode': 'async', 'news_found': 0, 'news_saved': 0, 'error': None, 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': None}
    поки чекали: ['running']
    {'job_id': '1619d39abaab', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': 168, 'news_saved': 168, 'error': None, 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': '2026-11-11T21:09:58+00:00'}
    у базі: {'count': 168}
    ```

    The `202` response has `queued`: the task has not started yet. The polling managed to see `running`, and then `done` with 168 saved news items.

What we manage to see before the end (`queued`, `running` or nothing) depends on the speed of the machine: collecting from the snapshot takes a fraction of a second. In the server log `POST /api/scrape/jobs → 202 6.9 ms`: the client did not wait for the collection.

The hash in Redis itself and an unknown task:

```python
import redis as redis_sync

store = redis_sync.Redis(decode_responses=True)
print(store.hgetall(f"job:{job_id}"), "TTL", store.ttl(f"job:{job_id}"))
response = api.get("/api/scrape/jobs/nope")
print(response.status_code, response.json())
```

??? question "Think: how will the hash in Redis differ from the API response for the same task?"
    (`задачі nope немає` means "there is no task nope".)

    ```text
    {'job_id': '1619d39abaab', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': '168', 'news_saved': '168', 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': '2026-11-11T21:09:58+00:00'} TTL 86400
    404 {'detail': 'задачі nope немає'}
    ```

    The numbers in the hash are strings, and there is no `error` field at all.

In the hash the numbers are strings (`'168'`), and there is no `error` field at all; in the API response they are `168` and `None`: the `JobStatus` model did that.

A repeated run on 2026-12-10 on Redis 7 and FastAPI 0.166 gave the same lines; only the `job_id` and the time differed.

## The result: an error becomes a status { #failure }

A scraper that fails (as in the test `test_background_job_failure_is_recorded`), through `TestClient` and `fakeredis`:

```python
async def broken(pages: list[str] | None) -> ScrapeOutcome:
    raise ConnectionError("rbc.ua не відповідає")


with TestClient(app) as client:
    app.dependency_overrides[get_scrapers] = lambda: {"async": broken, "sequential": broken}
    started = client.post("/api/scrape/jobs", json={})
    print(started.status_code, started.json()["status"])
    job = client.get(f"/api/scrape/jobs/{started.json()['job_id']}").json()
    print({key: job[key] for key in ("status", "news_found", "error")})
    app.dependency_overrides.clear()
```

- `broken` is a fake scraper that always raises `ConnectionError` (its message means "rbc.ua does not answer").
- `dependency_overrides[get_scrapers]` replaces the real scrapers with the broken one.
- `json={}` is a body without `source`: the default value is a live collection, that is, exactly `broken`.

??? question "Think: what code will the client get on `POST`? And what will be in the status?"
    ```text
    202 queued
    {'status': 'failed', 'news_found': 0, 'error': 'ConnectionError: rbc.ua не відповідає'}
    ```

    The client got `202`: at the moment of the response nobody knew yet that the collection would fail. But the status tells what happened: the type of the error and its text.

And in the log there is the full traceback for the developer:

```text
21:10:21 ERROR news_hub: scrape job f9215257a4d0 failed
Traceback (most recent call last):
  File ".../news_hub/jobs.py", line 77, in run_scrape_job
    outcome = await collect()
...
ConnectionError: rbc.ua не відповідає
```

A repeated run on 2026-12-10 gave the same two response lines and the same beginning and end of the traceback.

!!! note "`TestClient` waits for background tasks"
    `TestClient` returns a response only when the application has completely finished processing the request, together with the background tasks. That is why in tests the status is `done` or `failed` at once, and `queued`/`running` can be seen only on a real server. Hence the comment in `test_background_job_done`: "TestClient runs the task before returning".

## The limits of `BackgroundTasks` { #limits }

`BackgroundTasks` is the simplest way to do work after the response. But simplicity has a price.

??? question "Think: the task is collecting news, and at this very moment the server is restarted (the code was updated). What happens to the task and its status?"
    The task disappears together with the process: it lived in its memory, and nobody will start it again. And the status in Redis stays as it was, `running`. The client will see `running` until the TTL (a day) removes the key.

`BackgroundTasks` run **in the same process** as the server, after the response:

| What | Consequence |
|---|---|
| the process restarted in the middle of a collection | the task is lost; the status stays `running` forever (until the TTL removes it after a day) |
| several uvicorn processes | the task is run by the process that took the request; the status in Redis is shared by all |
| a heavy CPU task | it occupies the server process |
| retries, a schedule, a queue | there is none of that |

For reliable queues you take a separate worker process and a queue in Redis (Celery, RQ, arq): the task survives a server restart and can be repeated. For "collect now and look at the status" `BackgroundTasks` is enough for the aggregator.

A **task queue** is a separate list of tasks (for example in Redis) that separate **worker** processes work through. The server only puts a task into the queue; if a worker crashes, the task stays in the queue and another one takes it.

## Traps { #mistakes }

Each trap is a broken rule of a background task. Try to predict the consequence.

### Case 1: the request's session in the background { #case-request-session }

Somebody decided not to bother with a factory and passed the endpoint's repository into the task: `background.add_task(run_job, repo)`, where `repo` was obtained through `RepoDep`.

??? question "Think: when the task starts writing news through this `repo`, in what state will its session be?"
    The session is already **closed**: `get_db` with `scope="function"` did COMMIT and closed it before the response, and the task started after. A closed `AsyncSession` can be used again: it quietly opens a **new** transaction, and the `INSERT` even runs. But nobody will COMMIT this transaction any more: `get_db` finished long ago. Not a single exception: the task reports "saved", and the database is empty. The full analysis with a run is in the exercise ["Find the bug" in the checkpoint](checkpoint.md#find-bug).

    **Rule:** a background task takes nothing that has the lifetime of the request. It opens its own session through `session_factory()` and does COMMIT itself.

### Case 2: the function was called instead of passed { #case-call }

In the endpoint somebody wrote `background.add_task(run_scrape_job(job.job_id, ...))`, with parentheses, that is, they **called** the function and passed the result.

??? question "Think: `run_scrape_job` is an `async def`. What will `add_task` get and what will the client see?"
    Calling an `async def` does not run the function, it only creates a **coroutine**, an object meaning "work that still has to be started with `await`". `add_task` gets a coroutine instead of a function. Let's check on a small application:

    ```python
    from fastapi import BackgroundTasks, FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    done: list[str] = []


    async def job(name: str) -> None:
        done.append(name)


    @app.post("/right", status_code=202)
    async def right(background: BackgroundTasks) -> dict[str, str]:
        background.add_task(job, "right")          # the function and the arguments separately
        return {"status": "queued"}


    @app.post("/wrong", status_code=202)
    async def wrong(background: BackgroundTasks) -> dict[str, str]:
        background.add_task(job("wrong"))          # a call: a coroutine was passed, not a function
        return {"status": "queued"}


    client = TestClient(app, raise_server_exceptions=False)
    print("right:", client.post("/right").status_code, done)
    print("wrong:", client.post("/wrong").status_code, done)
    ```

    ```text
    right: 202 ['right']
    wrong: 202 ['right']
    sys:1: RuntimeWarning: coroutine 'job' was never awaited
    ```

    Both requests got `202`, but the second task was never run: `done` holds only `'right'`. The error happened after the response, when FastAPI tried to start the "task". With `raise_server_exceptions=True` you also see the exception itself:

    ```text
    TypeError: the first argument must be callable
    ```

    The client will never learn about it. (FastAPI 0.166, Starlette 1.10.)

    **Rule:** `add_task` gets **the function and the arguments separately**: `add_task(func, arg1, arg2)`. That is why in News Hub "what to collect" is passed as `lambda: collect(...)`, a function that the task calls itself.

### Case 3: a task without `try/except` { #case-no-except }

Somebody removed `try/except` from `run_scrape_job`: "FastAPI handles exceptions itself anyway".

??? question "Think: rbc.ua does not answer, `collect()` raises `ConnectionError`. What will a client that polls the status see?"
    `running`, forever (until the TTL). The status `running` was set before `collect()`, and `failed` is never reached. The exception only gets into the server log. The client polls the status until it gives up and never learns that the collection failed.

    **Rule:** in the background the task catches the error itself and writes it into the status (`failed` + text), and the traceback into the log.

### Case 4: cache invalidation only in middleware { #case-no-invalidate }

Somebody removed `await NewsCache(redis).invalidate()` from the task: "the `invalidate_cache` middleware increases the version after every `POST` anyway".

??? question "Think: the task saved 168 news items. What will `GET /api/news` show in the next minute?"
    The old feed from the cache. The middleware sees `POST /api/scrape/jobs`, but this path is not part of its condition, and rightly so: at the moment of the `202` response nothing has changed in the database yet. So after the collection nobody increases the version, and the new news appears only when the TTL removes the old entries.

    **Rule:** whoever does the COMMIT increases the cache version, after the COMMIT.

### All the traps together { #mistakes-summary }

| Mistake | Consequence | The right way |
|---|---|---|
| passing the request's session or repository into the task | the session is already closed, the data is not saved | its own session through `session_factory()`, its own COMMIT |
| `add_task(func(...))` instead of `add_task(func, ...)` | the client got `202`, the task did not run | the function and the arguments separately |
| a task without `try/except` | the status is `running` forever, the client knows nothing | `except Exception` → `failed` + `logger.exception` |
| not invalidating the cache in the task | an old feed for up to 60 s after a collection | `invalidate()` after the task's COMMIT |
| the status in a variable of the process | another process or a restart → `404` | the status in Redis with a TTL |
| `BackgroundTasks` for tasks that must not be lost | a restart and the task is gone | a queue with separate workers |

## Summary and rule { #rule }

1. **Long work goes into the background:** the endpoint answers `202 Accepted` with a `job_id`, and `BackgroundTasks` does the work after the response.
2. **The status lives separately from the request:** a hash `job:<id>` in Redis with a TTL of a day; the client **polls** `GET /api/scrape/jobs/{job_id}`.
3. **A task lives longer than the request:** it does not take the database session or `Request` from the request, but opens its own session, does COMMIT itself and increases the cache version itself.
4. **An error in the background becomes the status** `failed` with a text, and the traceback goes into the log.
5. **`BackgroundTasks` run in the same process:** a restart loses the task. For reliability you need a queue with workers.

!!! tip "Rule"
    Long work goes into the background: answer `202` with a task id, keep the status separately (here, a hash in Redis with a TTL), the client polls. A background task lives longer than the request, so it takes nothing from it that has the lifetime of the request (the database session, `Request`): it creates its own resources, does COMMIT itself and writes an error into the status.

## Check yourself { #questions }

1. How does `202 Accepted` differ from `200 OK` and `201 Created`?
2. Why is the status of a task `done` at once in tests, while on a real server you can see `running`?
3. A day later a client asks for the status of its task. What will it get and why?
4. Why does `POST /api/scrape/jobs` also fall under the rate limit, although it answers in milliseconds?
5. The server runs in four uvicorn processes. Process 1 took the `POST` request, and process 3 the `GET` of the status. Will process 3 find the task?

??? success "Answers"

    1. `200` and `201` say that the work is done (`201`: a resource was created). `202` is only "taken into work": there is no result yet, there is a task number.
    2. `TestClient` returns the response only after the background tasks have finished too. A real server sends the response at once and runs the task afterwards.
    3. `404`: the TTL of the status is a day, the key `job:<id>` is already gone. The status is for convenience, not an archive.
    4. Because only the response is fast, while the collection itself runs in the background and downloads the same seven pages. That is why both paths share one counter `rate:scrape:…`.
    5. Yes: the status lies in Redis, shared by all processes. And the task itself is run by process 1, the one that took the `POST`.

## What next { #next }

The aggregator now does not go to the database for every feed, does not let anyone call the collection without limits and does not keep the client waiting while the collection runs. It is time to check that all of this really works together and to practice on your own.

**Next:** [Checkpoint](checkpoint.md).

How `BackgroundTasks` works inside, what happens on a restart and when a real queue is needed is in [Part VI: background tasks and queues](../../06_middleware_cache_jobs/background_jobs.md).

**Official documentation:** [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/) — work after the response; [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/) — which code to return.
