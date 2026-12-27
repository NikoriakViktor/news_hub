---
title: "FastAPI Async and Python asyncio Explained Simply"
description: "FastAPI async explained with measurements: asyncio, threads and processes, async def vs def, blocking code and many requests at once in Python."
---

# FastAPI Async and Python asyncio Explained Simply

**In short.** Async lets one process serve many requests: while one waits for the database or the network, the server works on others. For that, the code puts `await` at every wait. Computation does not get faster this way, and one blocking call inside `async def` stops all requests.

> **What you will take away from this part.** You will understand how one FastAPI process serves hundreds of requests at the same time, and why one unlucky line can stop all of them. We start with plain Python: two kinds of work ("waiting" and "computing"), threads, processes, the GIL and `asyncio`. Then: who runs the event loop in a web application (ASGI and uvicorn), where FastAPI runs `async def` and `def`, how a blocking call snowballs into a server that goes down, and how to find it. Finally, how to make many requests at once without losing results: `gather`, `TaskGroup`, `Semaphore`, timeouts, cancellation. Each chapter starts with simple Python, shows what hurts, and only then brings in the tool. The examples are in [`examples/async_concurrency/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/async_concurrency).

## Story: "Why does an update take a second?" { #story }

Dmytro is writing News Hub, a news aggregator. Taras, who is building the mobile client, complains: "The source sites answer in 0.2 s, but updating the feed takes a whole second." Later the complaints get worse: "while somebody is refreshing the pages, even the feed does not open for me", "in the morning the feed is empty, although there are news on the site".

??? question "Think: all three complaints are about the server doing several things at once. What do you need to know to sort them out?"
    Three things, in exactly this order. **What** the server is busy with when it "works" (is it waiting or computing), and what threads, processes and `asyncio` do about it. **Where** FastAPI runs your code (in the event loop or in the thread pool), and what happens if you block the event loop. **How** to organize many simultaneous requests so that a failure, slowness or the sheer number of one source does not spoil the rest. The chapters of this part go in the same order.

## Chapters { #chapters }

| # | Chapter | What's inside | Code |
|---|---|---|---|
| 1 | [Python async vs Threading vs Multiprocessing: GIL Explained](concurrency_basics.md) | I/O-bound and CPU-bound, concurrency and parallelism, the GIL, coroutines and the event loop, race conditions, the cost of a thread and of a task | `basics_demo.py`, `coroutine_demo.py` |
| 2 | [ASGI vs WSGI in Python: the Difference and uvicorn](asgi_vs_wsgi.md) | the WSGI and ASGI interfaces without a framework, what uvicorn does, simultaneous requests, `--workers` | `wsgi_app.py`, `asgi_app.py`, `asgi_wsgi_demo.py` |
| 3 | [FastAPI async def vs def: When to Use Which](endpoint_types.md) | where FastAPI runs each function, the pool of 40 threads, `run_in_threadpool` and `asyncio.to_thread`, the pool size | `endpoint_types_app.py`, `endpoint_types_demo.py` |
| 4 | [FastAPI Blocking Code: Why One Call Freezes the Server](blocking_code.md) | blocking in pure asyncio, network → `httpx`, CPU → `ProcessPoolExecutor`, `bcrypt` → a thread, asyncio debug mode, an event loop lag monitor | `blocking_plain_demo.py`, `blocking_app.py`, `blocking_demo.py` |
| 5 | [Parallel Requests: `gather`, `TaskGroup`, `Semaphore`, Timeouts](concurrency_patterns.md) | home-made concurrency and its limits, "whatever succeeded" versus "all or nothing", a concurrency limit, timeouts, cancellation, `as_completed`, background tasks | `patterns_plain_demo.py`, `patterns_demo.py`; `steps/12/news_hub/scraper.py`, `lead.py` |

```bash
cd examples/async_concurrency
pip install -r requirements.txt
python basics_demo.py           # start here: waiting or computing, in plain Python
```

You do not need the internet: the demos start local uvicorn servers themselves and stop them. You need Python 3.11+ (`patterns_demo.py` uses `asyncio.TaskGroup` and `asyncio.timeout`).

## In practice: Zero to Hero { #practice }

- [Step 1. The First API with FastAPI](../tutorials/01_fastapi_basics/index.md) — `steps/01_fastapi_basics`: collecting pages with `asyncio.gather` and the ["async or blocking" measurements](../tutorials/01_fastapi_basics/async_measurements.md) on a demo application.
- [Step 4. Middleware, Cache and Redis](../tutorials/04_middleware_redis/index.md) — `steps/04_middleware_redis`: asynchronous Redis, background tasks and resources created in `lifespan`.
- [Step 8. Security: JWT, SSRF, Webhooks](../tutorials/08_security/index.md) — `steps/08_security`: [`bcrypt` in the thread pool](../tutorials/08_security/admin_jwt.md#threadpool), so that the admin login does not stop the event loop.

Next: [Async, Threads or Processes](concurrency_basics.md) — the two kinds of server work that everything else in this part depends on.

**Official documentation:** [Concurrency and async / await](https://fastapi.tiangolo.com/async/) — when to use `def` and when `async def`; [asyncio](https://docs.python.org/3/library/asyncio-task.html) — coroutines and tasks.
