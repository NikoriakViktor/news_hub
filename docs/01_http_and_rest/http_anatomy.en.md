---
title: "HTTP Request Structure Explained: Headers, Body, Cookies"
description: "The structure of an HTTP request and response with examples: method, URL, headers, body, status code and cookies, and how FastAPI reads each part."
---

# HTTP Request Structure Explained: Headers, Body, Cookies

**In short.** An HTTP request consists of a method and an address, headers and a body, and a response consists of a status code, headers and a body. FastAPI takes function parameters from exactly these parts: the path, the string after the question mark, headers, cookies or the request body.

> **What you will take away from this chapter.** You will see what an HTTP message is made of, byte by byte. You will know where FastAPI takes each parameter of your function from. And when something "does not arrive", you will be able to find the reason yourself.
>
> **How to read.** The chapter has "Think" questions. First answer them yourself, even if it is a guess, and only then open the hint. Being right matters less here: what matters is to notice where your picture differed from what the run showed.

## Story: a header that "is not there" { #story }

Dmytro is writing a FastAPI server that serves notes. Taras is building a mobile app for it. To be able to find requests in the logs, they agreed that the client adds its own identifier to every request and the server reads it.

Dmytro writes a function:

```python
@app.post("/inspect")
async def inspect_http(x_request_id: Annotated[str | None, Header()] = None) -> dict:
    return {"x_request_id": x_request_id}
```

Taras writes: "I send `X_Request_ID: under`, and your response says `null`. You have a bug." Dmytro checks his code and sees that everything is right. He checks Taras's code: the header is there.

One of the two is wrong. But to understand which one, you have to see what FastAPI **hides** from us: what exactly is on the network between Taras's phone and Dmytro's function. That is what we are going to do. You will get the answer [at the end](#solution), and you will reach it on your own.

## Step 1. The idea: HTTP is a letter { #idea }

Forget about code for a minute. Imagine that the client and the server talk by **paper letters**.

??? question "Think: what must a letter contain so that the postman delivers it and the receiver understands what to do?"
    You will get a list roughly like this:

    1. **What to do and where.** "Please hand out / accept / delete" and an address: "the notes cabinet, card 42".
    2. **Notes on the envelope.** Who is writing, what language the contents are in, how many pages are inside, "urgent".
    3. **The contents**: the pages inside the envelope. There may be none: "just give me the note" needs no contents.

    This is almost exactly an HTTP request. Compare:

    | In a letter | In HTTP | Example |
    |---|---|---|
    | what to do | the **method** | `GET`: hand it out, `POST`: accept it, `DELETE`: delete it |
    | where | the **path** and the **query string** | `/notes/42`, `?done=true` |
    | notes on the envelope | **headers** | `User-Agent: MyClient/1.0`, `Content-Type: application/json` |
    | contents | the **body** | `{"title": "Купити молоко"}` (the title means "Buy milk") |

The server's response is a **letter going back**. It also has an envelope with notes (headers) and contents (a body). Only instead of "what to do", the first line holds the **result**: "200: done", "404: there is no such card".

## Step 2. What the letter really looks like { #wire }

Now let's look at the real bytes. For this, [`examples/http_anatomy`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/http_anatomy) has two files:

- `inspect_app.py`: a server that returns everything it received;
- `raw_client.py`: a client without any libraries: it puts text straight into a network connection (a socket). So we see every character that goes over the network.

```bash
fastapi dev inspect_app.py --port 8014  # terminal 1: the server
python raw_client.py                    # terminal 2: the client
```

??? question "Think: is HTTP a binary format, like a picture, or plain text you can read with your eyes?"
    See for yourself: here is the request that `raw_client.py` sent, without any changes:

    ```text
    POST /inspect?debug=1 HTTP/1.1
    Host: 127.0.0.1:8014
    User-Agent: MyClient/1.0
    X-Request-ID: abc-1
    Cookie: session_id=tok-123
    Content-Type: application/json
    Content-Length: 38
    Connection: close

    {"title": "Купити молоко"}
    ```

    HTTP/1.1 is **plain text**. You can type it by hand (and that is what `raw_client.py` does). Newer versions (HTTP/2, HTTP/3) send the same parts in binary form, but the meaning is the same.

Let's read this letter line by line:

1. **`POST /inspect?debug=1 HTTP/1.1`** is the first line: what to do (`POST`), where (`/inspect`), with which details (`?debug=1`) and in which version of the protocol. Note that the query string `?debug=1` is **part of the address**, not a separate section of the letter.
2. **`Name: value`** lines are the headers, each on its own line. These are the notes on the envelope.
3. **An empty line** is the border between the envelope and the contents.
4. **`{"title": "Купити молоко"}`** is the body: the note that Taras's app creates.

??? question "Think: how does the server know that the body has ended? What if the client wants to send one more paragraph?"
    It cannot guess. It is **told**: `Content-Length: 38` means "the body is exactly 38 bytes". The server reads 38 bytes and considers the letter complete.

    Now count the characters in `{"title": "Купити молоко"}`. There are 26, but the header says 38.

??? question "Think: where did the other 12 come from?"
    `Content-Length` counts **bytes**, not characters. In the UTF-8 encoding a Latin letter takes 1 byte and a Cyrillic one takes 2. The words `Купити молоко` have 12 Cyrillic letters (the space is 1 byte, like a Latin letter), so each letter adds one more byte: 26 + 12 = 38.

    Check it yourself:

    ```python
    >>> len('{"title": "Купити молоко"}'), len('{"title": "Купити молоко"}'.encode())
    (26, 38)
    ```

    Whoever writes their own HTTP client and counts `len(string)` sends `Content-Length: 26`. Then the server cuts the body off in the middle of a word. HTTP libraries (`httpx`, `requests`) count the bytes themselves, so this mistake does not happen with them.

Now the server's response, the letter going back:

```text
HTTP/1.1 200 OK
date: Thu, 24 Dec 2026 12:51:55 GMT
server: uvicorn
content-length: 223
content-type: application/json
x-server: notes-demo
set-cookie: visited=true; Path=/; SameSite=lax
connection: close

{"method":"POST","path":"/inspect","query":{"debug":"1"},"user_agent":"MyClient/1.0","x_request_id":"abc-1","session_id":"tok-123","raw_body":"{\"title\": \"Купити молоко\"}","title":"Купити молоко"}
```

The structure is the same: the first line, the headers, an empty line, the body. Only the first line differs: instead of "what to do" it holds the **result** `200 OK`.

??? question "Think: the client sent `Content-Type`, and the server answered with `content-type` in lowercase. Is that a mistake?"
    No. Header names are **case-insensitive**: `Content-Type`, `content-type` and `CONTENT-TYPE` are the same header. The server is free to write them as it likes, and the client has to read any variant.

## Step 3. Who unpacks the letter { #unpack }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }. The addresses in it come from a later project of the book, the news aggregator, but the path of a request is the same as in the notes.

Between the network and Dmytro's function, the letter goes through two "post office workers":

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    N["network<br>HTTP text"] --> U["uvicorn<br>reads bytes,<br>splits them into parts"]
    U --> F["FastAPI<br>finds the route,<br>hands the parts to parameters,<br>checks types"]
    F --> E["your function<br>gets ready values"]
    E -->|"returns a dict"| F2["FastAPI<br>makes JSON,<br>status and headers"]
    F2 --> U2["uvicorn<br>writes the response text"] --> N2["network"]

    class N,N2 warning
    class U,U2,F,F2 step
    class E success
```

- **uvicorn** is the mail sorter. It reads bytes from the network, sees the first line, the headers and the body, and passes them on already taken apart.
- **FastAPI** is the secretary. It looks at the **signature of your function** and gives each parameter the part of the letter it needs.

??? question "Think: a function has the parameters `user_agent`, `x_request_id`, `session_id` and `note: NoteCreate`. How does FastAPI decide which part of the letter each one comes from?"
    From how the parameter is **declared**:

    ```python title="inspect_app.py"
    @app.post("/inspect")
    async def inspect_http(
        request: Request,                                             # the whole letter as it is
        response: Response,                                           # a blank response form, to add headers
        note: NoteCreate,                                             # Pydantic model → body
        user_agent: Annotated[str | None, Header()] = None,           # Header() → header
        x_request_id: Annotated[str | None, Header()] = None,
        session_id: Annotated[str | None, Cookie()] = None,           # Cookie() → the Cookie header
    ) -> dict:
        response.headers["X-Server"] = "notes-demo"
        response.set_cookie("visited", "true")
        return {
            "method": request.method,
            "path": request.url.path,
            "query": dict(request.query_params),
            "user_agent": user_agent,
            "x_request_id": x_request_id,
            "session_id": session_id,
            "raw_body": (await request.body()).decode(),
            "title": note.title,
        }
    ```

    The rule is this:

    - a **Pydantic model** is the body;
    - **`Header()`** is a header;
    - **`Cookie()`** is a cookie;
    - **a name that appears in the path** (`/notes/{note_id}`) is the path;
    - **the other simple types** are the query string (`?limit=5`).

    `Request` is the whole letter as it is, in case you need something unusual.

??? question "Think: the header is called `User-Agent`, with a hyphen. But a Python variable name cannot contain a hyphen. How does FastAPI connect the `user_agent` parameter to the header?"
    FastAPI converts the parameter name: it replaces `_` with `-` and ignores the case. So `user_agent` looks for the header `user-agent`, and `x_request_id` looks for the header `x-request-id`.

    Look at the server's response above: `"user_agent":"MyClient/1.0","x_request_id":"abc-1"`. Both headers were found.

### The full map: every part of the letter and how to get it { #map }

Now that the idea is clear, here is the exact map. It lists every part of a request, what it looks like on the network and the two ways FastAPI gets it. The first way is a declared parameter: FastAPI finds the value itself, checks the type and shows the parameter in `/docs`. The second is the `Request` object: raw access without checks.

| Part of the request | What is in it | Declared parameter | Through `Request` |
|---|---|---|---|
| method | `GET`, `POST`, `PUT`, `PATCH`, `DELETE` | the `@app.post(...)` decorator | `request.method` |
| path | `/inspect`, `/notes/42` | path parameter `note_id: int` | `request.url.path` |
| query string | `?done=true&limit=5` after the `?` | `limit: int = 10` or `Query()` | `request.query_params` |
| headers | `Name: value` pairs | <code>Annotated[str &#124; None, Header()]</code> | `request.headers` |
| cookie | the header `Cookie: session_id=tok-123` | <code>Annotated[str &#124; None, Cookie()]</code> | `request.cookies` |
| body | JSON, a form, a file | a Pydantic model | `await request.body()`, `await request.json()` |

A response is put together from the same parts, only in the other direction:

| Part of the response | How to set it in FastAPI |
|---|---|
| status code | `status_code=201` in the decorator; `response.status_code`; `HTTPException(404)` |
| headers | a `response: Response` parameter → `response.headers["X-..."] = ...` |
| cookie | `response.set_cookie(...)` |
| body | what the function returns (FastAPI turns it into JSON according to `response_model`); or a ready response: `JSONResponse`, `StreamingResponse`, `FileResponse` |

`Request` and `Response` are classes of Starlette, the library FastAPI is built on. FastAPI only re-exports them: `from fastapi import Request, Response`.

??? question "Think: if `Request` gives access to everything, why declare parameters with `Header()`, `Query()` and models at all?"
    A declared parameter is a promise that FastAPI checks for you. The type is converted (the string `"5"` becomes the number `5`). If the value is missing or wrong, the client gets a `422` with an exact `loc`, and the parameter appears in the `/docs` documentation. With `Request` you have to do all of this by hand, and it is easy to miss a mistake. So `Request` is used only for what cannot be described with parameters.

## The answer to the story { #solution }

Now you have everything you need to settle the argument between Dmytro and Taras.

??? question "Think: Taras sends `X_Request_ID`. What does FastAPI look for when the parameter is `x_request_id`? Do these names match?"
    FastAPI looks for `x-request-id`, with **hyphens**, because that is how it converted the parameter name. Taras sends `x_request_id`, with **underscores**. For HTTP these are two **different** headers. A run:

    ```text
    === POST /inspect HTTP/1.1 {'X_Request_ID': 'under'} {"title":"m"}
    HTTP/1.1 200 OK
    ...
    {"method":"POST","path":"/inspect","query":{},"user_agent":null,"x_request_id":null,"session_id":null,"raw_body":"{\"title\":\"m\"}","title":"m"}
    ```

    Taras is wrong: in HTTP, header names are written with hyphens. And this is not a small thing. If nginx stands in front of the server, by default it **throws away** headers with underscores (`underscores_in_headers off`). Then even `request.headers` will not see this header.

    The right way: `X-Request-ID: under`.

Notice **how** we found the reason. We did not guess from the code. We looked at the real letter and compared it with what the function expected. This is the main technique of debugging HTTP.

## When the letter does not reach the function { #not-reached }

Sometimes the function **is not called at all**, and the client still gets a response. Who is answering then? The letter was stopped earlier: by uvicorn, by the router or by FastAPI before calling the function.

For each case, first try to predict the response yourself, then compare it with the output.

### Case 1: the trailing slash { #slash }

In the example, the list route is deliberately declared with a slash: `@app.get("/notes/")`. The client asks for `GET /notes`, without a slash at the end.

??? question "Think: a 404 ("there is no such thing") or something else?"
    ```text
    === GET /notes HTTP/1.1
    HTTP/1.1 307 Temporary Redirect
    server: uvicorn
    content-length: 0
    location: http://127.0.0.1:8014/notes/
    ```

    Not a 404. Starlette, which FastAPI is built on, noticed an almost correct address and answered with a **redirect**: "you want to go here", in the `location` header. A browser follows it by itself. A client that does not follow redirects gets an empty response and wonders for a long time why "the server returned nothing".

    **Rule:** write the path exactly as it is in the route. And keep to one style in your routes: in the [notes route](../notes_tutorial/02_reading.md) all addresses have no slash: `/notes`, `/notes/{note_id}`.

### Case 2: the right address, the wrong action { #method }

The `/notes/` route can only do `GET`. The client sends `DELETE /notes/`.

??? question "Think: how is this different from the case "there is no such address"?"
    ```text
    === DELETE /notes/ HTTP/1.1
    HTTP/1.1 405 Method Not Allowed
    allow: GET
    content-type: application/json
    {"detail":"Method Not Allowed"}
    ```

    `404` means "there is no such address". `405` means "the address exists, but this action is not done here". The `allow` header also tells you which actions are allowed.

### Case 3: a letter without a required page { #validation }

The client sends `POST /inspect` with the body `{}`, but the `NoteCreate` model requires the `title` field.

??? question "Think: will the function be called with an empty `title` or not?"
    ```text
    === POST /inspect HTTP/1.1  {}
    HTTP/1.1 422 Unprocessable Entity
    content-type: application/json
    {"detail":[{"type":"missing","loc":["body","title"],"msg":"Field required","input":{}}]}
    ```

    It will not. FastAPI checks the letter **before** calling the function and returns `422`. The most useful part here is `loc`. It says **where exactly** the problem is: `["body", "title"]` means "the body has no `title` field". The first element of `loc` always names the part of the letter: `body`, `query`, `header`, `path` or `cookie`.

### Case 4: an optional header declared as required { #header-required }

Dmytro declares `x_request_id: Annotated[str, Header()]`, without `= None`.

??? question "Think: what does a client that did not send this header get?"
    Without a default value, FastAPI considers the parameter **required**. A client without the header gets a `422`, and `loc` points to the header: `["header", "x-request-id"]`. The function is not called.

    ```text
    GET /x без заголовка → 422, loc: ['header', 'x-request-id']
    ```

    The words `без заголовка` in this output mean "without the header".

    **Rule:** if a header is optional, write `= None` and the type <code>str &#124; None</code>.

### Case 5: a body read twice { #double-read }

Dmytro wants to have both the model and the raw JSON "just in case": he declares `note: NoteCreate`, and inside the function he also does `data = await request.json()` and then works with `data`.

??? question "Think: what is wrong here, if both ways read the same body?"
    The data is parsed **twice**, and the second copy is not checked. The model would reject an extra field or a wrong type, but `data` from `request.json()` lets anything through. It becomes easy to get around the model's check: it is enough for the code to take a value from `data` instead of `note`.

    **Rule:** either a model or `Request`. `Request` is only for what a model cannot describe.

## What the server remembers about each letter { #access-log }

uvicorn writes every request to the log. Here is the log of the runs above:

```text
INFO:     127.0.0.1:44776 - "POST /inspect?debug=1 HTTP/1.1" 200 OK
INFO:     127.0.0.1:44784 - "GET /notes HTTP/1.1" 307 Temporary Redirect
INFO:     127.0.0.1:44796 - "DELETE /notes/ HTTP/1.1" 405 Method Not Allowed
INFO:     127.0.0.1:44802 - "POST /inspect HTTP/1.1" 422 Unprocessable Entity
INFO:     127.0.0.1:44808 - "POST /inspect HTTP/1.1" 200 OK
```

??? question "Think: a password can be sent in the address (`?password=...`) or in the body. Which place is more dangerous and why? Hint: look at what exactly is written to the log."
    The log holds the **first line of the letter together with the query string** (`?debug=1`), but neither the headers nor the body. So everything in the address settles in the server's logs, in proxy logs and in the browser history. From there, anyone with access to the logs can read it.

    **Rule:** send secrets in headers (`Authorization`) or in the body, but never in the URL.

## Cookie: a note the browser sends back on its own { #cookies }

The response had the header `set-cookie: visited=true; Path=/; SameSite=lax`. It is a request to the browser: "remember `visited=true` and add it to every next letter to this site". And the browser does: it sends the header `Cookie: visited=true`. This is exactly how `session_id=tok-123` got into our first request.

??? question "Think: the cookie holds a session token. Who else, apart from the server, can read it or send it?"
    There are three such threats. A separate flag protects against each:

    - **JavaScript on the page.** If an attacker has injected their own script (XSS), the script can read the cookie. `HttpOnly` protects: scripts do not see such a cookie.
    - **Anyone on the network.** If the site is opened over `http://`, the letter goes as open text, together with the cookie. `Secure` protects: the browser sends such a cookie only over HTTPS.
    - **Someone else's site.** It can make the browser send a request to your site, and the browser adds the cookie by itself (CSRF). `SameSite` protects: it limits from which sites the cookie is added.

    ```python
    response.set_cookie("sid", token, httponly=True, secure=True, samesite="strict", max_age=3600)
    ```

    ```text
    set-cookie: sid=tok; HttpOnly; Max-Age=3600; Path=/; SameSite=strict; Secure
    ```

    Look at our first response: it only had `SameSite=lax`. By default FastAPI does **not set** `HttpOnly` and `Secure`, so for sessions you have to state them explicitly.

## Why you cannot trust what is written on the envelope { #trust }

One more property of a letter that is easy to forget: **the sender writes all the notes on the envelope.** The server cannot check whether they are true.

??? question "Think: a client sent `X-Forwarded-For: 10.0.0.1`. Does that mean it really came from the address `10.0.0.1`?"
    No. A client can write anything into `X-Forwarded-For`, `User-Agent` and `X-Request-ID`. `X-Forwarded-For` makes sense only when **your own** proxy (nginx) in front of the server has added it. That is why uvicorn trusts it only from the addresses listed in `--forwarded-allow-ips`. Otherwise anyone could get around an IP restriction simply by writing in someone else's address.

And one more thing: HTTP without TLS is a letter **without an envelope**. Everything, including `Authorization` and `Cookie`, goes as open text, and every network node on the way sees it. So from the outside, HTTPS only ([step 11](../tutorials/11_compose_deploy/index.md)).

## How to debug: four tools { #debugging }

The story of Dmytro and Taras taught the main thing: to understand what broke, you have to look at the **real** letter, not at your own code. Here is what to do it with:

- **What arrived at the server.** A temporary endpoint, like `/inspect` above, returns `request.headers`, `request.query_params` and `await request.body()`. That way you see what the client really sent.
- **What went back.** `curl -i URL` shows the response headers. `curl -v URL` also shows the headers of the request that `curl` itself sent.
- **`422`.** The first element of `loc` says which part of the letter to look in: `body`, `query`, `header`, `path` or `cookie`. The rest of `loc` is the path to the field.
- **A `307` in the uvicorn log** next to a request that "returned nothing" is almost always a slash at the end of the path.

## Summary: the four ideas of this chapter { #summary }

1. **HTTP is a letter:** the first line (what and where, or the result), headers (notes on the envelope), an empty line, the body.
2. **FastAPI spreads the letter over the function's parameters** according to how they are declared: a model is the body, `Header()` is a header, the rest is the path or the query string.
3. **When "something does not arrive", look at the real letter**, not at the code: `curl -v`, `request.headers`, a raw client.
4. **Some letters stop before the function:** `307` is the trailing slash, `405` is the wrong method, `422` is the wrong shape of data (look at `loc`).

## Check yourself { #questions }

1. You send `{"title": "Київ"}` (the title is "Kyiv"). The `len()` of the string is 17. What will `Content-Length` be?
2. A mobile client gets an empty response to `GET /notes`, and the server log shows `307`. What will you tell the client's developer?
3. Your parameter `api_key: Annotated[str | None, Header()] = None` is always `None`. Which two reasons will you check first?
4. A colleague suggests passing the token as `?token=...`, "because it is easier to test". What will you answer?

??? success "Answers"

    1. 21 bytes: `Київ` has 4 Cyrillic letters, and each takes one byte more (17 + 4).
    2. The route is declared with a slash at the end. The client has to ask for `/notes/` (or the route has to be changed), and the client itself evidently does not follow redirects.
    3. The client sends `api_key` with an underscore instead of `api-key`. Or there is a proxy (nginx) between them that throws away headers with `_`.
    4. An address with a token settles in server logs, proxy logs and the browser history. The token is better put into the `Authorization` header.

## Reference { #reference }

Tables for a quick lookup, once the idea is clear.

| Part of the request | Example | How to get it in FastAPI |
|---|---|---|
| method | `GET`, `POST`, `PUT`, `PATCH`, `DELETE` | the `@app.post(...)` decorator; `request.method` |
| path | `/notes/42` | path parameter `note_id: int`; `request.url.path` |
| query string | `?done=true&limit=5` | function parameter `limit: int = 10` or `Query()`; `request.query_params` |
| headers | `X-Request-ID: abc-1` | <code>Annotated[str &#124; None, Header()]</code>; `request.headers` |
| cookie | `Cookie: session_id=tok-123` | <code>Annotated[str &#124; None, Cookie()]</code>; `request.cookies` |
| body | JSON, a form, a file | a Pydantic model; `await request.body()`, `await request.json()` |

| Part of the response | How to set it in FastAPI |
|---|---|
| status code | `status_code=201` in the decorator; `response.status_code`; `HTTPException(404)` |
| headers | a `response: Response` parameter → `response.headers["X-..."] = ...` |
| cookie | `response.set_cookie(...)` |
| body | what the function returns (through `response_model` → JSON); or `JSONResponse`, `StreamingResponse`, `FileResponse` |

| Symptom | Cause | What to do |
|---|---|---|
| the body is cut off | `Content-Length` = `len(string)` | `len(body.encode())`; or an HTTP library |
| `307` instead of data | a slash at the end of the path | the path as in the route |
| a header is always `None` | `_` instead of `-` in the name; nginx drops `_` | `X-Token`, not `X_Token` |
| `422` with `loc: ["header", ...]` | `Header()` without a default value | `= None`, if the header is optional |
| a body model and `await request.json()` together | the data is parsed twice, the model's check is easy to get around | either a model or `Request` |
| trusting `X-Forwarded-For` from anyone | getting around IP restrictions | only from your own proxy (`--forwarded-allow-ips`) |
| a secret in the log | the secret was sent in the URL | a header or the body |

**In the notes project** the same parts of the letter appear one at a time:

- the path and the query string: `GET /notes/{note_id}`, `GET /notes?search=&done=` ([chapter 2](../notes_tutorial/02_reading.md));
- body → the `NoteCreate` model: `POST /notes` ([chapter 3](../notes_tutorial/03_writing.md));
- response headers ([chapter 12](../notes_tutorial/12_middleware.md), [chapter 14](../notes_tutorial/14_rate_limit.md): `Retry-After`);
- `Authorization: Bearer` ([chapter 15](../notes_tutorial/15_auth.md)).

**Later, in the news.** Once the notes are clear, you will see the same parts of the letter in a harder project, News Hub:

- a query string with validation: `GET /api/news?lang=&limit=` ([step 1](../tutorials/01_fastapi_basics/fastapi_app.md));
- body → model: `POST /api/scrape` ([step 1](../tutorials/01_fastapi_basics/scrape_endpoint.md));
- response headers `X-Request-ID`, `Retry-After` ([step 4](../tutorials/04_middleware_redis/index.md));
- `Authorization: Bearer` ([step 8](../tutorials/08_security/index.md));
- `X-Forwarded-For` behind nginx ([step 11](../tutorials/11_compose_deploy/index.md)).

`Request` and `Response` are Starlette classes; FastAPI only re-exports them (`from fastapi import Request, Response`). The output in this chapter was obtained on 2026-12-24 with FastAPI 0.168.4, Starlette 1.11.2, uvicorn 0.58, Python 3.12 (the port in the output is replaced with 8014, as in the example's README). On Python 3.13 and newer the text after `422` is different: `Unprocessable Content`; the number is the same.

## What's next { #next }

You know what the letter is made of. The next question is **what the action in the first line means**. Why can a `GET` be safely repeated and a `POST` not? And what follows from that for caching: [HTTP Methods: Safety, Idempotency, Caching](http_methods.md).

**Sources:** [RFC 9110 — HTTP Semantics](https://www.rfc-editor.org/rfc/rfc9110); [RFC 9112 — HTTP/1.1](https://www.rfc-editor.org/rfc/rfc9112); FastAPI: [Header Parameters](https://fastapi.tiangolo.com/tutorial/header-params/), [Cookie Parameters](https://fastapi.tiangolo.com/tutorial/cookie-params/), [Using the Request Directly](https://fastapi.tiangolo.com/advanced/using-request-directly/), [Response — Change Headers](https://fastapi.tiangolo.com/advanced/response-headers/); [Starlette — Requests](https://starlette.dev/requests/), [Responses](https://starlette.dev/responses/); [MDN — Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Set-Cookie).
