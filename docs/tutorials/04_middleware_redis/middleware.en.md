---
title: "FastAPI Logging Middleware: Request ID and Process Time"
description: "How to write a logging middleware in FastAPI: X-Request-ID, X-Process-Time, one log line per request, the order of layers and when Depends is better."
---

# FastAPI Logging Middleware: Request ID and Process Time

**In short.** To log every request, add a middleware: before `call_next` create a request ID and remember the time, after it write the method, address, code and duration. Return the ID in the `X-Request-ID` header, and the request is easy to find in the log. Register this layer last so that it is the outermost.

[Predict when the log will see a 429](../../06_middleware_cache_jobs/middleware.md#composition). Find the matching order of layers in the code of this step.

> Step 4 · section 1 of 4. Code: [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py).
> Theory: [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md).

> **What you will take away from this section.** You will write a **middleware**, a function that every request and every response passes through. You will mark every request with an identifier, measure the processing time and write a log line without touching a single endpoint. You will understand how several middleware nest inside one another, why the order of registration matters, and when `Depends` is a better choice than middleware.

## Story: "sometimes the feed is slow" { #story }

A user writes to support: "Last night the feed took about three seconds to open, several times. Usually it is instant." The developer opens the server log of step 3. There are only uvicorn lines in it, and all of them look the same:

```text
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
```

Only instead of `/health` there are thousands of `GET /api/news`, and all of them are `200 OK`.

??? question "Think: what is missing in this log to find exactly those slow requests?"
    Two things:

    1. **The processing time.** The line says that the request finished successfully, but not how long it took. A slow one and a fast one look the same.
    2. **A mark of the request.** Even if you find a suspicious line, you cannot connect it with what the client saw, or with other records about the same request.

    Both things are needed for **every** request, not for one endpoint. Where to add them is the topic of this section.

## The task { #task }

Some things concern **all** endpoints at once:

- mark every request, so that you can find it in the log later;
- measure how long it is processed;
- write a log line "method, path, status, time";
- later in this step: limit how often requests come and clear the cache after a write.

If you copy this into each of the 13 endpoints, you are sure to forget it in the fourteenth. We need one place that every request passes through.

## Idea: a security desk at the entrance { #idea }

Picture a big building with a security desk at the entrance. Everyone who comes in walks past the guard on duty. The guard hands out a numbered pass and writes down the time of entry. When the person leaves, the guard writes down the time of exit. The departments inside the building know nothing about the guard and do nothing for this.

??? question "Think: the guard may also refuse to let a person in. What if there are several posts one after another at the entrance: security, registration, cloakroom? In what order do you pass them on the way in and on the way out?"
    On the way in, from the outer to the inner: security, registration, cloakroom, then the department. On the way out, in the **reverse** order: cloakroom, registration, security. Whoever stands closer to the door sees a person first on the way in and last on the way out.

    And if security did not let someone in, that person reaches neither registration nor the cloakroom. Registration will simply never know about them. Remember this: [below](#wrong-order) requests will "disappear" from the log in exactly this way.

Middleware are such posts at the entrance to the application. Each of them can do something **before** the endpoint, **after** it, or not let the request go any further at all.

## The change: a function with `call_next` { #change }

**Middleware** is a function that **every** request passes through on the way to an endpoint and **every** response passes through on the way back. Endpoints know nothing about it.

```python title="news_hub/middleware.py (fragment)"
CallNext = Callable[[Request], Awaitable[Response]]


async def request_context(request: Request, call_next: CallNext) -> Response:
    """The outermost layer: it sees the whole processing time, including other middleware."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    request.state.request_id = request_id          # for internal_error: a 500 response will have X-Request-ID too
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception as error:
        logger.error("%s %s %s → 500 %s", request_id, request.method, request.url.path, type(error).__name__)
        raise                                      # next comes internal_error; the server writes the traceback
    elapsed_ms = (time.perf_counter() - start) * 1000
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time"] = f"{elapsed_ms:.1f}ms"
    logger.info("%s %s %s → %s %.1f ms", request_id, request.method, request.url.path,
                response.status_code, elapsed_ms)
    return response
```

The function gets two arguments. `request` is the request that has just arrived. `call_next` is the "pass it on" function. The line `await call_next(request)` splits the middleware into two halves: before it is the work **on the way in**, after it is the work **on the way out**.

??? question "Think: `start` is taken before `call_next`, and `elapsed_ms` after it. What exactly does `X-Process-Time` measure then: only the work of the endpoint, or something more?"
    Everything that happened inside `call_next`: the other middleware that stand deeper, the dependencies, the endpoint itself and the COMMIT in `get_db`. `request_context` is the outermost layer, so its time is almost the full time the server spent on the request.

| Code | What it means |
|---|---|
| code before `await call_next(request)` | runs **before** the endpoint: there is already a request, but no response yet |
| `await call_next(request)` | "pass the request on" to the next middleware, and from the last one to the endpoint; returns a ready response |
| code after `call_next` | runs **after** the endpoint: you can read the status and add headers |
| not calling `call_next` | the endpoint will not run; the middleware answers itself — this is how the [rate limit](rate_limit.md) works |
| `X-Request-ID` | the mark of the request: the client may send its own, otherwise we generate 8 characters from `uuid4` |
| `X-Process-Time` | how long the server processed the request, in milliseconds |
| `request.state.request_id` | the request id for the `internal_error` handler (below): `request.state` is shared by all layers of one request |
| `except Exception` … `raise` | an exception from deeper down: a log line with the id and the name of the exception, and the exception itself flies on to `internal_error` |

A few more details of the code:

- `uuid.uuid4().hex[:8]` is a random unique identifier from which we take the first 8 hexadecimal characters. That is enough for searching the log.
- `time.perf_counter()` is a clock for measuring intervals of time. It does not tell you "what time it is", but it is precise and does not jump when the system time is adjusted.
- Headers with the `X-` prefix are non-standard, the application makes them up itself. The client receives them together with the response.

With `X-Request-ID` you find everything in the log that belongs to one request. If the client (another service, a proxy) has already marked the request, we keep its mark: then the same id is visible in the logs of all services the request passed through.

The id is needed most of all when something has broken. But an unhandled exception flies past the lines after `call_next`, and the `500` response is formed by Starlette in the outermost layer, `ServerErrorMiddleware`, which our middleware cannot reach. That is why the `500` is built by an exception handler that Starlette calls exactly there:

```python title="news_hub/middleware.py (fragment)"
async def internal_error(request: Request, error: Exception) -> Response:
    """An unhandled exception → 500 with X-Request-ID; registered by app.add_exception_handler(Exception, …).

    Starlette calls the handler for Exception in the outermost layer (ServerErrorMiddleware), after all
    middleware, and then still passes the exception on: the server writes the traceback to the log, TestClient shows it
    in the test. The client gets only a general phrase and an id by which the traceback is found in the log.
    """
    request_id: str = getattr(request.state, "request_id", None) or uuid.uuid4().hex[:8]
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"},
                        headers={"X-Request-ID": request_id})
```

```python title="news_hub/api.py (fragment)"
app.middleware("http")(request_context)
app.add_exception_handler(Exception, internal_error)   # a 500 gets X-Request-ID too (see internal_error)
```

The server of the step with a database that does not exist (`DATABASE_URL=sqlite+aiosqlite:////nonexistent-dir/news.db`), a request with `X-Request-ID: err42`:

```text
500 {'detail': 'Internal Server Error'} X-Request-ID: err42
```

The server log (the traceback is shortened):

```text
19:24:11 ERROR news_hub: err42 GET /api/news/count → 500 OperationalError
INFO:     127.0.0.1:37252 - "GET /api/news/count HTTP/1.1" 500 Internal Server Error
ERROR:    Exception in ASGI application
Traceback (most recent call last):
  ...
sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) unable to open database file
```

The client sees only `err42` and a general phrase; the cause is in the log next to the same id. In tests the exception still flies straight into the test (the `TestClient` default), and the response that a client would get can be seen with `TestClient(app, raise_server_exceptions=False)`. The test is `test_unhandled_error_is_500_with_request_id` in [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py).

### The log: `setup_logging` { #logging }

`logger.info(...)` prints nothing by itself: uvicorn configures only its own loggers (`uvicorn`, `uvicorn.access`). That is why `lifespan` got a call to `setup_logging()`:

```python title="news_hub/api.py (fragment)"
def setup_logging() -> None:
    """uvicorn configures only its own loggers; without this the news_hub log lines would go nowhere."""
    logger = logging.getLogger("news_hub")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
```

A few words about the `logging` module. A **logger** is an object with a name (`news_hub`) to which the code passes messages. A **handler** decides where a message goes: `StreamHandler` prints to the console. A **formatter** sets what a line looks like: time, level, logger name, text. The **level** `INFO` means "print ordinary messages and everything more serious"; `WARNING` and `ERROR` pass too.

`if not logger.handlers` is there so that a repeated run of `lifespan` (every `with TestClient(app)` in the tests) does not add a second handler and the lines are not doubled.

## The change: registration and order { #order }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../../interactive/fastapi_request_flow.html){ target=_blank }

In `api.py` three middleware are registered right after the application is created. The order matters:

```python title="news_hub/api.py (fragment)"
# Middleware: the last one registered is the outer one. The request goes request_context → rate_limit → invalidate_cache
# → endpoint, the response goes in the reverse order.
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.middleware("http")(request_context)
```

`app.middleware("http")` is the same decorator as `@app.middleware("http")` above a function, only called explicitly: the functions live in a separate module, `middleware.py`, and here you see the whole chain and its order in one place.

??? question "Think: `invalidate_cache` is registered first, `request_context` last. Which of them will meet the request first?"
    `request_context`. Every new registration **wraps** everything registered before. So the last one registered becomes the outermost: it sees the request first and the response last.

Middleware nest inside one another like the layers of an onion. The request goes inward, the response goes outward in the reverse order. Step by step, one `POST /api/news` through three layers (the id, the time and the version number are example values):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1 ["1. request_context — way in"]
        direction LR
        a1["X-Request-ID = 7f3a9c21<br>start = 0 ms"]
    end
    subgraph M2 ["2. rate_limit"]
        direction LR
        b1{"POST /api/scrape*?"} -- no --> b2["let it through<br>call_next"]
    end
    subgraph M3 ["3. invalidate_cache — way in"]
        direction LR
        c1["nothing before the endpoint<br>call_next"]
    end
    subgraph E ["4. endpoint create_news + get_db"]
        direction LR
        e1["INSERT"] --> e2["COMMIT<br>before the response"] --> e3["201"]
    end
    subgraph M3b ["5. invalidate_cache — way out"]
        direction LR
        d1{"a write and status < 400?"} -- yes --> d2["INCR news:version<br>1 → 2"]
    end
    subgraph M1b ["6. request_context — way out"]
        direction LR
        f1["X-Process-Time = 9.8ms<br>log line"]
    end
    M1 --> M2 --> M3 --> E --> M3b --> M1b

    class a1,c1,f1,b2,e1,e3 step
    class b1,d1 decision
    class e2 warning
    class d2 success
```

Let's walk through the diagram step by step:

1. `request_context` gives the request an id and starts the clock, then calls `call_next`.
2. `rate_limit` checks whether this is `POST /api/scrape*`. It is not, so it passes the request on without any work.
3. `invalidate_cache` does nothing on the way in and passes the request on at once.
4. The endpoint `create_news` does `INSERT`, and `get_db` does COMMIT before the response goes out. The response is `201`.
5. `invalidate_cache` sees that this is a write and the status is less than `400`. So the data in the database has changed, and it increases the cache version.
6. `request_context` stops the clock, adds the headers and writes the log line.

Why exactly this order:

| Layer | Why it is here |
|---|---|
| `request_context` is the outer one | its time includes all other layers; **every** response gets the headers and a log line, including a `429` from the rate limit |
| `rate_limit` is in the middle | rejects the excess as early as possible: on a `429` neither `invalidate_cache`, nor the endpoint, nor the database runs |
| `invalidate_cache` is the inner one | sees the endpoint's response right away, when COMMIT has already happened ([why it matters](cache.md#commit)) |

## The result: headers and log { #result }

The server of the step (`uvicorn news_hub.api:app`, Redis 7, an SQLite database). We send two requests to `/health`: the first without the `X-Request-ID` header, the second with our own value `step-04`:

```python
import httpx

api = httpx.Client(base_url="http://127.0.0.1:8000")
for headers in ({}, {"X-Request-ID": "step-04"}):
    response = api.get("/health", headers=headers)
    print(response.status_code, response.headers["X-Request-ID"], response.headers["X-Process-Time"])
```

??? question "Think: what will be in `X-Request-ID` in each of the two responses? And will you get the same values if you run the code again?"
    ```text
    200 dda0826d 16.0ms
    200 step-04 1.5ms
    ```

    The first response has a random id of 8 characters, the second has the one the client sent. A second run gives another random id and another time, while `step-04` stays `step-04`. Here is one more run of the same code:

    ```text
    200 2268da05 0.8ms
    200 step-04 0.3ms
    ```

In the server console there is a `news_hub` log line next to the uvicorn line:

```text
21:09:17 INFO news_hub: dda0826d GET /health → 200 16.0 ms
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
21:09:17 INFO news_hub: step-04 GET /health → 200 1.5 ms
INFO:     127.0.0.1:56614 - "GET /health HTTP/1.1" 200 OK
```

- Without the header the id is generated (`dda0826d`), with the header it is the one the client sent (`step-04`).
- The time is an example and depends on the machine; the first request after the start is usually slower than the next ones.
- The `news_hub` line has the id, and the uvicorn line does not. It is the id that connects the log with the response the client saw.

Let's go back to the [story](#story). Now the log has both the time and the mark. You find slow requests by searching for the number of milliseconds, and if a client tells you the `X-Request-ID` from their response, by the exact id.

## Middleware or `Depends` { #middleware-vs-depends }

Both run code "before the endpoint". The difference is in what they can see.

??? question "Think: the `get_db` dependency also has code “before” (open a session) and “after” (`yield`, then COMMIT). Why then were the log and the timing not made a dependency?"
    A dependency works only for the endpoints that declare it. A request to a path that does not exist (`404`) or with wrong data (`422`) never reaches the endpoint, and the dependency does not run for it. The log, however, has to see **every** request, including these. Besides, a dependency cannot add a header to a ready response.

| | Middleware | `Depends` |
|---|---|---|
| for which requests | **all**, including a `404` on a missing path and a `422` | only for endpoints that declare it |
| what it sees | the raw `Request` and the ready `Response` | parsed parameters, the body, other dependencies |
| can it change the response | yes: headers, status, its own response | no, it can only raise `HTTPException` |
| when the code "after" runs | when the response is ready, after the COMMIT in `get_db` (`scope="function"`) | after `yield` |
| in `/docs` | not visible | the parameters of the dependency are visible in the schema |

That is why the log, the timing, the limit by address and cache invalidation are middleware, while the database session, the repository and the cache as an object (`CacheDep`) are dependencies.

!!! note "Middleware in FastAPI come in two kinds"
    `@app.middleware("http")` is a function with `call_next`, as here: simple to write and read. Classes at the ASGI level (`app.add_middleware(CORSMiddleware, ...)`) are faster and also work with WebSocket, but they are harder. An example of a ready class is [FastAPI CORS Error: What It Means and How to Fix It](../../06_middleware_cache_jobs/cors.md).

**ASGI** is the standard by which a server (uvicorn) talks to a Python application (FastAPI). Middleware at the ASGI level works with the "raw" messages of this standard, so it is faster, but harder to write.

## Traps { #mistakes }

Four cases that happen with middleware most often.

### Case 1: the order got mixed up { #wrong-order }

The same application, but `request_context` is registered **first**, so now it is the innermost, and `rate_limit` is the outer one. The sixth `POST /api/scrape` in a row (the limit is 5):

```python
app.middleware("http")(request_context)      # first → innermost
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)           # last → outer
```

??? question "Think: `rate_limit` refused the sixth request with the code `429`. Will this response have `X-Request-ID`? Will there be a log line from `request_context`?"
    ```text
    429 X-Request-ID: None | X-Process-Time: None
    ```

    Neither one nor the other. Remember security from the [idea](#idea): whoever did not get past security never reaches registration.

`rate_limit` answered `429` without calling `call_next`, so the request never reached `request_context`. A response without an id, without a time, without a log line: exactly the requests that are most interesting to investigate became invisible. With the right order the same `429` has both headers:

```text
429 {'X-Request-ID': '8afd252c', 'X-Process-Time': '0.8ms', 'Retry-After': '60', 'X-RateLimit-Remaining': '0'}
```

A repeated run through `TestClient` gave the same lines (only the id and the time differ). In both cases the console has a warning from `rate_limit` itself, because it is written inside it:

```text
03:29:14 WARNING news_hub: rate limit: testclient count=6
```

`testclient` is the address that `TestClient` puts in place of the client's IP address. But with the wrong order there is no line `INFO news_hub: <id> POST /api/scrape → 429 …`: `request_context` writes it, and the request did not reach it.

**Rule:** the outermost layer is the one that must see **every** response. The last one registered is the outer one.

### Case 2: `return response` was forgotten { #no-return }

Somebody wrote their own middleware and forgot the last line:

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()


@app.middleware("http")
async def timing(request, call_next):
    response = await call_next(request)
    response.headers["X-Process-Time"] = "1.0ms"
    # forgot return response


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


client = TestClient(app, raise_server_exceptions=False)
response = client.get("/health")
print(response.status_code, response.text)
```

??? question "Think: the `/health` endpoint works correctly and returns `{"status": "ok"}`. What will the client get?"
    ```text
    500 Internal Server Error
    ```

    A function without `return` returns `None`. Instead of a response the server got "nothing" and could not send anything. In the server log, the end of the traceback:

    ```text
        await response(scope, wrapped_receive, send)
              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    TypeError: 'NoneType' object is not callable
    ```

    Note: the endpoint ran successfully. Only the layer around it broke, and the client sees a `500` on **every** request to the application.

    **Rule:** a middleware always returns a response: either the one that `call_next` gave, or its own.

### Case 3: there are no log lines { #no-logs }

You started the application in your own script, without `with TestClient(app)` and without uvicorn. Requests go through, the `X-Request-ID` headers are there, but there are no `news_hub` lines in the console.

??? question "Think: `logger.info(...)` in `request_context` is called. Where do the lines go then?"
    There is nobody to print them. The log handler is added by `setup_logging()`, and it is called by `lifespan`, the startup code of the application. Without `lifespan` the `news_hub` logger has no handler.

    **Rule:** run the application through `with TestClient(app)` or uvicorn, and in your own script configure the log yourself: `logging.basicConfig(level=logging.INFO)`. This line is also in [typical mistakes](checkpoint.md#mistakes).

### Case 4: a `500` without `X-Request-ID` { #no-id-on-500 }

`request_context` puts the header only on a response that `call_next` returned. An unhandled exception flies past, and the `500` comes without an id, exactly the response that is the hardest to find in the log later.

**Rule:** the `500` is built by the handler `app.add_exception_handler(Exception, internal_error)`, which takes the id from `request.state` ([above](#change)).

## The rule { #rule }

!!! tip "Rule"
    What concerns every request (the mark, the timing, the log, limits) goes into middleware, not into endpoints. Make outermost the layer that must see **every** response, including those that other layers returned themselves. The last one registered is the outer one.

## Summary { #summary }

1. Middleware is a function that every request and every response passes through. Endpoints know nothing about it.
2. `await call_next(request)` splits it into two halves: before the endpoint and after it. Not calling `call_next` means answering yourself.
3. `X-Request-ID` and `X-Process-Time` together with a log line let you find any request and its time.
4. Middleware nest like the layers of an onion. The last one registered is the outer one: it sees the request first and the response last.
5. Cross-cutting things (log, timing, limit, clearing the cache) go into middleware. What specific endpoints need (session, repository) goes into `Depends`.

## Check yourself { #questions }

1. A client sent a request to a path that does not exist. Will the `404` response get the `X-Request-ID` header? Why?
2. You want to add one more middleware that checks an access key and answers `401`. Where do you register it relative to `request_context`, so that refusals get into the log too?
3. Why does `setup_logging` check `if not logger.handlers`?
4. Why is `invalidate_cache` the innermost layer and not the outer one?

??? success "Answers"

    1. Yes. `request_context` is a middleware, and middleware works for **all** requests, including those for which no endpoint was found.
    2. **Before** `request_context`, that is, register it earlier than that one: then `request_context` stays outer and sees the `401` too. If you register it after, the new layer becomes the outer one, and refusals will have no id and no log line, like the `429` in [case 1](#wrong-order).
    3. `lifespan` runs at every start of the application, including every `with TestClient(app)` in tests. Without the check every start would add one more handler, and every line would be printed several times.
    4. It has to see the endpoint's response right after COMMIT, and only for requests that really reached the endpoint. The `429` responses from `rate_limit` never reach it, and that is right: there was no write.

**Next:** [FastAPI Cache Invalidation in Redis: Version Keys and INCR](cache.md). Now that every request passes through one place, we can put a cache in front of the database: identical requests will get a ready response, and `invalidate_cache` will drop it after every successful write.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request; [Advanced Middleware](https://fastapi.tiangolo.com/advanced/middleware/) — ready-made middleware.
