---
title: "FastAPI Hello World: Your First API and How to Run It"
description: "FastAPI hello world step by step: one file, the fastapi dev command, a JSON answer in the browser and with curl, the /docs page and the server log."
---

# FastAPI Hello World: Your First API and How to Run It { #first-api }

**In short.** A first FastAPI API is one file: create `app = FastAPI()`, add a function with the `@app.get("/")` decorator and start the server with `fastapi dev`. You will see the JSON answer in the browser, and the documentation is already waiting at `/docs`.

> Route ["Zero to Hero: Notes"](index.md) · chapter 1 of 24 · [2. GET: One Item, 404 and Search →](02_reading.md)
> Code: [`api_01_hello`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_01_hello), [`api_02_more_endpoints`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_02_more_endpoints).
> Theory: [What Is FastAPI Used For? Explained in Simple Words](../03_fastapi_core/what_is_fastapi.md), [Anatomy of HTTP](../01_http_and_rest/http_anatomy.md).

> **What you will take away from this chapter.** You will run your first FastAPI server, get JSON from it in the browser and with `curl`, open the `/docs` documentation that nobody wrote by hand, and learn to read the server console: what came in, which function was called, what went back. Then you will add two more addresses and a list of notes.

## Where we are { #where-we-are }

There is nothing yet. There is Dmytro, who knows Django, and Taras, who needs JSON for his mobile app ([the story of the route](index.md#story)). Today Dmytro builds the smallest possible API: one address, one answer.

## Story: the shortest talk with a server { #story }

Taras does not want to wait until Dmytro has built everything. "Give me at least something," he asks, "one address that answers. I will check that my app can talk to your server at all."

In Django, Dmytro would need a project (`startproject`) for this, an app (`startapp`), a function in `views.py`, a line in `urls.py`, and also `settings.py`. Five files just to say "Hello".

??? question "Think: what is the minimum a server needs to answer a `GET /` request?"
    Only two things:

    1. **A link "address → function"**: when a `GET` for `/` arrives, call this function.
    2. **The function itself**, which returns the data.

    Everything else (settings, database, templates, admin) is not needed for "Hello". Django has these two things too: `path("", views.hello)` in `urls.py` and `def hello(request)` in `views.py`. It is just that the frame of a whole site surrounds them. FastAPI gives you only these two things and nothing extra.

## Idea: signs above the doors { #idea }

Imagine a corridor with doors. Above each one there is a sign: "`GET /`: a greeting", "`GET /notes`: the list of notes". A visitor (the client) reads the sign and knocks on the right door. Behind the door sits a worker (your function), who answers.

| In the corridor | In FastAPI |
|---|---|
| the sign above a door | the decorator `@app.get("/")` |
| the worker behind the door | the function `def hello()` |
| the corridor with all the doors | the application `app = FastAPI()` |
| the attendant at the entrance who leads you to the right door | FastAPI: finds the function by method and address |
| a door that does not exist | the answer `404 Not Found`: the attendant says "we have nothing like that here" |

## Step 1. The first endpoint { #step-1 }

The whole server is one file, [`api_01_hello/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/main.py) (without the comments):

```python title="api_01_hello/main.py"
from fastapi import FastAPI

from request_log import log_requests, log_step

app = FastAPI()
log_requests(app)                    # prints every request to the server console


@app.get("/")
def hello():
    """A greeting. FastAPI shows the function's docstring in /docs as the endpoint description."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}
```

The strings in the code are in Ukrainian: `ендпоінт hello` means "endpoint hello", and `Привіт, FastAPI!` means "Hello, FastAPI!".

Line by line:

| Code | What it means |
|---|---|
| `app = FastAPI()` | the **application**, that very "corridor". This is what the server runs |
| `@app.get("/")` | a **decorator**: "when a `GET` for the address `/` arrives, call the function below" |
| `def hello():` | an ordinary Python function. In FastAPI it is called an **endpoint**, or a **path operation** |
| `return {"message": ...}` | an ordinary dictionary; FastAPI turns it into **JSON** by itself |
| `log_requests(app)`, `log_step(...)` | helper lines from [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/request_log.py): they print to the console what is going on. FastAPI does not need them, they are for you |

Three words that you will meet in every chapter:

- A **decorator** is a line with `@` above a function. `@app.get("/")` **does not call** the function now. It only **registers** it: "answer `GET /` with this function". FastAPI will call it later, when a request arrives.
- An **HTTP method** is the verb of a request: `GET` (read), `POST` (create), `PATCH` (change), `DELETE` (delete). The decorator has the same name: `@app.get`, `@app.post`, `@app.patch`, `@app.delete`.
- **JSON** is a text format for data that all programming languages understand. The Python dictionary `{"done": False}` in JSON is `{"done": false}`. JSON is exactly what Taras's app on the phone will read.

??? question "Think: why does the `hello` function have no `request` parameter, like the Django view `def hello(request)`?"
    In Django a view **always** receives a `request` object and takes everything it needs out of it: `request.GET`, `request.POST`.

    In FastAPI a function receives **only what it has declared** in its parameters. `hello` asks for nothing, so it gets nothing. In the next chapter you will see `def get_note(note_id: int)`: FastAPI takes `note_id` out of the address by itself, turns it into a number and passes it in. This is the main idea of FastAPI: **you describe what the function needs, and FastAPI fetches it**.

### Running it { #run }

From the folder `examples/notes_api/api_01_hello`:

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    fastapi dev
    ```

=== "Windows (PowerShell)"

    ```powershell
    py -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    fastapi dev
    ```

You need Python 3.11 or newer: on an older one `pip` will not find a recent FastAPI (`Requires-Python >=3.11`). The systems differ only in the first two commands; everything after that is the same. For WSL, "running scripts is disabled", a busy port and other traps, see [Running the examples on Windows, Linux, macOS](https://github.com/NikoriakViktor/news_hub/blob/main/examples/RUNNING.md).

- `python3 -m venv .venv` (Windows: `py -m venv .venv`) creates a **virtual environment**: a separate folder with its own Python and libraries, so that the libraries of this project do not get mixed up with others.
- `pip install -r requirements.txt` installs `fastapi[standard]`: FastAPI itself, the `fastapi` command and the **uvicorn** server, which listens to the network and passes requests to the application.
- `fastapi dev` runs the server in development mode: you change a file, and the server restarts by itself. The command learns which variable to run from [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/pyproject.toml): `entrypoint = "main:app"` means "the file `main.py`, the variable `app`".

The FastAPI documentation recommends doing the same with a tool called `uv`: it creates the environment itself, and you do not have to activate it. For now `pip` is enough, and `uv` will appear in [chapter 7+](07b_uv_project.md), when Taras has to run the project too.

The terminal looks "frozen", and that is normal: the server is running and waiting for requests. Stop it with `Ctrl+C`. In the address `http://127.0.0.1:8000`, `127.0.0.1` is your computer, and `8000` is the port, the number of the "door" behind which the server listens.

### The result { #result-1 }

A browser is a client too: open http://127.0.0.1:8000/. Or in a second terminal use `curl`, a program that sends an HTTP request and prints the response. The output (the status code of the response is in square brackets):

```text
$ curl http://127.0.0.1:8000/
{"message":"Привіт, FastAPI!"}
[HTTP 200]
$ curl http://127.0.0.1:8000/nothing
{"detail":"Not Found"}
[HTTP 404]
```

And here is what the **server** printed at the same time (the real console):

```text
──► GET /
    ендпоінт hello
◄── 200 GET / · 9.5 мс

──► GET /nothing
◄── 404 GET /nothing · 0.3 мс   ← FastAPI відповів сам, наш код не викликався
```

In this output `мс` means "ms", and the note on the last line says: "FastAPI answered by itself, our code was not called".

Reading these lines is the most important skill of the whole route:

| Line | What it means |
|---|---|
| `──► GET /` | the request reached the server: the method and the address |
| `    ендпоінт hello` | FastAPI called **our** function `hello` |
| `◄── 200 GET / · 9.5 мс` | what the server answered and how long it took |
| no lines between `──►` and `◄──` | our code was **not** called: FastAPI answered by itself |

There is no sign for `/nothing`, so the FastAPI attendant answered `404` by itself, and not a single line of our code ran. We never wrote the "not found" error.

### Documentation that nobody wrote { #docs }

Open http://127.0.0.1:8000/docs. This is **Swagger UI**: a page that shows all the endpoints, and you can call each of them with the **Try it out → Execute** button. The description of the endpoint is the docstring of the `hello` function.

How does it know about our endpoints? FastAPI builds a description of the API in the **OpenAPI** format and serves it at `/openapi.json`. A real fragment:

```text
openapi keys: ['openapi', 'info', 'paths']
paths: {"/": {"get": {"summary": "Hello", "description": "Привітання. Docstring функції FastAPI показує в /docs як опис ендпоінта.", "operationId": "hello__get", ...}}}
```

`/docs` only draws this JSON. The function name `hello` became the `summary`, and the docstring became the `description`. Taras can open `/docs` and see for himself what Dmytro's server can do, without a single letter of explanation.

??? question "Think: Dmytro renamed the function `hello` to `greet`. What changes in `/docs`? And in the address?"
    In `/docs` the name changes (`summary`: "Greet"). The address does **not**: it is written in the decorator `@app.get("/")`, not in the function name. The client sees the address and the method; the function name is the server's own business.

## Step 2. A few addresses and the first data { #step-2 }

Taras is pleased: his app received `{"message": ...}`. "Now give me the notes," he says. "And something about the server itself: what it is called, how many notes there are."

There is nowhere to keep notes yet, since there is no database. Dmytro takes the simplest storage that Python has: a **dictionary in memory**. The key is the number of the note, the value is the note itself. [`api_02_more_endpoints/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_02_more_endpoints/main.py):

```python title="api_02_more_endpoints/main.py"
app = FastAPI(title="Нотатки")       # the title is shown at the top of the /docs page

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


@app.get("/")
def hello():
    """A greeting."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}


@app.get("/about")
def about():
    """What this application is."""
    log_step("ендпоінт about")
    return {"app": "Нотатки", "version": 2, "notes_count": len(NOTES)}


@app.get("/notes")
def list_notes():
    """All notes as a list."""
    log_step("ендпоінт list_notes")
    return list(NOTES.values())          # dict.values() → a list of dictionaries → a JSON array
```

The title `Нотатки` means "Notes". The three notes are "Купити молоко" ("Buy milk"), "Вивчити FastAPI" ("Learn FastAPI") and "Подзвонити мамі" ("Call mum").

What is new:

- **Several endpoints in one application.** Each address has its own decorator and its own function. A corridor with three doors.
- **`FastAPI(title="Нотатки")`** is the name at the top of `/docs`.
- **A function can return a list.** `list(NOTES.values())` is a list of dictionaries; in JSON that is an **array** `[...]`.

### The result { #result-2 }

```text
$ curl http://127.0.0.1:8000/about
{"app":"Нотатки","version":2,"notes_count":3}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
[HTTP 200]
$ curl http://127.0.0.1:8000/nothing
{"detail":"Not Found"}
[HTTP 404]
```

The Python value `False` became the JSON value `false` in the response: FastAPI turned the dictionary into JSON by itself.

??? question "Think: Taras added a note straight into the `NOTES` dictionary and restarted the server. What will he see in `/notes`?"
    Three notes again. The dictionary lives in the **memory of the server process**. The process stopped, and the memory was freed; it started again, and the dictionary was created again from those three lines in the code. On top of that, `fastapi dev` restarts the server every time a file is saved.

    For now this is even handy: every run starts with clean data. But a real application needs a memory that survives a restart. Dmytro will solve this problem in [chapter 8](08_raw_sql.md) with a database.

### How FastAPI picks a function { #routing }

```mermaid
flowchart TD
    subgraph s1["1. A request arrives"]
        direction LR
        req["GET /about"]
    end
    subgraph s2["2. FastAPI looks for the sign"]
        direction LR
        find{"is there a function<br>for GET /about?"}
    end
    subgraph s3["3. The response"]
        direction LR
        invokeAbout["call about()<br>dictionary → JSON, 200"]
        nf["404 Not Found<br>our code was not called"]
    end
    req --> find
    find -->|yes| invokeAbout
    find -->|no| nf
    class req step;
    class find decision;
    class invokeAbout success;
    class nf error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

FastAPI looks for a function by the **pair "method + address"**. `GET /notes` and `POST /notes` are two different signs above the same door. We will get to `POST` in [chapter 3](03_writing.md).

## The rule { #rule }

- An endpoint = a **decorator** (method + address) + a **function**. The decorator registers, FastAPI calls.
- The function returns ordinary Python data (a dictionary, a list), and FastAPI turns it into JSON.
- Addresses without a function are handled by FastAPI itself: `404`. You can see it in the console: there is nothing between `──►` and `◄──`.
- `/docs` and `/openapi.json` appear by themselves: from the addresses, function names and docstrings.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| "address → function" | the line `path("about/", views.about)` in `urls.py` | the decorator `@app.get("/about")` above the function |
| the function | `def about(request): ...` in `views.py` | `def about(): ...`, without `request` |
| return JSON | `return JsonResponse({...})` | `return {...}` |
| return a list | `JsonResponse([...], safe=False)` | `return [...]` |
| no such address | `404` from Django | `404` from FastAPI |
| API documentation | none (in DRF it takes a separate library) | `/docs` and `/openapi.json` by themselves |
| run for development | `python manage.py runserver` | `fastapi dev` |
| minimum number of files | `manage.py`, `settings.py`, `urls.py`, `views.py`, … | `main.py` |

For how the same thing works in Django, see [URLs and views](https://nikoriak.dev/notes_chat_app/en/tutorials/01_hello_django/urls_and_views/) in the book Notes Chat App.

## Compare with the previous step { #diff }

```bash
git diff --no-index examples/notes_api/api_01_hello/main.py examples/notes_api/api_02_more_endpoints/main.py
```

`1 file changed, 34 insertions(+), 18 deletions(-)`. The main part of the difference (comments left out):

```diff
-app = FastAPI()
+app = FastAPI(title="Нотатки")       # the title is shown at the top of the /docs page
+NOTES = {
+    1: {"id": 1, "title": "Купити молоко", "done": False},
+    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
+    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
+}
+@app.get("/about")
+def about():
+    ...
+@app.get("/notes")
+def list_notes():
+    ...
+    return list(NOTES.values())
```

## Check yourself { #check }

??? question "1. What does the line `@app.get("/notes")` do at the moment Python reads the file?"
    It only registers the function under it as the answer to `GET /notes`. The function itself is called later, for every such request.

??? question "2. In the server console there is not a single line between `──► GET /favicon.ico` and `◄── 404`. What does that mean?"
    The browser asked for the site icon on its own, and the application has no such address. FastAPI answered `404` by itself, our code was not called.

??? question "3. A function returned `{"done": False}`. What does the client receive?"
    The JSON text `{"done":false}` with status code `200`. FastAPI does the Python → JSON conversion.

??? question "4. Where does `/docs` take the description of an endpoint from?"
    From the function's docstring. The function name becomes the heading (`summary`).

??? question "5. Why do notes added to the dictionary while the server is running disappear after a restart?"
    The dictionary lives in the memory of the server process. A new process means a new dictionary from the code.

## What's next { #next }

**Growth point.** Taras got the whole list. But on the screen of a single note he needs **one** note, by its number. And a search. [Chapter 2. Reading: the path and the query string](02_reading.md).

Official FastAPI documentation: [First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/) — [path operation and decorator](https://fastapi.tiangolo.com/tutorial/first-steps/#step-3-create-a-path-operation), [interactive documentation `/docs`](https://fastapi.tiangolo.com/tutorial/first-steps/#interactive-api-docs).
