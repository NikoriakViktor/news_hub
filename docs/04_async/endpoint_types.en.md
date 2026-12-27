---
title: "FastAPI async def vs def: When to Use Which"
description: "FastAPI async def vs def: where each endpoint runs, the pool of 40 threads, run_in_threadpool, and measurements that show which one to choose."
---

# FastAPI async def vs def: When to Use Which

**In short.** Write `async def` if there are only async libraries with `await` inside. Write a plain `def` if the library is synchronous, such as `requests` or `sqlite3`: FastAPI runs that function in a separate thread by itself. If you are not sure, take `def`: it will not stop the whole server.

> **What you will take away from this chapter.** In FastAPI you can declare an endpoint both as `async def` and as an ordinary `def`, and both "work". You will see **where** exactly FastAPI runs each function: in the event loop or in the thread pool. Then you will measure how many simultaneous requests each variant can take, why an instant endpoint sometimes waits for seconds, and how to move a blocking call out of the event loop in two different ways. Code: [`examples/async_concurrency/endpoint_types_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_app.py) and [`endpoint_types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_demo.py); versions: FastAPI 0.168.1, Starlette 1.10, AnyIO 4.16, uvicorn 0.57; run on 2026-12-16.

## Story: `def` or `async def`? { #story }

Dmytro is reading the official FastAPI tutorial. In some examples the endpoints are `async def`, in others an ordinary `def`. He tries both:

```python
@app.get("/a")
async def a() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/b")
def b() -> dict[str, str]:
    return {"status": "ok"}
```

Both answer `200`. Taras checks from his phone and sees no difference.

??? question "Think: from the [previous chapter](asgi_vs_wsgi.md#interface) we know that an ASGI application is a coroutine that uvicorn runs in the event loop. FastAPI can simply `await` a coroutine. But what does it do with an ordinary `def` function?"
    If FastAPI simply called a `def` function in the event loop, any slow `def` endpoint would stop the whole server, like `time.sleep` in the [ASGI demo](asgi_vs_wsgi.md#concurrency).

    So FastAPI does something else: it runs a `def` function in a **separate thread from a pool**, while the event loop waits for its result with `await` and serves others. The difference between `def` and `async def` is **where** the code runs. You notice it only under load.

## The problem { #problem }

FastAPI accepts an endpoint both as `async def` and as an ordinary `def`, and both "work". The difference shows only under load: one variant serves hundreds of requests together, another forty, a third one at a time, and the whole server stands still with it. To choose on purpose, you need to know **where** FastAPI runs each function, what the limits are there, and how to move a blocking call out of the event loop.

In [step 1](../tutorials/01_fastapi_basics/async_measurements.md) this is measured on a demo application with `time.sleep`. Here you get the mechanism: threads, the pool, its size, dependencies and two different ways to "run in a thread".

A restaurant analogy. There is one waiter in the dining room, the **event loop**: they run quickly between the tables, but if they start frying a cutlet themselves, the room is left without them. In the kitchen there is the **thread pool**: 40 cooks. The waiter passes a `def` order to the kitchen and moves on. But there are exactly 40 cooks: the forty-first order will wait until somebody is free.

## Where each endpoint runs { #where }

[`endpoint_types_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_app.py) is the same "slow call" in six variants. Each endpoint waits `d` seconds and returns the name and number of the thread it ran in:

```python title="endpoint_types_app.py (fragment)"
def here() -> str:
    """The thread name and number: all threads of the anyio pool have the same name."""
    return f"{threading.current_thread().name} #{threading.get_ident() % 10_000}"


@app.get("/async-await")
async def async_await(d: float = 1.0) -> dict[str, str]:
    await asyncio.sleep(d)                      # 1. async def + await: the event loop is free
    return {"thread": here()}


@app.get("/async-blocking")
async def async_blocking(d: float = 1.0) -> dict[str, str]:
    time.sleep(d)                               # 2. async def + blocking call: the event loop stands still
    return {"thread": here()}


@app.get("/sync-def")
def sync_def(d: float = 1.0) -> dict[str, str]:
    time.sleep(d)                               # 3. def: FastAPI runs it in the thread pool
    return {"thread": here()}


@app.get("/async-threadpool")
async def async_threadpool(d: float = 1.0) -> dict[str, str]:
    thread = await run_in_threadpool(lambda: (time.sleep(d), here())[1])   # the same pool as for def
    return {"thread": thread}


@app.get("/async-to-thread")
async def async_to_thread(d: float = 1.0) -> dict[str, str]:
    thread = await asyncio.to_thread(lambda: (time.sleep(d), here())[1])   # ANOTHER pool: the event loop's executor
    return {"thread": thread}


def sync_dependency() -> str:
    return here()


@app.get("/dependency")
async def dependency(dep_thread: Annotated[str, Depends(sync_dependency)]) -> dict[str, str]:
    return {"thread": here(), "dependency_thread": dep_thread}
```

Two new tools in this code:

- **`run_in_threadpool(f)`** (from `fastapi.concurrency`): "run the synchronous function `f` in the thread pool and let me `await` the result". This is how you can call a blocking piece inside `async def` without stopping the loop.
- **`asyncio.to_thread(f)`**: the same from the Python standard library.

[`endpoint_types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/endpoint_types_demo.py) starts the application with a real uvicorn and calls each endpoint with `d=0`.

??? question "Think: in which thread will each of the six endpoints run? In particular, the `def` dependency of the `async def` endpoint `/dependency`."
    ```text
    --- 1. де виконується кожен ендпоінт (d=0)
       ліміти: {'anyio_thread_limit': 40, 'to_thread_workers': 20}
       /async-await       {'thread': 'MainThread #3632'}
       /async-blocking    {'thread': 'MainThread #3632'}
       /sync-def          {'thread': 'AnyIO worker thread #2992'}
       /async-threadpool  {'thread': 'AnyIO worker thread #2992'}
       /async-to-thread   {'thread': 'uvloop_0 #288'}
       /dependency        {'thread': 'MainThread #3632', 'dependency_thread': 'AnyIO worker thread #2992'}
    ```

    (The header says "where each endpoint runs"; `ліміти` means "limits".)

    Thread numbers differ from run to run; equal numbers within one run mean the same thread.

- `async def` runs in `MainThread`: this is uvicorn's event loop thread. A blocking call there stops everything.
- `def` and `run_in_threadpool` run in one pool: `AnyIO worker thread` (AnyIO is the library on which Starlette and FastAPI build their work with threads). Starlette's `run_in_threadpool` is `anyio.to_thread.run_sync`, which FastAPI itself uses to call `def` functions.
- `asyncio.to_thread` runs in a thread of the event loop's executor (`uvloop_0`; with the standard loop it is `asyncio_0`). An executor is a thread pool that the event loop itself has. It is a separate pool with its own size.
- **A `def` dependency also runs in the thread pool**, even if the endpoint is `async def`. FastAPI applies the rule "a coroutine goes to the loop, a function goes to a thread" to **each** function separately: the endpoint, every dependency, `BackgroundTasks` (a `def` task also goes to the pool).

## Mental model { #mental-model }

What FastAPI does with each function (the endpoint and every dependency), step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. the route is found"]
        direction LR
        R["GET /sync-def"] --> K{"is the function<br>a coroutine?"}
    end
    subgraph S2 ["2a. async def: in the event loop"]
        direction LR
        A1["await func()"] --> A2{"only await<br>inside?"}
        A2 -- yes --> A3["the loop is free<br>at every await"]
        A2 -- no --> A4["a blocking call:<br>the whole process stands still"]
    end
    subgraph S3 ["2b. def: in the thread pool"]
        direction LR
        D1["run_in_threadpool(func)"] --> D2{"is a limiter<br>token free (40)?"}
        D2 -- yes --> D3["an AnyIO worker thread:<br>func() blocks only it"]
        D2 -- no --> D4["waits in a queue,<br>the loop is free"]
    end
    S1 -- yes --> S2
    S1 -- no --> S3

    class R step
    class K,A2,D2 decision
    class A1,D1 step
    class A3,D3 success
    class A4 error
    class D4 warning
```

A "limiter token" is a "place in the kitchen". The AnyIO limiter hands out 40 tokens; every call in the pool takes one and returns it when it finishes. If no token is free, the call waits in a queue.

| Endpoint | Where it runs | How many at once (per process) | What you can do inside |
|---|---|---|---|
| `async def` + `await` | event loop | thousands | only `await` of asynchronous libraries |
| `async def` + blocking call | event loop | **one**, and the whole server waits | — this is a mistake |
| `def` | AnyIO thread pool | 40 (the limiter size) | blocking code: `requests`, a synchronous driver, a file |
| `async def` + `await run_in_threadpool(f)` | the same thread pool | 40 together with all `def` | a blocking piece inside an async endpoint |
| `async def` + `await asyncio.to_thread(f)` | **another** pool: the event loop's executor | `min(32, cores + 4)` | the same, but outside FastAPI's limiter |

## How many at once { #throughput }

Now each endpoint waits 1 s, and the demo sends many simultaneous requests: 100 to `/async-await`, 5 to `/async-blocking` (more makes no sense, you will see why), 60 to each of the rest.

??? question "Think: the pool has 40 threads, and there are 60 requests to `/sync-def`, 1 s each. How long will it all take? And 60 requests to `/async-to-thread`, where the pool has 20 threads?"
    ```text
    --- 2. одночасні запити, кожен чекає 1 с
       /async-await       × 100:  1.10 с, різних потоків: 1
       /async-blocking    ×   5:  5.01 с, різних потоків: 1
       /sync-def          ×  60:  2.03 с, різних потоків: 40
       /async-threadpool  ×  60:  2.12 с, різних потоків: 40
       /async-to-thread   ×  60:  3.12 с, різних потоків: 20
    ```

    (The header says "simultaneous requests, each waits 1 s"; `різних потоків` is "different threads".)

    An earlier run (2026-11-12, FastAPI 0.162) gave 1.12 / 5.01 / 2.03 / 2.10 / 3.10 s: the same picture.

The time is "how many waves" × the duration of one call:

- `async-await`: 100 waits in one thread, one wave, ≈ 1 s.
- `async-blocking`: one at a time, 5 waves, 5 s. A hundred such requests would wait 100 s.
- `sync-def` and `run_in_threadpool`: 40 threads → 60 requests = 2 waves (40 + 20), ≈ 2 s.
- `asyncio.to_thread`: 20 threads (`min(32, 16 cores + 4)`) → 3 waves (20 + 20 + 20), ≈ 3 s.

## The pool is shared: who else waits { #starvation }

There is one thread pool per process, and it is shared by **all** `def` endpoints, `def` dependencies, `run_in_threadpool`, `def` background tasks and `UploadFile` reads.

The demo occupies all 40 threads with forty slow requests to `/sync-def`, and at that moment asks two instant endpoints: `/health` (`async def`) and `/health-sync` (`def`).

??? question "Think: both `/health` endpoints do nothing, they only return `{"status": "ok"}`. Will they answer equally fast?"
    ```text
    --- 3. пул зайнятий: хто чекає
       /health      (async def) під час 40 × /sync-def:  0.00 с
       /health-sync (def)       під час 40 × /sync-def:  1.71 с
    ```

    (The header says "the pool is busy: who waits"; `під час` means "during".)

    No. The instant `def` endpoint waited 1.7 s for a free thread, while the `async def` one answered at once: it needs no thread from the pool.

So one slow `def` endpoint under load slows down the other `def` endpoints and all the endpoints with `def` dependencies, although the event loop is free. In the kitchen all 40 cooks are frying a long dish, and nobody will even pour a glass of water.

## Pool size { #thread-limit }

The size is set by the AnyIO limiter (`total_tokens`, 40 by default). You change it when the process starts, in `lifespan`:

```python title="endpoint_types_app.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    limiter = anyio.to_thread.current_default_thread_limiter()
    if limit := os.getenv("THREAD_LIMIT"):
        limiter.total_tokens = int(limit)       # the pool for def endpoints, def dependencies and run_in_threadpool
    app.state.thread_limit = limiter.total_tokens
    yield
```

The demo restarts the application with `THREAD_LIMIT=100` and repeats the 60 requests.

??? question "Think: the pool is now 100. What happens to `/sync-def`, `/async-threadpool` and `/async-to-thread`?"
    ```text
    --- 4. THREAD_LIMIT=100 (total_tokens лімітера anyio)
       /sync-def          ×  60:  1.07 с, різних потоків: 60
       /async-threadpool  ×  60:  1.17 с, різних потоків: 60
       /async-to-thread   ×  60:  3.09 с, різних потоків: 20
    ```

    (The header says "`total_tokens` of the anyio limiter".)

    In an earlier run (2026-11-12) it was 1.12 / 1.23 / 3.15 s and **59** different threads: one thread managed to take two requests.

- `def` and `run_in_threadpool`: one wave, ≈ 1 s, there were enough threads for everyone.
- `asyncio.to_thread` did not change: the AnyIO limiter has no effect on it. Two pools are two settings to tune and two different places to look for a queue.
- **A bigger pool is not free.** Every thread costs memory ([the cost of one worker](concurrency_basics.md#cost)). For computation in pure Python more threads give nothing (GIL). For a synchronous database driver, more threads than there are connections in the database pool only move the queue there.

## What to choose { #choose }

| What is inside | Endpoint |
|---|---|
| only async libraries (`httpx.AsyncClient`, `asyncpg`, `redis.asyncio`, `aiohttp`) | `async def` |
| only synchronous libraries (`requests`, `psycopg2`, `sqlite3`, an SDK without async) | `def`: FastAPI moves it to a thread itself |
| mostly async, but with one blocking call | `async def` + `await run_in_threadpool(f, ...)` |
| computation of hundreds of milliseconds and more | `ProcessPoolExecutor` through `loop.run_in_executor` ([Why the Server Freezes](blocking_code.md#cpu)) |
| waits for nothing and computes nothing (return a value from `app.state`) | `async def`: no hop to a thread |
| you are in doubt | `def`: at worst you limit yourself to 40 threads, but you do not stop the server |

`run_in_threadpool` or `asyncio.to_thread`? Both move a call to a thread. In a FastAPI application `run_in_threadpool` (or `anyio.to_thread.run_sync`) keeps all the synchronous work under one limiter, which you can see and configure. `asyncio.to_thread` is the standard library, handy outside FastAPI, but it is a second, independent pool.

## In News Hub { #news-hub }

- **All endpoints are `async def`**, and inside them there is `await` of asynchronous libraries: SQLAlchemy with `asyncpg`/`aiosqlite`, `redis.asyncio`, `aiohttp`, async LLM clients.
- **The "factory" dependencies are `def`**: `get_repo`, `get_cache`, `get_llm`, `get_sources` in [`api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py). They are instant and block nothing, but by the rule above each of them runs in a pool thread, like `sync_dependency` in the demo. Under normal load you do not notice it; if slow `def` functions took up the pool, they would wait too.
- **`asyncio.to_thread` was there and is gone.** The starting LLM code called the synchronous Gemini SDK through `asyncio.to_thread`, with a new client for every call; in step 7 this is replaced with the asynchronous `client.aio` ([step 7: before, a synchronous SDK in a thread](../tutorials/07_llm_api/gemini_pool.md#aio)). An async library is better than a thread: no pool and no pool limit.
- **`run_in_threadpool` is for `bcrypt`.** The admin login `POST /api/admin/token` is `async def`, and the password check `bcrypt.checkpw` is synchronous and slow. From [step 8](../tutorials/08_security/admin_jwt.md#threadpool) on it goes to the pool: `await run_in_threadpool(authenticate, ...)`, the row "mostly async, but with one blocking call" from the table above. The "before and after" measurement is in [Why the Server Freezes: in News Hub](blocking_code.md#news-hub).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `async def` "because it is faster", with `requests`/`time.sleep`/a synchronous database inside | the server serves one request at a time | `def` or an async library |
| `def` for code that is already async | `await` is impossible in `def`; `asyncio.run` in the thread creates a new loop for every request | `async def` |
| thinking that `def` endpoints are "unlimited" | the 41st simultaneous request waits for a free thread | measure; `total_tokens` or `async def` |
| a slow `def` next to `def` dependencies | the dependencies of other endpoints wait in the same queue | put the slow work in a separate pool or make it async |
| mixing `asyncio.to_thread` and `run_in_threadpool` | two pools with different sizes; enlarging one does not help the other | in FastAPI, `run_in_threadpool` |
| changing `total_tokens` at module level | `current_default_thread_limiter()` needs a running loop: outside one it is an error | in `lifespan` |
| shared variables in `def` endpoints without a lock | a race between pool threads ([race condition](concurrency_basics.md#race)) | no shared state, or `threading.Lock` |

## Debugging { #debugging }

- **The thread name in the log**: `%(threadName)s` in the `logging` format. `MainThread` in `def` code is impossible; so is `AnyIO worker thread` in `async def`. A mismatch shows where the code really runs.
- **The queue to the pool**: `anyio.to_thread.current_default_thread_limiter().statistics()` returns the busy tokens (`borrowed_tokens`) and the number of those waiting (`tasks_waiting`). A constant `tasks_waiting > 0` means the pool is too small or there are slow calls in it.
- **A test with 10 simultaneous requests** (as in [step 1](../tutorials/01_fastapi_basics/async_measurements.md#demo)) shows at once whether the endpoint goes in waves.

## Check yourself { #questions }

1. Where does a `def` endpoint run, and where does a `def` dependency of an `async def` endpoint run?
2. How long will 100 simultaneous requests to a `def` endpoint that waits 1 s take, with the default settings?
3. Why did the instant `def` endpoint answer in 1.7 s while 40 other `def` calls were waiting?
4. How does `run_in_threadpool` differ from `asyncio.to_thread` in a FastAPI application?
5. Why did `THREAD_LIMIT=100` speed up `/sync-def`, but not `/async-to-thread`?
6. When is `def` a safer choice than `async def`?

??? success "Answers"

    1. Both in the AnyIO thread pool: FastAPI moves every function that is not a coroutine to a thread, whatever the kind of endpoint.
    2. ≈ 3 s: 40 threads → three waves (40 + 40 + 20).
    3. There is one pool per process; all 40 tokens of the limiter were busy, and the instant call waited for a free thread.
    4. `run_in_threadpool` goes to the AnyIO pool with the limiter of 40, the same as for `def`; `asyncio.to_thread` goes to the event loop's executor of size `min(32, cores + 4)`.
    5. `total_tokens` changes only the AnyIO limiter; the event loop's executor has its own size.
    6. When there are blocking calls inside and there is no async alternative: `def` limits concurrency to 40 threads, while `async def` with blocking stops the whole process.

## What's next { #next }

[Why the Server Freezes: the Cascade Effect](blocking_code.md): the row "`async def` + blocking call" from the table above, up close. How one such call slows everyone down, what to replace it with and how to find the one that is left.

**Sources:** FastAPI — [Concurrency and async / await](https://fastapi.tiangolo.com/async/) (the "Path operation functions", "Dependencies" and "Very Technical Details" sections); Starlette — [Thread Pool](https://starlette.dev/threadpool/); AnyIO — [Working with threads](https://anyio.readthedocs.io/en/stable/threads.html) (the "Adjusting the default maximum worker thread count" section); Python — [`asyncio.to_thread`](https://docs.python.org/3/library/asyncio-task.html#asyncio.to_thread), [`ThreadPoolExecutor`](https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor) (the default size).
