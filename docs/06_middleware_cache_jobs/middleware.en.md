---
title: "FastAPI Middleware Order, Custom Classes and Pure ASGI"
description: "How FastAPI middleware works: three ways to write your own, the order of execution, why the last added is outermost, what it cannot see, and when to use Depends."
---

# FastAPI Middleware Order, Custom Classes and Pure ASGI

**In short.** Middleware in FastAPI wraps the whole application: code before `call_next` sees the request, code after it sees the response. The one added last is outermost, so it runs first. For the rules of a single endpoint use `Depends`, and under heavy load write a pure ASGI class instead of `BaseHTTPMiddleware`.

> **What you will take away from this chapter.** You will see how one piece of code (a log, a processing time, a limit) can run for **every** request without a single endpoint knowing about it. First we'll do it in plain Python: a function that wraps another function. Then comes real middleware in FastAPI, in three ways, with the cost of each. After that we'll look at the order of the layers ("last added is outermost"), what middleware does not see (`500`, the end of a stream, WebSocket), the built-in middleware, and the body size limit `max_body_size`. Code: [`examples/cache_jobs/middleware_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/middleware_demo.py), [`examples/cache_jobs/plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py), [`examples/fastapi_limits/body_limits_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/body_limits_demo.py). Versions: FastAPI 0.168.1.

## Story: "Why isn't this request in the log?" { #story }

Dmytro writes the backend of News Hub, a news aggregator. Taras makes a mobile app that reads the feed from his API. One morning Taras writes: "Last night the app got an error several times. Here are the times. What happened?"

Dmytro opens the log and sees only some of the requests. He had added the log line to each endpoint by hand. But `GET /api/newz`, with a typo, ended in a `404`: there is no such endpoint, so there is no log line either. And two more endpoints, which he had added late one evening, don't write to the log at all: he forgot.

??? question "Think: where should code live if every request needs it, even a request that has no endpoint?"
    Not in the endpoints. It should stand **in front of** them, on the path of every request: the request enters this code, the code passes it on, and the response comes back out through the same code. Then nobody can "forget" it in a new endpoint, and a `404` will pass through it too.

    Such code is called **middleware**, "the layer in the middle": between the server that accepted the HTTP request and your endpoints.

## Plain Python first { #plain-python }

Let's do without FastAPI. The "app" is a function: it takes a path and returns `(status, body)`. Middleware is a function that **wraps** another function: it does something before the call, makes the call, and does something after. You already know this trick: it's a decorator.

```python title="plain_python_demo.py (excerpt)"
def router(path: str) -> tuple[int, str]:
    if path == "/news":
        return 200, "[новини]"
    if path == "/boom":
        raise RuntimeError("база недоступна")
    return 404, "немає"


def with_log(handler: Handler) -> Handler:
    def wrapper(path: str) -> tuple[int, str]:
        print(f"  log→ {path}")
        status, body = handler(path)          # pass it on, inward
        print(f"  ←log {status}")
        return status, body
    return wrapper


def with_timing(handler: Handler) -> Handler:
    ...                                       # the same: the time before and after the call


app = with_log(with_timing(router))           # log is outermost, timing is inside
```

The strings in the code are Ukrainian: `"[новини]"` is "[news]", `"база недоступна"` is "the database is unavailable", and `"немає"` is "not found".

??? question "Think: in what order will the lines `log→`, `timing→`, `←timing`, `←log` appear? And what will happen on `/boom`, where the "database" raises an exception?"
    ```text
    --- 1. middleware простим Python: функція, що загортає обробник
      log→ /news
      timing→
      ←timing 0.00ms
      ←log 200
    /news: (200, '[новини]')
      log→ /nope
      timing→
      ←timing 0.00ms
      ←log 404
    /nope: (404, 'немає')
      log→ /boom
      timing→
    /boom: виняток RuntimeError('база недоступна') — рядків «←timing» і «←log» немає
    ```

    The request goes **inward**: first the outer wrapper (`log`), then the inner one (`timing`), then the "endpoint". The response goes **outward** in the reverse order. The `404` passed through both layers, just like the `200`, so the log sees it.

    On `/boom`, though, the exception flew through both wrappers: the "after" code did not run, and there is no log line. The last line of the output says exactly that: a `RuntimeError`, and no "←timing" or "←log" lines. Remember this: FastAPI will behave the same way.

The idea works. But plain Python is only a model here. A real web server receives not a path string but an HTTP request with headers and a body, and it sends the response in chunks. Nobody wants to write such a wrapper by hand for every project.

## The problem { #problem }

A request ID, the processing time, a log line, a rate limit, compression, a `Host` check: **every** request needs them. If you copy them into the endpoints, some will be forgotten, and a `404` for a path that doesn't exist will never reach the log. Middleware exists for this kind of code. But in practice there are more questions than you might expect:

1. **How exactly do you write it?** FastAPI has three ways to write middleware, and they differ in cost and in what they can do.
2. **In what order?** The order of the layers is easy to mix up, and then the log doesn't see the refusals from the layer next to it.
3. **What does middleware not see?** Some responses it simply does not see: `500`, the end of a stream, WebSocket.

How the News Hub middleware is written and registered is shown in [step 4](../tutorials/04_middleware_redis/middleware.md). Here we'll look at how it works in general.

## How FastAPI solves it { #solution }

The same wrapper, now for real HTTP. FastAPI (more precisely Starlette, which it is built on) gives the function two arguments: `request`, the parsed request, and `call_next`, which means "pass it on, inward". What `call_next` returns is the response, and you can add to it:

```python title="middleware_demo.py (excerpt)"
async def timing_function(request: Request, call_next: CallNext) -> Response:
    start = time.perf_counter()
    response = await call_next(request)                     # everything inside: other layers, the endpoint
    response.headers["X-Process-Time"] = f"{(time.perf_counter() - start) * 1000:.1f}ms"
    return response


app.middleware("http")(timing_function)                     # the same as @app.middleware("http") above the function
```

Compare it with `with_timing` from plain Python: "before", a call to whatever is inside, "after". The only difference is that the request and the response are now real, and FastAPI itself puts the layer into the chain for **every** request.

## Why wrappers can be nested { #composition }

Taras wants the log to show the requests rejected by the limit too. Dmytro suggests two orders. In which of them will the record of the `429` disappear?

```python
def journal(app):
    def handle(allowed):
        status = app(allowed)
        events.append(status)
        return status
    return handle

def limit(app):
    def handle(allowed):
        return app(allowed) if allowed else 429
    return handle

def endpoint(allowed):
    return 200

events = []
assert limit(journal(endpoint))(False) == 429
assert events == []
assert journal(limit(endpoint))(False) == 429
assert events == [429]
```

Each wrapper takes a handler and returns a handler that is called in the same way. So its result can be passed to the next wrapper. This is **composition**. Keeping the interface while adding behavior is the idea of the **Decorator** pattern. Being able to cut off the path to the next handler makes the example a relative of **Chain of Responsibility**.

In real ASGI we pass `scope, receive, send` instead of `allowed`. An instance of a class with `async def __call__` works too. The status arrives in the `http.response.start` event through `send`. To record it, the outer layer wraps `send` and passes the event on. When the limiter has sent the `429` itself, the router, the route's dependencies and the endpoint do not run. That is why [Depends](../03_fastapi_core/dependencies.md) inside a route will not see this refusal.

### The same composition in FastAPI { #real-stack }

Dmytro tries this on ready-made layers. `add_middleware` wraps the app each time, so these two versions build the same onion:

```python
app = FastAPI()
app.add_middleware(GZipMiddleware)
app.add_middleware(TrustedHostMiddleware)
app.add_middleware(CORSMiddleware)

# the same idea without the FastAPI helper (simplified):
app = CORSMiddleware(TrustedHostMiddleware(GZipMiddleware(FastAPI())))
```

The real stack is a little longer: FastAPI adds layers of its own. Here is what `app.middleware_stack` holds after the first request (FastAPI 0.168.4, Starlette 1.11.2):

```text
ServerErrorMiddleware > ExceptionTelemetryMiddleware > AppBodyLimitMiddleware > CORSMiddleware > TrustedHostMiddleware > GZipMiddleware > ExceptionMiddleware > AsyncExitStackMiddleware > APIRouter
```

If you already know these ideas from Python, here is where they are:

| Idea | Where it is in middleware |
|---|---|
| a function as a value | `receive`, `send`, `call_next` are passed as arguments |
| a closure | `send_wrapper` remembers `start` and `send` |
| an object you can call | `__call__` in [`TimingASGI`](#three-ways) |
| composition | `self.app` is the next layer |
| polymorphism | all layers have the same call `(scope, receive, send)` |

## Mental model: an onion { #mental-model }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

An ASGI app is an asynchronous call: `await app(scope, receive, send)`. Behind the name `app` there may be a function or an object with `__call__`. **ASGI** is an agreement between the server (uvicorn) and the app: the server calls the app with a description of the request (`scope`), a "read the body" function (`receive`) and a "send the response" function (`send`). Middleware is the same kind of app: it receives the next layer in its constructor and calls it. The layers sit one inside another, like an onion: the request goes inward, and the response goes outward through the same layers in the reverse order. Exactly like `with_log(with_timing(router))`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. server (uvicorn)"]
        direction LR
        U["HTTP request"] --> SE["ServerErrorMiddleware<br>unhandled exception → 500"]
    end
    subgraph S2 ["2. your middleware: last added is outermost"]
        direction LR
        B["B (added last)"] --> C["C"] --> A["A (added first)"]
    end
    subgraph S3 ["3. ExceptionMiddleware"]
        direction LR
        EX["HTTPException, 404, 422<br>→ response"]
    end
    subgraph S4 ["4. router and endpoint"]
        direction LR
        R["route lookup<br>path_params"] --> E["dependencies, endpoint"]
    end
    S1 --> S2 --> S3 --> S4

    class U,R,E step
    class SE error
    class B,C,A warning
    class EX success
```

??? question "Think: your layers stand between `ServerErrorMiddleware` and `ExceptionMiddleware`. What does that mean for a `404` and for a `500`?"
    Three conclusions from this diagram:

    1. **Middleware runs before routing.** It doesn't know which endpoint will run, and it has no `path_params`.
    2. **`HTTPException` is handled inside**, in `ExceptionMiddleware`. So your middleware sees a `404` as an ordinary response.
    3. **An unhandled exception flies through all your layers** up to `ServerErrorMiddleware`, which stands outside. So your middleware does not see a `500` as a response, just like `/boom` in plain Python.

## Three ways to write it { #three-ways }

[`examples/cache_jobs/middleware_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/middleware_demo.py) writes a processing time header in three ways:

```python title="middleware_demo.py (excerpt)"
async def timing_function(request: Request, call_next: CallNext) -> Response:        # 1. a function
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time"] = f"{(time.perf_counter() - start) * 1000:.1f}ms"
    return response
app.middleware("http")(timing_function)


class TimingBase(BaseHTTPMiddleware):                                                # 2. a class with dispatch
    async def dispatch(self, request: Request, call_next: CallNext) -> Response:
        ...                                                                          # the same body
app.add_middleware(TimingBase)


class TimingASGI:                                                                    # 3. pure ASGI
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":                       # websocket, lifespan: pass through as is
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":  # the headers can still be changed
                elapsed = (time.perf_counter() - start) * 1000
                message.setdefault("headers", []).append((b"x-time-to-headers", f"{elapsed:.1f}ms".encode()))
            await send(message)

        await self.app(scope, receive, send_wrapper)
app.add_middleware(TimingASGI)
```

`@app.middleware("http")` is a shortcut: the decorator wraps the function in `BaseHTTPMiddleware`. The first two ways both get a `Request` and `call_next`, while pure ASGI sees the raw protocol messages: `http.response.start` with the headers, and every `http.response.body`.

All three layers do visible work, they set a header:

```text
--- 1. той самий middleware трьома способами
function X-Process-Time=7.1ms  X-Time-To-Headers=None
base     X-Process-Time=1.5ms  X-Time-To-Headers=None
asgi     X-Process-Time=None  X-Time-To-Headers=1.4ms
```

??? question "Think: the result is the same. Then why have three ways? Do they differ in cost?"
    They do. The demo runs 3000 requests straight into ASGI, without a network, with each of the ways ("мкс на запит" means "µs per request", and the number in brackets is the extra cost compared with the app without middleware):

    ```text
    --- 2. ціна шару: 3000 запитів напряму в ASGI
    none         46 мкс на запит  (+0 мкс до застосунку без middleware)
    function    188 мкс на запит  (+141 мкс до застосунку без middleware)
    base        191 мкс на запит  (+145 мкс до застосунку без middleware)
    asgi         56 мкс на запит  (+10 мкс до застосунку без middleware)
    ```

    The absolute numbers depend on the machine (another run gave `+96`, `+102` and `+9` µs), but the ratio between them does not: `call_next` passes the response through an extra stream of messages, and that is several times more expensive than pure ASGI. For an API where a database query takes milliseconds, a hundred microseconds don't matter. But when there are five layers and the service answers from a cache, the difference is already noticeable.

| | `@app.middleware("http")` | `BaseHTTPMiddleware` | pure ASGI |
|---|---|---|---|
| writing and reading it | the simplest | simple, has `__init__` for parameters | harder: messages, `send_wrapper` |
| sees | `Request`, a ready `Response` (headers, status) | the same | every message: headers, body chunks, `more_body` |
| WebSocket | no | no | yes (`scope["type"] == "websocket"`) |
| `contextvars` | changes made inside are not visible to outer layers | the same | work |
| cost | ~+140 µs in the demo | ~+145 µs | ~+10 µs |
| when to use | log, headers, limits in the app | the same, with parameters | library layers, streaming, WebSocket, the hot path |

The Starlette documentation warns directly about `contextvars`: changes to a `ContextVar` inside `BaseHTTPMiddleware` do not propagate outward. A `ContextVar` is a variable from the standard library that has its own value for each request. This matters for tracing and log correlation, which keep the request id in a `ContextVar`.

**A rule to start with:** write a function with `@app.middleware("http")`. Move to pure ASGI when you hit its limits: streaming, WebSocket, the cost per request.

## Order: last added is outermost { #order }

In plain Python the order was visible in the code: `with_log(with_timing(router))`. In FastAPI the layers are added one by one, and you have to remember the order:

```python title="middleware_demo.py (excerpt)"
app.middleware("http")(layer("A"))       # first
app.add_middleware(ClassLayer)          # second: the decorator and add_middleware go into one list
app.middleware("http")(layer("B"))       # last → outermost
```

??? question "Think: A was added first, B last. Which of them will see the request first?"
    B. Each new layer wraps everything that was there before it, like `with_log(...)` around a wrapper that is already built:

    ```text
    --- 3. порядок: останній зареєстрований — зовнішній
    B→ C→ A→ ендпоінт ←A ←C ←B
    app.user_middleware: ['BaseHTTPMiddleware(middleware)', 'ClassLayer', 'BaseHTTPMiddleware(middleware)']
    ```

    (`C` is `ClassLayer`, and `ендпоінт` is the endpoint.) The decorator and `add_middleware` write to one list, `app.user_middleware`. Starlette inserts each new layer **at the start** of the list, that is, on the outside.

How to choose the order:

- **Outermost**: whatever must see every response, including those that other layers returned themselves: the request ID and the log, [FastAPI CORS Error: What It Means and How to Fix It](cors.md#errors).
- **Next**: whatever can answer by itself without letting the request in: `TrustedHost`, the rate limit, the body size check.
- **Closer to the endpoint**: whatever depends on the result: cache invalidation after a successful write.

What happens if you put the log inside the rate limit is shown in [step 4](../tutorials/04_middleware_redis/middleware.md#wrong-order): the `429` responses are left without an ID and without a log line.

## What middleware does not see { #blind-spots }

The demo has a route `/items/{item_id}`: `7` exists, `0` is a `404` through `HTTPException`, `13` is an unhandled exception. And there is a route `/guarded`, where **the middleware itself** raises `HTTPException(401)`. The middleware prints what it sees before `call_next` and after it.

??? question "Think: what will the middleware see on each of the four requests? Especially on `/items/13` and `/guarded`."
    In the output `до` means "before" and `після` means "after":

    ```text
    --- 4. чого middleware не бачить
    GET /items/7   → 200 X-Process-Time=2.4ms | {"id":7}
        до: path_params={} route=None
        після: 200 path_params={'item_id': '7'} route=/items/{item_id} _StreamingResponse
    GET /items/0   → 404 X-Process-Time=0.9ms | {"detail":"немає"}
        до: path_params={} route=None
        після: 404 path_params={'item_id': '0'} route=/items/{item_id} _StreamingResponse
    GET /items/13  → 500 X-Process-Time=None | Internal Server Error
        до: path_params={} route=None
    GET /guarded   → 500 X-Process-Time=None | Internal Server Error
        до: path_params={} route=None
    ```

    Four surprises, one by one below.

- **Before `call_next` there is no route yet.** `path_params` is empty and `scope["route"]` is `None`. After `call_next` the router has already written them into the shared `scope`, so you can take the path template (`/items/{item_id}`) for metrics. But middleware cannot make a **"let in or not" decision based on the route**. That is what a dependency is for.
- **A `404` from `HTTPException`** looks like an ordinary response to the middleware: it was built inside.
- **An unhandled exception (`/items/13`)** does not come back from `call_next` as a response, it is **raised**. The code after `call_next` does not run: no header, and no "after" line in the log. So the very requests that matter most for an investigation disappear from the log. This is the same `/boom` as in [plain Python](#plain-python), and these are the very requests Dmytro could not find.
- **`HTTPException` in the middleware itself (`/guarded`)** gives a `500`, not a `401`. `ExceptionMiddleware` stands inside and does not catch an exception from an outer layer. Middleware that wants to refuse **returns** a response (`JSONResponse(status_code=401, ...)`) instead of raising an exception.

??? question "Think: how do you get the `500`s into the log after all, while `ServerErrorMiddleware` still builds the `500` response for the client as before?"
    Wrap `call_next` in `try/except`, write the record and raise the exception again:

    ```python title="middleware_demo.py (excerpt)"
    try:
        return await call_next(request)
    except Exception as error:                        # record it and raise it again: ServerErrorMiddleware will make the 500
        print(f"    журнал: {request.method} {request.url.path} → виняток {type(error).__name__} ...")
        raise
    ```

    ```text
        журнал: GET /boom → виняток RuntimeError за 1.6ms
    GET /boom з try/except у middleware → 500
    ```

    The line that starts with `журнал` ("log") is the trace we wanted: the method, the path, the exception and the time.

    `raise` without arguments raises the same exception again. The middleware doesn't "swallow" the error and doesn't invent its own response, it only leaves a trace in the log.

### The response body and streaming { #streaming }

**Streaming** is a response that the server sends in chunks while it is still computing the rest (`StreamingResponse`, SSE, large files).

```text
    тип відповіді в call_next: _StreamingResponse | є .body: False
--- 5. стрімінг: функція бачить лише заголовки, ASGI — кінець тіла
function заголовок: 2.4ms | тіло прийшло за 308ms
asgi     заголовок: 2.4ms | тіло прийшло за 306ms | ASGI до останнього шматка: 304ms
```

The first line shows the type of the response in `call_next` and whether it has `.body` (it does not). The last two show when the header was set, when the whole body arrived and, for ASGI, the time to the last chunk.

`call_next` always returns a `_StreamingResponse`, even for ordinary JSON, and it has no `.body`. To read the body, you have to go through `body_iterator` and then build a new response. Then the whole response ends up in memory, and with real streaming the client gets nothing until the end.

??? question "Think: the endpoint streams three chunks, 100 ms each. Why did the function middleware set `X-Process-Time: 2.4ms` and not ~300 ms?"
    Because it got the response from `call_next` as soon as the **headers** were ready, and the `X-Process-Time` header has to leave before the body. The time to the last chunk (304 ms) is visible only in pure ASGI, where you can wait for `more_body=False`. For SSE, file downloads and long responses, the "processing time" from function middleware means only the time to the first byte.

### WebSocket { #websocket }

```text
--- 6. WebSocket: @app.middleware('http') його не бачить
middleware бачив: ['http /']
```

The second line lists what the middleware saw: only the `http` request, no WebSocket. `BaseHTTPMiddleware` passes everything except `scope["type"] == "http"` through unchanged. Limits, logs and checks for WebSocket are the job of a pure ASGI layer or of the endpoint's own code ([What kinds of API there are](../01_http_and_rest/api_styles.md#security)).

## Middleware or a dependency { #middleware-vs-depends }

??? question "Think: admin endpoints must check a token. Should you write that in middleware with `if request.url.path.startswith("/api/admin")` or as a dependency?"
    As a dependency. Middleware doesn't know the route (see [above](#blind-spots)), so a prefix check is a string comparison before routing. A new admin route without this prefix goes through unchecked. `/API/admin` and `//api/admin` get past the check too: FastAPI itself answers them with `404`, but if a proxy or another layer normalizes the path after the check, there is no protection. A dependency runs for the route that was found, sees the parsed parameters, and its `HTTPException` is handled properly.

The main table is in [step 4](../tutorials/04_middleware_redis/middleware.md#middleware-vs-depends). The short rule: middleware is for things that concern **every request, whatever the route** (log, request ID, headers, compression). A dependency is for things that need **the route or parsed data** (user, permissions, database session). If all endpoints need a dependency, attach it at the level of the app or a router: `FastAPI(dependencies=[...])`, `APIRouter(dependencies=[...])` ([Dependencies](../03_fastapi_core/dependencies.md#levels)). Then it still runs only for routes that were found, and still sees the `HTTPException` handlers.

## Built-in middleware { #builtins }

Some typical layers you don't have to write: Starlette and FastAPI already have them.

```text
--- 7. вбудовані: GZip, TrustedHost, HTTPSRedirect
GET /small Accept-Encoding: gzip → content-encoding=None, байтів у мережі=25, після розпакування=25
GET /big   Accept-Encoding: gzip → content-encoding=gzip, байтів у мережі=476, після розпакування=3701
GET /big    без gzip у запиті → content-encoding=None, байтів=3701
Host: api.example.com   → 200 {"text":"коротко"}
Host: news.example.com  → 200 {"text":"коротко"}
Host: evil.test         → 400 Invalid host header
http://…/api/news?page=2 → 307 Location: https://api.example.com/api/news?page=2
https://…/api/news → 200
```

In this output `байтів у мережі` is "bytes on the network", `після розпакування` is "after decompression", and `без gzip у запиті` is "no gzip in the request".

??? question "Think: why didn't `GZipMiddleware` compress `/small`, although the client asked for gzip?"
    Because the response is shorter than `minimum_size=500` bytes. Compressing 25 bytes is pointless: the gzip headers and the CPU work cost more than you save. `/big`, on the other hand, shrank from 3701 to 476 bytes.

| Middleware | What it does | Details |
|---|---|---|
| `GZipMiddleware(minimum_size=500)` | compresses the response if the client sent `Accept-Encoding: gzip` | does not compress anything under `minimum_size` bytes; `text/event-stream` is excluded by default. The JSON shrank from 3701 to 476 bytes |
| `TrustedHostMiddleware(allowed_hosts=[...])` | `400 Invalid host header` for a foreign `Host` | supports `*.example.com`; protects against a forged `Host` in links (password reset) and against cache poisoning |
| `HTTPSRedirectMiddleware` | `http://` → `307` to `https://` with the same path and query | behind a proxy that terminates TLS, the app sees `http` and will loop if it does not trust `X-Forwarded-Proto` |
| `CORSMiddleware` | CORS headers and preflight | [a separate chapter](cors.md) |
| `RequestBodyLimitMiddleware(max_body_size=...)` | `413` for a body that is too large | is in Starlette 1.10; in FastAPI 0.164+ `max_body_size` is more convenient, with different limits for routers and endpoints ([below](#body-limit)) |
| `SessionMiddleware` | a signed cookie with the session | needs `itsdangerous`; a JWT API doesn't need it. The signature protects against forgery, not against reading: the cookie decodes to `{"visits": 1}`. Don't put secrets there; in Django, by default, the cookie holds only a key, and the data is in the database |
| `OpenTelemetryMiddleware` | request tracing (a span for every request) | needs `opentelemetry-api`; marked as experimental in Starlette 1.11 |

Much of this can also be done in nginx: compression, HTTPS, body size, the `Host` check. There is no need to do it twice. Choose one place and write down which one.

### Third-party packages { #third-party }

Before you install a package, look at the date of its last release. The state of PyPI on December 24, 2026:

| Package | What for | Last release |
|---|---|---|
| `asgi-correlation-id` | request id in the logs | 5.0.1, June 2026 |
| `slowapi` | rate limit | 0.1.10, June 2026 |
| `starlette-context` | request data available anywhere in the code | 0.5.1, February 2026 |
| `starlette-prometheus` | metrics | 0.10.0, September 2024 |
| `fastapi-cache2` | the `@cache` decorator | 0.2.2, July 2024 |
| `starlette-csrf` | CSRF for forms with cookies | 3.0.0, June 2023 |
| `asgi-ratelimit` | rate limit | 0.10.0, December 2022 |

!!! warning "An old package drags in old dependencies"
    `pip install "fastapi-cache2[redis]"` installed `redis` 4.6.0, which has no `aclose()`, a method from modern examples. And without `jinja2` installed separately, the package did not import at all with the new Starlette. That is why the cache in this book is written [on `redis-py` itself](caching.md).

## Request body limit: `max_body_size` { #body-limit }

Limiting the body size is a typical job for middleware: stop the request before the app reads it into memory. Otherwise a client will send a gigabyte, and the server will obediently read it.

Starlette 1.10 has `RequestBodyLimitMiddleware` for this. Since FastAPI 0.164 the same limit is set with the `max_body_size` parameter on the app, `APIRouter`, `include_router()` or an endpoint, so different routes can have different limits ([Request Body Limits](https://fastapi.tiangolo.com/advanced/request-body-limits/)). FastAPI 0.165 added `form_limits` for forms.

The code is in [`examples/fastapi_limits/body_limits_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/body_limits_demo.py):

```python
app = FastAPI(max_body_size=1 * KiB)                              # the app's limit
uploads = APIRouter(prefix="/uploads", max_body_size=100 * KiB)   # the uploads router has a larger one


@uploads.post("/small", max_body_size=10 * KiB)                   # the endpoint has its own
def upload_small(file: Annotated[bytes, File()]) -> dict[str, int]: ...


@app.post("/notes", max_body_size=100 * KiB, form_limits={"max_fields": 3, "max_part_size": 2 * KiB})
def create_note(title: Annotated[str, Form()], text: Annotated[str, Form()]) -> dict[str, int]: ...
```

??? question "Think: a client sent 2 KiB of **invalid** JSON to an app with a 1 KiB limit. What will come back: a `422` from Pydantic or a `413`?"
    A `413`. The limit fires while the body is still being read, so it never gets to parsing. The output has three groups: the app's limit (1 KiB), a router (100 KiB) and an endpoint (10 KiB) with inheritance, and `form_limits`. The invalid JSON is the last line of the first group:

    ```text
    Ліміт застосунку (1 КіБ) — POST /items:
      JSON на 100 байтів                                   → 200 {"fields":1}
      JSON на 2 КіБ                                        → 413 Content Too Large
      2 КіБ шматками, без Content-Length                   → 413 {"detail":"Content Too Large"}
      невалідний JSON на 2 КіБ (Pydantic до нього не дійде) → 413 Content Too Large

    Роутер (100 КіБ) і ендпоінт (10 КіБ) — успадкування:
      POST /uploads/      файл 50 КіБ                      → 200 {"size":51200}
      POST /uploads/small файл 50 КіБ                      → 413 Content Too Large
      POST /uploads/small файл 5 КіБ                       → 200 {"size":5120}

    form_limits (max_fields=3, max_part_size=2 КіБ) — POST /notes:
      2 поля                                               → 200 {"title":1,"text":1}
      5 полів                                              → 400 {"detail":"Too many fields. Maximum number of fields is 3."}
      поле text на 3 КіБ                                   → 400 {"detail":"Field exceeded maximum size of 2KB."}
    ```

What we can see:

- **The limit counts the whole body**, not a single field: 2 KiB of invalid JSON gets a `413`, not a `422`, because it never gets to parsing.
- **It works without `Content-Length` too:** FastAPI counts the bytes it has read. The response is slightly different: with the header the size is known in advance, and the `413` comes as text; with chunks the limit fires during reading, and the `413` comes as JSON `{"detail": ...}`. What matters to the client is the code, not the body.
- **Inheritance:** `None` (the default) means "the same as whatever contains me"; an endpoint can set either a smaller or a larger limit. If it is not set anywhere, the body is unlimited.
- **`form_limits`** limits form parsing (`Form`, `File`, `UploadFile`): `max_fields` and `max_files` are 1000 by default, `max_part_size` (the size of a text field) is 1 MiB. Going over gives a `400`, not a `413`. File size is limited only by `max_body_size`.

**Trap: middleware that reads the body.** Middleware runs before the route is chosen, so `await request.body()` in it is subject to the limit of the **app**, not of the router. Here a 50 KiB file gets a `413`, although the router allows 100 KiB:

```text
Middleware, що читає тіло, читає його ДО вибору маршруту — для нього діє ліміт застосунку:
  POST /upload файл 50 КіБ (роутер дозволяє 100 КіБ)   → 413 Content Too Large
```

If such middleware has to let large uploads through, the FastAPI documentation advises making the app's limit large and putting the small limits on the endpoints.

News Hub accepts only JSON, so it has one limit, 1 MiB for the whole app, from [step 8](../tutorials/08_security/security_tests.md#body-limit). nginx has the same limit (`client_max_body_size 1m`, step 11). The limit in the app does not depend on the proxy: it also works in tests and when you run `uvicorn` directly.

## In News Hub { #news-hub }

There are three middleware functions in [`steps/04_middleware_redis/news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py): `request_context` (outermost: `X-Request-ID`, `X-Process-Time`, the log), `rate_limit` (answers `429` itself, without raising exceptions) and `invalidate_cache` (closest to the endpoint: sees the status after COMMIT). They are registered in the reverse order:

```python title="steps/12_ci_cd/news_hub/api.py (excerpt)"
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.middleware("http")(request_context)
```

??? question "Think: `request_context` is registered last. Where will it be in the onion, and why is that right for the log?"
    Outermost. Then it also sees the `429`s that `rate_limit` returns itself without letting the request in, and Dmytro's log finally contains every refusal. If `request_context` had been added first, it would be the innermost one, and the `429`s would pass it by.

Each of them is explained in [step 4](../tutorials/04_middleware_redis/middleware.md) and [rate limit](../tutorials/04_middleware_redis/rate_limit.md). What on this page applies to News Hub:

- `request_context` has no `try/except` around `call_next`: an unhandled exception in an endpoint will give a `500` **without** a log line from `request_context` and without `X-Request-ID`. uvicorn itself will write the traceback, but without the request id.
- All three are functions that go through `BaseHTTPMiddleware`. For an aggregator with dozens of requests per minute that is enough.
- News Hub leaves compression, HTTPS and the body limit to nginx ([step 11](../tutorials/11_compose_deploy/nginx_real_ip.md#nginx-rest)).
- Middleware does not get dependencies through `Depends`, so it takes shared resources (the Redis client for the limit and the cache) from `request.app.state` (with the function `get_redis(request)`), where `lifespan` puts them. Endpoints get the same client through a typed dependency, `RedisDep = Annotated[Redis, Depends(get_redis)]`. Why it is so, and what the newer `Depends(..., scope="lifespan")` offers, is in [The lifecycle of dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `raise HTTPException(401)` in middleware | `500 Internal Server Error` | `return JSONResponse(status_code=401, ...)` |
| logging after `call_next` without `try/except` | `500`s don't get into the middleware log | `try/except`: write the record and `raise` |
| checking permissions in middleware with `request.url.path.startswith(...)` | a new route without the prefix stays open; so does a path that is normalized after the check | a dependency on the router |
| `await response.body()` or reading `body_iterator` in middleware | streaming stops being streaming, memory | pure ASGI with `send_wrapper` |
| `X-Process-Time` for streaming | shows the time to the headers | measure in ASGI until `more_body=False` |
| the log was added **first** | becomes the innermost layer and doesn't see `429`/`400` from the outer layers | the log goes last in `add_middleware` |
| request state in a `self` attribute of an ASGI class | one instance for all requests: the state gets mixed up | local variables in `__call__` or `scope["state"]` |
| `HTTPSRedirectMiddleware` behind a proxy with TLS | an endless redirect | redirect in the proxy, or trust `X-Forwarded-Proto` from your own proxy |

## Debugging { #debugging }

- **Order:** print `app.user_middleware`. It is a list from the outside in (after everything has been added). `ServerErrorMiddleware` and `ExceptionMiddleware` are not in it: Starlette adds them itself, at the edges.
- **Did the request reach the endpoint:** a temporary `print` before and after `call_next` in every layer, like `layer()` in the demo. A chain `B→ C→ A→` without `ендпоінт` ("endpoint") shows at once who answered by itself.
- **A `500` without details:** run `TestClient(app)` with `raise_server_exceptions=True` (this is the default). The exception will show up in the test with a full traceback.
- **Streaming "hangs":** check whether some layer collects the whole body. The suspects are the ones that read `response.body` or `body_iterator`.

## Security { #security }

- **Middleware does not replace authorization.** A path prefix check is a string comparison before routing, and getting around it is easier than it seems. Permissions are checked by route dependencies ([Part VIII](../08_security/README.md)).
- **`X-Request-ID` from the client** is text from a user. Limit its length and character set before you write it to the log: otherwise someone can forge log lines.
- **The log must not contain secrets:** the `Authorization` header, cookies, a body with a password. Middleware sees them all.
- **`TrustedHostMiddleware`** (or `server_name` in nginx) shuts out attacks that use a forged `Host`.
- **Compressing responses that hold secrets** next to data controlled by an attacker opens a side channel (BREACH). For a JSON API with tokens in the headers, not in the body, the risk is small, but it is worth knowing about.

## Questions { #questions }

1. Three middleware were added in the order A, B, C. In what order will they see the request and the response?
2. Why does `raise HTTPException(401)` in middleware give a `500`?
3. What does a middleware function see when the endpoint raises `RuntimeError`?
4. Why is `request.path_params` empty before `call_next`?
5. Why doesn't `X-Process-Time` show the full time for a `StreamingResponse`?
6. When is it worth writing pure ASGI instead of `@app.middleware("http")`?
7. Why is a dependency at the router level better than middleware for checking permissions?

??? success "Answers"

    1. Request: C → B → A → endpoint; response: A → B → C. Last added is outermost.
    2. `ExceptionMiddleware`, which turns `HTTPException` into a response, stands inside. An exception from an outer layer flies up to `ServerErrorMiddleware`, and that one answers `500`.
    3. Nothing in the form of a response: `call_next` raises the exception. The code after it will not run unless you wrap the call in `try/except`.
    4. Middleware runs before the router, and it is the router that fills in `path_params`.
    5. `call_next` returns the response as soon as the headers are ready. The body is streamed after the middleware has already set the header.
    6. When you need WebSocket, the exact time to the end of the body, work with a stream without buffering, `contextvars`, or minimal overhead.
    7. It runs only for a route that was found, sees the parsed parameters and the user, and its `HTTPException` is handled properly.

## Reference { #reference }

| What | How |
|---|---|
| a middleware function | `@app.middleware("http")`, `async def f(request, call_next)` |
| a class with parameters | `class X(BaseHTTPMiddleware)` + `app.add_middleware(X, ...)` |
| pure ASGI | `__call__(scope, receive, send)`, `send_wrapper` |
| order | last added is outermost; the list is `app.user_middleware` |
| refuse from middleware | `return JSONResponse(...)`, not `raise HTTPException` |
| a `500` into the log | `try: return await call_next(request)` / `except: ...; raise` |
| body limit | `FastAPI(max_body_size=...)`, `APIRouter(max_body_size=...)`, `@app.post(..., max_body_size=...)` |

## What's next { #next }

[FastAPI CORS Error: What It Means and How to Fix It](cors.md) is the most common built-in middleware, and you will see why it is placed outermost. Then comes [Redis for an API](redis_basics.md): the storage that holds the cache, the limits and the queues of this part.

**Sources:** [Starlette — Middleware](https://starlette.dev/middleware/) (sections "BaseHTTPMiddleware", "Pure ASGI Middleware"); FastAPI — [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/), [Advanced Middleware](https://fastapi.tiangolo.com/advanced/middleware/); [ASGI — HTTP & WebSocket spec](https://asgi.readthedocs.io/en/latest/specs/www.html); [OWASP — Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).
