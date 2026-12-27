---
title: "FastAPI Async vs Sync Performance: Measured on Real Code"
description: "FastAPI async vs sync performance measured: how long 10, 20 and 500 parallel requests take, why time.sleep in async def stops the server, what to do."
---

# FastAPI Async vs Sync Performance: Measured on Real Code

**In short.** Ten requests that wait 2 seconds each finish in about 2 seconds if `async def` uses `await`, and in 20 if it contains a blocking call such as `time.sleep`. Put such code in an ordinary `def`: FastAPI runs it in a separate thread, and the other requests do not wait.

> Step 1 · section 6 of 7. Code: [`examples/fastapi_demo`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_demo).
> Theory: [Part IV. Async and Concurrency](../../04_async/README.md).

> **What you will take away from this section.** You will understand how `async def` differs from `def` in an endpoint: who runs the function and what happens to the rest of the server while it works. You will see by measurements how one blocking call stops the **whole** server. And you will learn to check your own measurements, so as not to measure the client instead of the server by accident.

## The task { #task }

All endpoints of the aggregator are `async def`, and the scraper is on `aiohttp` rather than the familiar `requests`. A colleague asks: "Why so complicated? Everyone knows `requests`, let's use that".

Why is it so? What happens if you call something blocking in `async def`? This is not a topic for argument but a question that can be answered by measurements. That is what we will do.

??? question "Think: an endpoint waits 2 seconds for a response from rbc.ua. While it is waiting, another request comes to the server, `/health`. When will that one get its response: at once or after 2 seconds?"
    It depends on **how** the endpoint waits. If through `await` of an asynchronous library, at once. If through a blocking call (`requests.get`, `time.sleep`) inside `async def`, only after 2 seconds, when the endpoint finishes. Below you will see this and measure it.

## Idea: one cook and a timer { #idea }

Let us return to the restaurant from the [step introduction](index.md#idea). Imagine there is **one** cook in the kitchen, and a very fast one. The order: boil an egg, 2 minutes.

- **A cook with a timer.** Puts the egg in the water, sets a timer and goes to the next order. In those 2 minutes they have started ten more dishes. The timer rings, and they take out the egg. This is `await asyncio.sleep(2)`: "wake me in 2 s, and meanwhile do something else".
- **A cook who watches the pot.** Stands over the egg for 2 minutes without moving. All other orders wait. Ten eggs take twenty minutes. This is `time.sleep(2)` in `async def`: the function holds the cook, and the cook serves nobody else.
- **A cook with helpers.** 40 helpers sit next to the kitchen. The cook gives boring waiting tasks to them: "stand over the pot". The cook is free. This is an ordinary `def` endpoint: FastAPI gives it to the thread pool.

The cook is the **event loop**: one program in one thread that runs all `async` tasks in turn. It works fast only when the tasks themselves say "I am waiting, do something else". That is exactly what `await` does.

## Two ways to run an endpoint { #two-ways }

Now precisely. FastAPI accepts both `async def` and an ordinary `def`. The difference is in **who** runs the function:

| Endpoint | Who runs it | What is allowed inside |
|---|---|---|
| `async def` | the **event loop**, one thread for all requests | only `await` of something asynchronous; while a coroutine waits, the loop serves other requests |
| `def` | the **thread pool** (40 by default) | blocking code: it occupies its own thread, not the event loop |

A few terms from the table:

- A **coroutine** is what a call of an `async def` function returns: a task the event loop can suspend at `await` and continue later.
- A **blocking call** is a function that does not give control back until it finishes: `time.sleep`, `requests.get`, a query through a synchronous database driver. It cannot say "I am waiting, do something else".
- A **thread pool** is a set of threads created in advance, to which FastAPI gives `def` endpoints. Blocking code occupies one thread, and the event loop stays free.

The dangerous combination is `async def` + a blocking call (`time.sleep`, `requests.get`, a synchronous database driver). The function occupies the event loop, and the **whole server** waits.

??? question "Think: three simultaneous requests to an `async def` endpoint with `time.sleep(2)`. When will each one finish? And when will `/health` answer if it is asked half a second later?"
    Predict, then look at the diagram and at the real measurement under it.

Step by step: three simultaneous requests to an endpoint that "waits 2 seconds", in two variants:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B0 ["sync-broken, t = 0 s: time.sleep(2) in async def"]
        direction LR
        b0a["request 1<br>sleeps, holds the loop"] ~~~ b0b["request 2<br>waits in the queue"] ~~~ b0c["request 3<br>waits in the queue"] ~~~ b0h["/health<br>does not answer"]
    end
    subgraph B2 ["t = 2 s: the loop was free for a moment"]
        direction LR
        b2a["request 1<br>done in 2 s"] ~~~ b2b["request 2<br>sleeps, holds the loop"] ~~~ b2c["request 3<br>waits"]
    end
    subgraph B4 ["t = 4 s"]
        direction LR
        b4b["request 2<br>done in 4 s"] ~~~ b4c["request 3<br>sleeps, holds the loop"]
    end
    subgraph B6 ["t = 6 s: 6 s in total = 3 × 2 s"]
        direction LR
        b6c["request 3<br>done in 6 s"]
    end
    B0 --> B2 --> B4 --> B6

    subgraph A0 ["async-correct, t = 0 s: await asyncio.sleep(2)"]
        direction LR
        a0a["request 1<br>await, the loop is free"] ~~~ a0b["request 2<br>await, the loop is free"] ~~~ a0c["request 3<br>await, the loop is free"] ~~~ a0h["/health<br>answers at once"]
    end
    subgraph A2 ["t = 2 s: 2 s in total"]
        direction LR
        a2a["request 1<br>done in 2 s"] ~~~ a2b["request 2<br>done in 2 s"] ~~~ a2c["request 3<br>done in 2 s"]
    end
    A0 --> A2
    B6 ~~~ A0

    class b0a,b2b,b4c warning
    class b0b,b0c,b2c step
    class b0h error
    class b2a success
    class b4b,b6c error
    class a0a,a0b,a0c step
    class a0h,a2a,a2b,a2c success
```

Here is a real measurement of this diagram. A small script (it is not in the repository, we wrote it for this page) sends three simultaneous requests to each endpoint of the demo application from the next section, and asks `/health` 0.5 s later:

```python
import asyncio, time, httpx
async def main():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:8001", timeout=60) as c:
        for path in ("/sync-broken", "/sync-safe", "/async-correct"):
            t0 = time.perf_counter()
            async def one():
                await c.get(path); return round(time.perf_counter() - t0, 2)
            async def health():
                await asyncio.sleep(0.5); t = time.perf_counter(); await c.get("/health"); return round(time.perf_counter() - t, 2)
            res = await asyncio.gather(one(), one(), one(), health())
            print(f"{path:15} запити готові на: {res[:3]} с | /health під час них: {res[3]} с")
asyncio.run(main())
```

```text
/sync-broken    запити готові на: [2.02, 4.02, 6.02] с | /health під час них: 5.51 с
/sync-safe      запити готові на: [2.02, 2.02, 2.02] с | /health під час них: 0.0 с
/async-correct  запити готові на: [2.01, 2.01, 2.01] с | /health під час них: 0.0 с
```

The output lines read "requests ready at: … s | /health during them: … s". Exactly as in the diagram. In `/sync-broken` the requests finish at seconds 2, 4 and 6, one at a time. And `/health`, asked at 0.5 s, waited 5.51 s: it stood in the queue behind all three "sleepers". A server with one sleeping endpoint answered **nobody**.

## Experiment: `fastapi_demo` { #demo }

Three endpoints are only the beginning. [`examples/fastapi_demo`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_demo) is a separate small application: six endpoints that do the same thing (wait or compute), but differently:

| Endpoint | How it is written | What happens to the server |
|---|---|---|
| `/sync-broken` | `async def` + `time.sleep(2)` | the event loop stands still, requests go one by one |
| `/sync-safe` | `def` + `time.sleep(2)` | FastAPI runs it in the thread pool |
| `/async-correct` | `async def` + `await asyncio.sleep(2)` | all requests wait at the same time |
| `/cpu-broken` | `async def` + a computation loop | the event loop stands still for the time of the computation |
| `/cpu-fixed` | `run_in_executor(ProcessPoolExecutor)` | the computation is in another process |
| `/db-sync-broken/{id}`, `/db-async-correct/{id}` | a "synchronous database driver" (1.5 s) without / with `run_in_executor` | the same with a database as the example |

Two new cases need explanation:

- A **CPU task** is not waiting but real work of the processor: a big computation loop. There is nothing to `await` here, so it holds the event loop for the whole computation. A separate **process** (`ProcessPoolExecutor`) saves the day: it computes on another core, and the event loop only waits for the result through `await`.
- **`run_in_executor`** is a way to call a blocking function from `async def` without blocking the loop: "run this in a pool of threads (or processes), and I will wait through `await`". This is how old synchronous libraries that cannot be replaced are handled.

```python title="examples/fastapi_demo/app/main.py (fragments)"
@app.get("/sync-broken")
async def sync_broken(request: Request):
    time.sleep(2)                     # occupies the event loop for 2 s


@app.get("/sync-safe")
def sync_safe(request: Request):
    time.sleep(2)                     # occupies one thread of the pool, the loop is free


@app.get("/async-correct")
async def async_correct(request: Request):
    await asyncio.sleep(2)            # hands control to the loop for 2 s


@app.get("/db-async-correct/{user_id}")
async def db_async_correct(user_id: int):
    loop = asyncio.get_event_loop()
    user = await loop.run_in_executor(None, _sync_db_query, user_id)   # the blocking call goes to a thread
```

The difference between `/sync-broken` and `/sync-safe` is **one word**, `async`. The code inside is the same. That is why this mistake is so common: it is not visible until load comes to the server.

Running it from the folder `examples/fastapi_demo`:

```bash
pip install -r app/requirements.txt aiohttp   # aiohttp — клієнт load_test.py
uvicorn app.main:app --port 8001
python load_test.py                           # в іншому терміналі: 5 тестів, Enter між ними
```

## Result { #results }

Before looking at the table, predict a few numbers.

??? question "Think: 10 simultaneous requests to `/sync-broken`. And 20? How long will 500 requests to `/async-correct` take?"
    `/sync-broken`: 10 × 2 = 20 s and 20 × 2 = 40 s, the requests go one by one. `/async-correct`: about 2 s for any number, because all wait at the same time. 500 requests take a little over 2 s: accepting and answering each request also takes time.

Measurements on the author's machine (4 cores, one uvicorn process). On another machine the numbers will be a little different, the ratios the same:

| Endpoint | How it is written | Simultaneous requests | Total time |
|---|---|---:|---:|
| `/sync-broken` | `async def` + `time.sleep(2)` | 10 | 20.57 s |
| `/sync-broken` | the same | 20 | 40.03 s |
| `/sync-safe` | `def` + `time.sleep(2)` | 20 | 2.03 s |
| `/async-correct` | `async def` + `await asyncio.sleep(2)` | 20 | 2.01 s |
| `/async-correct` | the same | 500 | 2.21 s |
| `/db-sync-broken/1` | `async def` + a synchronous "database driver" (1.5 s) | 8 | 12.01 s |
| `/db-async-correct/1` | the same through `run_in_executor` | 8 | 1.51 s |

A repeated measurement for the book (2026-11-11, WSL2, the client is aiohttp without a connection limit):

| Endpoint | Requests | Time | Expected |
|---|---:|---:|---|
| `/sync-broken` | 5 | 10.01 s | 5 × 2 s |
| `/sync-safe` | 20 | 2.04 s | ≈ 2 s |
| `/async-correct` | 20 | 2.01 s | ≈ 2 s |
| `/async-correct` | 500 | 2.13 s | ≈ 2 s |
| `/db-sync-broken/1` | 4 | 6.01 s | 4 × 1.5 s |
| `/db-async-correct/1` | 8 | 1.52 s | ≈ 1.5 s |

While 10 requests to `/sync-broken` were going on, the test asked `/health` every second, and six times in a row got no response within 2 s. The server answered **nobody**.

??? question "Think: `/sync-safe` with 20 requests takes 2 s. The pool has 40 threads. What happens with 80 simultaneous requests?"
    About 4 s. The first 40 requests occupy all 40 threads and finish in 2 s. The other 40 wait for a free thread and finish 2 s later. A real measurement (2026-12-09, the same aiohttp client without a connection limit):

    ```text
    40 2.02
    80 4.06
    ```

    So `def` is not free parallelism. It is limited by the size of the pool. `async def` with `await` has no such ceiling: 500 requests take the same ~2 s.

!!! warning "Measure the measuring tool first"
    The client of a load test is part of the experiment too. `httpx.AsyncClient` with hundreds of simultaneous connections becomes a bottleneck itself: 500 requests to an instant `/health` through httpx take 5.66 s, through aiohttp 0.22 s. And the client's timeout must be longer than the test (20 × 2 = 40 s). Otherwise the client breaks off requests, the server still executes them and slows down the next measurement. That is why `load_test.py` is written on aiohttp without a connection limit, with a timeout of 60 s.

    Rule: when a measurement surprises you, check what you are measuring. The client, the network and the timeouts are part of the experiment too.

??? question "Think: you measure 500 requests and see 5.66 s instead of the expected ~2. Is the server slow?"
    Not necessarily. First measure the **fastest** possible endpoint (`/health`) with the same client. If even it gives 5.66 s, the client is the slow one, not the server. That is how it turned out that httpx with hundreds of connections is slower than aiohttp (5.66 s against 0.22 s on the same 500 requests to `/health`). So the three requests in the script above may be sent through httpx, but 500 may not.

## What this means for the aggregator { #news-hub }

Let us return to the colleague's question: why not `requests`?

| In `news_hub` | Why |
|---|---|
| `scraper.py` is `aiohttp` with `await` | pages are awaited at the same time, the event loop is free; 7 pages take 0.4 s instead of 1.6 s ([section 4](scrape_endpoint.md#live)) |
| `async def` endpoints without blocking calls | `NewsStore` is a dictionary in memory, access is instant |
| step 3: the drivers `asyncpg` and `aiosqlite` | the database must be awaited through `await` too, otherwise it is `/db-sync-broken` |

??? question "Think: if `scrape` were `async def` and downloaded pages with `requests.get`, what would happen to other clients during the collection?"
    They would wait. This is `/sync-broken`: while `requests.get` waits for rbc.ua, the event loop is busy, and even `/health` does not answer. And the pages would be downloaded one after another, as in `sequential` mode. So `requests` in `async def` loses twice: the server freezes, and the collection is slower.

For CPU tasks (`/cpu-broken` → `/cpu-fixed` through `ProcessPoolExecutor`) and the database connection pool, see [Part IV. Async](../../04_async/README.md).

## The rule { #rule }

!!! tip "Rule"
    In `async def`, only `await` of asynchronous libraries. Blocking code (`requests`, `time.sleep`, a synchronous driver, heavy computations) goes into a `def` endpoint, `run_in_executor` or a separate process. In doubt, measure: 10 simultaneous requests show at once whether the server works in parallel.

## Summary { #summary }

1. **`async def` is run by the event loop, one for the whole server.** While a coroutine waits through `await`, it serves others.
2. **A blocking call in `async def` stops the whole server:** requests go one by one, even `/health` does not answer.
3. **A `def` endpoint runs in the thread pool (40):** blocking code there is safe, but parallelism is limited by the pool size.
4. **CPU tasks need a separate process;** old synchronous libraries need `run_in_executor`.
5. **Check the measuring tool:** the client and the timeouts are part of the experiment.

## Check yourself { #self-check }

1. `async def` + `time.sleep(2)`, 20 simultaneous requests. How long will the last one wait, and why? And with `def`?
2. A colleague replaced `async def` with `def` in an endpoint with `requests.get` and says: "now we can have even 1000 simultaneous requests". What will you answer?
3. An `async def` endpoint computes a big loop without a single `await`. Will `await asyncio.sleep(0)` at the end of the function help?
4. Why was aiohttp chosen for the test with 500 requests, and not httpx?

??? success "Answers"

    1. ~40 s: `time.sleep` occupies the event loop, requests run one after another (measured: 40.03 s). With `def`, ~2 s: FastAPI runs the functions in the thread pool (measured: 2.03 s).
    2. The pool has 40 threads. 1000 requests go in batches of 40: 80 requests to `/sync-safe` already took 4.06 s. For mass waiting `async def` with an asynchronous client is better.
    3. No. The event loop is busy for the whole computation anyway, and `await` at the end only gives up control when the work is already done. A separate process is needed (`/cpu-fixed`).
    4. httpx with hundreds of simultaneous connections becomes a bottleneck itself: 500 requests to `/health` take 5.66 s against 0.22 s through aiohttp.

**Next:** [Why Not dict: 5 Problems](pains.md). The service is ready: it accepts requests, describes itself, does not hang. Before checking the step, let us look at what it **lets through**, and why FastAPI will not help here.

**Official documentation:** [Concurrency and async / await](https://fastapi.tiangolo.com/async/): when `def` and when `async def`; [asyncio](https://docs.python.org/3/library/asyncio-task.html): coroutines and tasks.
