---
title: "FastAPI CORS Error: What It Means and How to Fix It"
description: "What a CORS error means and why the browser blocks a request: origin, preflight, CORSMiddleware settings in FastAPI, allow_credentials and 500 errors."
---

# FastAPI CORS Error: What It Means and How to Fix It

**In short.** A CORS error means the browser did not give the response to the page because the server did not allow its address. In FastAPI add `CORSMiddleware` and put the exact address of the frontend with its port into `allow_origins`, for example `http://localhost:3000`. CORS does not affect `curl` or mobile apps.

> **What you will take away from this chapter.** You will understand why the browser sometimes "doesn't see" a response that the server has just sent successfully, and what to do about it. First we'll look at the browser's rule (the Same-Origin Policy) and set up the CORS permission by hand on the standard `http.server`, to see which headers it is made of. Then `CORSMiddleware` does the same. After that come preflight, all the parameters, the dangerous combination of `["*"]` with `allow_credentials=True`, errors without CORS headers, and a list of origins from the settings. Code: [`examples/cors/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cors/cors_app.py) — `plain_cors_demo.py`, `cors_app.py`, `cors_demo.py`. Versions: FastAPI 0.168.1.

## Story: `200` in the log, an error in the browser { #story }

Besides the mobile app, Taras is making a web version of News Hub. It lives at `https://ui.example.com`, and Dmytro's API at `https://api.example.com`. The page calls `fetch("https://api.example.com/api/me")`.

Dmytro looks at the log: the request arrived, the server answered `200`. But Taras has "blocked by CORS policy" in the browser console, and the script did not get the data.

??? question "Think: the server answered `200`. Then who blocked the response?"
    **The browser.** The response reached it, but it did not hand it to the page's script. The server blocked nothing here. On the contrary, it did not tell the browser that sharing is allowed.

    The typical reaction is to add `allow_origins=["*"]`, and everything starts working. But that can open users' data to any website. To configure CORS correctly, you need to understand **who** blocks what here, and what it protects against.

## Mental model { #mental-model }

Three terms you can't do without.

An **origin** is scheme + host + port: `https://ui.example.com:443`. `http://localhost:3000` and `http://localhost:8000` are different origins, because the ports differ.

The **Same-Origin Policy** is a browser rule: a script from a page of one origin **cannot read** responses from another one. It can send requests.

Why such a rule? Imagine that you have logged in to your online bank, and the browser keeps its cookie. Then you open someone else's site in the next tab. Without this rule, a script from that site could `fetch` from the bank (the browser would add your cookies by itself) and read your balance.

**CORS** (Cross-Origin Resource Sharing) is the server's way to relax this rule: the `Access-Control-Allow-*` headers in a response tell the browser which origin may receive the response.

An everyday analogy: the browser is the doorman of an apartment building. He lets letters (requests) through in both directions, but hands a reply to a resident only when the envelope says "may be given to the resident of flat `ui.example.com`". That mark is put there by the sender of the reply: the server.

Three conclusions that matter more than all the parameters:

1. **CORS is enforced by the browser, not by the server.** `curl`, Postman, Python and a bot ignore CORS.
2. **CORS does not block the request, it hides the response.** The request arrived, the function ran, and only the browser decides whether to give the result to the script.
3. **CORS is not a protection of the server, it is a permission.** Without CORS headers the browser allows nothing. Every line of the configuration relaxes the protection.

## Plain Python first { #plain-python }

CORS is just a few headers. Let's make them by hand on the standard `http.server`. There is no real browser in the demo, so its decision is imitated by the function `browser_reads()`: whether `Access-Control-Allow-Origin` in the response matches the origin of the page.

```python title="plain_cors_demo.py (excerpt)"
def browser_reads(headers: dict[str, str], origin: str) -> bool:
    return headers.get("access-control-allow-origin") in ("*", origin)


class ManualCors(NoCors):
    """CORS by hand: permission for a known origin and an answer to the preflight OPTIONS."""

    def cors_headers(self) -> dict[str, str]:
        origin = self.headers.get("Origin", "")
        return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"} if origin in ALLOWED else {}

    def do_OPTIONS(self) -> None:
        headers = self.cors_headers()
        if headers:
            headers |= {"Access-Control-Allow-Methods": "GET, DELETE",
                        "Access-Control-Allow-Headers": "Authorization"}
        self.send_json(200, {}, headers)
```

`NoCors` is an ordinary JSON server that knows nothing about CORS. `ManualCors` adds the header only if the origin is in the list `ALLOWED = {"https://ui.example.com"}`, and answers `OPTIONS`.

??? question "Think: what will a page from `ui.example.com` get from a server without CORS? And from `ManualCors`: a page from its own origin and one from a foreign `evil.example`?"
    ```text
    --- 1. сервер без CORS: запит з іншого джерела
    200 заголовки CORS: {} | браузер віддасть скрипту: False
    --- 2. CORS вручну: своє джерело, чуже джерело, preflight
    https://ui.example.com: 200 браузер віддасть скрипту: True
    https://evil.example: 200 браузер віддасть скрипту: False
    OPTIONS з https://ui.example.com: 200 {'access-control-allow-origin': 'https://ui.example.com', 'access-control-allow-methods': 'GET, DELETE', 'access-control-allow-headers': 'Authorization'}
    ```

    The output is in Ukrainian: `браузер віддасть скрипту` means "the browser will hand it to the script", and `заголовки CORS` means "CORS headers".

    Without CORS you get `200`, but the script receives nothing: that is Taras's story. With manual CORS your own origin gets permission, the foreign one does not. Notice that both requests got `200`. The server answered both; the only difference is in a header.

Now the error branch. The handler for `/api/boom` answers through the standard `send_error(500, ...)`, and that one knows nothing about our `cors_headers()`:

```text
--- 3. гілка помилки (send_error): заголовок CORS забули
500 браузер віддасть скрипту: False
```

(The second line of the heading says: "error branch (`send_error`): the CORS header was forgotten".)

??? question "Think: what hurts in manual CORS if the application has a hundred endpoints?"
    1. **The header must be added to every response**: successful, `401`, `404`, `500`. Forget it in one branch, and the frontend sees a "CORS error" instead of a clear error.
    2. **The preflight `OPTIONS` must be handled for every path**, with the correct methods and headers.
    3. **It is easy to do it dangerously.** The simplest "fix" (returning in `Access-Control-Allow-Origin` whatever came in `Origin`) allows any website (more on this [below](#wildcard-credentials)).

    This is a job for one layer around the whole application, that is, for [middleware](middleware.md).

## The problem { #problem }

A frontend at `https://ui.example.com` calls `fetch("https://api.example.com/api/me")`. The server answered `200`, the log looks fine, but the browser console says "blocked by CORS policy", and the script did not get the data. The manual solution in plain Python works, but you have to remember every response and every `OPTIONS`, and the shortest way (mirroring any `Origin`) opens the data to all sites.

## How FastAPI solves it: `CORSMiddleware` { #solution }

FastAPI (from Starlette) has a ready-made middleware. It sets the headers on **every** response that passes through it, and answers preflights by itself:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(CORSMiddleware, allow_origins=["https://ui.example.com"])
```

The full configuration with all the parameters is [below](#setup). First let's look at what a preflight is, because without it the parameters make no sense.

## Simple requests and preflight { #preflight }

The browser sends a request right away if it is "simple": `GET`, `HEAD` or `POST` with only safe headers and a `Content-Type` that is one of `application/x-www-form-urlencoded`, `multipart/form-data`, `text/plain`. An ordinary HTML form could send such a request too, so it adds no new risk.

??? question "Think: Taras makes a `fetch` with `method: "DELETE"` and an `Authorization` header. Will the browser send this request right away?"
    No. First the browser asks the server with a separate `OPTIONS` request: "may `ui.example.com` do a `DELETE` with the header `authorization`?". This is the **preflight**, a request sent in advance. Only if the answer allows it will the browser send the `DELETE` itself.

A preflight is needed for everything that is not "simple":

- the methods `PUT`, `PATCH`, `DELETE`;
- `Content-Type: application/json`, that is, almost every `POST` to a JSON API;
- any non-standard header: `Authorization`, `X-Request-ID`, `X-Api-Key`.

```mermaid
sequenceDiagram
    participant B as Browser (page ui.example.com)
    participant M as CORSMiddleware
    participant A as FastAPI route

    B->>M: OPTIONS /api/me<br>Origin: https://ui.example.com<br>Access-Control-Request-Method: DELETE<br>Access-Control-Request-Headers: authorization
    Note over M: answers by itself, the request never reaches the route
    M-->>B: 200 OK<br>Access-Control-Allow-Origin: https://ui.example.com<br>Access-Control-Allow-Methods: GET, POST, DELETE<br>Access-Control-Allow-Headers: ..., Authorization, ...<br>Access-Control-Max-Age: 600
    B->>M: DELETE /api/me + Origin
    M->>A: request unchanged
    A-->>M: response
    M-->>B: response + Access-Control-Allow-Origin
    Note over B: Allow-Origin matches Origin — hand it to the script
```

If the preflight fails, the browser **does not send** the main request. A simple request is always sent, and the check happens on the response.

The same path step by step, for a preflight from `ui.example.com`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph P1 ["1 · the browser asks"]
        direction LR
        a1["OPTIONS /api/me<br>Origin: ui.example.com"] --> a2["method DELETE<br>header authorization"]
    end
    subgraph P2 ["2 · CORSMiddleware checks"]
        direction LR
        b1{"Origin in allow_origins?"} -- yes --> b2{"DELETE and authorization<br>allowed?"}
        b1 -- no --> b3["400 Disallowed<br>CORS origin"]
    end
    subgraph P3 ["3 · answer to the preflight"]
        direction LR
        c1["200 + Access-Control-Allow-*"] --> c2["the browser sends<br>DELETE"]
    end
    P1 --> P2 --> P3

    class a1,a2 step
    class b1,b2 decision
    class b3 error
    class c1,c2 success
```

## Configuring `CORSMiddleware` { #setup }

[`examples/cors/cors_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cors/cors_app.py):

```python title="cors_app.py (excerpt)"
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,                        # exact origins, no trailing slash
    allow_credentials=True,                       # the browser may send cookies
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,                                  # how many seconds the browser remembers the preflight result
)
```

| Parameter | Default in Starlette 1.10 | What it means |
|---|---|---|
| `allow_origins` | `()`: nobody | exact origins; `["*"]` means any |
| `allow_origin_regex` | `None` | a regular expression for the origin, checked with `fullmatch` |
| `allow_methods` | `("GET",)` | methods for the preflight; `["*"]` means all |
| `allow_headers` | `()` | non-standard request headers; `Accept`, `Accept-Language`, `Content-Language`, `Content-Type` are always added |
| `allow_credentials` | `False` | allow requests with cookies |
| `expose_headers` | `()` | which **response** headers the script will be able to read (besides the standard ones), for example `X-Request-ID` |
| `max_age` | `600` | the preflight cache in the browser, seconds |

You don't need to add `OPTIONS` to `allow_methods`: the middleware handles the preflight itself.

## What the server answers { #demo }

[`cors_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cors/cors_demo.py) sends what a browser would send. The function `browser_reads()` checks the response by the browser's rules: `Access-Control-Allow-Origin` must match the origin, and for a request with cookies there must also be `Access-Control-Allow-Credentials: true`.

The application allows only `https://ui.example.com`. It has `GET /api/me` (user data, identified by a cookie) and `POST /api/transfer` (a money transfer from a form).

??? question "Think: a page on a foreign site `evil.example` makes a `GET /api/me` with the user's cookie. What will the **server** do: refuse or answer with the data?"
    It answers with the data. The server does not know which page made the request, and `CORSMiddleware` does not reject simple requests. It only leaves out the permitting header:

    ```text
    --- 1. preflight з UI: DELETE + Authorization
    200 OK {'vary': 'Origin, Access-Control-Request-Method, Access-Control-Request-Headers, Access-Control-Request-Private-Network', 'access-control-allow-methods': 'GET, POST, DELETE', 'access-control-max-age': '600', 'access-control-allow-headers': 'Accept, Accept-Language, Authorization, Content-Language, Content-Type', 'access-control-allow-credentials': 'true', 'access-control-allow-origin': 'https://ui.example.com'}
    --- 2. preflight з чужого сайту
    400 Disallowed CORS origin
    --- 3. preflight із заголовком, якого немає в allow_headers
    400 Disallowed CORS headers
    --- 4. GET /api/me з cookie: UI і чужий сайт
    https://ui.example.com: 200 {"user":"olena","balance":1200}  браузер віддасть скрипту: True
    https://evil.example: 200 {"user":"olena","balance":1200}  браузер віддасть скрипту: False
    --- 5. «проста» форма POST з чужого сайту: preflight не потрібен
    200 браузер віддасть скрипту: False | переказів на сервері: 1
    ```

    In the output, `браузер віддасть скрипту` means "the browser will hand it to the script", and `переказів на сервері` means "transfers on the server".

- **1–3.** The middleware handles the preflight: `200` with the permissions or `400` with a reason. For the browser the missing headers would be enough, but the text `Disallowed CORS origin` / `headers` / `method` in the Network tab tells you at once what is wrong.
- **4.** The server **answered with data** to a request from a foreign site. Only the browser protects the data from being read, because it will not hand the response to the script without `Access-Control-Allow-Origin`.
- **5.** A form from a foreign site **carried out the transfer**. CORS has nothing to do with it: a simple request got through, and the browser only hid the response. What protects against this is cookies with `SameSite` and CSRF tokens, not CORS.

## `["*"]` together with `allow_credentials=True` { #wildcard-credentials }

By the Fetch specification, the browser does not hand over the response to a request with cookies if it has `Access-Control-Allow-Origin: *`. You might think that this combination simply does not work.

??? question "Think: `allow_origins=["*"]` and `allow_credentials=True`. What will Starlette put into `Access-Control-Allow-Origin` for a request from `evil.example`?"
    Not `*`, but exactly `https://evil.example`. **Starlette puts into `Access-Control-Allow-Origin` the origin that the request came from**:

    ```text
    --- 8. allow_origins=["*"] + allow_credentials=True
    200 {"user":"olena","balance":1200} {'access-control-allow-origin': 'https://evil.example', 'access-control-allow-credentials': 'true', 'vary': 'Origin'}
    браузер віддасть скрипту з evil.example: True
    preflight з evil.example: 200 https://evil.example
    --- 9. allow_origins=["*"] без credentials
    200 {'access-control-allow-origin': '*', 'vary': 'Origin'}
    з cookie (credentials: 'include'): False | без cookie: True
    ```

    In the output, `браузер віддасть скрипту з evil.example` means "the browser will hand it to the script from evil.example", and `з cookie` / `без cookie` mean "with cookies" / "without cookies".

    This is the same "mirroring" that the [plain Python](#plain-python) section warned about.

So `["*"]` + `allow_credentials=True` means: **any site that the user opens can read their data** with their cookie. The browser protection people count on is not there: the server itself gave the required permission. Next to this line in the Starlette code there is even a comment, "If credentials are allowed, then we must respond with the specific origin instead of '*'".

Whether the cookies reach a request from another **site** also depends on their `SameSite`. With `Lax` (the typical value in browsers and in Starlette's `set_cookie`) cookies are not sent with a cross-site `fetch`. But a frontend on another domain that really needs cookies has to set `SameSite=None`, and then `["*"]` with `allow_credentials` opens everything. Subdomains (`evil.example.com` and `api.example.com`) are one site for `SameSite`, so even `Lax` does not separate them.

`["*"]` **without** `allow_credentials` is safe for truly public data: the browser lets the script read the response, but without the user's cookie.

## What credentials are { #credentials }

In CORS, "credentials" means what the browser adds to a request **by itself**: cookies, built-in HTTP authentication (Basic, which the browser remembers) and client TLS certificates. The `Authorization: Bearer ...` header that a script sets by hand **does not belong** here. It does not need `allow_credentials`. What it needs is `"Authorization"` in `allow_headers`, because it is a non-standard header and it causes a preflight.

??? question "Think: the API accepts a JWT in the `Authorization` header. What can a foreign site take, even if `allow_origins=["*"]`?"
    It has no token. The browser does not add `Authorization` by itself: a script sets it, and a script of a foreign site does not know the user's token. So the foreign site only gets a `401`.

Hence a practical rule: an API with a JWT in a header (like News Hub) does not need `allow_credentials=True`. A foreign site does not know the user's token, so even with `["*"]` it only gets a `401`.

## Errors without CORS headers { #errors }

In plain Python we forgot the header in the error branch. Does `CORSMiddleware` save us from that? Partly, and here again the position of the layer in the [middleware onion](middleware.md#mental-model) matters.

??? question "Think: which of these responses get a CORS header: a `401` from `HTTPException`, a `500` from an unhandled exception, a `429` from a rate limit added before CORS, and a `429` from a rate limit added after it?"
    ```text
    --- 7. помилки: 401, 500, 429
    /api/me  → 401, allow-origin: https://ui.example.com
    /api/boom  → 500, allow-origin: None
    /api/me {'X-Flood': '1'} → 429, allow-origin: https://ui.example.com
    rate limit доданий після CORS → 429, allow-origin: None
    ```

    The last line of the output reads: "rate limit added after CORS".

- **`401` and other `HTTPException`s** have CORS headers: they are handled by `ExceptionMiddleware` inside, closer to the route than CORS.
- **`500` never does.** An unhandled exception is caught by `ServerErrorMiddleware`, the outermost layer, already outside `CORSMiddleware`. The browser will show a "CORS error", although the cause is a server crash. Look for it in the server log.
- **Middleware added after `CORSMiddleware`** wraps it from the outside. Its own responses (here a `429` from the rate limit) get no CORS headers, and instead of a `429` with `Retry-After` the frontend sees a CORS error. `add_middleware(CORSMiddleware, ...)` should be **last**, so that it is the outer one.

```mermaid
flowchart LR
    classDef step    fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef warning fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    classDef success fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    R["request"] --> SE["ServerErrorMiddleware<br>500 — no CORS"] --> C["CORSMiddleware<br>(added last)"] --> RL["rate limit<br>429 — with CORS"] --> EX["ExceptionMiddleware<br>401, 404 — with CORS"] --> A["route"]

    class R,A step
    class SE warning
    class C,RL,EX success
```

## A list of origins from the settings { #settings }

The origins differ in development (`http://localhost:3000`) and in production, so they are taken from an environment variable. `pydantic-settings` parses a `list[str]` as JSON (`'["https://a","https://b"]'`). To write an ordinary comma-separated list, the field is marked with `NoDecode` and parsed by your own code:

```python title="cors_app.py (excerpt)"
class Settings(BaseSettings):
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]   # NoDecode: don't parse as JSON

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()]
        return value
```

??? question "Think: why does the validator cut off the `/` at the end? What happens with `allow_origins=["https://ui.example.com/"]`?"
    There will be no CORS header at all:

    ```text
    --- 6. allow_origins з косою рискою в кінці
    200 allow-origin: None
    --- 10. список джерел зі змінної середовища
    ['https://ui.example.com', 'http://localhost:3000']
    ```

    The two headings in the output read: "allow_origins with a trailing slash" and "list of origins from an environment variable".

    The browser sends `Origin` without a trailing slash, and `allow_origins` compares strings exactly. `https://ui.example.com/` in the settings matches nothing, and there will be no CORS header. That is why the validator cuts off the `/`.

## In News Hub { #news-hub }

News Hub has no `CORSMiddleware`, and it does not need one:

- Swagger UI (`/docs`) opens from the same origin as the API;
- the Telegram bot, the scheduler and the tests are not browsers, so CORS does not concern them;
- the admin authenticates with a JWT in the `Authorization` header, not with a cookie ([step 8](../tutorials/08_security/index.md)).

When a frontend on another domain appears (like Taras's web version), it is enough to set `allow_origins` from the settings, `allow_headers=["Authorization", "Content-Type"]` and **no** `allow_credentials`. `CORSMiddleware` has to be added last, after `rate_limit` and `request_context`, so that the `429` and the `X-Request-ID` header reach the frontend. For the script to be able to read `X-Request-ID`, it must be listed in `expose_headers`.

## Common mistakes { #mistakes }

| Mistake | Consequence | How to do it right |
|---|---|---|
| `allow_origins=["*"]` + `allow_credentials=True` | Starlette mirrors any origin: any site reads the user's data with their cookie | an exact list of origins |
| a trailing slash in the origin | the CORS header does not appear, "No 'Access-Control-Allow-Origin' header" | `https://ui.example.com` without `/` |
| CORS as protection against CSRF | a simple `POST` from a foreign site is executed | `SameSite` for cookies, a CSRF token |
| `allow_credentials=True` for an API with `Authorization: Bearer` | an unneeded permission | `"Authorization"` in `allow_headers`, no credentials needed |
| `allow_origin_regex=r"https://.*example.com"` | it matches `https://evilexample.com` | `r"https://([a-z0-9-]+\.)?example\.com"` |
| middleware added after `CORSMiddleware` | its `429`/`401` have no CORS headers | `CORSMiddleware` goes last |
| a "CORS error" on a `500` | people look for the mistake in the CORS settings | read the server log: a `500` never has CORS |
| `X-Request-ID` is not visible in `fetch` | the script sees only the standard response headers | `expose_headers=["X-Request-ID"]` |
| a `max_age` of several days | policy changes reach browsers slowly; Chrome caps it at 2 hours anyway | minutes, not days |
| CORS by hand in the handlers | the header gets forgotten in error branches | one `CORSMiddleware` for the whole application |

## Debugging { #debugging }

- **DevTools → Network**: turn on the display of `OPTIONS` requests (the filter "All", or "Fetch/XHR" → "Preflight"). Look at the preflight first: its status code and the `access-control-allow-*` in the response.
- **The console message** names the cause: "No 'Access-Control-Allow-Origin' header is present" means the origin did not match or a `500` happened; "is not allowed by Access-Control-Allow-Headers" means the header is not in `allow_headers`; "must not be the wildcard '*' when the request's credentials mode is 'include'" means `["*"]` without `allow_credentials` while `fetch` uses `credentials: "include"`.
- **Reproduce without a browser**: `curl -i -X OPTIONS http://localhost:8000/api/me -H "Origin: https://ui.example.com" -H "Access-Control-Request-Method: DELETE" -H "Access-Control-Request-Headers: authorization"`.
- In tests, do it like `cors_demo.py`: a `TestClient` with an `Origin` header and a check of `access-control-allow-origin`.

## Security { #security }

- **Not a single line of CORS protects the server.** Requests from foreign sites, `curl` and scripts always get through. Authentication, authorization, `SameSite`, CSRF tokens and rate limits must work independently of CORS.
- **`["*"]` + `allow_credentials=True` in Starlette is in effect "any site acting as the user"**, with no safety net from the browser.
- **Write a regular expression for origins** with `\.` and explicit boundaries; Starlette's `fullmatch` helps, but an unescaped `.` means any character.
- **Don't mirror `Origin` by hand** in your own middleware ("I'll allow whatever came"): it is the same `*` with credentials.
- **WebSocket is not checked by CORS** ([What Kinds of API There Are](../01_http_and_rest/api_styles.md#security)): for it, the origin is checked by hand.
- **A cookie for a cross-site frontend** (`SameSite=None`) only goes with `Secure`, that is, only over HTTPS.

## Questions { #questions }

1. Who blocks the request on a CORS error, the server or the browser? Did the route function run?
2. Why does a `POST` with `Content-Type: application/json` cause a preflight, while a `POST` from an HTML form does not?
3. What does Starlette return in `Access-Control-Allow-Origin` with `allow_origins=["*"]` and `allow_credentials=True`? Why is it dangerous?
4. Does an API that accepts `Authorization: Bearer` need `allow_credentials=True`?
5. Why does the frontend see a "CORS error" instead of a `500`?
6. Where in the middleware chain should `CORSMiddleware` stand, and why?
7. Why does `https://ui.example.com/` in `allow_origins` not work?

??? success "Answers"

    1. The browser. The server received the request and answered; for a simple request the function ran, the browser just did not hand the response to the script. For a failed preflight there was no main request.
    2. `application/json` is not one of the three "simple" content types; an HTML form sends `application/x-www-form-urlencoded` or `multipart/form-data`, and the browser has always allowed such a request.
    3. The origin of the request, whatever it is, together with `Access-Control-Allow-Credentials: true`. Any site can read responses with the user's cookie.
    4. No: a hand-set `Authorization` header is not credentials in CORS. You need `"Authorization"` in `allow_headers`.
    5. The `500` is built by `ServerErrorMiddleware`, which is outside `CORSMiddleware`, so the response has no CORS headers, and the browser hides it.
    6. Outermost, that is, added last: then the responses of all inner middleware (`429`, `401`) get the CORS headers.
    7. The browser sends `Origin` without a trailing slash, and the comparison is exact.

## Reference { #reference }

| Situation | Configuration |
|---|---|
| public data, no cookies | `allow_origins=["*"]` |
| a frontend on another domain, JWT in a header | `allow_origins=[...]`, `allow_headers=["Authorization", "Content-Type"]`, no `allow_credentials` |
| a frontend with cookies | an exact `allow_origins` list, `allow_credentials=True`, cookie `SameSite=None; Secure` + CSRF protection |
| the script must read your response header | `expose_headers=["X-Request-ID"]` |
| position in the chain | `add_middleware(CORSMiddleware, ...)` goes last |

## What's next { #next }

[Redis for an API](redis_basics.md) is the storage that the cache, the limits and the queues of this part rest on. The other chapters are in the [part overview](README.md).

**Sources:** [Fetch Standard — CORS protocol](https://fetch.spec.whatwg.org/#http-cors-protocol); [MDN — Cross-Origin Resource Sharing](https://developer.mozilla.org/en-US/docs/Web/HTTP/CORS), [Access-Control-Max-Age](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Access-Control-Max-Age); FastAPI — [CORS](https://fastapi.tiangolo.com/tutorial/cors/); [Starlette — Middleware: CORSMiddleware](https://starlette.dev/middleware/#corsmiddleware); [Pydantic Settings — parsing environment variable values](https://docs.pydantic.dev/latest/concepts/pydantic_settings/#parsing-environment-variable-values); [OWASP — CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
