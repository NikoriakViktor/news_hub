---
title: "FastAPI Middleware Example: Logging, Order and CORS"
description: "A FastAPI middleware example: code before and after every request, timing and logging, the order of layers, ready-made CORS and GZip, compared with Django."
---

# FastAPI Middleware Example: Logging, Order and CORS { #middleware }

**In short.** Middleware is code that runs before and after every request: it measures time, writes a log, adds headers. In FastAPI it is a function with the `@app.middleware("http")` decorator that calls `call_next(request)`. The middleware added last sees the request first.

> The [“Zero to Hero: Notes”](index.md) route · chapter 12 of 24 · [← 11+. Django ORM and SQLAlchemy](11b_whole_project.md) · [13. Redis: Cache →](13_cache.md)
> Code: [`mw_01_middleware/notes_app/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_01_middleware/notes_app/middleware.py), [`mw_01_middleware/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_01_middleware/notes_app/main.py), [`mw_02_builtin/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_02_builtin/notes_app/main.py), Django for comparison: [`django_mw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/django_mw).
> Theory: [Middleware](../06_middleware_cache_jobs/middleware.md), [the order of middleware](../06_middleware_cache_jobs/middleware.md#order), [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md).

> **What you will take away from this chapter.** You will write your first **middleware**: a function that FastAPI calls before and after the endpoint for every request. You will see the “onion”: in what order the middleware layers see the request and the response, and why middleware works even when FastAPI answers `404` by itself. You will find out that the console log that has been with you since the first chapter is middleware too. You will see the same three middleware in Django and compare the two models. Then you will connect ready-made middleware, CORS for the web frontend and GZip for compression, and catch a trap with their order that shows up only in the response headers.

## Where we are { #where }

After [chapter 11](11_migrations.md) the notes live in an SQLite database, Alembic migrations manage the database schema, and a note has got a `content` field. The endpoints in `routers/notes.py` have not changed since [chapter 7](07_project.md): only the storage under them changed. (If you read [chapter 11+](11b_whole_project.md), it had the whole Django project in SQLAlchemy; the route goes on with the same notes API from `db_04_alembic`.)

Now what changes is not the storage and not the endpoints, but what is **around** them.

## Story: “How long does it take, and which request was it?” { #story }

Taras writes to Dmytro:

“Sometimes the list of notes takes a long time to open. I can't tell: is it the network or your server? And when something breaks, I don't know how to explain to you *which exactly* request broke. ‘I pressed save around half past two’ is not much of a description.”

Dmytro thinks: **every** response needs two headers:

- `X-Process-Time`: how many milliseconds the server spent handling the request (without the network);
- `X-Request-ID`: a short number of the request. Taras writes “request `b5aad63c`” in a bug report, and Dmytro finds that number in the server console.

There are five endpoints, plus `/health`. Plus the ones that will appear later.

??? question "Think: what if you add a stopwatch and a request number to every endpoint? What would come of it?"
    Six copies of the same code. Somebody will surely add the seventh endpoint without them. And requests that FastAPI rejects by itself never reach an endpoint: there is no such address (`404`), a parameter has the wrong type (`422`). These are exactly the requests that are the hardest for Taras to explain, and they would have no headers.

    What is needed is **one** place that every request passes through: both before FastAPI decides which function to call, and after the response is ready.

## Idea: the checkpoint at the entrance of a business centre { #idea }

Imagine a business centre with a dozen offices. At the entrance there is a checkpoint: a guard writes down the time you came in and gives you a numbered visitor card. You go to an office (the endpoint), do your business and come back. On the way out the guard writes down the time and takes the card.

The guard does not care which office you visited. He works the same way for everyone, even for someone who came to an office that does not exist and left right away.

There can be several checkpoints: a metal detector frame, then the reception. Then you go in through the frame and then the reception, and you go out the other way round: the reception, then the frame. This is an **onion**: layers that the request passes from the outside to the inside, and the response from the inside to the outside.

??? question "Think: why is the order of the checkpoints reversed on the way out?"
    Because each checkpoint **wraps** everything that is inside it. The frame will not let you out until you have left the reception: the reception is inside the frame. Whoever is closer to the door sees you first on the way in and last on the way out.

## Theory: middleware is a function around the endpoint { #theory }

**Middleware** is a function that FastAPI calls for **every** HTTP request. It receives the request and `call_next`, which means “pass the request further” (in the sketch below, `назва` stands for any function name):

```python
async def назва(request, call_next):
    ...                                   # BEFORE: the request has not reached the endpoint yet
    response = await call_next(request)   # further: the next middleware → … → the endpoint
    ...                                   # AFTER: there is a response already, headers can be added
    return response
```

| Part | What you can do there | What is visible there |
|---|---|---|
| BEFORE `call_next` | read headers, the address, the method; put something into `request.state`; return a response right away (and then the endpoint is not called) | only the request; **the route is not known yet** |
| `await call_next(request)` | — | here FastAPI looks for the route, solves the dependencies, checks the data, calls the endpoint |
| AFTER `call_next` | add headers, write to the log, measure the time | the ready response: status, headers |

Middleware is `async def`, because `call_next` has to be awaited (`await`). The endpoints stay ordinary `def`.

`request.state` is the “pocket” of a request: middleware puts values there, and the endpoint and dependencies of the same request can read them (`request.state.request_id`).

### The onion: the order of layers { #order }

The rule in FastAPI is this: **the middleware connected last is the outermost one**. It sees the request first and the response last.

```mermaid
flowchart LR
    client(["client"]) -->|request| log["request_log<br>connected 3rd"]
    log --> rid["add_request_id<br>connected 2nd"]
    rid --> pt["add_process_time<br>connected 1st"]
    pt --> ep["endpoint"]
    ep -.->|response| pt
    pt -.-> rid
    rid -.-> log
    log -.-> client
    class log,rid,pt step;
    class ep success;
    class client decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Why it is so: every new `app.middleware(...)` **wraps** the whole application assembled before it. The last wrapping is the outermost.

### Middleware also sees what FastAPI rejected by itself { #sees-everything }

The search for the route happens **inside** `call_next`. That is why middleware receives every request: both `GET /notes/1` and `GET /nope`, to which FastAPI answers `404 {"detail": "Not Found"}` without a single line of our code.

Check it yourself: in middleware, before `call_next` there is no route in `request.scope` yet, and after it there is (`ДО` means “before”, `ПІСЛЯ` means “after”):

```text
route ДО call_next: None | ПІСЛЯ: /notes
```

??? question "Think: what does this mean for dependencies? Could the stopwatch be a dependency?"
    A dependency is called only when the route has already been found and the input data checked. For `GET /nope` and for `GET /notes?limit=0` (`422`) no dependency is called, and there will be no header. Besides, a dependency finishes its work before FastAPI assembles the response, so it knows neither the status nor the full time. For “every request, always” you need middleware.

### A discovery: middleware has been with you since the first chapter { #reveal }

Remember the lines that the server console has been printing since [chapter 1](01_first_api.md):

```text
──► GET /notes/2
    ендпоінт get_note(note_id=2)
◄── 200 GET /notes/2 · 1.2 мс
```

They are printed by the `log_requests` function from the file `request_log.py`. Until now you took it for a “helper file you don't need to understand”. Now you can open it: inside is the same `@app.middleware("http")`, with `call_next`, BEFORE and AFTER. The `──►` line is BEFORE, the `◄──` line is AFTER, and the note `FastAPI відповів сам` (“FastAPI answered by itself”) appears when none of our functions was called between them. You have been using middleware for eleven chapters in a row.

## Code change: `middleware.py` { #change }

A new file in the step [`mw_01_middleware`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_01_middleware) holds two middleware:

```python
async def add_process_time(request: Request, call_next) -> Response:
    """The X-Process-Time header: how many milliseconds the server spent on the request (without the network)."""
    log_layer("middleware add_process_time: ДО — запускаємо секундомір")
    start = time.perf_counter()
    response = await call_next(request)
    ms = (time.perf_counter() - start) * 1000
    response.headers["X-Process-Time"] = f"{ms:.1f}ms"
    log_layer(f"middleware add_process_time: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
    return response


async def add_request_id(request: Request, call_next) -> Response:
    """The X-Request-ID header: a request number to find it in the logs. If the client sent its own, we take it."""
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:8]
    request.state.request_id = request_id         # the endpoint and dependencies can read request.state.request_id
    log_layer(f"middleware add_request_id: ДО — номер запиту {request_id}")
    response = await call_next(request)
    response.headers["X-Request-ID"] = request_id
    log_layer("middleware add_request_id: ПІСЛЯ — дописали X-Request-ID")
    return response
```

The log messages mean: `запускаємо секундомір` is “starting the stopwatch”, `дописали` is “added”, `номер запиту` is “request number”.

| Line | What it is for |
|---|---|
| `time.perf_counter()` | a clock for measuring intervals: it does not jump when the system changes its time |
| `request.headers.get("X-Request-ID") or uuid4().hex[:8]` | if the client already has its own number (for example, Taras generates it in the app), we take it; if not, we create 8 characters |
| `response.headers[...] = ...` | adds a header to a response that is already ready; this is only possible AFTER `call_next` |
| `log_layer(...)` | a new helper in `request_log.py`: it prints a middleware line but does not count it as “an endpoint was called”, so the note “FastAPI answered by itself” stays honest |

## Code change: `main.py` { #change-main }

```python
# The same as the @app.middleware("http") decorator above a function. The last one connected is the outermost.
app.middleware("http")(add_process_time)     # 1st: closest to the endpoint
app.middleware("http")(add_request_id)       # 2nd: wraps add_process_time
log_requests(app)                            # 3rd: the outermost, prints ──► and ◄── (see request_log.py)
```

`app.middleware("http")(function)` is the same decorator `@app.middleware("http")`, only written as a call: this way the functions can be kept in a separate file, and the order is visible in one place.

Notice: `log_requests(app)` has moved **lower**. In the previous steps it stood right after `FastAPI()`. Now it is connected last, so that it is the outermost and prints `──►` before all the other layers.

## Result { #result }

```bash
fastapi dev --port 8441
```

```text
$ curl -i http://127.0.0.1:8441/notes/1
HTTP/1.1 200 OK
content-length: 70
content-type: application/json
x-process-time: 21.4ms
x-request-id: b5aad63c

{"id":1,"title":"Купити молоко","done":false,"content":""}

$ curl -i -H "X-Request-ID: taras-42" http://127.0.0.1:8441/notes/99
HTTP/1.1 404 Not Found
content-length: 52
content-type: application/json
x-process-time: 1.7ms
x-request-id: taras-42

{"detail":"Нотатку 99 не знайдено"}

$ curl -i http://127.0.0.1:8441/nope
HTTP/1.1 404 Not Found
content-length: 22
content-type: application/json
x-process-time: 0.2ms
x-request-id: b93bc931

{"detail":"Not Found"}
```

(The `date` and `server` lines are removed. `Купити молоко` is “Buy milk”, and `Нотатку 99 не знайдено` means “Note 99 not found”.) All three responses have the headers: the `200`, our `404`, and the `404` that FastAPI gave by itself. The number `taras-42` sent by the client came back unchanged.

The server console (`залежність` means “dependency”, `ендпоінт` is “endpoint”, `відкрили сесію` is “opened the session”, `параметри` is “parameters”):

```text
──► GET /notes/1
  middleware add_request_id: ДО — номер запиту b5aad63c
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=1)
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (1,)
    ендпоінт get_note(note=Note(id=1, title='Купити молоко', done=False, content=''))
  middleware add_process_time: ПІСЛЯ — 21.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes/1 · 22.0 мс
    залежність get_session: закриваємо сесію

──► GET /nope
  middleware add_request_id: ДО — номер запиту b93bc931
  middleware add_process_time: ДО — запускаємо секундомір
  middleware add_process_time: ПІСЛЯ — 0.2 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 404 GET /nope · 0.4 мс   ← FastAPI відповів сам, наш код не викликався
```

The onion is visible in the indentation: `request_log` (──►) → `add_request_id` BEFORE → `add_process_time` BEFORE → the dependencies and the endpoint → `add_process_time` AFTER → `add_request_id` AFTER → `request_log` (◄──).

??? question "Think: `X-Process-Time` says 21.4 ms, and the `◄──` line says 22.0 ms. Where does the difference come from?"
    `add_process_time` is the innermost layer: it measures only what is inside it (the dependencies, SQL, the endpoint). `request_log` is the outermost: its stopwatch also covers `add_request_id` and `add_process_time` itself. The difference is the running time of the middleware themselves. If you want `X-Process-Time` to cover everything, connect it last.

??? question "Think: `залежність get_session: закриваємо сесію` (“closing the session”) is printed AFTER the `◄──` line. Why?"
    It is an ordinary dependency with `yield` ([chapter 6](06_dependencies.md)): the part after `yield` runs when the response has already gone to the client. By that moment the middleware has already returned the response, so the line is below.

## The same in Django { #django-same }

Dmytro knows Django, so he opens [`django_mw`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/django_mw): the same notes in memory and the same three middleware, written the Django way. A middleware in Django is a **class**:

```python
class ProcessTimeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        log("  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір")
        start = time.perf_counter()
        response = self.get_response(request)
        ms = (time.perf_counter() - start) * 1000
        response["X-Process-Time"] = f"{ms:.1f}ms"
        log(f"  middleware ProcessTimeMiddleware: ПІСЛЯ — {ms:.1f} мс, дописали X-Process-Time")
        return response
```

| FastAPI | Django |
|---|---|
| `async def mw(request, call_next)` | a class: `__init__(self, get_response)` once at startup, `__call__(self, request)` on every request |
| `await call_next(request)` | `self.get_response(request)` |
| `request.state.request_id = ...` | `request.request_id = ...` (an attribute right on the request) |
| `response.headers["X-Request-ID"] = ...` | `response["X-Request-ID"] = ...` |
| connecting: `app.middleware("http")(f)` / `app.add_middleware(MyClass)` | the `MIDDLEWARE` list in `settings.py` |
| the **last** one connected is the outermost | the **first** one in the list is the outermost |

In Django the order is written as a list, and it reads from top to bottom, from the outside to the inside:

```python
MIDDLEWARE = [
    "notes.middleware.RequestLogMiddleware",       # 1st: the outermost, prints ──► and ◄──
    "notes.middleware.RequestIdMiddleware",        # 2nd
    "notes.middleware.ProcessTimeMiddleware",      # 3rd: closest to the view
    "django.middleware.common.CommonMiddleware",   # built in: /notes → /notes/ (APPEND_SLASH) and so on
]
```

The console of `python manage.py runserver 8442` for the same requests (`один раз під час старту` means “once at startup”, `далі буде view` means “the view comes next”):

```text
  middleware RequestLogMiddleware: __init__ — один раз під час старту
...
──► GET /notes/1
  middleware RequestIdMiddleware: ДО — номер запиту 18ff0678
  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір
  middleware RequestLogMiddleware.process_view: далі буде view note_detail{'note_id': 1}
    view note_detail(note_id=1)
  middleware ProcessTimeMiddleware: ПІСЛЯ — 0.6 мс, дописали X-Process-Time
  middleware RequestIdMiddleware: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes/1 · 0.8 мс
[18/Dec/2026 04:06:16] "GET /notes/1 HTTP/1.1" 200 62

──► GET /nope
  middleware RequestIdMiddleware: ДО — номер запиту 424ccac9
  middleware ProcessTimeMiddleware: ДО — запускаємо секундомір
  middleware ProcessTimeMiddleware: ПІСЛЯ — 3.0 мс, дописали X-Process-Time
  middleware RequestIdMiddleware: ПІСЛЯ — дописали X-Request-ID
◄── 404 GET /nope · 3.1 мс
Not Found: /nope
```

The same onion. Two differences worth remembering:

1. **`process_view`.** Django has an extra “hook”: after all the BEFORE parts, but before the view itself, it calls `process_view(request, view_func, view_args, view_kwargs)`, and the middleware **already knows** which view will handle the request (`note_detail`, `note_id=1`). In FastAPI middleware the route is not known yet before `call_next`. For `GET /nope` there is no view, and `process_view` was not called.
2. **The response to `/nope`.** Django in `DEBUG` mode returns an HTML error page (`байтів` means “bytes”):

    ```text
    $ curl -s -o /dev/null -w "%{http_code} %{size_download} байтів %{content_type}\n" http://127.0.0.1:8442/nope
    404 2560 байтів text/html; charset=utf-8
    ```

    FastAPI answered the same request with the JSON `{"detail":"Not Found"}`, 22 bytes long. Django is a framework for websites; an API is an extra role for it.

??? question "Think: in FastAPI `log_requests` is connected last, and in Django `RequestLogMiddleware` stands first in the list. Do they do the same thing?"
    Yes: both are the outermost. The rules differ, the point is the same: the outermost layer sees the request first and the response last. In Django the order reads as a list “from the outside in”, in FastAPI as a sequence of wrappings “from the inside out”.

## Ready-made middleware: CORS and GZip { #builtin }

You do not have to write everything yourself: FastAPI (through Starlette) has ready-made middleware classes. They are connected with `app.add_middleware(MyClass, setting=...)`, and the rule of order is the same.

### CORS: Taras's web frontend { #cors }

Taras is also making a web version of the app. During development it lives at `http://localhost:5173`, and the API at `http://127.0.0.1:8000`. For a browser these are **different sites** (a different port is already a different “origin”). And the browser will not let JavaScript code from one site read the responses of another until that other one says explicitly “this site is allowed”. This rule is **CORS** (Cross-Origin Resource Sharing).

For “complex” requests (`PATCH`, `DELETE`, `POST` with JSON) the browser first sends a **preliminary request** (preflight): `OPTIONS` with the question “may I make a `PATCH` from `localhost:5173`?”. Only after a “yes” does it send the real request.

In the step [`mw_02_builtin`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_02_builtin):

```python
CORS_ORIGINS = os.environ.get("CORS_ORIGINS", "http://localhost:5173").split(",")

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,                       # which sites are allowed
    allow_methods=["GET", "POST", "PATCH", "DELETE"],  # with which methods
    allow_headers=["Content-Type", "X-Request-ID"],    # which headers the browser may send
    expose_headers=["X-Request-ID", "X-Process-Time"], # which response headers JavaScript may read
)
```

We do not run a browser, but its requests can be repeated with `curl`:

```text
$ curl -i -X OPTIONS http://127.0.0.1:8443/notes/1 -H "Origin: http://localhost:5173" -H "Access-Control-Request-Method: PATCH"
HTTP/1.1 200 OK
vary: Origin, Access-Control-Request-Method, Access-Control-Request-Headers, Access-Control-Request-Private-Network
access-control-allow-methods: GET, POST, PATCH, DELETE
access-control-max-age: 600
access-control-allow-headers: Accept, Accept-Language, Content-Language, Content-Type, X-Request-ID
access-control-allow-origin: http://localhost:5173
content-length: 2
content-type: text/plain; charset=utf-8

OK

$ curl -i -X OPTIONS http://127.0.0.1:8443/notes/1 -H "Origin: https://evil.example" -H "Access-Control-Request-Method: PATCH"
HTTP/1.1 400 Bad Request
...
Disallowed CORS origin

$ curl -i http://127.0.0.1:8443/notes/1 -H "Origin: http://localhost:5173"
HTTP/1.1 200 OK
x-process-time: 16.6ms
x-request-id: e7bd3908
access-control-expose-headers: X-Request-ID, X-Process-Time
access-control-allow-origin: http://localhost:5173
vary: Origin

{"id":1,"title":"Купити молоко","done":false,"content":""}
```

In the server console, for both `OPTIONS` requests:

```text
──► OPTIONS /notes/1
◄── 200 OPTIONS /notes/1 · 1.2 мс   ← FastAPI відповів сам, наш код не викликався

──► OPTIONS /notes/1
◄── 400 OPTIONS /notes/1 · 0.1 мс   ← FastAPI відповів сам, наш код не викликався
```

There are not even the `add_request_id` lines: `CORSMiddleware` stands **outside** our middleware and answers `OPTIONS` by itself, so the request goes no further. This is what “middleware can answer without calling `call_next`” means.

??? question "Think: `curl` with `Origin: https://evil.example` still gets the note with an ordinary `GET`. What is CORS for, then?"
    CORS protects not the server but **the user in the browser**: a stranger's site opened in the next tab will not be able to read the response of our API on the user's behalf. `curl`, Postman and Taras's mobile app do not check CORS rules: for them these are just headers. Protection from unwanted clients is the job of authentication and a rate limit ([chapter 14](14_rate_limit.md)), not of CORS. For the details see [CORS: the preflight request](../06_middleware_cache_jobs/cors.md#preflight).

### GZip: compressing large responses { #gzip }

`GZipMiddleware` compresses a response if the client sent `Accept-Encoding: gzip` and the response is bigger than `minimum_size`. Dmytro creates a note with a long `content` (900 characters) and compares (`байтів передано` means “bytes transferred”, `байтів без стиснення` means “bytes without compression”):

```text
$ curl -s -o /dev/null -D - http://127.0.0.1:8443/notes -H "Accept-Encoding: gzip" -w "%{size_download} байтів передано\n"
HTTP/1.1 200 OK
content-length: 187
content-type: application/json
vary: Accept-Encoding, Origin
content-encoding: gzip
x-process-time: 6.5ms
x-request-id: d3c42a80

187 байтів передано
$ curl -s -o /dev/null -w "%{size_download} байтів без стиснення\n" http://127.0.0.1:8443/notes
1920 байтів без стиснення
$ curl -s -o /dev/null -D - http://127.0.0.1:8443/health -H "Accept-Encoding: gzip"
HTTP/1.1 200 OK
content-length: 15
content-type: application/json
x-process-time: 10.8ms
x-request-id: e107b9d8
vary: Origin
```

1920 bytes → 187: repeating text shrinks ten times. And `{"status":"ok"}` (15 bytes) is not compressed: compressing tiny things is a waste of processor time.

### The trap: GZip and order { #gzip-order }

At first Dmytro put GZip the same way as CORS, outside his own middleware. And a test failed: `/health` also came compressed. Here is the trap in its smallest form: an application with one endpoint `/health` and one “transparent” middleware `@app.middleware("http")`, with GZip first outside and then inside (the official GZip example is [GZipMiddleware](https://fastapi.tiangolo.com/advanced/middleware/#gzipmiddleware)):

```python
async def passthrough(request, call_next):
    return await call_next(request)

if gzip_outside:                       # GZip is connected LAST: it is outside
    app.middleware("http")(passthrough)
    app.add_middleware(GZipMiddleware, minimum_size=500)
else:                                  # GZip is connected FIRST: it is closest to the endpoint
    app.add_middleware(GZipMiddleware, minimum_size=500)
    app.middleware("http")(passthrough)
```

The two lines of output are “GZip outside” and “GZip inside”:

```text
GZip зовні     → content-encoding: gzip, content-length: None
GZip всередині → content-encoding: None, content-length: 15
```

A middleware made with `@app.middleware("http")` passes the response body further as a **stream**, without the `Content-Length` header. GZip standing outside does not know the size, so it compresses everything just in case. GZip standing inside sees the ready response of the endpoint with `Content-Length: 15` and honestly lets it through.

That is why in `mw_02_builtin` GZip is connected **first**:

```python
app.add_middleware(GZipMiddleware, minimum_size=500)   # closest to the endpoint: sees the ready response and its size
app.middleware("http")(add_process_time)
app.middleware("http")(add_request_id)
app.add_middleware(CORSMiddleware, ...)                # outside: answers OPTIONS by itself
log_requests(app)                                      # the outermost
```

In this scheme `запит` means “request” and `ендпоінт` means “endpoint”:

```text
запит ──► request_log ──► CORS ──► add_request_id ──► add_process_time ──► GZip ──► ендпоінт
```

The mistake is visible only in the response headers: the client unpacks the body by itself, and the JSON looks right. The test `test_gzip_only_big_responses` checks exactly the header.

## What Django has out of the box { #django-default }

A new Django project (`startproject`) already has seven middleware in `settings.MIDDLEWARE`. A new FastAPI application has none: you connect only what you need.

| Django (`settings.MIDDLEWARE` of a new project) | What it does | In FastAPI |
|---|---|---|
| `SecurityMiddleware` | security headers, redirect to HTTPS | partly: `HTTPSRedirectMiddleware`, `TrustedHostMiddleware`; for headers, your own middleware |
| `SessionMiddleware` | a session in a cookie | `starlette.middleware.sessions.SessionMiddleware` (needs the `itsdangerous` package); APIs more often use tokens |
| `CommonMiddleware` | `APPEND_SLASH`: `/notes` → `/notes/` | the router does it itself: `GET /notes/` → `307` to `/notes` |
| `CsrfViewMiddleware` | protects forms from CSRF | none: an API with a token in a header does not need CSRF protection |
| `AuthenticationMiddleware` | `request.user` for every request | a `get_current_user` dependency on the endpoints that need it ([Part VIII](../08_security/README.md)) |
| `MessageMiddleware` | “flash” messages for templates | none: there are no templates |
| `XFrameOptionsMiddleware` | the `X-Frame-Options` header | your own middleware of 3 lines |
| — (a separate package, [`django-cors-headers`](https://pypi.org/project/django-cors-headers/)) | CORS | `CORSMiddleware` is built in |
| `django.middleware.gzip.GZipMiddleware` (not in the default list) | compression | `GZipMiddleware` is built in |

For the full list and the recommended order in Django, see [Middleware ordering](https://docs.djangoproject.com/en/5.2/ref/middleware/#middleware-ordering).

## Middleware or a dependency? { #middleware-vs-dependency }

Both are “code that runs next to the endpoint”. Here is how to choose:

| Question | Middleware | Dependency (`Depends`) |
|---|---|---|
| for which requests? | **for all**, even `404` and `422` from FastAPI, even `/docs` | only for the endpoints where it is connected |
| does it know the route and parameters? | no (before `call_next`) | yes: `note_id`, the body, the model |
| does it see the ready response? | yes: status, headers, time | no (only through a `Response` parameter, to add a header) |
| can it use other dependencies (a session, Redis)? | no | yes |
| is it visible in `/docs`? | no | yes: parameters, responses |
| typical tasks | the log, the request number, time, CORS, compression | find a note, a database session, the user, permissions, a rate limit on writing |

The rule in one sentence: **if it is about HTTP in general, it is middleware; if it is about particular endpoints and their data, it is a dependency.** For more, see [Middleware or `Depends`](../06_middleware_cache_jobs/middleware.md#middleware-vs-depends).

## The rule { #rule }

- Middleware is `async def mw(request, call_next)`: BEFORE → `await call_next(request)` → AFTER → `return response`.
- The last one connected in FastAPI (the first in Django's list) is the outermost.
- Middleware sees every request, even those FastAPI answered by itself; the route is not known yet before `call_next`.
- Ready-made middleware are connected with `app.add_middleware(MyClass, ...)`; CORS goes outside, GZip closest to the endpoint.
- Everything that concerns particular endpoints and their data is a dependency, not middleware.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| the form of middleware | a class: `__init__(get_response)`, `__call__(request)` | a function `async def mw(request, call_next)` or an ASGI class |
| where to connect it | `settings.MIDDLEWARE` | `app.middleware("http")`, `app.add_middleware(...)` |
| order | the first in the list is outside | the last connected is outside |
| “which view it will be” | `process_view` | not in middleware; available in dependencies and after `call_next` (`request.scope["route"]`) |
| exception handling | `process_exception` | `app.exception_handler(...)` |
| ready-made middleware by default | 7 in a new project | 0 |
| CORS | the `django-cors-headers` package | `CORSMiddleware` is built in |

For how the life cycle of a request works in Django, see the Django book: [The life cycle of a request](https://nikoriak.dev/notes_chat_app/en/02_django_core/request_lifecycle/). Official: [Django middleware](https://docs.djangoproject.com/en/5.2/topics/http/middleware/), [writing your own middleware](https://docs.djangoproject.com/en/5.2/topics/http/middleware/#writing-your-own-middleware), [`process_view`](https://docs.djangoproject.com/en/5.2/topics/http/middleware/#process-view).

## Compare with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/db_04_alembic/notes_app examples/notes_api/mw_01_middleware/notes_app
```

```text
 .../notes_app/db.py                                |  2 +-
 .../notes_app/main.py                              | 38 ++++++++++------
 .../mw_01_middleware/notes_app/middleware.py       | 53 ++++++++++++++++++++++
 .../notes_app/request_log.py                       | 12 ++++-
 4 files changed, 88 insertions(+), 17 deletions(-)
```

```bash
git diff --no-index --stat examples/notes_api/mw_01_middleware/notes_app examples/notes_api/mw_02_builtin/notes_app
```

```text
 .../notes_app/main.py                              | 51 +++++++++++++++-------
 1 file changed, 35 insertions(+), 16 deletions(-)
```

| File | Change |
|---|---|
| `middleware.py` | **new** (`mw_01`): `add_process_time`, `add_request_id` |
| `main.py` | the middleware are connected; `log_requests` last; in `mw_02`, `CORSMiddleware` and `GZipMiddleware` |
| `request_log.py` | + `log_layer` |
| `db.py` | only the text of the hint about `alembic upgrade head` |
| `routers/notes.py`, `storage.py`, `schemas.py` | **no changes** |

## Things to try { #try }

1. Swap the two `app.middleware("http")(...)` lines in `mw_01` and see how the order in the console changed.
2. Connect `add_process_time` **last**, and compare `X-Process-Time` with the time in the `◄──` line.
3. Remove `return response` in `add_request_id`. What will the server answer? (Hint: middleware must return a response.)
4. In `mw_02` set `CORS_ORIGINS=http://localhost:3000` and repeat `OPTIONS` with `Origin: http://localhost:5173`.
5. Move `GZipMiddleware` below `add_request_id` and run `pytest -q`. Which test fails, and why?
6. Run `django_mw` (`python manage.py runserver 8001`) and compare the consoles on the same requests.

## Check yourself { #questions }

??? question "What is `call_next`, and what happens if you do not call it?"
    `call_next(request)` passes the request to the next layer of the onion, all the way to the endpoint, and returns the response. You can leave it out on purpose: then the middleware returns a response itself, and the endpoint is not called (this is how `CORSMiddleware` answers `OPTIONS`).

??? question "Three middleware are connected in the order A, B, C. Who sees the request first in FastAPI? And in Django, if `MIDDLEWARE = [A, B, C]`?"
    In FastAPI, C (the last one connected is the outermost). In Django, A (the first in the list is the outermost).

??? question "Why is `X-Request-ID` there even in the `404 Not Found` response to `/nope`?"
    Middleware wraps the whole application, including the search for the route. FastAPI looks for the route inside `call_next`, does not find it and returns a `404`, and the AFTER part of the middleware still adds the header.

??? question "What is there in Django middleware that FastAPI middleware does not have?"
    `process_view`: a call after all the BEFORE parts, when it is already known which view will handle the request and with which arguments. In FastAPI the route is found inside `call_next`; the knowledge about the endpoint and its parameters is in the dependencies.

??? question "Why is `GZipMiddleware` connected first in this project, and `CORSMiddleware` later?"
    GZip must see the ready response of the endpoint with `Content-Length`, so as not to compress small responses; middleware made with `@app.middleware("http")` pass the body as a stream without this header. CORS, on the contrary, goes outside: it answers the preliminary `OPTIONS` request by itself and does not need to pass through our layers.

## What's next { #next }

**Growth point.** Now Taras sees `X-Process-Time` in every response. And he sees that the first `GET /notes` takes 20 ms, and the next ones 2–6 ms, although nobody has changed the notes. Every time the server goes to the database for the same list. In [chapter 13](13_cache.md) the list will go into Redis, and a repeated request will do without SQL.

Documentation: [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/), [the order of several middleware](https://fastapi.tiangolo.com/tutorial/middleware/#multiple-middleware-execution-order), [CORS](https://fastapi.tiangolo.com/tutorial/cors/), [built-in middleware](https://fastapi.tiangolo.com/advanced/middleware/), [CORS on MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS).
