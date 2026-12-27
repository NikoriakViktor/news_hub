---
title: "How to Create an API with Python: a 13-Line Example"
description: "How to create an API with Python and FastAPI: one file of 13 lines, running fastapi dev, requests from a browser, the 422 error and ready /docs."
---

# How to Create an API with Python: a 13-Line Example

**In short.** To create an API with Python, install FastAPI, create `app = FastAPI()` and mark a function with the `@app.get("/")` decorator: the dictionary it returns becomes JSON. Run `fastapi dev` and open `http://127.0.0.1:8000/docs`. The whole example below takes 13 lines.

> Step 0 · section 1 of 2. Code: [`examples/first_api/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/first_api/main.py).
> Theory: [HTTP Request Structure Explained: Headers, Body, Cookies](../../01_http_and_rest/http_anatomy.md), [HTTP Status Codes for REST APIs: List and When to Use](../../01_http_and_rest/status_codes.md).

> **What you will take away from this section.** You will start your own server and get JSON from it in the browser and with `curl`. You will understand how FastAPI connects an address with a function, and how the type annotation `news_id: int` turns into a check of the incoming data. You will see your first `422` error, learn to read it and open the `/docs` documentation that nobody wrote by hand.

## Story: a function you cannot import { #story }

Dmytro wrote a Python function that returns a news item by its number. It works great: `get_news(7)`, and there is the news item.

His friend Taras is writing a mobile app and a Telegram bot in another city. He also needs news by number. He writes to Dmytro: "Give me your function".

??? question "Think: can Taras simply write `from dmytro import get_news` in his phone app?"
    No. The function lives in a program on Dmytro's computer. Taras's app runs on another device and may even be written in another language. You cannot import a function from across the country.

    What you can do is let the function be **called over the network**: Taras sends a request to an address, Dmytro's program calls the function and sends the result back. A program that accepts requests this way is a **server**. And the agreement about what to send to which addresses is an **API**. That is exactly what we are going to make now.

## The task { #task }

Start your own server, get JSON from it in the browser, see documentation that nobody wrote, and get your first `422` error.

## Idea: an intercom at the door { #idea }

Imagine the entrance of an apartment block with an intercom. The panel has apartment numbers. You dial `7`, and whoever lives in apartment seven answers. You dial `42`, and it is a different person. A number that the building does not have is simply not accepted by the intercom.

??? question "Think: in this intercom, what matches the address of a request, and what matches a function on the server?"
    The **apartment number** is the address of the request: `/news/7`. The **resident** who answers is the function the server calls for that address. And the **intercom panel**, which connects a number with an apartment, is FastAPI.

    The intercom also checks that you dialed a number. FastAPI does the same: if the address must hold a number and `abc` arrives, the resident is not even bothered. You will see this [below](#error-422).

## The change: the file `main.py` { #change }

Here is the whole server. It is the file [`examples/first_api/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/first_api/main.py):

```python title="main.py"
from fastapi import FastAPI

app = FastAPI(title="Перший API")


@app.get("/")
def hello() -> dict[str, str]:
    return {"message": "Привіт! Це відповідь сервера"}


@app.get("/news/{news_id}")
def get_news(news_id: int, lang: str = "uk") -> dict[str, int | str]:
    return {"id": news_id, "lang": lang, "title": f"Новина номер {news_id}"}
```

Line by line:

| Code | What it means |
|---|---|
| `app = FastAPI(...)` | the application: what the server will run |
| `@app.get("/")` | "when a `GET` comes to the address `/`, call the function below" |
| `return {...}` | an ordinary Python dictionary; FastAPI turns it into JSON by itself |
| `"/news/{news_id}"` | `{news_id}` is the changing part of the address: `/news/7`, `/news/42` |
| `news_id: int` | a **type annotation**: FastAPI checks that the address holds a number and passes an `int`, not a string |
| `lang: str = "uk"` | the parameter is not in the path → FastAPI looks for it after `?`: `/news/7?lang=en`; if it is not passed, it will be `"uk"` |

Let us explain three words from the table in more detail.

- A **decorator** is the line with `@` above a function. `@app.get("/")` does not call the function now. It only **registers** it: "answer `GET /` with this function". This is the intercom panel from the [idea](#idea).
- A **path parameter** is the changing part of the address in curly braces: `{news_id}`. FastAPI sees that the path has `{news_id}` and the function has the argument `news_id`, and connects them by name.
- A **query parameter** is what goes after `?`. The argument `lang` is not mentioned in the path, so FastAPI looks for it there. The default value `"uk"` makes it optional.

Python itself does not check type annotations (`: int`, `-> dict[...]`), but FastAPI does. The whole of [step 2](../02_typing_pydantic/index.md) is about this.

??? question "Think: a client opens `/news/7?lang=en`. Which values will the function `get_news` receive? What type will `news_id` be?"
    `news_id = 7` and `lang = "en"`. The **text** `"7"` came from the address, but thanks to `news_id: int` FastAPI turned it into the **number** `7`. The function receives a ready `int`. We will check this on a real server in the [result](#result).

## Running it { #run }

From the `examples/first_api` folder:

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt    # fastapi[standard]
fastapi dev
```

What happens here:

- `python -m venv .venv` creates a **virtual environment**: a separate folder with its own Python and its own libraries. This way the libraries of one project do not get in the way of another.
- `source .venv/bin/activate` turns this environment on in the current terminal.
- `pip install -r requirements.txt` installs the libraries from the list. It has one line, `fastapi[standard]`: FastAPI itself plus the "standard set" for it. The set holds the `fastapi` command and **uvicorn**, a server program that listens to the network, accepts requests and passes them to the FastAPI application.
- `fastapi dev` starts a server **for development**. This is how the official FastAPI tutorial advises running an application.

??? question "Think: the command `fastapi dev` does not say a word about `main.py` or `app`. How does it know what to run?"
    It searches by itself. The command looks into the current folder, finds `main.py` and in it the variable `app`, which is a FastAPI application. It honestly says what it found in the output below: `main:app`.

The server prints (run of 2026-12-16, FastAPI 0.168.1):

```text
 ⚡️ Starting FastAPI in development mode

 🐍 Using import string: main:app (auto-discovered, use --verbose to learn more)

 💡 You can configure an entrypoint in pyproject.toml for this app with:

    [tool.fastapi]
    entrypoint = "main:app"

 🌐 Server started at http://127.0.0.1:8000
    Documentation at http://127.0.0.1:8000/docs

  Logs:

INFO:     Will watch for changes in these directories: ['/…/examples/first_api']
INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
INFO:     Started reloader process [1207003] using WatchFiles
INFO:     Started server process [1207035]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
```

Let us read it from top to bottom:

- **`Using import string: main:app`**: "take the variable `app` from the file `main.py`". You will see this notation more than once: it means "module:variable".
- **`💡 ... [tool.fastapi]`** is a hint: so that the command does not have to search, the address of the application can be written into the `pyproject.toml` file. In step 0 there is one file, and the search works. In the News Hub project this is done from step 2 on, because there the application lives in `news_hub/api.py`.
- **`Documentation at .../docs`** is the address of the documentation that FastAPI builds by itself. We will open it [below](#docs).
- **`Will watch for changes`** and **`reloader process`** are development mode: you change and save a file, and the server restarts itself. For a real (production) server there is `fastapi run`, without this watching. We will get to it in step 10.
- **`Uvicorn running`**: under the hood the same uvicorn is working. `fastapi dev` only starts it with the right settings.

Your process numbers will be different. The terminal "hangs", and that is normal: the server is working and waiting for requests. To stop it, press `Ctrl+C`.

The address `http://127.0.0.1:8000` consists of two parts. `127.0.0.1` is **your own computer**; only programs on that same computer can reach such a server. `8000` is the **port**: the number of the "door" behind which this particular server listens. Several servers can run on one computer, each on its own port.

## Result: requests from the browser { #result }

Open the addresses in the browser one after another. A browser is a client too: it sends `GET`.

??? question "Think: what will the server answer to `/nothing`? There is no such address in `main.py`."
    `404 Not Found` with the body `{"detail":"Not Found"}`. No function is registered on `/nothing`, so FastAPI itself answers that there is no such address. You did not have to write this error in your code.

Below is what the server answers (code and body):

| Address | Code | Response body |
|---|---|---|
| http://127.0.0.1:8000/ | `200 OK` | `{"message":"Привіт! Це відповідь сервера"}` |
| http://127.0.0.1:8000/news/7 | `200 OK` | `{"id":7,"lang":"uk","title":"Новина номер 7"}` |
| http://127.0.0.1:8000/news/7?lang=en | `200 OK` | `{"id":7,"lang":"en","title":"Новина номер 7"}` |
| http://127.0.0.1:8000/nothing | `404 Not Found` | `{"detail":"Not Found"}` |

The Ukrainian strings mean "Hi! This is the server's response" and "News item number 7". Note `"id":7` without quotes. It is a number, not the string `"7"`: the annotation `news_id: int` worked.

And in the server's terminal a line appears for every request, so you can see that the request arrived (`127.0.0.1:42330` is the address and port of the client, your numbers will be different):

```text
INFO:     127.0.0.1:42330 - "GET / HTTP/1.1" 200 OK
INFO:     127.0.0.1:42338 - "GET /news/7 HTTP/1.1" 200 OK
INFO:     127.0.0.1:42340 - "GET /news/7?lang=en HTTP/1.1" 200 OK
INFO:     127.0.0.1:42354 - "GET /nothing HTTP/1.1" 404 Not Found
```

Each log line is the method, the path, the version of the HTTP protocol and the response code. When something goes wrong, the server log is the first place to look.

The same without a browser, from the terminal (a second one, because the first is taken by the server):

```bash
curl -i http://127.0.0.1:8000/news/7
```

`curl` is a program that sends HTTP requests from the terminal. It is a client just like a browser, only without a window.

```text
HTTP/1.1 200 OK
date: Wed, 11 Nov 2026 21:10:46 GMT
server: uvicorn
content-length: 56
content-type: application/json

{"id":7,"lang":"uk","title":"Новина номер 7"}
```

`-i` shows the response **headers**, the service lines before the body. `content-type: application/json`: the server tells the client "the body holds JSON"; `content-length: 56` is the size of the body in bytes (Cyrillic takes 2 bytes per letter).

A response is read from top to bottom. The first line is the **status line**: the protocol version, the code and its name. Then come the headers, one per line, in the form `name: value`. An empty line separates the headers from the **body**. The date in `date` will be your own; a repeated run gives the rest the same. The structure of a request and a response is described in detail in [HTTP Request Structure Explained: Headers, Body, Cookies](../../01_http_and_rest/http_anatomy.md).

## The first error: `422` { #error-422 }

??? question "Think: a client opens `/news/abc`. The function `get_news` expects `news_id: int`. What will happen: will the function crash with an error, receive the string `"abc"`, or something else?"
    Something else. The function will not even be called. Here is the server's response.

Open http://127.0.0.1:8000/news/abc:

```text
HTTP/1.1 422 Unprocessable Entity

{"detail":[{"type":"int_parsing","loc":["path","news_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
```

(The headers between the status line and the body are left out here so that they do not get in the way.) A line appears in the server log:

```text
INFO:     127.0.0.1:55768 - "GET /news/abc HTTP/1.1" 422 Unprocessable Entity
```

The function `get_news` **was not even called**. FastAPI read `news_id: int`, tried to turn `"abc"` into a number, could not, and answered the client itself about what is wrong:

| Field | Value | In simple words |
|---|---|---|
| `type` | `int_parsing` | could not read an integer |
| `loc` | `["path", "news_id"]` | where: in the address (`path`), the part `news_id` |
| `msg` | `Input should be a valid integer…` | an explanation for a human |
| `input` | `"abc"` | what actually arrived |

Note that `detail` is a **list**. If a request has several errors, FastAPI returns all of them together, not only the first. The client fixes everything in one go.

Without FastAPI you would have to write this check yourself in every function. Forget it, and `int("abc")` inside the function gives `500`: "the server is broken", although it is the client's fault. The format of such errors is described in detail in [`ValidationError`](../../02_typing_and_pydantic/validation_error.md).

## `/docs`: documentation that nobody wrote { #docs }

Open http://127.0.0.1:8000/docs. There is a list of the API's addresses with parameters and types that FastAPI read from the code. Click `GET /news/{news_id}` → **Try it out** → type `7` → **Execute**. The page sends the request itself and shows the response. Type `abc`, and you will see the same `422`.

??? question "Think: how does the `/docs` page know that `news_id` is a number and `lang` is an optional string? You did not write any documentation."
    From the same type annotations in the code: `news_id: int` and `lang: str = "uk"`. FastAPI reads them once and uses them twice: to check requests and to describe the API.

Under the hood `/docs` reads a description of the API in the machine format OpenAPI, http://127.0.0.1:8000/openapi.json:

```text
{"openapi":"3.1.0","info":{"title":"Перший API","version":"0.1.0"},"paths":{"/":{"get":{"summary":"Hello", ...
```

`title` is `FastAPI(title="Перший API")` (the title means "The First API"), and `summary` FastAPI made from the function name `hello`. You changed the code, and the documentation changed too.

**OpenAPI** is a standard format for describing an API: which addresses, which parameters, which responses. It is understood not only by `/docs` but also by Postman and other tools. The documentation cannot "go stale" compared with the code, because it is built from the code every time.

## Traps { #mistakes }

A first run rarely goes perfectly. Here are the five cases that happen most often.

### Case 1: `command not found` { #no-venv }

You opened a new terminal and typed `fastapi dev` right away. The `bash` shell answers (other shells say the same in slightly different words):

```text
bash: line 1: fastapi: command not found
```

??? question "Think: FastAPI is installed. Why does the terminal not find the command?"
    The `fastapi` command is installed into the virtual environment `.venv`, and in the new terminal it is **not turned on**. The same with libraries: Python outside the environment will say `ModuleNotFoundError: No module named 'fastapi'`.

    **Rule:** in every new terminal, first `source .venv/bin/activate` (Windows: `.venv\Scripts\activate`).

### Case 2: "please install fastapi[standard]" { #no-standard }

You installed the library in the short way, `pip install fastapi`, without `[standard]`. The command exists but refuses to work:

```text
To use the fastapi command, please install "fastapi[standard]":

	pip install "fastapi[standard]"

Traceback (most recent call last):
  ...
RuntimeError: To use the fastapi command, please install "fastapi[standard]":
```

??? question "Think: FastAPI is installed. What exactly is missing?"
    FastAPI alone is enough to **write** an application, but not to **run** it. The uvicorn server and the real start command are in the "standard set". `pip install fastapi` installs only the library, and `[standard]` in square brackets adds the set.

    **Rule:** `pip install "fastapi[standard]"` (the quotes are needed: without them some shells, `zsh` for example, treat `[...]` as a file name pattern).

### Case 3: `Could not find a default file to run` { #wrong-folder }

The environment is on, but the server does not start:

```text
 ⚡️ Starting FastAPI in development mode

    Could not find a default file to run, please provide an explicit path
```

??? question "Think: the file `main.py` certainly exists. What does the command lack?"
    `fastapi dev` looks for `main.py` in the **current folder** of the terminal. If you ran it from another folder, the file is not there.

    **Rule:** first `cd examples/first_api`, then `fastapi dev`. Or give the file explicitly: `fastapi dev examples/first_api/main.py`.

### Case 4: the port is already taken { #port-busy }

You started a server in a second terminal and forgot about the first one. Here is what the second server prints (both were started with `--port 8474`; with the default port the brackets will say `8000`):

```text
INFO:     Started server process [4177]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
ERROR:    [Errno 98] error while attempting to bind on address ('127.0.0.1', 8474): address already in use
INFO:     Waiting for application shutdown.
INFO:     Application shutdown complete.
```

??? question "Think: what does “address already in use” mean?"
    Another process is already listening on this port, most often your first server. Two cannot listen at the same "door". So the second server ends right away.

    **Rule:** stop the first server (`Ctrl+C` in its terminal) or start the second one on another port: `fastapi dev --port 8001`.

### Case 5: remove the type, remove the check { #no-type }

Somebody decided that `news_id: int` is needless strictness and wrote `news_id: str`.

??? question "Think: what will `/news/abc` answer now?"
    ```text
    {'id': 'abc', 'lang': 'uk', 'title': 'Новина номер abc'}
    ```

    Code `200`. The check is gone: the API promises "news item number abc", and the client does not find out it made a mistake. This is worse than `422`.

    **Rule:** the type of a parameter is a check. Write the type you really expect.

## Try it yourself { #try }

1. Add the address `GET /about` that returns `{"project": "News Hub", "step": 0}`. Save the file (`fastapi dev` will restart the server itself) and find the new address in `/docs`.
2. Make `lang` required: remove `= "uk"`. What does `/news/7` without `?lang=` answer now?
3. Change `news_id: int` to `news_id: str`. What does `/news/abc` answer now? Why is that worse?

??? success "Answers"

    1. `@app.get("/about")` plus a function that returns a dictionary. The address appears in `/docs` with no other changes.
    2. `422` with `"type": "missing"` and `"loc": ["query", "lang"]`: a required parameter was not passed.
    3. `200` and `"id": "abc"`. The check is gone: the API promises "news item number abc", and the client does not find out it made a mistake.

    The answer to task 2 from a run:

    ```text
    {'detail': [{'type': 'missing', 'loc': ['query', 'lang'], 'msg': 'Field required', 'input': None}]}
    ```

## The rule { #rule }

!!! tip "Rule"
    The client asks, the server answers with a code and JSON. In FastAPI an address is a decorator, a handler is an ordinary function, and **type annotations are a check of the incoming data**: a wrong request gets `422` before your code runs, and `/docs` describes the API from these very annotations.

## Summary { #summary }

1. A server is a FastAPI application (`app`). For development it is started by `fastapi dev`: it finds `main:app` itself, watches for changes and shows the address of `/docs`.
2. The decorator `@app.get("/path")` connects an address with a function. The dictionary the function returns becomes JSON.
3. `{news_id}` in the path is a path parameter; an argument that is not in the path is a query parameter after `?`.
4. The annotation `news_id: int` is a check: `abc` gets `422`, and the function is not even called.
5. `/docs` and `/openapi.json` are built from the same code, so they do not go stale.

## Check yourself { #questions }

1. What does `main:app` mean in the output of `fastapi dev`?
2. How does a path parameter differ from a query parameter? Give an example of each from `main.py`.
3. Why does the server answer `/news/abc` with `422` and not `500`?
4. What happens if you open `/news/7` before running `fastapi dev`?

??? success "Answers"

    1. "Take the variable `app` from the file `main.py`": that is the FastAPI application the server will run. `fastapi dev` found it by itself and showed what it found.
    2. A path parameter is part of the address itself: `news_id` in `/news/7`. A query parameter comes after `?`: `lang` in `/news/7?lang=en`.
    3. FastAPI checks `news_id: int` before calling the function. `abc` does not turn into a number, so the client gets `422`, "an error in the request". It never gets as far as code that could fail with `500`.
    4. The browser cannot connect: nobody is listening on port `8000`. This is not even a server response with a code: there is simply nobody to answer.

## What is next { #next }

The server works, and you have seen both sides of the conversation: the client and the server. Before going to step 1, it is worth checking honestly whether your basics are enough: Python, the terminal, git, HTTP and SQL.

[What to Know Before Learning FastAPI: a 14-Question Check](readiness.md): what you need to know so as not to get lost later.

**Official documentation:** [FastAPI: First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/): the first application and `/docs`; [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/): the parts of an address and their types.
