---
title: "ASGI vs WSGI in Python: the Difference and uvicorn"
description: "ASGI vs WSGI shown on the simplest Python apps: a thread per request or an event loop, what uvicorn does, workers, and why FastAPI is built on ASGI."
---

# ASGI vs WSGI in Python: the Difference and uvicorn

**In short.** WSGI and ASGI are the rules by which a web server calls Python code. In WSGI a request holds a thread until the end; Flask works this way by default. In ASGI the application is a coroutine: while a request waits, the thread serves others. FastAPI is built on ASGI and is run by a server such as uvicorn.

> **What you will take away from this chapter.** You will find out who stands between the network and your code when an HTTP request arrives, and how this "someone" calls the application. First, the simplest web application in pure Python (WSGI, the server from the standard library), and you will see why it serves requests one at a time. Then the same in the ASGI style that FastAPI is built on: an application that is a coroutine and exchanges messages with the server. Finally, what uvicorn does, where the event loop comes from and what `--workers` really gives you. Code: [`examples/async_concurrency/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/async_concurrency): `wsgi_app.py`, `asgi_app.py`, `asgi_wsgi_demo.py`.

## Story: "And what is ASGI?" { #story }

Dmytro runs News Hub with `fastapi dev`, and in a container with `uvicorn news_hub.api:app`. An acquaintance wrote in Flask for years and ran applications through Gunicorn. Now they read the FastAPI documentation and ask:

"It says here that FastAPI is an ASGI framework. Flask had WSGI. What is the difference? Doesn't the server simply call my function either way?"

??? question "Think: the server received a request and called the handler function. The function waits 0.5 s for the database. What is the thread that called it doing during this time?"
    It depends on **how** the server called the function.

    If it is an ordinary function, the thread is busy with it until the very end, even when it does nothing but wait. Another request in this thread will wait. This is how **WSGI** works.

    If it is a coroutine, at `await` it pauses and gives up the thread. While it waits for the database, the same thread takes on other requests. This is how **ASGI** works.

An analogy. WSGI is a shop checkout where the cashier serves a customer from start to finish: while the customer looks for a card in their bag, the queue stands still. The only way to serve more customers per minute is more checkouts. ASGI is a waiter in a café: they take the order at one table and, while the kitchen cooks, go to another.

## Who stands between the network and the code { #problem }

Between the network and the application code stands a server: it accepts TCP connections, parses HTTP and calls the application. How exactly it calls it is set by an **interface**, an agreement between the server and the application.

- **WSGI** (Web Server Gateway Interface; Flask, classic Django): the application is an ordinary function: one call occupies a thread from the start to the end of the request.
- **ASGI** (Asynchronous Server Gateway Interface; FastAPI, Starlette, Django since 3.0): the application is a coroutine: while it waits, the same thread serves other requests.

The interface decides how many requests the server handles at once, where the event loop comes from, what `--workers` is and why News Hub has one process per container.

## First, plain Python: WSGI { #plain-python }

The Python standard library has its own WSGI server, `wsgiref`. The smallest application for it is [`wsgi_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/wsgi_app.py), without any framework:

```python title="wsgi_app.py (fragment)"
def app(environ, start_response):
    if environ["PATH_INFO"] == "/slow":
        time.sleep(0.5)                          # WSGI has no await: you can only wait by blocking the thread
    body = f"pid={os.getpid()} thread={threading.current_thread().name}".encode()
    start_response("200 OK", [("Content-Type", "text/plain"), ("Content-Length", str(len(body)))])
    return [body]
```

The server calls `app` with two arguments:

- **`environ`**: a dictionary with everything about the request: method, path, headers;
- **`start_response`**: the function with which the application reports the status and headers of the response.

The response body the application simply **returns**, as a list of byte strings.

[`asgi_wsgi_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/asgi_wsgi_demo.py) calls this application directly, without a server, so you can see that it is an ordinary function:

```text
--- 1. WSGI: застосунок — функція
   app(environ, start_response) → звичайний виклик функції
   environ (кілька ключів): {'REQUEST_METHOD': 'GET', 'PATH_INFO': '/', 'wsgi.version': (1, 0)}
   start_response: 200 OK | тіло: [b'pid=98240 thread=MainThread']
```

In the output, the first line says "WSGI: the application is a function"; `звичайний виклик функції` is "an ordinary function call", `кілька ключів` is "a few keys", `тіло` is "body".

Now the same application under the `wsgiref` server, and five clients ask for `/slow` at the same time (each request waits 0.5 s). `python wsgi_app.py 8771` is a server with one thread, `python wsgi_app.py 8772 threaded` creates a new thread for every request.

??? question "Think: how long will five concurrent requests of 0.5 s each take on a server with one thread? And with a thread per request?"
    Run on 2026-11-12:

    ```text
    --- 3. 5 одночасних запитів, кожен чекає 0.5 с
       WSGI, wsgiref, 1 потік                        2.52 с
       WSGI, wsgiref, потік на запит                 0.51 с
    ```

    In English: case 3, "5 concurrent requests, each waits 0.5 s"; `1 потік` is "1 thread", `потік на запит` is "a thread per request".

    One thread serves requests **one at a time**: 5 × 0.5 s. A thread per request takes 0.5 s for all five, because each one waits in its own thread.

Here is the problem with WSGI. A function cannot "pause", so the number of concurrent requests is exactly the number of threads. That is why real WSGI servers start several processes (Gunicorn `--workers`) and threads (`--threads`): the number of concurrent requests equals the total number of threads. And every thread costs memory ([the price of a worker](concurrency_basics.md#cost)). A long connection, WebSocket or SSE, that hangs for minutes, holds its thread the whole time.

## ASGI: a coroutine and messages { #interface }

[`asgi_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/asgi_app.py) is the same smallest application, but with the ASGI interface:

```python title="asgi_app.py (fragment)"
async def app(scope, receive, send):
    if scope["type"] == "lifespan":              # process start and stop: FastAPI runs lifespan here
        ...
    await receive()                              # {"type": "http.request", "body": b"", ...}
    if scope["path"] == "/slow":
        await asyncio.sleep(0.5)                 # waits without occupying the event loop
    elif scope["path"] == "/block":
        time.sleep(0.5)                          # occupies the event loop of this process
    await send({"type": "http.response.start", "status": 200, "headers": [...]})
    await send({"type": "http.response.body", "body": body})
```

Three arguments instead of two, and all are about exchanging messages:

- **`scope`**: what kind of connection it is: `http`, `websocket` or `lifespan`, the method, the path, the headers (as bytes). The same as `environ` in WSGI.
- **`receive`**: a coroutine that returns the next message from the client: a chunk of the body, a disconnect, a WebSocket message.
- **`send`**: a coroutine that sends the response in pieces: first the status and headers, then the body (possibly in several messages, which is how `StreamingResponse` and SSE work).

??? question "Think: the demo calls `app(scope, receive, send)` directly, as it just called the WSGI function. What will this call return?"
    ```text
    --- 2. ASGI: застосунок — корутина і повідомлення
       app(scope, receive, send) → coroutine; виконується лише під await
       scope: {'type': 'http', 'method': 'GET', 'path': '/', 'headers': []}
       send: {'type': 'http.response.start', 'status': 200, 'headers': [(b'content-type', b'text/plain'), (b'content-length', b'9')]}
       send: {'type': 'http.response.body', 'body': b'pid=98240'}
    ```

    In English: case 2, "ASGI: the application is a coroutine and messages"; the call returns a coroutine, which "runs only under await".

    A coroutine object, like any `async def` function ([`asyncio`](concurrency_basics.md#asyncio)). The body runs only under `await`. That is what the demo did: it ran the coroutine and caught two `send` messages, first the status and headers, then the body.

FastAPI is the same coroutine `app(scope, receive, send)`, only bigger: Starlette turns `scope` into a `Request`, the router picks the endpoint, and the response is turned into `send` messages ([what is FastAPI](../03_fastapi_core/what_is_fastapi.md#inside)).

## Concurrent requests { #concurrency }

Now the ASGI application under a real server: uvicorn, one process. Five concurrent requests to `/slow` (`await asyncio.sleep(0.5)`) and to `/block` (`time.sleep(0.5)`).

??? question "Think: WSGI with one thread gave 2.5 s. What will uvicorn, also one thread, give for `/slow`? And for `/block`?"
    Five concurrent requests, each waits 0.5 s (run on 2026-11-12):

    ```text
    --- 3. 5 одночасних запитів, кожен чекає 0.5 с
       WSGI, wsgiref, 1 потік                        2.52 с
       WSGI, wsgiref, потік на запит                 0.51 с
       ASGI, uvicorn, 1 процес, await asyncio.sleep  0.51 с
       ASGI, uvicorn, 1 процес, time.sleep           2.50 с
    ```

    A second run on 2026-12-16: 2.52 / 0.51 / 0.50 / 2.50 s.

- A WSGI server with one thread handles requests **one at a time**: 5 × 0.5 s.
- ASGI with `await` takes 0.5 s for all five in **one** thread of one process. Without a single extra thread.
- ASGI with `time.sleep` is 2.5 s again: ASGI gives you the chance not to block, but it does not forbid blocking. One blocking call returns the server to the "one at a time" model ([Why the Server Freezes](blocking_code.md)).

## Mental model { #mental-model }

Now that both interfaces are visible in code and measurements, here is the overall picture:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W ["WSGI: Gunicorn, wsgiref"]
        direction TB
        W1["process or thread 1<br>app(environ, start_response)"] ~~~ W2["process or thread 2<br>the next request"]
    end
    subgraph A ["ASGI: uvicorn"]
        direction TB
        A1["process: event loop"] --> A2["a task per request<br>await app(scope, receive, send)"]
    end
    N["nginx"] --> W
    N --> A

    class N step
    class W1,W2 warning
    class A1 decision
    class A2 success
```

| | WSGI | ASGI |
|---|---|---|
| application | function `app(environ, start_response)` | coroutine `async def app(scope, receive, send)` |
| one request occupies | a thread or process until the end of the request | a task in the event loop; the thread is free at every `await` |
| concurrent requests | as many as threads × processes | thousands per process, while they are waiting |
| WebSocket, SSE, long connections | outside the standard: each connection holds a thread | in the standard: `scope["type"] == "websocket"` |
| startup and shutdown | outside the standard | `lifespan` messages |
| computation in a handler | occupies its own thread | occupies the **whole** event loop of the process |
| servers | Gunicorn, uWSGI, `wsgiref` | uvicorn, Hypercorn, Granian |

The "computation in a handler" row is the other side of ASGI. In WSGI a slow handler slows down only its own thread. In ASGI all the requests of a process live in one thread, so a slow handler without `await` slows down everyone.

## What uvicorn does { #uvicorn }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

`fastapi dev` and `fastapi run` run uvicorn inside. Here is what happens from the start of the process to the response:

```mermaid
sequenceDiagram
    participant OS as OS: socket :8000
    participant U as uvicorn: event loop
    participant App as FastAPI app
    U->>App: lifespan.startup — run lifespan up to yield
    App-->>U: lifespan.startup.complete
    OS->>U: new connection, HTTP bytes
    U->>U: parse HTTP (httptools), build scope
    U->>App: new task: await app(scope, receive, send)
    App->>U: await send(http.response.start)
    App->>U: await send(http.response.body)
    U->>OS: response bytes
    Note over U: while the task waits at await, the loop serves other connections
    U->>App: on shutdown: lifespan.shutdown — the code after yield
```

- **uvicorn creates the event loop**, not the application. `--loop auto` (the default) takes `uvloop`, a faster replacement for the standard loop, if it is installed (`uvicorn[standard]`, as in News Hub), otherwise the standard `asyncio`. That is why in the [async def or def](endpoint_types.md#where) demo the `asyncio.to_thread` pool thread is called `uvloop_0`, and the request task in [debug mode](blocking_code.md#debug-mode) is `RequestResponseCycle.run_asgi` from `httptools_impl.py`.
- **FastAPI's `lifespan`** is the handling of the `lifespan.startup` / `lifespan.shutdown` messages ([`lifespan`](../03_fastapi_core/dependencies_lifecycle.md#lifespan)). It runs **once per process**.
- **Each request is a separate task** in the same loop. Tasks do not have threads of their own, so everything that is not `await` runs in the single thread of the process.

## `--workers`: several processes { #workers }

One process is one event loop and one core for Python code. `uvicorn --workers N` (or the `WEB_CONCURRENCY` variable) starts N processes that listen on the same port. You might think that two processes mean twice as many requests.

The demo starts `asgi_app` with `--workers 2`, sends 40 requests and looks at which process (`pid`) answered each. Then, three times, five concurrent blocking requests (`/block`, `time.sleep(0.5)`).

??? question "Think: how will the 40 requests split between the two processes? And how long will five blocking requests take, if with one process it is 2.5 s?"
    ```text
    --- 4. uvicorn --workers 2: два процеси, у кожного свій цикл подій
       pid=98553: 36 запитів з 40
       pid=98554: 4 запитів з 40
       5 × time.sleep(0.5), спроба 1:  1.50 с  {'pid=98553': 3, 'pid=98554': 2}
       5 × time.sleep(0.5), спроба 2:  1.50 с  {'pid=98553': 3, 'pid=98554': 2}
       5 × time.sleep(0.5), спроба 3:  2.00 с  {'pid=98553': 4, 'pid=98554': 1}
    ```

    In English: case 4, "uvicorn --workers 2: two processes, each with its own event loop"; `36 запитів з 40` is "36 requests of 40"; `спроба` is "attempt".

    A second run on 2026-12-16: again 36 and 4 of forty; the attempts were 2.00 s (4 + 1), 1.50 s (3 + 2), 1.50 s (2 + 3).

    Not 20 and 20, and not a stable 1.5 s.

- **The split is not even.** A connection is accepted by the process that takes it from the socket queue first: the OS kernel decides this, not uvicorn. 36 and 4 of forty, and the five concurrent blocking requests in earlier runs split as 3 + 2, 4 + 1 and 5 + 0 (then 2.51 s, as with one process).
- **Processes do not cure blocking.** Two processes with blocking code are two "one at a time" servers. An ideal 1.5 s instead of 2.5 s, and not even always.
- **Everything in memory is separate for each process**: `app.state`, a cache in a variable, counters ([processes do not share memory](concurrency_basics.md#processes)). `lifespan` also runs in each one: N processes, N database connection pools.
- **How many processes.** The "2 × cores + 1" rule is Gunicorn's recommendation for **synchronous** workers, which need spare capacity for waiting. An async process does not need spare capacity for waiting: more processes than cores makes no sense. In containers it is usually one process per container, and you scale by the number of containers.

## In News Hub { #news-hub }

```dockerfile title="steps/12_ci_cd/Dockerfile (fragment)"
# The number of processes is the WEB_CONCURRENCY variable (uvicorn reads it itself), default 1:
# in a container we scale by the number of containers (step 11), not with --workers inside.
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

- `uvicorn[standard]` in `requirements.txt` gives `uvloop` and `httptools`, as in the demo. `fastapi[standard]` for `fastapi dev` is only in `requirements-dev.txt`, it does not get into the image.
- One process per container; why, and how much memory each worker costs, is in [step 10: one process per container](../tutorials/10_docker/health_shutdown.md#workers). In front of uvicorn there is nginx ([step 11](../tutorials/11_compose_deploy/nginx_real_ip.md)).
- State shared by several processes and containers lives in PostgreSQL and Redis. The connection pool (`pool_size=10`, `max_overflow=20`, [step 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md#pool)) is per process: N processes can open up to N × 30 connections to PostgreSQL.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| "ASGI means everything is asynchronous by itself" | `time.sleep`, `requests` in `async def`: the server is "one at a time" again | `await` of asynchronous libraries ([Why the Server Freezes](blocking_code.md)) |
| `--workers` against blocking code | several "one at a time" servers; the split of connections is uneven | remove the blocking |
| state in memory with `--workers N` | each process has its own | Redis or a database |
| `--workers` and `--reload` together | `WARNING: "workers" flag is ignored when reloading is enabled.` and one process runs | `--reload` (turned on by `fastapi dev`) locally, `--workers`/containers on the server |
| "2 × cores + 1" for uvicorn | processes compete for cores and memory, the database connection pool multiplies | ≈ the number of cores or one process per container |
| `asyncio.run()` inside an endpoint | `RuntimeError: asyncio.run() cannot be called from a running event loop` ([measurement](concurrency_basics.md#asyncio)) | there is already a loop: just `await` |

## Debugging { #debugging }

- **Which event loop?** `type(asyncio.get_running_loop())` in an endpoint: `uvloop.Loop` or `_UnixSelectorEventLoop`. To force one: `uvicorn --loop asyncio`.
- **How many processes?** `ps -ef | grep uvicorn` or `docker top <container>`: the main process and N workers. `os.getpid()` in the response or the log shows which process answered.
- **Did `lifespan` run in every process?** A log line in `lifespan` should appear N times.

## Security { #security }

- **Slow clients.** An ASGI server holds connections cheaply, but not for free without limit. `--timeout-keep-alive` (5 s by default) closes idle ones; a proxy in front of the server (nginx) protects you from thousands of slow connections, not the application itself.
- **`--limit-concurrency` counts connections, not requests.** Exceeding it gives `503` to all new connections, even if they have not asked for anything yet:

    ```text
    --- 5. uvicorn --limit-concurrency 10: ліміт рахує відкриті з'єднання
        8 одночасних з'єднань → коди відповідей {200: 8}
       15 одночасних з'єднань → коди відповідей {503: 15}
    ```

    In English: case 5, "uvicorn --limit-concurrency 10: the limit counts open connections"; 8 concurrent connections get `200`, 15 concurrent connections get `503`.

    All fifteen concurrent connections with a limit of 10 got `503` (the second run on 2026-12-16 gave the same): at the moment of each request there were already more open connections than the limit. This is a safety catch against overload, not a fair limiter. Limit clients in the proxy or with your own rate limit ([step 4](../tutorials/04_middleware_redis/index.md)).

## Check yourself { #questions }

1. How does calling a WSGI application differ from calling an ASGI application?
2. Why did a WSGI server with one thread handle five requests in 2.5 s, and uvicorn with `await` in 0.5 s?
3. Who creates the event loop in a FastAPI application?
4. How many times will `lifespan` run if you start `uvicorn --workers 4`?
5. Why did `--workers 2` not give a stable 1.5 s for five blocking requests?
6. Why does the "2 × cores + 1" formula not suit an async server?

??? success "Answers"

    1. WSGI is an ordinary function call that returns the body; ASGI is a coroutine that receives messages through `receive` and sends the response through `send`, and runs only under `await`.
    2. The single WSGI thread is busy with a request until the end; an ASGI task gives the thread back to the event loop at `await`, and the loop starts the next requests.
    3. The uvicorn server (`uvloop` if installed, otherwise `asyncio`).
    4. Four times, once in each process.
    5. The OS kernel distributes connections between the processes, and not evenly: 3 + 2, 4 + 1 and 5 + 0 have all happened.
    6. It is designed for synchronous workers that sit idle while waiting. An async process fills the waiting with other requests by itself, so extra processes only compete for cores and memory.

## What's next { #next }

[async def or def](endpoint_types.md). In FastAPI you can write an endpoint both as `async def` and as an ordinary `def`. We have just seen that an ASGI application is a coroutine. So where does FastAPI run an ordinary function, and how many such requests can it handle at once?

**Sources:** [ASGI Specification](https://asgi.readthedocs.io/en/latest/specs/main.html) and [Lifespan Protocol](https://asgi.readthedocs.io/en/latest/specs/lifespan.html); [PEP 3333 — Python Web Server Gateway Interface](https://peps.python.org/pep-3333/); uvicorn: [Settings](https://uvicorn.dev/settings/) (`--workers`, `--loop`, `--limit-concurrency`, `--timeout-keep-alive`), [Deployment](https://uvicorn.dev/deployment/); Gunicorn: [Design: How Many Workers?](https://gunicorn.org/design/#how-many-workers); FastAPI: [Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/).
