---
title: "FastAPI Background Tasks vs Celery: Which to Use"
description: "Background tasks in FastAPI: a BackgroundTasks example, when you need a queue, arq vs Celery, RQ and Dramatiq, the 202 answer and job status."
---

# FastAPI Background Tasks vs Celery: Which to Use

**In short.** `BackgroundTasks` runs a function after the response in the same server process: it fits short work that you can afford to lose on a restart. If a task is long or must not disappear, take a queue with a separate worker: arq for an async application, Celery for large systems.

> **What you will take away from this chapter.** You will see what to do with work that takes longer than the client is ready to wait for a response: answer `202 Accepted` right away, and do the work later, "in the background". First plain Python: a thread started from a handler, and how it vanishes together with the process. Then FastAPI's `BackgroundTasks` from the inside: when exactly the tasks run, what happens on an exception, `def` or `async def`, what a task finds of the request's dependencies, and what happens to it when the server restarts. Then a task queue: a reliable queue on Redis built by hand, retries with a pause, "dead" tasks, idempotency, the arq queue and a comparison of arq, Celery, RQ, Dramatiq. At the end: how all of this is arranged in News Hub. Code: [`examples/cache_jobs/background_jobs_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/background_jobs_demo.py), [`background_deps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/background_deps_demo.py), [`arq_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/arq_demo.py), [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py). Versions: FastAPI 0.168.1, uvicorn, Redis 7.4, arq.

## Story: a button that "hangs" { #story }

Taras added an admin button "collect news" to the mobile app for Dmytro. It calls `POST /api/scrape`, and that collects the rbc.ua pages right during the request. While there are seven pages, the response comes in a few seconds. But Dmytro wants twenty pages, and then also an LLM analysis of every news item.

Now the button spins its indicator for a minute. Dmytro's phone turns the screen off, the connection breaks, and the app shows a "network error". Meanwhile on the server the collection finished successfully, only nobody will ever know. Dmytro presses again, and the collection runs a second time.

??? question "Think: how can the button answer right away, while the collection still happens?"
    Separate "accept the job" from "do the job". The server answers at once: "accepted, here is the task number", and collects after the response. The client asks by the number from time to time: "well, how is it going?"

    This is how a dry cleaner's works. You are not told "wait two hours at the counter". You get a ticket with a number and come back later. The ticket is the status `202 Accepted` with a `job_id`, and "how is it going?" is `GET /api/scrape/jobs/{job_id}`.

    The question that remains: **who** does the work after the response, and **where**? Let's start with the simplest way.

## Plain Python first { #plain-python }

The simplest "after the response" is to start a thread (`threading.Thread`) and return the response immediately, without waiting for it ([`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py), section 6). The log strings are in Ukrainian: `задача: старт` means "task: start", `задача: кінець` "task: end", `обробник повернув 202` "the handler returned 202", and `прийнято` "accepted".

```python title="plain_python_demo.py (excerpt)"
def send_notifications() -> None:
    stamp("задача: старт")
    time.sleep(0.3)
    stamp("задача: кінець")

def handle_request() -> tuple[int, str]:
    threading.Thread(target=send_notifications).start()
    stamp("обробник повернув 202")
    return 202, "прийнято"
```

??? question "Think: what appears in the log first, "the handler returned 202" or "task: end"? How long did the handler wait?"
    ```text
    --- 6. фонова задача простим Python: потік після відповіді
        0 ms  задача: старт
        0 ms  обробник повернув 202
      300 ms  задача: кінець
    ```

    The first line of the output says: "a background task in plain Python: a thread after the response". The handler returned the response at once, at 0 ms, while the task worked for another 300 ms without it. That is exactly what we wanted.

And what if the server stops while the task is still working? Section 7 starts a separate process: it launches a daemon thread (`daemon=True`: such a thread does not keep the process alive) with a 2-second task and exits after 0.2 s.

??? question "Think: will the task print "task: end"?"
    ```text
    --- 7. процес завершився раніше за задачу (daemon-потік)
    ['задача: старт', 'сервер зупиняється']
    ```

    The heading says: "the process ended before the task (a daemon thread)". The list reads "task: start", "the server is stopping".

    No. The process ended, and the task vanished in the middle of its work, without a single error in the log. Nobody will find out that the collection did not happen.

What hurts in "a thread from a handler":

- **The task lives in process memory.** A restart, a crash, a server update, and it is gone without a trace.
- **Nobody knows how it ended.** The client got `202` and left, and only the log sees an exception in the thread.
- **There are no retries.** The site did not answer for a moment, and the task simply failed.
- **Threads are not free.** A thousand presses mean a thousand threads.

## The problem { #problem }

Collecting news takes seconds, analyzing a hundred news items with an LLM takes minutes, sending notifications depends on someone else's server. You cannot keep an HTTP request open all that time: the client, the proxy and the load balancer will cut it off by timeout. So you answer at once and work later, "in the background". FastAPI has `BackgroundTasks` for this, and for most tasks it is enough.

But "in the background" raises new questions. What happens to the task if the server is restarted? Who finds out that it failed? How to retry it if the site did not answer for a while? And how not to send a notification twice when the task is retried? The answers to these are what separate `BackgroundTasks` from a task queue (arq, Celery, RQ, Dramatiq).

How News Hub answers `202` and keeps the task status is shown in [step 4](../tutorials/04_middleware_redis/background_jobs.md). Here we look at what happens inside, and when a real queue is needed.

## How FastAPI solves it: `BackgroundTasks` { #solution }

In FastAPI you don't have to start threads yourself. The endpoint declares a parameter of type `BackgroundTasks`, adds functions to it with `add_task`, and FastAPI runs them **after** the response has gone to the client:

```python title="background_jobs_demo.py (excerpt)"
@app.post("/jobs", status_code=status.HTTP_202_ACCEPTED)
async def create_job(background: BackgroundTasks, scenario: str = "ok") -> dict[str, str]:
    if scenario == "ok":
        background.add_task(slow_task, "A")              # 300 ms each
        background.add_task(slow_task, "B")
    elif scenario == "fail-first":
        background.add_task(failing_task)                # raises RuntimeError
        background.add_task(slow_task, "after-fail")
    ...
    return {"job_id": "demo"}
```

This is the dry cleaner's ticket, but the cleaning happens in the same room as the reception: the task runs in the server process. So `BackgroundTasks` removes only part of the pain of plain Python: you don't need to manage threads, and FastAPI itself waits for the tasks on a graceful stop. But the task still lives in process memory. When that is not enough, the work is moved to a separate process: a **task queue**.

## Mental model { #mental-model }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph BT ["BackgroundTasks: the same process"]
        direction LR
        a1["request"] --> a2["202 response"] --> a3["task in the<br>server process"]
    end
    subgraph Q ["queue: a separate process"]
        direction LR
        b1["request"] --> b2["task → Redis<br>202 response"] --> b3["a worker takes it<br>from the queue"]
    end
    subgraph R ["restart in the middle of the work"]
        direction LR
        c1["BackgroundTasks:<br>the task is gone"]
        c2["queue: the task stayed<br>in Redis, it runs again"]
    end
    BT --> R
    Q --> R

    class a1,a2,b1,b2 step
    class a3,b3 warning
    class c1 error
    class c2 success
```

| | `BackgroundTasks` | queue (arq, Celery, RQ, Dramatiq) |
|---|---|---|
| where it runs | in the server process, after the response | in a separate worker process, possibly on another machine |
| where the task lives | in process memory | in a broker (Redis, RabbitMQ) |
| restart in the middle of work | the task is lost | it stayed in the broker, a worker will run it |
| retries, delayed start, schedule | none | yes |
| status and result | you write it yourself (like `JobStore` in News Hub) | built in |
| scaling | together with the server | workers separately from the API |
| infrastructure | nothing | broker + worker process + monitoring |

## How `BackgroundTasks` works { #inside }

[`examples/cache_jobs/background_jobs_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/background_jobs_demo.py) calls the application from the section [above](#solution) directly through ASGI and marks the time of every event. The first scenario adds two 300 ms tasks, the second adds a task that raises an exception and one more after it.

??? question "Think: two tasks of 300 ms each. When will the client get `202`? Will the tasks run at the same time or one after another? And what happens to the second task if the first one raised an exception?"
    ```text
    --- 1. BackgroundTasks: відповідь іде одразу, задачі — після неї, по черзі
        7 ms  ендпоінт повернув 202
        7 ms  клієнт отримав статус 202
        7 ms  задача A: старт
      307 ms  задача A: кінець
      307 ms  задача B: старт
      608 ms  задача B: кінець
      608 ms  виклик ASGI завершився
    --- 2. виняток у першій задачі: клієнт уже отримав 202, друга задача не запускається
        0 ms  ендпоінт повернув 202
        0 ms  клієнт отримав статус 202
        0 ms  задача fail: старт
        0 ms  виклик ASGI завершився винятком RuntimeError: джерело недоступне
    ```

    The headings of the output say: "`BackgroundTasks`: the response goes at once, the tasks after it, one by one" and "an exception in the first task: the client already got 202, the second task does not start". The lines mean: "the endpoint returned 202", "the client got status 202", "task A/B: start/end", "the ASGI call finished (with an exception `RuntimeError: the source is unavailable`)".

- **Tasks run after the response has been sent**, within the same ASGI call. For the server the request is not finished until the tasks are.
- **Tasks run sequentially**, in the order of `add_task`, not in parallel: B started only when A finished.
- **An exception in a task stops the rest.** The task `after-fail` did not start at all. The client got `202` and will never know that something went wrong: only the server sees the exception in its log (`Exception in ASGI application`). That is why `run_scrape_job` in News Hub catches all exceptions and writes `failed` into the status.

### `def` or `async def` { #sync-async }

A background task can be an ordinary function (`def`) or a coroutine (`async def`). The demo queues a task with a blocking `time.sleep(0.3)` in both variants, and meanwhile sends another request, `GET /ping`.

??? question "Think: in which variant will `GET /ping` wait while the task is blocked?"
    ```text
    --- 3. блокуючий код у задачі: def проти async def — скільки чекає інший запит
    block-sync   GET /ping чекав відповіді: 16 ms
    block-async  GET /ping чекав відповіді: 303 ms
    ```

    The output says: "blocking code in a task: def versus async def, how long another request waits", and each row shows how long `GET /ping` waited for the response.

    In `async def`. The other request stood still for all 300 ms of the blocking.

FastAPI runs a task declared with an ordinary `def` in a thread pool, and the event loop stays free. An `async def` runs in the event loop, so `time.sleep(0.3)` or a synchronous HTTP client inside it stops **the whole server**: the other request waited 303 ms. The rule is the same as for endpoints ([Part IV](../04_async/README.md)). In `async def` use only non-blocking calls (`await`), and put blocking code into `def` or `asyncio.to_thread`. Heavy CPU computation suits neither: in a thread the GIL holds it, and it slows the server down. Move it into a separate process or a worker.

### What a task finds of the request's dependencies { #dependencies }

An endpoint gets a database session from a dependency with `yield`: the session is opened before the `yield`, and committed and closed after it. The simplest thing is to pass this same session to the background task. But the task starts **after** the response, so when exactly is the session closed?

[`examples/cache_jobs/background_deps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/background_deps_demo.py) imitates a session with an object that has a `closed` flag and passes it to a task from two endpoints. The only difference is the lifetime (`scope`) of the dependency:

```python title="background_deps_demo.py (excerpt)"
RequestSessionDep = Annotated[Session, Depends(get_session)]                     # scope="request"
FunctionSessionDep = Annotated[Session, Depends(get_session, scope="function")]


@app.post("/jobs/function-scope", status_code=status.HTTP_202_ACCEPTED)
async def job_function_scope(session: FunctionSessionDep, background: BackgroundTasks) -> dict[str, str]:
    background.add_task(save_news, session)
    return {"status": "queued"}
```

??? question "Think: in which of the two variants will the task find the session already closed?"
    ```text
    --- 1a. сесія запиту в задачі, scope="request" (за замовчуванням)
      залежність: відкрито сесія №1
      ендпоінт: повертає 202
      задача: старт, сесія №1 closed=False
      задача: новину записано
      залежність: закрито сесія №1
      клієнт: 202
    --- 1b. сесія запиту в задачі, scope="function"
      залежність: відкрито сесія №2
      ендпоінт: повертає 202
      залежність: закрито сесія №2
      задача: старт, сесія №2 closed=True
      задача: сесія №2 вже закрита
      клієнт: 202
    ```

    The headings say: "the request session in a task, scope=request (default)" and "scope=function". The lines mean: "dependency: opened / closed session No. N", "endpoint: returns 202", "task: start, session closed=…", "task: the news item is written", "the session is already closed", "client: 202".

    With `scope="function"`. The code after `yield` runs right after the endpoint, before the response, so the task gets a closed session. With `scope="request"` (the default) the session is closed only after the background tasks.

    (The line "client: 202" comes last because the test client waits for the whole ASGI call. A real client gets `202` earlier, as in the [section above](#inside).)

News Hub uses exactly `scope="function"`: the COMMIT must happen **before** the response, so that the client does not get `201` for a record that is not in the database ([Dependencies: Lifetime and Limits](../03_fastapi_core/dependencies_lifecycle.md#story)). So you cannot pass the request session into a task there. But even with `scope="request"` it is a bad idea: the request session is tied to its transaction, and the task may outlive the request only because FastAPI postpones the closing.

The right way is for the task to open **its own** session and do its own COMMIT:

```text
--- 2. задача відкриває власну сесію (як run_scrape_job у News Hub)
  ендпоінт: повертає 202
  задача: відкрила власну сесія №3
  задача: записала й закрила сесія №3
  клієнт: 202
```

The output says: "the task opens its own session (like `run_scrape_job` in News Hub)": the endpoint returns 202; the task opened its own session No. 3; the task wrote and closed it; client: 202.

??? question "Think: does the task also open the Redis client and the session factory itself?"
    No. These are resources for the whole life of the application: creating a Redis client for every task is the same as creating one for every request ([Redis for an API](redis_basics.md#client)). The `POST /api/scrape/jobs` endpoint receives them through dependencies and passes them to the task as **arguments**:

    ```python title="steps/04_middleware_redis/news_hub/api.py (excerpt)"
    job = await JobStore(redis).create(request.source, request.mode)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(request, scrapers), redis, session_factory)
    ```

    The task itself has no `Depends`: FastAPI runs it after the response and substitutes nothing into it. The Redis client is the same one that `lifespan` put into `app.state.redis`. That is why in steps 4–12 Redis deliberately lives in `app.state`, and not only in a dependency with `scope="lifespan"`, like the storage in step 1: it is shared by endpoints, middleware and background tasks ([Dependencies: Lifetime and Limits](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)).

### What happens on a restart { #restart }

Section 4 of the demo starts a real uvicorn, queues a 2-second task and stops the server after 0.3 s, in three ways.

??? question "Think: the server got a stop signal, and the task is still working. Will it have time to finish?"
    It depends on the signal:

    ```text
    --- 4. сервер зупиняють посеред 2-секундної задачі
    SIGTERM (за замовчуванням)                 відповідь 202; процес завершився за 1.8 с; вивід: ['задача: старт', 'задача: кінець']
    SIGTERM --timeout-graceful-shutdown 1      відповідь 202; процес завершився за 1.2 с; вивід: ['задача: старт', 'ERROR:    Cancel 1 running task(s), timeout graceful shutdown exceeded', '… CancelledError у задачі']
    SIGKILL (за замовчуванням)                 відповідь 202; процес завершився за 0.0 с; вивід: ['задача: старт']
    ```

    The output says: "the server is stopped in the middle of a 2-second task". In each row you see the response (202), the time it took the process to end (`процес завершився за`) and the task output (`вивід`); `за замовчуванням` means "by default", and `CancelledError у задачі` is "CancelledError in the task".

- **`SIGTERM`** (that is how `docker stop`, Compose and systemd stop) starts a graceful shutdown. uvicorn stops accepting new requests and **waits** for unfinished ones, and with them the background tasks. The task made it.
- **With `--timeout-graceful-shutdown 1`** uvicorn waited one second and cancelled the task (`CancelledError`).
- **`SIGKILL`**: the task simply vanished, with no trace in the log. The same as with the daemon thread in [plain Python](#plain-python).

In Docker there are 10 seconds between `SIGTERM` and `SIGKILL` by default (`docker stop -t`, `stop_grace_period` in Compose). A task that lasts a minute is cut off at every container update. Besides, a process crash, running out of memory (the OOM killer) or a server reboot kill it without warning. The status of such a task in News Hub stays `running` forever, until the TTL removes it ([limits of `BackgroundTasks`](../tutorials/04_middleware_redis/background_jobs.md#limits)).

## A task queue { #queue }

A queue separates "accept a task" and "run a task" into different processes. The API (the producer) puts the task into a broker and responds, and a worker (the consumer) takes it and runs it.

An analogy: a restaurant kitchen. The waiter (API) does not cook: they hang the order on a hook above the kitchen (the broker) and go back to the guests. The cooks (workers) take orders off the hook one by one. If the waiter is replaced in the middle of a shift, the orders stay on the hook. Want it faster? Put in more cooks, not waiters.

The simplest queue is a list in Redis: `RPUSH` adds, `BLPOP` takes, waiting if the queue is empty. **Exactly one** worker gets each task, because `BLPOP` removes the element atomically. So more workers mean more tasks per second.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    A["API<br>producer"] -- "LPUSH" --> Q[("ready<br>list in Redis")]
    Q -- "LMOVE" --> P[("processing")]
    P --> W1["worker 1"]
    P --> W2["worker 2"]
    W1 -- "success: LREM" --> D["done"]
    W2 -- "3 failures" --> DL[("dead")]

    class A,W1,W2 step
    class Q,P warning
    class D success
    class DL error
```

The main question of a queue: **what happens when a worker dies with a task in its hands?** The demo, sections 5–7, implements a reliable queue by hand, so that you can see what the libraries do.

### A task must not vanish with its worker { #reliable }

A cook took an order off the hook and collapsed. If the order was in the cook's pocket, it is lost. If the cook moved it to a second hook, "in progress", and takes it off there only when the dish is ready, the order can be brought back.

```python title="background_jobs_demo.py (excerpt)"
async def take(r: Redis) -> tuple[str, dict[str, object]] | None:
    """LMOVE ready → processing (atomic): the task does not vanish if the worker dies."""
    raw = await r.lmove(QUEUE, PROCESSING, "RIGHT", "LEFT")
    return (raw, json.loads(raw)) if raw else None

async def ack(r: Redis, raw: str) -> None:            # only after a successful run
    await r.lrem(PROCESSING, 1, raw)
```

??? question "Think: a worker took a task and died before the `ack`. Where will it end up in a simple queue (`RPOP`) and in a reliable one (`LMOVE`)?"
    ```text
    --- 5. воркер помер з задачею в руках: BLPOP-стиль проти LMOVE + processing
    проста черга (RPOP): у черзі 0 — задача пропала
    надійна черга: ready = 0 processing = 1
    прибиральник повернув у чергу: 1 | ready = 1
    ```

    The output says: "the worker died with a task in its hands: BLPOP style versus LMOVE + processing"; "simple queue (RPOP): 0 in the queue, the task is lost"; "reliable queue: ready = 0, processing = 1"; "the cleaner returned to the queue: 1".

    In the simple one, nowhere. In the reliable one it lies in `processing`, and the "cleaner" returns it to `ready`.

With `RPOP`/`BLPOP` the task disappears from Redis at the moment the worker takes it. If the worker dies, it is lost. `LMOVE` atomically moves the task into the `processing` list, and it is removed from there only after success. The "cleaner" returns to the queue the tasks stuck in `processing`. In a real queue it returns only those that have been there longer than the task timeout, otherwise it would take tasks away from live workers. This is how queues that guarantee delivery **at least once** work.

### Retries and "dead" tasks { #retries }

The rbc.ua site sometimes does not answer for a second or two. And sometimes it changes the page layout, and parsing fails every time. The demo queues two tasks: `flaky` fails twice and succeeds the third time, `broken` always fails. Each gets three attempts with a pause that doubles.

??? question "Think: what happens to each task? And what to do with the one that used up its attempts?"
    ```text
    --- 6. повтори з паузою й «мертві» задачі
       flaky: спроба 1 — сайт не відповів; повтор через 50 ms
       broken: спроба 1 — сторінка змінила розмітку; повтор через 50 ms
       flaky: спроба 2 — сайт не відповів; повтор через 100 ms
       broken: спроба 2 — сторінка змінила розмітку; повтор через 100 ms
       flaky: спроба 3 — успіх
       broken: спроба 3 — сторінка змінила розмітку; у dead-чергу
    dead-черга: ['broken']
    ```

    The output says: "retries with a pause and dead tasks". `спроба` means "attempt", `сайт не відповів` "the site did not answer", `сторінка змінила розмітку` "the page changed its layout", `повтор через` "retry in", `успіх` "success", and `у dead-чергу` "into the dead queue".

    Retries saved `flaky`. Retries will never help `broken`, and it was put aside into a separate dead queue for a person to look at.

- **A retry with a growing pause** (50, 100, 200 ms…, exponential backoff) saves from temporary failures: the network, `503`, `429` from someone else's API. Retries without a pause only finish off a server that is not answering anyway. A random jitter is often added to the pause, so that a thousand tasks do not retry at the same instant.
- **A limit on attempts** is mandatory. A bug in the code or data (`ValueError`: the page changed its layout) is not fixed by retrying.
- **A dead queue** keeps the tasks that used up their attempts, together with the error. They are reviewed and restarted by hand once the cause is fixed.
- The code decides what to retry. Network errors and `5xx`: yes. `4xx` and validation errors: no.

### Idempotency { #idempotency }

At-least-once means that a task **may run twice**: the worker did the work but died before the `ack`; the client did not wait for the `202` and sent the request again; the user pressed the button twice, like Dmytro in the [story](#story). So a task must be **idempotent**: running it again must not change the result. Like a light switch that "turns on" rather than "toggles": however many times you press "on", the light stays on.

```python title="background_jobs_demo.py (excerpt)"
async def notify_idempotent(news_id: int, key: str) -> bool:
    if not await r.set(f"demo:done:{key}", "1", nx=True, ex=24 * 3600):
        return False                                    # already done, we repeat nothing
    await r.rpush("demo:sent", f"сповіщення про новину {news_id}")
    return True
```

??? question "Think: the same task "send a notification about news item 42" arrived twice. How many notifications does a subscriber get without a key, and with the key `news-42`?"
    ```text
    --- 7. ідемпотентність: та сама задача прийшла двічі (повтор після таймауту, подвійний клік)
    без ключа: надіслано 2 сповіщення
    з ключем news-42: [True, False] | надіслано 1
    ```

    The output says: "idempotency: the same task arrived twice (a retry after a timeout, a double click)"; "without a key: 2 notifications sent"; "with the key news-42: [True, False], 1 sent".

    Without a key, two. With a key the second call saw that `SET … NX` failed ("already done") and sent nothing.

| Method | Example |
|---|---|
| an "already done" key, `SET … NX EX` | notifications, payment, webhook: a key with the event id |
| a unique constraint in the database | `INSERT … ON CONFLICT DO NOTHING`: a repeat does not create a duplicate |
| an operation that is idempotent by nature | "set the status to `done`", not "add 1" |
| the same `job_id` in the queue | arq will not queue a task with a `_job_id` that already exists |
| an idempotency key from the client | the `Idempotency-Key` header in a `POST`: a repeated request with the same key returns the first result |

It makes sense to set the "already done" key **after** success, or together with the result in one transaction. Otherwise a task that failed after `SET NX` will never be retried. In the demo the order is simplified: the side effect is one `RPUSH` in the same Redis.

## arq: a queue on asyncio { #arq }

The home-made queue in the demo shows the mechanics, but in production you take a ready library. **arq** is a task queue on Redis for `async` code: tasks are `async def` functions, and the API queues them with one call.

[`examples/cache_jobs/arq_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/arq_demo.py) needs a real Redis (`REDIS_URL=redis://localhost:6390/0`). For the demo the worker runs in the same process in `burst` mode (run everything in the queue and exit), and in section 4 as a separate process:

```python title="arq_demo.py (excerpt)"
async def scrape(ctx: dict[str, Any], source: str) -> dict[str, Any]:
    if ctx["job_try"] < 3:
        raise Retry(defer=0.2)                 # retry later without keeping the worker busy
    return {"source": source, "news_saved": 168, "tries": ctx["job_try"]}

pool = await create_pool(RedisSettings.from_dsn(REDIS_URL))
job = await pool.enqueue_job("scrape", "rbc", _job_id="scrape:rbc")     # in the API: enqueue and answer 202
```

??? question "Think: what is returned if you queue a task with the same `_job_id` again? And what happens to the task if the worker is killed with `SIGKILL` in the middle of its work?"
    ```text
    --- 1. постановка в чергу: відповідь API не чекає виконання
    job_id: scrape:rbc | статус: queued
    той самий _job_id ще раз → None (дубль не поставлено)
    --- 2. воркер (окремий процес у житті; тут — burst у тому самому процесі)
    спроб scrape: 3 | статус: complete
    результат: {'source': 'rbc', 'news_saved': 168, 'tries': 3}
    broken: success = False | result = ValueError('сторінка змінила розмітку') | job_try = 1
    воркер: виконано 1 | з помилкою 1 | повторів 2
    --- 3. після виконання результат живе keep_result секунд — той самий _job_id знову не ставиться
    enqueue scrape:rbc → None
    --- 4. воркер убили (SIGKILL) посеред задачі
    після SIGKILL: статус in_progress | старти: ['спроба 1']
    новий воркер: статус complete через 14 с | старти: ['спроба 1', 'спроба 2'] | результат: зібрано
    ```

    The headings say: "queuing: the API response does not wait for execution"; "a worker (a separate process in real life; here burst in the same process)"; "after execution the result lives for keep_result seconds, and the same _job_id is not queued again"; "the worker was killed (SIGKILL) in the middle of a task". The other phrases mean: `той самий _job_id ще раз → None (дубль не поставлено)` "the same _job_id again → None (no duplicate queued)", `спроб` "attempts", `статус` "status", `воркер: виконано 1 | з помилкою 1 | повторів 2` "worker: 1 done, 1 with an error, 2 retries", `після` "after", `новий воркер` "new worker", `через 14 с` "in 14 s".

    The duplicate is not queued (`None`). And the task survived the `SIGKILL`: a new worker ran it again, unlike `BackgroundTasks` in the [restart section](#restart).

What you can see from this:

- **Status and result are built in**: `queued` → `in_progress` → `complete`, the result is kept for `keep_result` seconds. No home-made `JobStore` is needed.
- **`_job_id` is the idempotency of queuing**: while the task is in the queue or its result is alive, no duplicate is queued (`None`).
- **Only `Retry` retries.** An ordinary exception (`ValueError`) means `failed` right after the first attempt, although `max_tries=5`. A task turns on retries for temporary errors itself.
- **The task survived a `SIGKILL` of the worker.** It stayed in Redis with the status `in_progress`, and a new worker ran it again (`спроба 2`, "attempt 2"). It took 14 s of waiting: arq considers a task stuck only when its "in progress" mark disappears, and that lives for `job_timeout + 10` seconds (here `job_timeout=2`). The task was run twice, so it has to be idempotent.

## Which queue to choose { #which-queue }

The demo ran only arq. The others are not installed or run in this book; the table relies on their documentation.

| | arq | Celery | RQ | Dramatiq |
|---|---|---|---|---|
| tasks | `async def` | ordinary functions | ordinary functions | ordinary functions |
| broker | Redis | RabbitMQ, Redis, SQS… | Redis | RabbitMQ, Redis |
| retries | `Retry` from code; tasks cut off by a worker stopping are run again | `autoretry_for`, `self.retry()` | `Retry(max=...)` when queuing | by default, with a growing pause |
| acknowledgment | after execution | **before execution by default**; `acks_late=True` means after | — | after execution |
| schedule (cron) | built-in `cron` | `celery beat` (a separate process) | built-in scheduler | `periodiq` / APScheduler |
| monitoring | minimal | Flower | `rq-dashboard` | `dramatiq-dashboard` |
| when to choose | an async FastAPI application that already has Redis | large systems, complex scenarios (chains, groups), RabbitMQ | simple synchronous tasks, minimal setup | reliable retries out of the box, simpler than Celery |

How to choose:

1. **The task is short, losing it is not critical, the external effect is idempotent**: `BackgroundTasks`. Examples: a notification email, an audit record, warming up a cache.
2. **The task is long or must not be lost, you need retries, a schedule or separate workers**: a queue. For async FastAPI code with Redis, arq is a natural choice. Celery is for when you need its features or it is already in the system.
3. **Every task in a queue is at-least-once**, so design it to be idempotent from day one.

??? question "Think: which of these is `BackgroundTasks` and which a queue: a record in the audit log after an admin logs in; a daily digest sent to thousands of subscribers; analyzing 500 news items with a paid LLM?"
    The audit is `BackgroundTasks`: it is short, and losing one record when the server crashes is unpleasant but not a disaster. The mailing to thousands is a queue: it takes long, you need retries for those whom Telegram refused, and it must not be sent twice. Analyzing 500 news items is a queue if it lasts longer than the graceful shutdown window or has to be scaled separately. Otherwise `BackgroundTasks` with a commit after every news item, so that a failure does not undo what has been done (that is how News Hub does it).

## Task status { #status }

Whatever the tool, the API answers the same way: `202 Accepted` with the task id (preferably also `Location` pointing to the status resource), and the client polls `GET /jobs/{id}`.

| State | What it means |
|---|---|
| `queued` | accepted, not started yet |
| `running` | in progress; `started_at`, progress if there is any |
| `done` | ready; the result or a link to it |
| `failed` | an error; the text **without** secrets and internal details |

The status lives for a limited time (TTL). If a task can get stuck, store the time of the last update, so that a `running` task without updates for an hour can be declared stuck. Alternatives to polling are a webhook to the client's address or a notification through WebSocket/SSE ([What Kinds of API There Are](../01_http_and_rest/api_styles.md#webhook)).

## In News Hub { #news-hub }

!!! tip "Interactive diagram"
    [Background collection: 202, task status in Redis, done / failed](../interactive/background_jobs_flow.html){ target=_blank }

News Hub uses `BackgroundTasks`: `POST /api/scrape/jobs` → `202` + `job_id`, the status is a `job:<id>` hash in Redis with a TTL of one day ([`jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/jobs.py)). The task in step 4:

```python title="steps/04_middleware_redis/news_hub/jobs.py (excerpt)"
async def run_scrape_job(job_id: str, collect: Callable[[], Awaitable[ScrapeOutcome]], redis: Redis,
                         session_factory: async_sessionmaker[AsyncSession]) -> None:
    jobs = JobStore(redis)
    await jobs.update(job_id, status="running")
    try:
        outcome = await collect()
        valid, _ = validate_news(outcome.news)
        async with session_factory() as session:          # its own session: the request session is already closed
            saved = await NewsRepository(session).add_many(valid)
            await session.commit()
        await NewsCache(redis).invalidate()                # after COMMIT
        await jobs.update(job_id, status="done", news_found=len(outcome.news), news_saved=saved,
                          finished_at=_now())
    except Exception as error:                             # nobody awaits the task, so we record the error in the status
        logger.exception("scrape job %s failed", job_id)
        await jobs.update(job_id, status="failed", error=f"{type(error).__name__}: {error}", finished_at=_now())
```

What from this page is applied there:

| Principle | In News Hub |
|---|---|
| the task takes no request resources | its own database session through `session_factory()`, its own COMMIT ([step 4](../tutorials/04_middleware_redis/background_jobs.md#run-job)); the Redis client as an argument, the same one as in `app.state` |
| an exception is not lost | `except Exception` → status `failed` with the error text |
| partial work is not lost | the LLM analysis commits every news item separately: a failure on the 30th does not undo 29 ([step 7](../tutorials/07_llm_api/endpoints_and_tests.md#job)) |
| a side effect failure ≠ a task failure | sending notifications after collection is in `try/except`: the news is already in the database ([step 9](../tutorials/09_telegram_bot/subscriptions_notify.md)) |
| idempotency | from step 9 the collection inserts only new news (`insert_new`), and notifications go only for what was just inserted; a repeated collection duplicates neither news nor notifications |
| schedule | in step 8 an external scheduler starts the collection through a signed webhook, and a repeat of the same request is rejected with `SET NX` ([step 8](../tutorials/08_security/webhooks.md#change)). From step 9 there is also its own schedule loop: `lifespan` starts it with `asyncio.create_task`, and the slot `SET collector:slot NX EX <interval>` in Redis lets one collection through per interval, however many API processes there are ([`collector.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/collector.py), `SCRAPE_INTERVAL_MINUTES`; step by step: [collecting news on a schedule](../tutorials/09_telegram_bot/scheduled_collector.md)) |
| restart | the task is cut off, the status stays `running` until the TTL: a deliberate compromise |

The schedule loop from step 9 is one more reason to keep Redis in `app.state`. `lifespan` itself starts it, outside any request, so there is no `Depends` there at all: the collector gets `app.state.redis` directly when it is created.

For an aggregator this is enough: the collection can be repeated at any time, and it is idempotent. A queue with a separate worker would be needed if tasks lasted longer than `stop_grace_period`, could not be repeated by hand, or the LLM analysis had to be scaled separately from the API.

## Common mistakes { #mistakes }

| Mistake | Consequence | How to do it right |
|---|---|---|
| passing the request's database session into a task | with `scope="function"` the session is already closed; with `"request"` the task is tied to someone else's transaction | its own session and its own COMMIT ([step 4](../tutorials/04_middleware_redis/background_jobs.md#run-job)) |
| an exception in a task without `try/except` | the client sees `queued`/`running` forever; the following tasks do not start | catch it and write `failed` |
| `time.sleep` / a synchronous client in an `async def` task | stops the whole server | `def` (thread pool) or `await` |
| heavy computation in `BackgroundTasks` | occupies the server process | a separate process or a worker |
| a minute-long task in `BackgroundTasks` under Docker | cut off at every update | a queue, or a `stop_grace_period` longer than the task |
| `BLPOP` as a "reliable" queue | the task vanishes with the worker | `LMOVE` + `processing`, or a ready queue |
| endless retries without a pause | they finish off someone else's server, the queue clogs up | a limit on attempts, a growing pause, a dead queue |
| a non-idempotent task in a queue | duplicates on retry | an "already done" key, unique constraints |
| Celery with default settings for tasks that must not be lost | acknowledgment before execution: a task cut off by a worker crash is not retried | `acks_late=True` + `task_reject_on_worker_lost=True` + idempotency |
| a task queue in Redis with `allkeys-lru` | Redis throws tasks away under load | `noeviction` for the queue's Redis ([Memory and disk](redis_basics.md#memory)) |

## Debugging { #debugging }

- **"The task did not run":** look for `Exception in ASGI application` in the uvicorn log. That is what an exception in `BackgroundTasks` that the task did not catch looks like.
- **"The status is stuck at `running`":** was the server restarted? (`docker compose ps`, `docker inspect`: `RestartCount`, `OOMKilled`).
- **A queue on Redis:** `LLEN`, `LRANGE … 0 10` for lists; for arq the keys `arq:queue` (a sorted set), `arq:job:<id>`, `arq:in-progress:<id>`, `arq:result:<id>`.
- **Retries:** the worker log must show the attempt number (`job_try`) and the reason. Without that you cannot tell a temporary failure from a bug in the code.
- **Reproduce a crash:** `kill -9` the worker in the middle of a task, as section 4 of `arq_demo.py` does. It is the only way to be sure that a task really survives a crash.

## Security { #security }

- **Task data is user input.** The worker validates it just as an endpoint does, because the API is not the only one that can write into the broker.
- **Serialization:** `pickle` in a broker means code execution for anyone who can write into Redis. arq uses `pickle` by default, Celery uses JSON. The queue's Redis must not be reachable from outside ([Redis security](redis_basics.md#security)).
- **The error text in the status** is seen by the client. No tracebacks, no addresses of internal services, no secrets: details go to the log, the client gets a short reason.
- **A limit on queuing tasks**: every task is work for a worker. Without a [rate limit](rate_limiting.md) and a cap on the queue length, one client fills it up for hours.
- **A task id** must be unpredictable (`uuid4`) if the status shows other people's data. By going through sequential ids one can view other people's tasks.

## Questions { #questions }

1. When do `BackgroundTasks` tasks run, before the response or after it? In parallel or one by one?
2. What happens to the second task if the first one raised an exception? What does the client see?
3. Why does `time.sleep` in an `async def` background task slow other requests down, but not in `def`?
4. Why does the News Hub background task open its own database session instead of taking the request session?
5. What happens to a background task on `docker stop` if it lasts 5 seconds? And 30?
6. How is `LMOVE` into a `processing` list better than `BLPOP`?
7. Why can a task in a queue run twice, and what to do about it?
8. Which exceptions does arq retry automatically?
9. When would News Hub be worth moving from `BackgroundTasks` to a queue?

??? success "Answers"

    1. After the response is sent, in the same ASGI call, one by one in the order of `add_task`.
    2. The second will not start. The client already got `202` and learns nothing; the exception will be only in the server log.
    3. An `async def` runs in the event loop, and `time.sleep` stops it. FastAPI runs `def` in a thread pool, so the event loop is free.
    4. `SessionDep` has `scope="function"`: the session is closed right after the endpoint, before the response, so the task would get a closed session. Besides, the task has its own transaction and its own COMMIT.
    5. 5 seconds: on `SIGTERM` uvicorn waits for it, within the 10 seconds before `SIGKILL`. 30 seconds: Docker kills the process after 10 seconds, and the task is lost.
    6. The task stays in Redis until the worker confirms success, and if the worker dies, it can be returned to the queue. `BLPOP` deletes the task at the moment it is taken.
    7. The worker may have done the work and died before acknowledging, or the task was queued twice. The task is made idempotent: an "already done" key, unique constraints, `_job_id`.
    8. Only `Retry`, raised by the task. Tasks cut off by a worker stopping or crashing are run again. An ordinary exception makes the task `failed` at once.
    9. When tasks last longer than the graceful shutdown window, cannot simply be repeated by hand, need automatic retries or a schedule, or the analysis has to be scaled separately from the API.

## Reference { #reference }

| Task | How |
|---|---|
| answer at once, work afterwards | `background: BackgroundTasks` + `background.add_task(f, *args)`, status `202` |
| blocking code in a task | `def`, not `async def` |
| a database in a task | its own session from the factory and its own COMMIT; application resources as arguments |
| task status | `202` + `job_id`; a hash in Redis with a TTL; `queued` → `running` → `done`/`failed` |
| the task must not be lost | a queue: `LMOVE ready → processing`, `LREM` after success; or arq |
| temporary failures | a limited number of retries with a growing pause; a dead queue |
| a repeat must not duplicate | idempotency: `SET … NX EX`, unique constraints, `_job_id` |

## What's next { #next }

[Part VI. Middleware, Cache and Background Tasks](README.md) is the part overview. For practice see [step 4](../tutorials/04_middleware_redis/index.md), and for tests of concurrent requests to the limit and of background collection see [step 5](../tutorials/05_api_testing/index.md). The next part is [Part VII. Testing an API](../07_testing/README.md): everything that happens "sometimes" in this part (a race for the limit, a task that failed in the background) you must be able to reproduce and check every time.

**Sources:** FastAPI — [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/), [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/); [Starlette — Background Tasks](https://starlette.dev/background/); [Uvicorn — Settings](https://uvicorn.dev/settings/) (`--timeout-graceful-shutdown`); [Docker — docker container stop](https://docs.docker.com/reference/cli/docker/container/stop/); Redis — [LMOVE: reliable queue pattern](https://redis.io/docs/latest/commands/lmove/); [arq](https://arq-docs.helpmanual.io/); [Celery — Tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html); [RQ](https://python-rq.org/docs/); [Dramatiq](https://dramatiq.io/); MDN — [202 Accepted](https://developer.mozilla.org/en-US/docs/Web/HTTP/Status/202); IETF — [The Idempotency-Key HTTP Header Field](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/) (a draft).
