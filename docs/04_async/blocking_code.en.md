---
title: "FastAPI Blocking Code: Why One Call Freezes the Server"
description: "Why one endpoint can freeze a whole FastAPI server: requests, time.sleep and bcrypt inside async def, what to replace them with and how to find the call."
---

# FastAPI Blocking Code: Why One Call Freezes the Server

**In short.** FastAPI freezes when `async def` contains a call without `await` that waits or computes for a long time: `requests.get`, `time.sleep`, a synchronous database driver. It holds the event loop, and every request stands still. Replace it with an async one, move it to a thread with `run_in_threadpool`, or declare the endpoint as `def`.

> **What you will take away from this chapter.** You will see how one call without `await` in an `async def` stops the **whole** server, not only its own endpoint, and why under load this snowballs into a crash. First in pure `asyncio`, without FastAPI: three "requests" and a "pulse" that shows whether the event loop is free. Then on a real uvicorn: a network call through `requests`, computation on the processor and a `bcrypt` password check, each with the right replacement. Finally, how to find the blocking that is left: asyncio debug mode, an event loop lag monitor and load with a `/health` probe. Code: [`blocking_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_plain_demo.py) (pure asyncio), [`blocking_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_app.py) and [`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_demo.py) (FastAPI under uvicorn). Versions: Python 3.12, FastAPI 0.168.1, uvicorn 0.58, httpx 0.29, bcrypt 5.1; run on 2026-12-16.

## Story: "The server froze, and the endpoint has nothing to do with it" { #story }

Dmytro adds an endpoint to the News Hub demo server that fetches a page from a news source. He takes the code from an old script of his: it had `requests` in it, and it worked. He declares the endpoint as `async def`, "because FastAPI is asynchronous":

```python
@app.get("/requests")
async def with_requests(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()
```

One request in Swagger takes half a second, all is well. But in the evening Taras writes from the mobile client: "While somebody is refreshing the pages, even the feed does not open for me. And sometimes `/health` does not answer: Docker has already restarted the container twice."

Dmytro is surprised: "The feed and `/health` are other endpoints. They don't go to the network at all."

??? question "Think: from the chapter [async def or def](endpoint_types.md#where) you know where FastAPI runs `async def`. What happens to all the other requests while `requests.get` is waiting for the source to answer?"
    FastAPI runs `async def` right in the **event loop**, in the one and only thread of the process. `requests.get` is an ordinary function: it does not give up control through `await`, it just sits and waits for the network. While it waits, the loop's thread is busy, and the loop cannot switch to `/health` or to the feed. So **the whole process** is waiting.

    The difference with `await` is **who** waits. With `await`, the coroutine waits, and meanwhile the loop serves others. Without `await`, the loop itself waits.

## Idea: the waiter who went off to fry a cutlet { #idea }

In the chapter [async def or def](endpoint_types.md#problem) the restaurant had one waiter, the **event loop**, and a kitchen with 40 cooks, the **thread pool**. The waiter is fast because they never stand still: they take an order, pass it to the kitchen, go to the next table, and come back when the dish is ready. That "I will come back when it is ready" is `await`.

Now the waiter has gone to the kitchen to fry a cutlet themselves. For five minutes nobody in the dining room takes orders, brings bills or pours water. The cutlet will be just as tasty, but the whole room will stand still. A blocking call in an `async def` is the waiter at the stove.

Three rules follow from the analogy:

1. **You may wait, you may not stand still.** A long wait with `await` harms nobody. A short wait without `await` stops everyone.
2. **Blocking adds up.** If five guests ordered a cutlet, the waiter will fry five cutlets one after another, and the room will stand still five times as long.
3. **The cure is to give the work to someone else**: to an asynchronous library (it waits through `await`), to a cook from the thread pool, or to a separate kitchen, another process.

## First, plain Python { #plain-python }

Let's first check this without FastAPI and without a network, only `asyncio` from the standard library. Three "requests" are three coroutines, each "waits for the network" for 0.3 s. The first one waits the wrong way (`time.sleep`), the second the right way (`await asyncio.sleep`), the third sends the same blocking `time.sleep` to a separate thread (`asyncio.to_thread`):

```python title="blocking_plain_demo.py (fragment)"
async def handler_blocking() -> str:
    time.sleep(WAIT)                            # blocks: no await, the loop stands still
    return "ok"


async def handler_await() -> str:
    await asyncio.sleep(WAIT)                   # waits with await: the loop is free
    return "ok"


async def handler_thread() -> str:
    await asyncio.to_thread(time.sleep, WAIT)   # the same blocking call, but in a separate thread
    return "ok"
```

How do we find out whether the loop was free? We put a **pulse** next to them: a task that falls asleep every 0.05 s and records how much later it woke up. If the loop is free, it wakes up on time. If somebody is holding the loop, it is late by exactly as long as the loop was held:

```python title="blocking_plain_demo.py (fragment)"
async def pulse(stop: asyncio.Event, late: list[float], interval: float = 0.05) -> None:
    """Sleeps for interval and records how much later it woke up."""
    loop = asyncio.get_running_loop()
    while not stop.is_set():
        start = loop.time()
        await asyncio.sleep(interval)
        late.append(loop.time() - start - interval)
```

The pulse is the same `/health` from Taras's story, only inside the process: a tiny task that needs a free loop for a moment.

??? question "Think: three "requests" at once through `asyncio.gather`, 0.3 s each. How long will each variant take, and how late will the pulse be?"
    ```text
    --- 1. 3 одночасних «запити», кожен чекає 0.3 с; поруч — пульс кожні 0.05 с
       time.sleep у корутині                  усього 0.90 с | пульс запізнився до 0.85 с
       await asyncio.sleep                    усього 0.30 с | пульс запізнився до 0.00 с
       await asyncio.to_thread(time.sleep)    усього 0.30 с | пульс запізнився до 0.00 с
    ```

    The output reads: "3 simultaneous "requests", each waits 0.3 s; next to them, a pulse every 0.05 s". In each line `усього` is "total" and `пульс запізнився до` is "the pulse was late by up to"; `у корутині` means "in a coroutine".

    - `time.sleep` in a coroutine: `gather` sped up nothing, the three requests went **one after another** (0.9 s), and the pulse stood still almost all that time (0.85 s).
    - `await asyncio.sleep`: 0.3 s for all three, the pulse is on time.
    - `asyncio.to_thread`: the same blocking `time.sleep`, but in a thread. The loop is free, and the three threads wait together: 0.3 s.

One more thing: `asyncio` can notice by itself that it was being held. If you run the loop in **debug mode** (`asyncio.run(..., debug=True)`), it reports every step that held the loop longer than 0.1 s:

```text
--- 2. asyncio.run(..., debug=True): asyncio сам повідомляє про повільний крок
   WARNING asyncio: Executing <Task finished name='Task-22' coro=<handler_blocking() done, defined at blocking_plain_demo.py:28> result='ok' created at runners.py:100> took 0.302 seconds
```

(The header says "asyncio itself reports the slow step".)

??? question "Think: what hurts in the first variant? And why is this worse than just a "slow request"?"
    A slow request is a problem only for the one who sent it. Here **everyone** became slow: the two other "requests", which had to wait for their turn, and the pulse, which was doing nothing at all. One blocking call turned into a stop of the whole loop.

    And second: the code looks normal. `async def`, `gather`, everything is "asynchronous". You cannot see the mistake by eye or with a single request in Swagger. You see it only when there are several requests at the same time.

## The problem { #problem }

In a uvicorn process, **one event loop thread** serves all the `async def` endpoints. While a coroutine is waiting at `await`, the loop works on others. But a call **without** `await` (`requests.get`, `time.sleep`, a synchronous database driver, a computation loop, `bcrypt`) occupies this thread completely. For that time **all** the requests of the process stop: those already running, new ones, `/health`. It is not one endpoint that becomes slow, it is the whole server.

What to do about it depends on **what** the call is busy with:

- it is **waiting** (network, disk, database): replace it with an asynchronous library with `await`, or move it to a thread;
- it is **computing** in pure Python: move it to another process (a thread will not help because of the [GIL](concurrency_basics.md#gil));
- it is **computing in C code that releases the GIL** (`bcrypt`, `hashlib`, `zlib`): move it to a thread, which is cheaper than a process.

Next comes each of the three cases on a real FastAPI under uvicorn, with a measurement "before" and "after". And then: how to find blocking that you don't know about.

## Mental model { #mental-model }

Taras's story laid out in time: client A calls `/requests`, client B calls `/health`.

```mermaid
sequenceDiagram
    participant A as client A: /requests
    participant H as client B: /health
    participant L as event loop
    participant U as source (0.5 s)
    A->>L: request
    L->>U: requests.get — no await, the thread is busy
    H->>L: /health
    Note over L,H: /health sits in the queue: the loop has no time
    U-->>L: response after 0.5 s
    L-->>A: response
    L-->>H: /health — only now
    Note over L: with httpx: await client.get — the loop answers /health at once
```

In [step 1](../tutorials/01_fastapi_basics/async_measurements.md) the same effect is measured with `time.sleep`. Here it is measured with a real network call, with the processor and with `bcrypt`, with an event loop delay monitor.

## Experiment: the network { #network }

[`blocking_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_app.py) calls a local "source", [`upstream_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/upstream_app.py), which answers after 0.5 s. The endpoint from Dmytro's story and two replacements:

```python title="blocking_app.py (fragment)"
@app.get("/requests")
async def with_requests(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()   # blocks the loop


@app.get("/requests-def")
def with_requests_in_def(delay: float = 0.5) -> dict:
    return requests.get(f"{UPSTREAM}/page/1", params={"delay": delay}, timeout=10).json()   # a thread from the pool


@app.get("/httpx")
async def with_httpx(request: Request, delay: float = 0.5) -> dict:
    response = await request.app.state.http.get("/page/1", params={"delay": delay})        # await
    return response.json()
```

- `/requests`: as in the story, `async def` + blocking `requests`.
- `/requests-def`: **the same** code, only `def` instead of `async def`. FastAPI will run it in the thread pool ([async def or def](endpoint_types.md#where)).
- `/httpx`: the asynchronous client `httpx.AsyncClient` with `await`.

The `httpx` client is created **once** at startup in `lifespan` and closed at shutdown, just like the process pool and the lag monitor below:

```python title="blocking_app.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.http = httpx.AsyncClient(base_url=UPSTREAM, timeout=10)     # one client per process
    app.state.processes = ProcessPoolExecutor(max_workers=4)
    watcher = asyncio.create_task(watch_lag())
    yield
    watcher.cancel()
    app.state.processes.shutdown()
    await app.state.http.aclose()
```

??? note "Why `lifespan` and `app.state` here, and not a lifespan dependency, like the storage in step 1"
    In [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md#depends) only the endpoints need the storage, so a lifespan dependency creates it. Here `lifespan` also holds a **background task**, `watch_lag`: no endpoint asks for it, it has to start together with the process and stop together with it. In News Hub from step 4 on, resources shared with background tasks and middleware also live in `lifespan` and `app.state` ([step 4](../tutorials/04_middleware_redis/index.md)). For the blocking mechanism it makes no difference: the only thing that matters is that there is **one client per process**, not a new one for every request.

[`blocking_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/blocking_demo.py) sends five simultaneous requests to each endpoint and, alongside them, asks `/health` every 50 ms, as Taras does. "Loop lag" is the biggest delay of the background pulse task inside the server (more about it [below](#lag)).

??? question "Think: five simultaneous requests, the source answers in 0.5 s. How long will each variant take, and how long will `/health` wait?"
    ```text
    --- 1. мережа: 5 одночасних запитів до джерела, що відповідає за 0.5 с
       /requests     async def + requests.get            2.52 с | /health до 2.46 с | лаг циклу 2.47 с
       /requests-def def + requests.get (пул потоків)    0.52 с | /health до 0.00 с | лаг циклу 0.00 с
       /httpx        async def + await httpx             0.51 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    The header says "network: 5 simultaneous requests to a source that answers in 0.5 s". In the lines, `/health до` is "/health up to", `лаг циклу` is "loop lag", `пул потоків` is "thread pool".

    - `requests` in `async def`: five requests **one after another**, 2.5 s, and the event loop stood still for up to 2.47 s in a row. `/health` waited behind all five, and this is exactly what Taras saw.
    - The same `requests` in `def`: 0.52 s, each call blocks its own pool thread, not the loop.
    - `httpx.AsyncClient` with `await`: 0.51 s and zero loop delay, the right replacement.

How long exactly `/health` waited depends on the order in which the loop works through the queue between the blockings. In this run `/health` got in line behind all five: 2.46 s. In an earlier run of the same demo (2026-11-12) it slipped in between the blockings and waited "only" 0.45 s. The worst case is the sum of all the blockings, and that is the one to plan for.

## The cascade effect { #cascade }

Blocking **adds up**, it does not average out. If an endpoint holds the loop for `t` seconds and `n` such requests arrive at the same time, the last of them and **every other request** of the process wait up to `n × t`. In the experiment above: 5 × 0.5 = 2.5 s.

??? question "Think: what will the clients who got no answer in time do? And what will Docker do when `/health` does not answer?"
    The clients repeat the request, and the queue to the blocked loop grows. Docker (or a load balancer), after a few failed `/health` checks, considers the process dead and restarts it, together with all the requests that were already running. This is exactly what Taras saw twice.

Under load this turns into a spiral:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. blocking"]
        direction LR
        a1["5 requests × 0.5 s<br>without await"] --> a2["requests go<br>one by one: 2.5 s"]
    end
    subgraph S2 ["2. retries"]
        direction LR
        b1["clients got no answer in time"] --> b2["they repeat the request:<br>the queue grows"]
    end
    subgraph S3 ["3. /health is silent"]
        direction LR
        c1{"did the health check<br>answer in time?"} -- no --> c2["the process is 'dead'"]
    end
    subgraph S4 ["4. restart"]
        direction LR
        d1["Docker restarts<br>the container"] --> d2["all requests in progress<br>are cut off"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1 step
    class a2,b2 warning
    class c1 decision
    class c2,d1,d2 error
```

That is why one "innocent" `time.sleep(1)` in a rarely used endpoint is not a slow endpoint, it is a periodic stop of the whole server.

## Experiment: the processor { #cpu }

With the network it is simple: there are asynchronous libraries. But what if a call does not wait, but **computes**? `crunch` is 0.3 s of pure processor work in Python:

```python title="blocking_app.py (fragment)"
def crunch(n: int = 8_000_000) -> int:
    return sum(i * i for i in range(n))       # ≈ 0.3 s of pure CPU


@app.get("/cpu")
async def cpu_in_loop() -> dict:
    return {"result": crunch()}                                                          # blocks the loop


@app.get("/cpu-def")
def cpu_in_thread() -> dict:
    return {"result": crunch()}                                                          # a thread, but GIL


@app.get("/cpu-process")
async def cpu_in_process(request: Request) -> dict:
    loop = asyncio.get_running_loop()
    return {"result": await loop.run_in_executor(request.app.state.processes, crunch)}   # another process
```

The new tool here is **`loop.run_in_executor(pool, f)`**: "run `f` in this pool of workers and let me `await` the result". The pool is a `ProcessPoolExecutor` of four **processes**, created in `lifespan`. Each process has its own Python interpreter and its own GIL.

??? question "Think: `/cpu-def` runs in a pool thread, not in the loop. Will `/health` answer instantly, as with `/requests-def`?"
    ```text
    --- 2. процесор: 5 одночасних обчислень
       /cpu          async def + цикл обчислень          1.80 с | /health до 1.75 с | лаг циклу 1.75 с
       /cpu-def      def + цикл обчислень (GIL)          1.89 с | /health до 0.20 с | лаг циклу 0.17 с
       /cpu-process  run_in_executor(ProcessPool)        0.90 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    (The header says "processor: 5 simultaneous computations"; `цикл обчислень` is "computation loop".)

    No. With the network the thread was **waiting** and released the GIL, so nothing got in the loop's way. With computation the thread is **computing** and holds the GIL, and the event loop is a Python thread too: it needs the GIL to answer `/health`.

- `async def` with computation: the loop stands still for 1.75 s, as with `time.sleep`.
- `def`: the loop is alive but **not free**: the computing threads take the GIL away from the loop's thread, and `/health` waited up to 0.2 s. The computations themselves did not get faster (1.89 s): the GIL lets them through one at a time ([GIL](concurrency_basics.md#gil)).
- `ProcessPoolExecutor`: the loop is free, and the computations run in parallel on the four processes of the pool (0.9 s, two waves: 4 + 1).

The price of a process is in how the data gets there. Arguments and the result are passed between processes through `pickle`: the function has to be at module level (not a `lambda`), and large data gets copied. That is why the pool is created **once** in `lifespan`: starting a process means launching a new interpreter, tens or hundreds of milliseconds.

## Experiment: `bcrypt` { #bcrypt }

The third case is the sneakiest, because it happens in every API with passwords. Checking a password is deliberately slow processor work: 12 rounds of `bcrypt` are ≈ 0.2–0.3 s, so that guessing passwords is expensive. But `bcrypt` is not written in Python and **releases the GIL** while it computes:

```python title="blocking_app.py (fragment)"
@app.get("/login")
async def login_in_loop() -> dict:
    return {"ok": bcrypt.checkpw(b"wrong", PASSWORD_HASH)}                              # ≈ 0.25 s in the loop


@app.get("/login-thread")
async def login_in_thread() -> dict:
    return {"ok": await run_in_threadpool(bcrypt.checkpw, b"wrong", PASSWORD_HASH)}     # bcrypt releases the GIL
```

`run_in_threadpool` (from `fastapi.concurrency`) uses the same thread pool as `def` endpoints do ([async def or def](endpoint_types.md#where)).

??? question "Think: `bcrypt` is computation too. Will a thread help here, if it did not help with `crunch`?"
    ```text
    --- 3. bcrypt.checkpw (12 раундів): 5 одночасних входів
       /login        async def + bcrypt.checkpw          1.12 с | /health до 1.06 с | лаг циклу 1.07 с
       /login-thread await run_in_threadpool(checkpw)    0.25 с | /health до 0.00 с | лаг циклу 0.00 с
    ```

    (The header says "`bcrypt.checkpw` (12 rounds): 5 simultaneous logins".)

    It will, and how: 0.25 s for all five logins instead of 1.12 s, and zero loop delay. `bcrypt` computes in C code and releases the GIL for that time, so five threads compute **really in parallel** on five cores, and the event loop is free.

The same goes for `hashlib`, `zlib` and many operations in Pillow and NumPy: computation in C code that releases the GIL is moved to a **thread**, which is cheaper and needs no `pickle`. Computation in pure Python goes to a **process**.

## Table of replacements { #replacements }

The three experiments add up to one rule: **inside `async def`, only `await` of asynchronous libraries**. Everything else goes into a `def`, a thread or a process. What to replace with what:

| Blocking call in `async def` | Replacement | Verified here |
|---|---|---|
| `time.sleep(n)` | `await asyncio.sleep(n)` | [plain Python](#plain-python), [step 1](../tutorials/01_fastapi_basics/async_measurements.md#results) |
| `requests.get(url)`, `urllib.request` | `await client.get(url)`: `httpx.AsyncClient` or `aiohttp.ClientSession`, **one per application**, created at startup | [network](#network) |
| synchronous database driver (`psycopg2`, `sqlite3`, a synchronous SQLAlchemy session) | async driver: `asyncpg`, psycopg 3 in async mode, `aiosqlite`; SQLAlchemy `AsyncSession` ([Part V](../05_databases/README.md)) | [step 1: `/db-sync-broken`](../tutorials/01_fastapi_basics/async_measurements.md#results) |
| synchronous Redis client (`redis.Redis`) | `redis.asyncio.Redis` | — |
| an SDK without an async client | a `def` endpoint or `await run_in_threadpool(...)` | [network](#network) (`/requests-def`) |
| computation in pure Python (hundreds of ms and more) | `await loop.run_in_executor(process_pool, f, ...)` | [processor](#cpu) |
| `bcrypt`, `hashlib`, `zlib`, Pillow: C code that releases the GIL | `await run_in_threadpool(f, ...)` | [bcrypt](#bcrypt) |
| `subprocess.run(cmd)` | `await asyncio.create_subprocess_exec(...)` | — |
| reading a large file, `open(...).read()` | `await run_in_threadpool(...)` (the `aiofiles` library does the same, with threads) | — |
| `socket.gethostbyname` | `await loop.getaddrinfo(...)` (asyncio runs it in a thread itself) | — |

`run_in_threadpool` or `asyncio.to_thread`? In [plain Python](#plain-python) we had `asyncio.to_thread`, which is from the standard library. In a FastAPI application `run_in_threadpool` is better: it goes to the same pool with the limit of 40 as `def` endpoints, and all the synchronous work stays under one limiter ([async def or def: pool size](endpoint_types.md#thread-limit)).

## How to find blocking { #find }

The table of replacements helps when you **know** where the blocking call is. But the most dangerous ones are those you don't know about: a synchronous call inside an "asynchronous" library, a forgotten `time.sleep` in a rare branch, parsing of a large JSON. They are hunted with three tools, from development to production.

??? question "Think: there is a blocking call in one of a hundred endpoints. A single request in Swagger answers in 0.3 s, which is normal. How do you find out that it blocks the loop and is not just slow?"
    Look not at the request itself, but at **the others**: is something delayed that should answer instantly? This is how all three tools below work. asyncio debug mode measures how long each step held the loop; the lag monitor measures how late the pulse task was; a load test measures how long `/health` waited.

### asyncio debug mode { #debug-mode }

`PYTHONASYNCIODEBUG=1` (or `asyncio.run(main(), debug=True)`, as in [plain Python](#plain-python)) turns on the checks of the event loop. One of them is a warning about every step that held the loop longer than `loop.slow_callback_duration` (0.1 s by default). Under uvicorn you set the variable in the environment:

```bash
PYTHONASYNCIODEBUG=1 uvicorn blocking_app:app --port 8793
```

```text
--- 4. PYTHONASYNCIODEBUG=1: asyncio сам називає повільний крок
   Executing <Task finished name='Task-4' coro=<RequestResponseCycle.run_asgi() done, defined at httptools_impl.py:435> result=None took 0.506 seconds
   WARNING:  цикл подій запізнився на 0.46 с
```

(The header says "asyncio itself names the slow step", and the last line says "the event loop was late by 0.46 s".) The first line comes from asyncio, the second from the lag monitor below. The warning worked both with the standard loop and with `uvloop`. The limits:

- It names the **task**, not the line. In plain Python this was our coroutine `handler_blocking()`; under uvicorn it is `RequestResponseCycle.run_asgi`, the request task, the same for all endpoints. To find which endpoint it was, search the access log by time or use the [loop lag](#lag).
- Debug mode slows the loop down and adds checks to every call: it is for development and tests, not for production.
- A coroutine that somebody forgot to `await` is always flagged by Python (`RuntimeWarning: coroutine '...' was never awaited`); debug mode adds to the warning the place where it was created.

### Event loop lag { #lag }

In production debug mode is off. The simplest monitor there is the same pulse as in [plain Python](#plain-python): a background task falls asleep for a short interval and measures how much later it woke up. A delay means the loop was busy with something without `await` at that time:

```python title="blocking_app.py (fragment)"
async def watch_lag(interval: float = 0.05) -> None:
    """Sleeps for interval and measures how much later it woke up. A delay = the loop was busy."""
    loop = asyncio.get_running_loop()
    while True:
        start = loop.time()
        await asyncio.sleep(interval)
        late = loop.time() - start - interval
        lag["max"] = max(lag["max"], late)
        if late > 0.2:
            logger.warning("цикл подій запізнився на %.2f с", late)
```

The warning text means "the event loop was late by … s". The task is started in `lifespan` (`asyncio.create_task(watch_lag())`) and cancelled at shutdown. The "loop lag" column in all the tables above comes from it: the `/lag` endpoint returns the biggest delay since the previous call. A "maximum lag per minute" metric in your monitoring shows blocking earlier than user complaints do.

### Load with a `/health` probe { #probe }

A single request in Swagger will not show blocking. 5–10 simultaneous requests and a parallel `/health`, as in `blocking_demo.py`, will: if `/health` is waiting, something is holding the loop. This is a check "from the outside", without any changes to the server code, and it is a handy way to check a suspicious endpoint before a release.

## In News Hub { #news-hub }

Almost all of News Hub's code is `await` of asynchronous libraries (SQLAlchemy with `asyncpg`/`aiosqlite`, `redis.asyncio`, `aiohttp`, async LLM clients), and the synchronous code lives in `def` dependencies and in the threads of libraries (DNS in `aiohttp` is `ThreadedResolver`, and `PolicyResolver` in [`safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/safe_fetch.py) is built on it). Two places deserve a separate talk.

**The admin login is `bcrypt`, and it is already in the thread pool.** The endpoint `POST /api/admin/token` is `async def`, and `authenticate` calls `bcrypt.checkpw` with 12 rounds (`hash_password` in `security.py`). It is the same call as `/login` in the experiment. Called directly, it would hold the loop for ≈ 0.2–0.3 s on every login attempt, for **all** the requests of the process. Login limits protect against mass guessing ([step 8](../tutorials/08_security/admin_jwt.md#login-limit)), but not against simultaneous attempts from many addresses: the limit counts attempts, and every one of them stops the loop. That is why from step 8 on the call goes to the pool, like `/login-thread`:

```python title="steps/12_ci_cd/news_hub/api.py (fragment)"
    if not await run_in_threadpool(authenticate, settings, body.username, body.password):
        await guard.failed(body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильне ім'я або пароль")
```

The error message means "wrong username or password". A "before and after" measurement on the real News Hub is in [step 8: bcrypt in the thread pool](../tutorials/08_security/admin_jwt.md#threadpool): with five simultaneous logins, `/health` waited from 0.16 to 1.09 s before the change and 2–4 ms after it. The tests do not see this (`pytest` is green in both variants): it is a question of time, not of the result, so the rule is written down in the step's `CLAUDE.md`.

**HTML parsing happens in the loop.** In [`scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/scraper.py), after `await resp.text(...)`, `fetch_one` calls `parse_rbc_news(html)`: BeautifulSoup, pure processor work. For the seven rbc.ua pages these are short stretches, but it is still computation in the event loop. The measurements are in the section [HTML parsing → parsing is processor work](../01_http_and_rest/html_parsing.md#cpu): a real feed page is parsed in ≈ 10 ms, while a heavy synthetic one (9602 tags) held the loop for 173 ms; with `asyncio.to_thread` the loop delay dropped to 15 ms. If the [loop lag](#lag) grows during collection, move the parsing to `run_in_threadpool` or to a process.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `requests` in `async def` | requests go one by one, `/health` waits | `httpx.AsyncClient` / `aiohttp` |
| a new `httpx.AsyncClient()` for every request | a new connection (TCP + TLS) every time | one client per process, created at startup and closed at shutdown |
| a synchronous SQLAlchemy session in `async def` | every SQL query blocks the loop | `AsyncSession` and an async driver |
| computation in `def` "so as not to block" | the loop is alive, but the GIL slows down both it and the computation | `ProcessPoolExecutor`; for C libraries, a thread |
| `ProcessPoolExecutor()` inside an endpoint | a new process pool for every request: seconds to start | one pool in `lifespan` |
| `bcrypt.checkpw` in `async def` | ≈ 0.2–0.3 s stop of the whole process on every login attempt | `await run_in_threadpool(...)` |
| an "async library" with a synchronous call inside | blocking that you cannot see in the endpoint code | check with loop lag under load |
| asyncio debug mode in production | extra cost on every call | in production, a lag monitor and metrics |

## Debugging { #debugging }

1. **Reproduce it with load:** 5–10 simultaneous requests to the suspicious endpoint and a parallel `/health`.
2. **Look at the lag:** if it grows, something blocks in the loop; if it does not grow but the responses are slow, the waiting is outside the loop (thread pool, database connection pool, the source itself).
3. **Turn on `PYTHONASYNCIODEBUG=1` locally**: you will see how long each slow step takes.
4. **Find the line:** wrap the suspicious calls in `time.perf_counter()`, or move them to `run_in_threadpool` for a while: if the lag disappears, that call was the blocker.

## Security { #security }

- **A blocking endpoint is a ready-made DoS attack.** A few simultaneous requests to it are enough to stop the process from answering everyone. The most dangerous ones are those available without authentication and slow on purpose: login with `bcrypt`, report generation.
- **Rate limiting does not replace non-blocking code**: it counts attempts from one address, while every single one of them stops the loop.
- **A timeout on every external call**, even a blocking one: `requests.get(..., timeout=10)`. Without it one hung site holds a thread (or the whole loop) forever.

## Check yourself { #questions }

1. Why does `requests.get` in an `async def` slow down not only that endpoint?
2. Why did `/health` wait 2.46 s in one run and 0.45 s in another, with the same five requests?
3. Why did `/cpu-def` not stop the loop, but still slow down `/health`?
4. Why is `bcrypt` moved to a thread, and `crunch()` to a process?
5. What exactly does asyncio debug mode report, and what does it not report?
6. How do you notice blocking on a server where debug mode is off?

??? success "Answers"

    1. It occupies the only event loop thread of the process; while the call lasts, no other `async def` request is handled.
    2. It depends on the order in which the loop works through the queue between the blockings: `/health` could get through between them or wait behind all five. The worst case is the sum of the blockings.
    3. The computing thread holds the GIL, and the loop's thread gets it only between switches: the loop works, but with delays.
    4. `bcrypt` computes in C code and releases the GIL, so the threads work in parallel and cheaply. `crunch()` is pure Python, in threads it would run one at a time.
    5. That a task held the loop longer than `slow_callback_duration`, and for how long; it does not report the line of code, and under uvicorn not the endpoint either.
    6. With a loop lag monitor: a background task that measures how late its `asyncio.sleep` is. Or from the outside, with load and a parallel `/health`.

## What's next { #next }

[Parallel Requests: `gather`, `TaskGroup`, `Semaphore`, Timeouts](concurrency_patterns.md). We have learned not to block the loop. But Dmytro needs more: to fetch seven pages of a source **at the same time**, so that one failed or hung page does not spoil the rest.

**Sources:** Python — [Developing with asyncio](https://docs.python.org/3/library/asyncio-dev.html) (the "Debug Mode" and "Running Blocking Code" sections), [`loop.run_in_executor`](https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.run_in_executor), [`loop.slow_callback_duration`](https://docs.python.org/3/library/asyncio-eventloop.html#asyncio.loop.slow_callback_duration), [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread); FastAPI — [Concurrency and async / await](https://fastapi.tiangolo.com/async/); HTTPX — [Async Support](https://www.python-httpx.org/async/); [bcrypt on PyPI](https://pypi.org/project/bcrypt/).
