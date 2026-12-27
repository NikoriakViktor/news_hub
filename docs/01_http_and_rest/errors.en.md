---
title: "REST API Error Handling: Problem Details (RFC 9457)"
description: "REST API error handling in FastAPI: exception handlers for HTTPException, validation and other errors, one RFC 9457 Problem Details format, and data leaks."
---

# REST API Error Handling: Problem Details (RFC 9457)

**In short.** Clients find it easier when all API errors look the same. The RFC 9457 standard describes such a format: `type`, `title`, `status`, `detail`, `instance`. In FastAPI you need three handlers for it: for `HTTPException`, for validation errors and for all other exceptions.

> **What you will take away from this chapter.** You will see which paths errors take into a FastAPI response and why a hand-made handler easily misses half of them. You will learn to return all errors in one standard format, RFC 9457 "Problem Details". And you will know which data in an error message turns into a leak.

## Story: three formats of one error { #problem }

Taras is building the display of errors in the mobile app: if the server did not answer with `2xx`, the person has to be shown a clear message. The status code says **what** went wrong. And the body should explain **why** and what to do about it.

Taras looks at what Dmytro's notes API returns: `GET /notes/7`, which does not exist, an address with a typo, and a `POST /users` registration with a short password. Standard FastAPI answers like this:

```text
raise HTTPException(404) → 404 application/json {"detail":"Нотатку 7 не знайдено"}
невідомий маршрут → 404 application/json {"detail":"Not Found"}
короткий пароль → 422 application/json {"detail":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 8 characters","input":"hunter2","ctx":{"min_length":8}}]}
```

(`Нотатку 7 не знайдено` is "Note 7 not found", `невідомий маршрут` is "unknown route", `короткий пароль` is "short password".)

In the `404` the `detail` field is a string, and in the `422` it is a list of dictionaries. Taras has to handle the two cases separately.

Dmytro decides to help: he writes his own error handlers to make the format "more convenient". After that Taras already sees **three** different formats, and one user error suddenly turns into `500 Internal Server Error`. On top of that, Taras notices that the password a person typed into the registration form comes back in the response body.

What went wrong for Dmytro? And how do you make one format for the whole API without breaking anything? You will work it out yourself; [the solution](#solution) comes later.

## Idea: the agreed accident statement { #idea }

Picture a minor road accident. Two drivers do not wait for the police but fill in an **agreed accident statement**: one and the same form for all insurance companies. It has fixed boxes: what happened, where, when, who was involved, and room for details.

??? question "Think: why is it more convenient for insurers when all drivers fill in one form instead of writing a free-form letter?"
    Because then any insurance company can read any statement **without preparation**. It knows in which box to look for the place and in which for the description. Everyone would write a free-form letter in their own way, and each letter would have to be worked through separately.

    An error message in an API is the same kind of statement. If every endpoint writes an error its own way (here `{"detail": "..."}`, there `{"error": "..."}`, elsewhere just text), the client has to handle each variant separately. For HTTP errors such a "statement form" exists: the **RFC 9457 Problem Details** standard. API gateways, client libraries and other services understand it.

The boxes of this form:

| Field | What it is | Example |
|---|---|---|
| `type` | a URI of the problem type; `about:blank` means "nothing more than the HTTP code" | `/problems/validation-error` |
| `title` | a short title of the type, the same for all cases of this type | `Not Found` |
| `status` | the HTTP code; repeated in the body so that it does not get lost behind a proxy | `404` |
| `detail` | an explanation of this particular case | `Нотатку 7 не знайдено` ("Note 7 not found") |
| `instance` | which request caused the problem | `/notes/7` |
| extensions | any additional fields | `invalid_params` |

One more difference is in the `Content-Type` header. The standard has its own content type, `application/problem+json`. The client sees before it even parses the body: "this is a form about a problem".

| | FastAPI by default | RFC 9457 Problem Details |
|---|---|---|
| `Content-Type` | `application/json` | `application/problem+json` |
| an `HTTPException` error | `{"detail": "Нотатку 7 не знайдено"}` | `{"type", "title", "status", "detail", "instance"}` |
| a validation error | `{"detail": [{"type", "loc", "msg", "input", "ctx"}]}` | the same fields + an extension, for example `invalid_params` |
| who defines the format | FastAPI | a standard: API gateways, client libraries and other services understand it |

## Step 1. Where errors come from { #mental-model }

To replace the format of **all** errors, you need to know where they come from. In FastAPI an **exception handler** is a function that FastAPI calls instead of your endpoint when an exception of a certain class occurs. It decides what the response will look like.

??? question "Think: who raises the `404` error when a client asks for an address that does not exist at all? Your function?"
    No. There is no function for a non-existent address, so there is nothing to call. The `404` for an unknown route and the `405` for the wrong method are raised by the **Starlette router**, before any of your functions. And the `422` is raised by FastAPI when the body or the parameters have not passed validation.

So errors reach the response by three paths, and each has its own exception class:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:2px,color:#1a1a1a;

    A["raise HTTPException(...)<br>in code"] --> H1["StarletteHTTPException"]
    B["no such route / wrong method<br>(the router)"] --> H1
    C["body or parameters<br>failed validation"] --> H2["RequestValidationError"]
    D["any other exception"] --> H3["Exception → 500"]

    class A,B,C,D step
    class H1,H2 warning
    class H3 error
```

Notice the top branch. Both your `raise HTTPException` and the router arrive at the `StarletteHTTPException` class. It is the base class. And `fastapi.HTTPException`, which you import in your code, is its **subclass**. Remember this: it is about to bite.

## Step 2. How to replace the handlers the wrong way { #naive }

Here is what Dmytro wrote; this is what people usually do the first time. The full code is in [`examples/errors/naive_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/errors/naive_app.py):

```python title="naive_app.py (fragment)"
@app.exception_handler(HTTPException)                      # fastapi.HTTPException is a subclass of starlette's
async def http_handler(request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse({"problem": exc.detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"errors": exc.errors()}, status_code=422)   # without jsonable_encoder
```

- `@app.exception_handler(Class)` registers the function as the handler for exceptions of this class.
- The first handler wraps `exc.detail` into a `problem` field.
- The second returns the list of Pydantic errors `exc.errors()` as it is, in an `errors` field.

The app has a `UserCreate` registration model with a `password` field (at least 8 characters) and a validator that raises `ValueError("ім'я admin зарезервоване")` ("the name admin is reserved") if someone wants to call themselves `admin`.

??? question "Think: the handler is registered for `fastapi.HTTPException`. What will the client get for an unknown route and for the wrong method?"
    Running `python naive_demo.py`:

    ```text
    raise HTTPException(404)  → 404 application/json          {"problem":"Нотатку 7 не знайдено"}
    невідомий маршрут         → 404 application/json          {"detail":"Not Found"}
    не той метод              → 405 application/json          {"detail":"Method Not Allowed"}
    ```

    (`не той метод` is "wrong method".)

    The handler worked only for the first line. The router's `404` and `405` are raised with the base class `starlette.exceptions.HTTPException`, and a handler for a subclass does not catch the base class. Now the API answers in two different formats.

??? question "Think: what comes back if you send the password `hunter2`? Look at what each element of `exc.errors()` contains at the start of the chapter."
    ```text
    короткий пароль           → 422 application/json          {"errors":[{"type":"string_too_short","loc":["body","password"],"msg":"String should have at least 8 characters","input":"hunter2","ctx":{"min_length":8}}]}
    ```

    A Pydantic error contains an `input` field: the value the client sent. The password `hunter2` came back in the response. Now it will end up in the logs of proxies and of the client.

??? question "Think: and if the name is `admin`? The validator raises an ordinary `ValueError`, so the client should get a `422`. Will they?"
    ```text
    ім'я admin (ValueError)   → 500 text/plain; charset=utf-8 Internal Server Error
    ```

    (`ім'я admin` is "the name admin".)

    They got a `500`. The reason is in the server log:

    ```text
    TypeError: Object of type ValueError is not JSON serializable
    ```

    Pydantic put **the exception object itself**, the `ValueError`, into `ctx.error`. `JSONResponse` cannot turn such an object into JSON and crashes. A client error became a server error. FastAPI's standard handler passes the errors through `jsonable_encoder`, and the hand-made one does not.

Dmytro's three mistakes:

1. **A handler for `fastapi.HTTPException`** catches only what your code raises. The router's `404`/`405` slipped past.
2. **`exc.errors()` as it is** contains `input`, which means passwords and tokens.
3. **`ctx` may contain an exception object**, and without `jsonable_encoder` that is a `500`.

## Step 3. The right way: Problem Details { #problem-details }

Now let's fix all three mistakes. The code is in [`examples/errors/problem_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/errors/problem_app.py). It has a Pydantic model `Problem` with the RFC 9457 fields and `InvalidParam` for validation errors (`name`, `reason`, `code`).

```python title="problem_app.py (fragment)"
def problem(status: int, request: Request, *, detail: str | None = None, type_: str = "about:blank",
            title: str | None = None, headers: dict[str, str] | None = None, **ext: Any) -> JSONResponse:
    body = Problem(type=type_, title=title or HTTPStatus(status).phrase, status=status,
                   detail=detail, instance=request.url.path, **ext)
    return JSONResponse(body.model_dump(exclude_none=True), status_code=status,
                        media_type=PROBLEM, headers=headers)


@app.exception_handler(StarletteHTTPException)          # base class: catches both our 404s and the router's 404/405
async def http_problem(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail != HTTPStatus(exc.status_code).phrase else None
    return problem(exc.status_code, request, detail=detail, headers=exc.headers)   # headers: WWW-Authenticate and so on


@app.exception_handler(RequestValidationError)
async def validation_problem(request: Request, exc: RequestValidationError) -> JSONResponse:
    params = [InvalidParam(name=".".join(str(part) for part in error["loc"]), reason=error["msg"], code=error["type"])
              for error in exc.errors()]                 # only loc, msg, type: no input (passwords) and no ctx (objects)
    return problem(422, request, type_="/problems/validation-error", title="Запит не пройшов перевірку",
                   detail=f"Помилок: {len(params)}", invalid_params=[p.model_dump() for p in params])


@app.exception_handler(Exception)
async def server_problem(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled error on %s", request.url.path)                   # details go to the log
    return problem(500, request)                                               # the client gets no details
```

Let's take it apart:

- **`problem()`** is one function that fills in the "form". By default `title` is the standard name of the code (`HTTPStatus(404).phrase` is `Not Found`). `instance` is the request path. `exclude_none=True` removes empty fields. `media_type=PROBLEM` sets `application/problem+json`.
- **`http_problem`** is registered for the **base** `StarletteHTTPException`. It catches both your `raise` and the router's errors. If `detail` merely repeats the name of the code, it is not duplicated. And the main thing: `headers=exc.headers` passes the exception's headers on.
- **`validation_problem`** takes only three things from each Pydantic error: `loc` (where), `msg` (what), `type` (the code). The `input` and `ctx` fields are not taken at all. The title it sets means "The request failed validation", and `Помилок` means "Errors".
- **`server_problem`** catches any other exception. It writes the details to the log with `log.exception` and gives the client an empty `500` form.

??? question "Think: before looking at the output, predict what will come back for an unknown route, for a short password together with the name `admin`, and for an exception with the text `password=secret host=db.internal`."
    Running `python problem_demo.py`:

    ```text
    --- raise HTTPException(404): 404 application/problem+json
    {"type": "about:blank", "title": "Not Found", "status": 404, "detail": "Нотатку 7 не знайдено", "instance": "/notes/7"}
    --- невідомий маршрут: 404 application/problem+json
    {"type": "about:blank", "title": "Not Found", "status": 404, "instance": "/nope"}
    --- не той метод: 405 application/problem+json
    {"type": "about:blank", "title": "Method Not Allowed", "status": 405, "instance": "/notes/7"}
    --- короткий пароль, ім'я admin: 422 application/problem+json
    {"type": "/problems/validation-error", "title": "Запит не пройшов перевірку", "status": 422, "detail": "Помилок: 2", "instance": "/users", "invalid_params": [{"name": "body.username", "reason": "Value error, ім'я admin зарезервоване", "code": "value_error"}, {"name": "body.password", "reason": "String should have at least 8 characters", "code": "string_too_short"}]}
    --- 401: 401 application/problem+json www-authenticate=Bearer
    {"type": "about:blank", "title": "Unauthorized", "status": 401, "detail": "Not authenticated", "instance": "/private"}
    --- необроблений виняток: 500 application/problem+json
    {"type": "about:blank", "title": "Internal Server Error", "status": 500, "instance": "/boom"}
    ```

    (`необроблений виняток` is "unhandled exception".)

    - **One format for all six cases**, including the router's `404`/`405`.
    - **There is no password in the response.** Both errors (name and password) came together, because FastAPI checks the whole body before it answers.
    - **A `500` without details.** The client sees only `Internal Server Error`, and the traceback went to the server log:

    ```text
    unhandled error on /boom
    Traceback (most recent call last):
    ...
    RuntimeError: password=secret host=db.internal
    ```

??? question "Think: why should the handler pass `exc.headers` on? What gets lost without it in the `401` and `405` responses?"
    Some errors carry important headers. The `401` came with `www-authenticate: Bearer`: it tells the client how to authenticate. The `405` came with an `allow` header:

    ```text
    405 allow: GET
    ```

    Without `headers=exc.headers` these headers get lost. The client will not learn the authentication scheme, and a `429` will lose `Retry-After`, "after how long to try again".

??? question "Think: why is the `type` field `about:blank` in the `404` and `/problems/validation-error` in the `422`?"
    `about:blank` means: "there is nothing to add to the HTTP code here". Then `title` is the standard name of the code. This is how ordinary HTTP errors are marked.

    Your own `type` (`/problems/validation-error`) is needed when an error has its own structure, here the `invalid_params` extension. By `type` the client recognizes that this field is in the body.

## Step 4. The documentation has to know too { #openapi }

??? question "Think: the handler changes the responses. And what does `/docs` show for the `422` response?"
    `/docs` is built from OpenAPI, and OpenAPI knows nothing about handlers. It would still promise the old `HTTPValidationError` schema for `422`. Generated clients would expect a format that no longer exists.

So the description is replaced there too:

```python
app = FastAPI(
    # model registers the Problem schema in components; FastAPI puts it under application/json, so we add problem+json explicitly
    responses={422: {"model": Problem, "description": "Помилка перевірки",
                     "content": {PROBLEM: {"schema": {"$ref": "#/components/schemas/Problem"}}}}},
)
```

```text
--- OpenAPI 422: Помилка перевірки ['application/problem+json', 'application/json'] Problem
```

(`Помилка перевірки` is "Validation error".)

`model=` is needed so that the `Problem` schema (and the nested `InvalidParam`) appears in `components`, the OpenAPI section with shared schemas. FastAPI adds `application/json` by itself while doing this, so the documentation has two content types with the same schema. This is not an error, but the accurate description is only `application/problem+json`.

## The solution to the story { #solution }

??? question "Think: name all the reasons why Taras got three formats, a `500` and a password in the response."
    1. **Two formats instead of one.** Dmytro's handler was registered for `fastapi.HTTPException`, so the router's `404`/`405` stayed in the `{"detail": ...}` format. The third format is `{"errors": ...}` for `422`.
    2. **The password in the response.** `exc.errors()` was returned as it is, together with the `input` field.
    3. **A `500` instead of a `422`.** `ctx` held a `ValueError` object, and `JSONResponse` could not serialize it.

    The fix is the three handlers from step 3: for the base `StarletteHTTPException`, for `RequestValidationError` (only `loc`, `msg`, `type`) and for `Exception` (without details). Plus the description of `422` in OpenAPI. The endpoints do not change.

## Traps { #mistakes }

### Case 1: a "helpful" message for `500`

Dmytro wants the client to see what happened on a `500`, so he writes an `Exception` handler that returns `str(exc)`.

??? question "Think: what will the client see on the `/boom` endpoint?"
    `str(exc)` is the text of the exception. For `/boom` it is `password=secret host=db.internal`, as in the log above. Exception messages often contain connection strings, SQL and file paths. **Rule:** a general message for the client, details for the log.

### Case 2: the right body, the wrong type

Dmytro builds the body according to RFC 9457 but returns it through an ordinary `JSONResponse` without `media_type`.

??? question "Think: what will an API gateway that can process Problem Details see?"
    It checks `Content-Type`. It says `application/json`, not `application/problem+json`, so the gateway does not recognize the format. **Rule:** `media_type="application/problem+json"`.

The other typical mistakes:

| Mistake | Consequence | The right way |
|---|---|---|
| a handler for `fastapi.HTTPException` | the router's `404`/`405` stay in the old format | `starlette.exceptions.HTTPException` |
| `exc.errors()` put into the response as it is | passwords and tokens from `input` in the response; `ctx` with an exception object → `500` | only `loc`, `msg`, `type`, or `jsonable_encoder` and remove `input` |
| `JSONResponse(...)` without `headers=exc.headers` | `WWW-Authenticate`, `Retry-After`, `Allow` get lost | pass `exc.headers` on |
| the `Exception` handler returns `str(exc)` | the client sees SQL, paths, passwords from connection strings | a general message; details go to the log |
| `application/json` for Problem Details | clients and gateways do not recognize the format | `media_type="application/problem+json"` |
| changed the handler but not OpenAPI | the documentation promises a format that no longer exists | `responses={422: ...}` on the app |
| `HTTP_422_UNPROCESSABLE_ENTITY` | a deprecation warning | `HTTP_422_UNPROCESSABLE_CONTENT` or just `422` |

## Debugging { #debugging }

- Check **all** the error paths, not only your own `raise`: an unknown route, the wrong method, broken JSON, an unhandled exception. If even one of them has a different format, the handler is registered for the wrong class.
- A `500` instead of a `422` after replacing a handler: look in the log for `TypeError: Object of type ... is not JSON serializable`. It means that a `ctx` with an object got into the response.
- In `TestClient` set `raise_server_exceptions=False`. Then the test will see a `500` response instead of an exception. Both demo scripts do this.

## Security { #security }

- **`input` in validation errors is a leak.** Pydantic returns what the client sent: passwords, tokens, card numbers. FastAPI's standard handler returns it too (see `"input":"hunter2"` in the [story](#problem)). For login and payment forms it has to be removed.
- **A `500` response carries no details.** An exception message often contains a connection string, SQL, a file path.
- **`detail` in `HTTPException` is for the client.** Do not put internal ids, table names or another service's response as it is there.
- **One format for all errors makes reconnaissance harder.** If the router's `404` and your code's `404` look different, an attacker can tell "there is no such route" from "there is no such object".

## Summary { #summary }

1. Errors arrive by three paths: `StarletteHTTPException` (your `raise` and the router), `RequestValidationError` and any other exception. To change the format of all of them you need three handlers.
2. Register the handler for the **base** `starlette.exceptions.HTTPException`, otherwise the router's `404`/`405` stay in the old format.
3. RFC 9457 is a standard error "form": `type`, `title`, `status`, `detail`, `instance` and the content type `application/problem+json`.
4. From Pydantic errors, put only `loc`, `msg`, `type` into the response: `input` is a leak, and `ctx` can break serialization.
5. The handler passes `exc.headers` on, and the description of `422` in OpenAPI is changed together with the handler.

## Check yourself { #questions }

1. How does `title` differ from `detail` in RFC 9457?
2. Why does a handler registered for `fastapi.HTTPException` not change the response for an unknown route?
3. Why can a hand-made `RequestValidationError` handler return a `500`?
4. What in FastAPI's standard validation error can be dangerous for a login form?
5. What happens to `WWW-Authenticate` if the handler does not pass `exc.headers` on?
6. Why do you have to change the description of `422` in OpenAPI after replacing the handler?

??? success "Answers"

    1. `title` is the title of the problem type, the same for all its cases; `detail` is the explanation of this particular case.
    2. The router's `404`/`405` are `starlette.exceptions.HTTPException`, the base class; a handler for a subclass does not catch it.
    3. `ctx` may hold an exception object (a `ValueError` from a validator), and `JSONResponse` does not serialize it without `jsonable_encoder`.
    4. The `input` field: it returns the password that was sent.
    5. The header gets lost, and the client does not learn the authentication scheme.
    6. Otherwise `/docs` and generated clients will expect the `HTTPValidationError` format, which no longer exists.

## Reference { #reference }

| What | How in FastAPI |
|---|---|
| handler for HTTP errors (yours and the router's) | `@app.exception_handler(starlette.exceptions.HTTPException)` |
| handler for validation errors | `@app.exception_handler(RequestValidationError)`; `exc.errors()` |
| handler for everything else | `@app.exception_handler(Exception)` + `log.exception(...)` |
| Problem Details content type | `JSONResponse(..., media_type="application/problem+json")` |
| keep the exception's headers | `JSONResponse(..., headers=exc.headers)` |
| name of the code for `title` | `HTTPStatus(status).phrase` |
| describe the error in OpenAPI | `FastAPI(responses={422: {"model": Problem, ...}})` |
| see a `500` in a test | `TestClient(app, raise_server_exceptions=False)` |

### In the notes and later, in the news { #news-hub }

In the notes route Dmytro keeps FastAPI's standard format: there is one client, Taras's app, and `{"detail": ...}` is enough for it. The custom handlers from this page will be needed when there are more clients.

The bigger project, News Hub, keeps the standard format too. All its clients (Swagger, Postman, the bot, the tests) live in one repository and understand `{"detail": ...}`. It has one custom handler, for LLM errors ([step 7](../tutorials/07_llm_api/index.md)):

```python
@app.exception_handler(LLMError)
```

It turns a provider failure into a `502`, and an open circuit breaker into a `503` with `Retry-After`. That way no analysis endpoint returns a `500` because someone else is unavailable.

Problem Details are worth introducing when external clients appear, or several services that have to read each other's errors in the same way. Then it is done with the three handlers from this page, without any changes to the endpoints.

The output in this chapter was obtained on 2026-12-24 with FastAPI 0.168.4, Pydantic 2.14.4 (`python naive_demo.py`, `python problem_demo.py`; FastAPI's default format is the first part of the output of `naive_demo.py`, on the same endpoints without custom handlers).

## What's next { #next }

Now your API has a contract both for successful responses and for errors. So far our server has only been answering. But Dmytro has not forgotten his [second idea](../notes_tutorial/index.md#story), the bot that collects news. Such a server has to visit other people's sites itself, that is, become a client. How to make such requests properly (timeouts, a connection pool, retries, encodings): [HTTP Clients: requests, httpx, aiohttp](http_clients.md).

The other API styles, besides request and response in REST (updates without a request, webhooks), are in the deeper dive at the end of the part: [Types of APIs: REST vs GraphQL vs gRPC vs WebSocket](api_styles.md).

**Sources:** [RFC 9457 — Problem Details for HTTP APIs](https://www.rfc-editor.org/rfc/rfc9457); FastAPI — [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/) (sections "Install custom exception handlers", "Override the default exception handlers", "FastAPI's HTTPException vs Starlette's HTTPException"), [Additional Responses in OpenAPI](https://fastapi.tiangolo.com/advanced/additional-responses/); [Pydantic — Validation Errors](https://docs.pydantic.dev/latest/errors/validation_errors/).
