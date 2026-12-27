---
title: "What Is FastAPI Used For? Explained in Simple Words"
description: "What FastAPI is and what it is used for: a Python framework for building APIs. One endpoint without it and with it, and what Starlette, Pydantic and uvicorn do."
---

# What Is FastAPI Used For? Explained in Simple Words

**In short.** FastAPI is a Python framework for building APIs. You write an ordinary function with types, and it accepts the HTTP request, checks the data, returns JSON and creates the documentation. Inside, Starlette does the network part, Pydantic checks the data, and the uvicorn server runs the application.

> **What you will take away from this chapter.** You will understand what FastAPI does with your function: how a decorator registers it for an address, how FastAPI reads its signature, where it takes each parameter from, and what `Annotated` and `Query` are. You will also see which layers FastAPI is made of and what happens to a request on its way from the network to your function. Code: [`examples/fastapi_core/how_fastapi_reads_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/how_fastapi_reads_demo.py), versions: FastAPI 0.168.4.

## Story: the first endpoint without a framework { #story }

Dmytro is making a notes API, and Taras is writing a mobile app for it ([the story of the route](../notes_tutorial/index.md#story)). This time Taras is making a widget for the phone's home screen. There is little room there, a long title does not fit, so he needs one thing: "Give me a note by its number, and only the first seven characters of the title: `GET /notes/2?max_chars=7`". Dmytro decides to do without frameworks first: Python has a built-in HTTP server, after all.

## Plain Python first { #plain-python }

One endpoint, `GET /notes/2?max_chars=7`, without any framework, on the standard library's `http.server`:

```python title="plain_server.py"
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parts = urlsplit(self.path)                      # 1. parse the address
        segments = parts.path.strip("/").split("/")
        if len(segments) != 2 or segments[0] != "notes":
            return self.send_json(404, {"error": "not found"})
        try:
            note_id = int(segments[1])                   # 2. string → number
        except ValueError:
            return self.send_json(400, {"error": "note_id має бути числом"})
        query = parse_qs(parts.query)                    # 3. query string
        try:
            max_chars = int(query.get("max_chars", ["20"])[0])
        except ValueError:
            return self.send_json(400, {"error": "max_chars має бути числом"})
        if not 1 <= max_chars <= 100:                    # 4. constraints
            return self.send_json(400, {"error": "max_chars від 1 до 100"})
        note = NOTES.get(note_id)
        if note is None:
            return self.send_json(404, {"error": f"Нотатку {note_id} не знайдено"})
        self.send_json(200, {**note, "title": note["title"][:max_chars]})    # 5. result → JSON

    def send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
```

The responses (`curl`):

```text
GET /notes/2?max_chars=7   -> 200 {"id": 2, "title": "Вивчити", "done": false}
GET /notes/abc             -> 400 {"error": "note_id має бути числом"}
GET /notes/2?max_chars=0   -> 400 {"error": "max_chars від 1 до 100"}
GET /notes/2?max_chars=abc -> 400 {"error": "max_chars має бути числом"}
GET /notes/7               -> 404 {"error": "Нотатку 7 не знайдено"}
```

The Ukrainian error messages mean: "`note_id` must be a number", "`max_chars` is from 1 to 100", "`max_chars` must be a number", "Note 7 not found". The titles are "Buy milk" (`Купити молоко`) and "Learn FastAPI" (`Вивчити FastAPI`); `Вивчити` is "Learn".

It works. But out of thirty lines, only two are real logic: find the note and return it.

??? question "Think: what will happen to this code when there are twenty endpoints?"
    Each one will repeat the same steps: parse the address, turn strings into numbers, check the bounds, assemble the JSON. Somewhere a check will be forgotten, somewhere an error message will have a different format. And the client will never learn which parameters exist: this code has no API description at all.

## The problem { #problem }

An HTTP API is always the same routine you can see in the code above: parse the URL, take out the parameters, turn strings into numbers, check the constraints, answer with a clear error, turn the result into JSON, describe all of it for the clients. If you do this by hand in every handler, the checks and the documentation inevitably drift away from the code. And a check by hand stops at the **first** error: on `/notes/abc?max_chars=0` the client learns only about `note_id`.

## How FastAPI solves it { #solution }

Imagine a post office. You do not explain to the clerk how to read your letter: you fill in a **form**. The form has fields: "Postcode: 5 digits", "Weight: up to 30 kg", "Phone: optional". The clerk checks the form **before** passing the parcel on. If the postcode has letters in it, she returns the form and shows all the wrong fields at once.

FastAPI works the same way. The form is the **signature of your function**: the names of the parameters, their types, the default values. You write an ordinary Python function, and FastAPI reads its signature and does steps 1–5 from the code above by itself. Let's look at exactly how, one step at a time. The outputs below come from [`examples/fastapi_core/how_fastapi_reads_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/how_fastapi_reads_demo.py).

### Step 1. The decorator registers a function for an address { #decorator }

```python
from fastapi import FastAPI

app = FastAPI()
print("маршрутів до @app.get:", len(app.routes))


@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: int = 20) -> dict:
    note = NOTES[note_id]
    return {**note, "title": note["title"][:max_chars]}     # the first max_chars characters of the title


print("маршрутів після:", len(app.routes))
```

??? question "Think: when will the body of `get_note` run: at the moment Python reads the line with `@app.get`, or later?"
    Later. The decorator `@app.get("/notes/{note_id}")` does **not call** the function. It only writes it into the table of routes: "`get_note` answers `GET /notes/...`". FastAPI will call it when a request with such an address arrives.

```text
маршрутів до @app.get: 4
маршрутів після: 5
останній: /notes/{note_id} ['GET'] → get_note
```

The three lines read: "routes before `@app.get`: 4", "routes after: 5", "the last one". Four routes were there before ours: `/docs`, `/redoc`, `/openapi.json` and `/docs/oauth2-redirect`, FastAPI adds them by itself. Ours became the fifth.

### Step 2. The function signature is the form { #signature }

What does FastAPI learn from the line `def get_note(note_id: int, max_chars: int = 20)`? Exactly what Python itself sees. Let's look with the standard `inspect` module:

```python
import inspect

for name, p in inspect.signature(get_note).parameters.items():
    ...
```

```text
note_id: тип=int, за замовчуванням=немає (обов'язковий)
max_chars: тип=int, за замовчуванням=20
```

In this output, `тип` is "type", `за замовчуванням` is "default", and `немає (обов'язковий)` is "none (required)". No magic: the name, the type and the default value are ordinary Python type hints. FastAPI reads them **once, at startup**, and builds a plan from them: which data to expect, how to convert it, what to do when it is missing.

### Step 3. Where each parameter comes from { #where-from }

??? question "Think: `note_id` and `max_chars` are both `int`. How does FastAPI guess that the first is taken from the path `/notes/2`, and the second from the part after `?`?"
    By the name. `note_id` is written in the address template in curly braces: `"/notes/{note_id}"`. So it is a **path parameter**. `max_chars` is not in the template, and its type is simple (a number, a string, yes/no). So it is a **query string parameter**.

Three rules by which FastAPI sorts the parameters:

1. The name is in `{…}` in the address template → a **path** parameter. It is always required.
2. A simple type (`int`, `str`, `bool`, `float`…) and the name is not in the template → a **query string** parameter.
3. A Pydantic model → the request **body** ([the chapter about the body](request_body.md)).

And the default value decides whether a parameter is required: with `= 20` you may leave it out, without it the parameter is required.

What FastAPI wrote into its API description (`/openapi.json`):

```text
note_id → in: path | required: True | schema: {'type': 'integer', 'title': 'Note Id'}
max_chars → in: query | required: False | schema: {'type': 'integer', 'default': 20, 'title': 'Max Chars'}
```

`in: path` and `in: query` are exactly the answer to the question "where from". Now the requests:

??? question "Think: what will the server answer to `/notes/2?max_chars=0`? Zero is an integer."
    `200`, and the function will get `max_chars=0`: the widget will show a note with an empty title. The type `int` only says "this must be an integer". FastAPI knows nothing about `max_chars` having to be from 1 to 100: we did not tell it.

```text
GET /notes/2?max_chars=7     -> 200 {'id': 2, 'title': 'Вивчити', 'done': False}
GET /notes/2                 -> 200 {'id': 2, 'title': 'Вивчити FastAPI', 'done': False}
GET /notes/2?max_chars=abc   -> 422 {'detail': [{'type': 'int_parsing', 'loc': ['query', 'max_chars'], 'msg': 'Input should be a valid integer, unable to parse string as an integer', 'input': 'abc'}]}
GET /notes/2?max_chars=0     -> 200 {'id': 2, 'title': '', 'done': False}
```

Turning the string `"7"` into the number `7` and refusing `abc` already works: the type `int` gave us that. But the constraint "from 1 to 100" from plain Python has disappeared for now. It has to be written down somewhere.

### Step 4. Where to write the rules: `Annotated` { #annotated }

The problem: in the signature `max_chars: int = 20` there is room for a **type** and for a **default value**. There is no room for "from 1 to 100". You cannot change the type: `max_chars` is still an integer.

Python has `typing.Annotated` for this. Writing `Annotated[int, something]` means: "the type is `int`, and here is a note attached to it". Like a sticker on a box: the contents of the box are the same, but the courier reads the sticker "Fragile, glass".

??? question "Think: if you call such a function directly, as an ordinary Python function, `f(0)`, will Python check the rule "from 1"?"
    No. For Python itself, `Annotated[int, …]` is just `int`. It keeps the note but does not act on it. The one who knows how will read and act on it: FastAPI.

```python
from typing import Annotated, get_type_hints
from fastapi import Query

MaxChars = Annotated[int, Query(ge=1, le=100, description="скільки символів назви показати")]


def f(max_chars: MaxChars = 20) -> int:
    return max_chars
```

```text
тип без приміток: <class 'int'>
примітка: Query | правила: [Ge(ge=1), Le(le=100)] | опис: скільки символів назви показати
звичайний виклик f(5): 5 | f(0): 0 ← Python нічого не перевіряє
```

The lines read: "the type without notes", "the note: ..., rules: ..., description: how many characters of the title to show", and "an ordinary call ... ← Python checks nothing". The type is still `int`, and next to it lies a note with the rules. Now let's see what that note is.

### Step 5. `Query`: the note "from the query string, here are the rules" { #query }

`Query` is a class from FastAPI. A `Query(...)` object in the note tells FastAPI two things:

1. **Where** to take the value from: the query string (the part after `?`).
2. **Which rules** to check and to show in `/docs`.

The most common rules:

| `Query` argument | What it means | Example |
|---|---|---|
| `ge`, `le` | a number not less than / not greater than | `Query(ge=1, le=100)` |
| `gt`, `lt` | strictly greater / strictly less | `Query(gt=0)` |
| `min_length`, `max_length` | the length of a string | `Query(min_length=3)` |
| `pattern` | a regular expression for a string | `Query(pattern="^[a-z]+$")` |
| `description` | an explanation for `/docs` | `Query(description="скільки символів")` |
| `alias` | a different name in the address | `Query(alias="page-size")` |

`Query` has siblings that say the same about other parts of a request: `Path` (the path), `Header` (a header), `Cookie`, `Body` (the body). The idea is the same: **a type + a note saying where to take it from and what to check**. The [next chapter](path_and_query.md) goes through them.

Now the same endpoint with a rule:

```python
@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: Annotated[int, Query(ge=1, le=100)] = 20) -> dict:
    note = NOTES[note_id]
    return {**note, "title": note["title"][:max_chars]}
```

??? question "Think: on `/notes/abc?max_chars=0` both parameters are wrong. How many errors will the client get: one, as in plain Python, or two?"
    Two. FastAPI first checks **all** the parameters, collects all the errors, and only then decides: to call the function or to return `422`. Every error has a `loc`, the exact place: `['path', 'note_id']` or `['query', 'max_chars']`.

```text
GET /notes/2?max_chars=7     -> 200 {'id': 2, 'title': 'Вивчити', 'done': False}
GET /notes/2?max_chars=0     -> 422 [(['query', 'max_chars'], 'Input should be greater than or equal to 1')]
GET /notes/2?max_chars=500   -> 422 [(['query', 'max_chars'], 'Input should be less than or equal to 100')]
GET /notes/abc?max_chars=0   -> 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer'), (['query', 'max_chars'], 'Input should be greater than or equal to 1')]
опис для /docs: {'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 20, 'title': 'Max Chars'}
```

The last line, `опис для /docs`, means "the description for `/docs`". One rule in the signature gave three things at once: a check, a clear error with its location, and a description for `/docs` (`minimum: 1`, `maximum: 100`). In plain Python these were three separate pieces of code that easily drift apart.

### The old notation you will still meet { #old-style }

In old code, in articles and answers on the internet, people often write it like this:

```python
def get_note(note_id: int, max_chars: int = Query(20, ge=1, le=100)) -> dict: ...
```

Here `Query(...)` stands in the place of the **default value**, and the value `20` itself is hidden inside. FastAPI understands this notation too. But look at what happens if you call such a function without FastAPI, for example in a test or from another function:

```text
old_style(5): 5
old_style() без FastAPI: Query(20) ← не 20, а об'єкт Query
f() з Annotated без FastAPI: 20 ← звичайне 20
```

The second line says "`old_style()` without FastAPI: `Query(20)` ← not 20 but a `Query` object", and the third one "`f()` with `Annotated` without FastAPI: 20 ← an ordinary 20". In the old notation the default value is a `Query` object, not a number. With `Annotated` the function stays an ordinary Python function: `= 20` means exactly `20`. That is why the official FastAPI documentation recommends `Annotated`, and in this book we write it only this way. And a note that you use in several places can be given a name, like `MaxChars` above.

### All together { #together }

The full endpoint that replaces the thirty lines of plain Python:

```python title="fa_notes.py"
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query

app = FastAPI()
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: Annotated[int, Query(ge=1, le=100)] = 20) -> dict:
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    note = NOTES[note_id]
    return {**note, "title": note["title"][:max_chars]}
```

```text
GET /notes/2?max_chars=7   -> 200 {"id": 2, "title": "Вивчити", "done": false}
GET /notes/abc             -> 422 [{"type": "int_parsing", "loc": ["path", "note_id"], …}]
GET /notes/2?max_chars=0   -> 422 [{"type": "greater_than_equal", "loc": ["query", "max_chars"], …}]
GET /notes/abc?max_chars=0 -> 422 [{"loc": ["path", "note_id"], …}, {"loc": ["query", "max_chars"], …}]
GET /notes/7               -> 404 {"detail": "Нотатку 7 не знайдено"}
```

Steps 1–5 from plain Python have disappeared from the code: the framework does them now, because it read the function signature. You describe **what** the function accepts and returns (with types), and FastAPI decides **how** to check, convert and document it. It collects **all** the errors at once, and each one has a `loc`, the place where it happened. And the API description (`/docs`) appears by itself: see [the chapter about OpenAPI](openapi.md).

## The mental model { #mental-model }

FastAPI is not one big framework but a thin layer on top of two libraries, plus a separate server:

| Layer | What it does | Example |
|---|---|---|
| **uvicorn** (ASGI server) | listens on a port, parses the bytes of HTTP, passes the request to the application using the ASGI protocol | started by `fastapi dev` (development) or `fastapi run`; directly: `uvicorn main:app` |
| **Starlette** (ASGI framework) | routing, middleware, `Request`/`Response`, WebSocket, `TestClient` | `app.routes`, `app.state` |
| **Pydantic** | checking and converting data by types, JSON Schema | `NoteCreate`, `Query(ge=1)` |
| **FastAPI** | reads the function signature: which parameters come from where, which dependencies, which response model; builds OpenAPI | `@app.get`, `Depends`, `/docs` |

```python
>>> from fastapi import FastAPI
>>> from starlette.applications import Starlette
>>> isinstance(FastAPI(), Starlette)
True
```

`FastAPI` is a subclass of `Starlette`. Everything Starlette can do (middleware, `app.state`, static files), FastAPI can do too.

## How FastAPI works inside: Starlette, Pydantic, uvicorn { #inside }

The path of one request, `GET /notes/2?max_chars=7`, from the network to the function and back:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U ["uvicorn"]
        direction LR
        U1["HTTP bytes"] --> U2["ASGI scope<br>method=GET, path=/notes/2"]
    end
    subgraph ST ["Starlette"]
        direction LR
        S1["middleware"] --> S2{"route<br>/notes/{note_id}?"}
    end
    subgraph FA ["FastAPI: parameters"]
        direction LR
        F1["note_id='2' → int 2"] --> F2["max_chars='7' → int 7"] --> F3{"all<br>valid?"}
    end
    subgraph EP ["call"]
        direction LR
        E1["get_note(2, 7)"] --> E2["dict → JSON"]
    end
    ERR["422<br>detail with loc and msg"]
    U --> ST --> FA --> EP
    F3 -->|no| ERR

    class U1,U2,S1,F1,F2,E1 step
    class S2,F3 decision
    class E2 success
    class ERR error
```

1. **uvicorn** accepts the connection, parses HTTP and calls the application: `await app(scope, receive, send)`.
2. **Starlette** runs the request through the middleware and looks for a route by method and path. If it finds none, `404`.
3. For the route it found, **FastAPI** takes each parameter of the function: from the path (`note_id`), from the query string (`max_chars`), from the body or headers. It converts strings into types and checks the constraints through Pydantic. It calls the dependencies.
4. If something is wrong, you get `422` with a list of errors, and the function is **not called**.
5. The function is called: `async def` directly in the event loop, `def`, like our `get_note`, in a thread pool.
6. The result is turned into JSON (through `response_model` or the return annotation) and goes back the same way.

## A minimal example { #minimal }

The same endpoint, but this time the functions return the name of the thread they run in: `async def` versus `def`.

```python title="ex_min.py"
import threading
from fastapi import FastAPI

app = FastAPI()


@app.get("/notes/{note_id}")
async def get_note(note_id: int, max_chars: int = 20) -> dict:
    return {"note_id": note_id, "max_chars": max_chars, "thread": threading.current_thread().name}


@app.get("/sync")
def sync_endpoint() -> dict:
    return {"thread": threading.current_thread().name}
```

```python
from fastapi.testclient import TestClient

c = TestClient(app)
print([(r.path, sorted(r.methods)) for r in app.routes])
print(c.get("/notes/2?max_chars=7").json())
print(c.get("/notes/2").json()["max_chars"], c.get("/notes/abc").status_code)
print(c.get("/sync").json())
```

```text
[('/openapi.json', ['GET', 'HEAD']), ('/docs', ['GET', 'HEAD']), ('/docs/oauth2-redirect', ['GET', 'HEAD']), ('/redoc', ['GET', 'HEAD']), ('/notes/{note_id}', ['GET']), ('/sync', ['GET'])]
{'note_id': 2, 'max_chars': 7, 'thread': 'asyncio-portal-7aeaa2b07fb0'}
20 422
{'thread': 'AnyIO worker thread'}
```

What you can see here:

- There are six routes, although we declared two: FastAPI added `/openapi.json`, `/docs`, `/docs/oauth2-redirect` and `/redoc` by itself.
- `note_id` from the path became the number `2`; `max_chars` without a value got the default `20`; `/notes/abc` → `422`.
- `async def` ran in the event loop thread (in `TestClient` it is called `asyncio-portal-…`), while `def` ran in a worker thread of the pool (`AnyIO worker thread`). Why this matters: [Part IV](../04_async/README.md).

## Further on, in the news { #news-hub }

Notes are Dmytro's first project in FastAPI. The second, bigger one is the news aggregator News Hub: it collects news from sites by itself ([how to move on to it](../notes_tutorial/next.md)). The mechanism there is the same, only with more details: [`steps/02_typing_pydantic/news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py).

| Layer | In the aggregator |
|---|---|
| uvicorn | `fastapi dev`; from step 10 on, in a Docker image |
| Starlette | from step 4 on: `app.state.redis`, `Request` in `get_redis`, its own middleware |
| Pydantic | `NewsItem`, `ScrapeRequest`, `ScrapeReport`, `Query(ge=1, le=1000)` |
| FastAPI | `@app.get("/api/news")`, `StoreDep`, `response_model`, `/docs` |

For a step-by-step walkthrough see [Step 1. FastAPI on top of dictionaries](../tutorials/01_fastapi_basics/fastapi_app.md) and [Step 2. `NewsItem` in the API](../tutorials/02_typing_pydantic/newsitem_in_api.md).

## Common mistakes { #mistakes }

| Mistake | What happens | The right way |
|---|---|---|
| `python api.py` instead of a server | the file runs, but the server does not start: `app` is only an object | `fastapi dev` (the `fastapi[standard]` package) |
| `fastapi dev` from the wrong folder | `Could not find a default file to run` | run it from the step's folder, where `pyproject.toml` has `[tool.fastapi] entrypoint` |
| `max_chars: int = Query(20, ge=1)` (old notation) | works in FastAPI, but calling the function directly gets a `Query` object instead of `20` | `max_chars: Annotated[int, Query(ge=1)] = 20`, see [why](#old-style) |
| checks like `if max_chars < 1: return {"error": ...}` inside the function | the client gets `200` with an error in the body, `/docs` knows nothing about the constraints | `max_chars: Annotated[int, Query(ge=1)] = 20` |
| a blocking call in `async def` | one request stops the whole server | an async library or `def`, see the [measurements](../tutorials/01_fastapi_basics/async_measurements.md) |

## Debugging { #debugging }

- `print(app.routes)`: which routes are actually registered, and with which methods.
- `/openapi.json`: how FastAPI understood your parameters: where from (`in: query`/`path`), which type, which constraints.
- `fastapi dev` already prints every request to the console; for more detail use `fastapi dev --verbose` (what exactly was found and imported) or `uvicorn ... --log-level debug`.
- `TestClient(app)`: a request without a server or a network, in the same process. It is the fastest way to check a guess.

## Security { #security }

- `/docs` and `/openapi.json` are open to everyone by default. For an internal API you turn them off: `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`.
- Checking types is not the same as checking permissions: `note_id: int` guarantees a number, but not that this user has the right to see this particular note. For permissions see ["Your Own Notes"](../notes_tutorial/16_owner.md), and in the news, [step 8](../tutorials/08_security/index.md).

## Questions { #questions }

1. Which four components take part in answering a request, and what does each one do?
2. What happens to the request `/notes/abc` for `get_note(note_id: int)`, and will the function be called?
3. Where does a `def` endpoint run, and where does an `async def` one?
4. Where do the `/docs` and `/redoc` routes in the application come from, if you did not declare them?
5. How does FastAPI decide that `note_id` in `get_note(note_id: int, max_chars: int = 20)` is taken from the path, and `max_chars` from the query string?
6. What does `Annotated[int, Query(ge=1, le=100)]` mean for Python, and what does it mean for FastAPI?
7. Why is `max_chars: int = Query(20, ge=1)` worse than `max_chars: Annotated[int, Query(ge=1)] = 20`?

??? success "Answers"

    1. uvicorn: the network and HTTP; Starlette: routing, middleware, request/response; Pydantic: checking and converting data; FastAPI: reads the function signature, calls the dependencies, builds OpenAPI.
    2. `422` with `loc: ["path", "note_id"]`; the function is not called.
    3. `async def` in the event loop; `def` in a thread pool (AnyIO worker thread).
    4. FastAPI adds them by itself when the application is created; they are turned off with the parameters `docs_url`, `redoc_url`, `openapi_url`.
    5. By the address template: `note_id` is in `"/notes/{note_id}"`, so it is a path parameter; `max_chars` is not there and its type is simple, so it is a query string parameter.
    6. For Python it is just `int`: it keeps the note but does not act on it. FastAPI reads the `Query` note: takes the value from the query string, checks `1 ≤ max_chars ≤ 100` and writes these bounds into `/docs`.
    7. In the old notation the default value becomes a `Query` object: a call to the function without FastAPI gets `Query(20)` instead of `20`. With `Annotated` the function stays an ordinary Python function.

## What's next { #next }

[FastAPI Path vs Query Parameters, with Examples](path_and_query.md): how FastAPI reads the address of a request, what comes from the path, what from the string after `?`, and how `422` works.

**Sources:** [FastAPI — First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/); [Starlette](https://starlette.dev/); [Concurrency and async / await](https://fastapi.tiangolo.com/async/).
