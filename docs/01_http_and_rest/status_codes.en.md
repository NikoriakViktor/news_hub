---
title: "HTTP Status Codes for REST APIs: List and When to Use"
description: "HTTP status codes for a REST API: 200, 201, 204, 400, 401 vs 403, 404, 409, 422, 429 and 500, when to use each and which ones FastAPI sets by itself."
---

# HTTP Status Codes for REST APIs: List and When to Use

**In short.** The first digit of a status code says the main thing: `2xx` means success, `3xx` means look elsewhere or use the cache, `4xx` means an error in the client's request, `5xx` means an error on the server. Fifteen codes are enough for most APIs, for example `200`, `201`, `404`, `422` and `500`.

> **What you will take away from this chapter.** You will understand what the first digit of a status code tells a client and why it decides whether to repeat a request. You will know the fifteen codes that are enough for most APIs, and when to use each. You will see which codes FastAPI sets by itself, without a single line of your code, and where it departs from the letter of the standard.

## Story: an error that "succeeded" { #story }

Dmytro writes the first version of the notes API. When there is no note, his function returns `{"error": "not found"}` with an ordinary `return`. When someone registers with a name that is already taken, the database raises an `IntegrityError`, and nobody catches it.

Taras writes the client by a simple and common rule:

- a `2xx` code: show the data;
- a `5xx` code: wait and retry;
- anything else: show an error.

A week later two complaints arrive from users:

1. "I open a deleted note and see an empty card with no title, as if everything were fine."
2. "I register with the name `olena`, but it is already taken, and the app spins the indicator for a minute and then says "server unavailable"."

Taras says: "My client does exactly what the server says." Dmytro says: "My server returns the right data." Both complaints have the same cause. You will find it yourself [at the end](#solution).

## Step 1. The idea: a stamp on the response envelope { #idea }

We already know that an [HTTP response is a letter going back](http_anatomy.md#idea), and its first line holds the result: `200 OK`, `404 Not Found`.

Imagine that the post office gets a great many letters. The worker who sorts the replies has no time to read each one. So a **stamp with a number** is put on the envelope. One glance at the stamp is enough to decide where the letter goes.

??? question "Think: which few categories of stamps are needed so that the sender of a letter knows right away what to do next?"
    One thing matters to the sender: **what do I do now?** There are not many options:

    1. "Done": you can read what is inside.
    2. "Not here, look at another address": go where you are pointed.
    3. "You made a mistake in the letter": the letter has to be fixed. Sending the same one again is useless.
    4. "We have a breakdown": the letter may well be correct. It is worth trying later.

    This is exactly how HTTP codes are arranged. **The first digit** is the category of the stamp. The other two digits add the details.

Notice the difference between categories 3 and 4. It answers the question of **who is to blame**. If the client is to blame, repeating gives nothing. If the server is to blame, repeating may help.

## Step 2. The first digit: who is to blame and what to do { #mental-model }

The status code is the first thing a client sees, and often the **only** thing it looks at. A mobile app repeats a request only on `503`. A proxy caches only `200`. A browser shows a login form on `401`. Monitoring counts errors by `5xx` codes. None of them reads the response body.

So if an API returns `200` with `{"error": ...}` in the body, or `500` for a client's mistake, every client has to parse the body and guess. That is why the code is not a decoration but the main signal.

Here are the four classes an API works with:

| Class | Meaning | What the client does |
|---|---|---|
| `2xx` | it worked | reads the body (if there is one) |
| `3xx` | look elsewhere | follows `Location` |
| `4xx` | the **client's** error | fixes the request; repeating it unchanged is useless |
| `5xx` | the **server's** error | the request may be correct; retry later |

??? question "Think: a client sent a request and got `422`. Then again, and again `422`. Should it try a third time?"
    No. `4xx` means "the error is in the request itself". The same request will get the same response. The request has to change: fix the data, add a token, go to another address.

    On a `503`, though, a retry makes sense: the request may be correct, the server just cannot process it right now.

## Step 3. Fifteen codes that are enough { #codes }

The standard (RFC 9110, §15) defines many codes. But this set is enough for most APIs. Some codes require, or strongly prefer, a certain **header** in the response: that is part of the "stamp" too.

| Code | When | Required or desirable in the response |
|---|---|---|
| `200 OK` | success with a body | — |
| `201 Created` | a new resource was created | `Location`: the address of the resource |
| `202 Accepted` | accepted, running in the background | an address where the status can be found |
| `204 No Content` | success without a body (`DELETE`) | no body |
| `400 Bad Request` | the request cannot be processed because of the client, and there is no more precise code | a description in `detail` |
| `401 Unauthorized` | the client is **not authenticated**: no credentials, or they are invalid | `WWW-Authenticate`: how to authenticate |
| `403 Forbidden` | the client was recognized but **has no rights** | — |
| `404 Not Found` | there is no resource (or its existence is hidden) | — |
| `405 Method Not Allowed` | the path exists, the method does not | `Allow`: the permitted methods |
| `409 Conflict` | a conflict with the state of the resource: a duplicate of a unique field, a stale version | — |
| `422 Unprocessable Content` | the format is right, but the data fails validation | a list of errors |
| `429 Too Many Requests` | the rate limit was exceeded | `Retry-After`: in how many seconds |
| `500 Internal Server Error` | an unexpected server error | no details |
| `502 Bad Gateway` | the server got a bad response from whoever it called itself | — |
| `503 Service Unavailable` | temporarily unavailable: overload, a dependency is down | `Retry-After` |

The table is long. So let's go through the pairs that are confused most often.

**There are different kinds of success.** `200` means "here is the result". `201` means "I created a new resource, and here is where it lives" (the `Location` header; you saw it in [HTTP Methods](http_methods.md#in-practice)). `202` means "I accepted the job but have not done it yet; find out the status at this address". `204` means "done, and there is nothing to show".

??? question "Think: "not authenticated" (`401`) and "no rights" (`403`): what is the difference? What should the client do in each case?"
    `401` means "I do not know who you are". There are no credentials, or they are invalid (for example, the token has expired). The client has to **log in again**. That is why a `WWW-Authenticate` header is added to a `401`: it says how exactly to authenticate (`Bearer` means with a token).

    `403` means "I know who you are, but you are not allowed here". Logging in again will not help: it gives no extra rights.

    The name `401 Unauthorized` is historically unfortunate: it is really about authentication, not about rights.

??? question "Think: `502` and `503` are both about "the server could not cope". How do they differ?"
    `502 Bad Gateway`: your server itself called another server (for example, an LLM provider), and that one answered with an error or with nonsense. The one that was called is to blame.

    `503 Service Unavailable`: the server **temporarily** cannot process the request: it is overloaded, or a dependency it needs is down (the database, Redis). That is why `Retry-After` is added to a `503`: in how many seconds it is worth trying again.

??? question "Think: why do `429` and `503` need a `Retry-After` header? What happens without it?"
    Without `Retry-After` clients do not know how long to wait, and they often retry at once. A server that is already overloaded gets even more requests. `Retry-After: <seconds>` spreads the retries out in time.

## Step 4. `400` or `422` { #400-vs-422 }

Now the most confusing pair. RFC 9110 defines both codes:

- **`400 Bad Request`** is a general client error: the request cannot be processed and there is no more precise code.
- **`422 Unprocessable Content`** (formerly "Unprocessable Entity" from WebDAV, RFC 4918): the content type is understood and the syntax is correct, but the instructions in it cannot be carried out.

Let's go back to the analogy. `422` is a letter written in the right language and without grammar mistakes, but with an impossible request: "create a note without a title" when a title must have at least one character. A letter that cannot even be read (a sentence cut off, a strange language) is, by the letter of the standard, closer to `400`.

??? question "Think: a client sends JSON cut off in the middle: `{"title": "Milk"`, without the closing brace. What will FastAPI answer: `400` or `422`?"
    Checked on [`codes_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/http_anatomy/codes_app.py). It has a `NoteCreate` model with the same rule as in [chapter 5 of the notes route](../notes_tutorial/05_rules_docs.md): `title: str = Field(min_length=1, max_length=100)`. The first line of the output says "broken JSON":

    ```text
    --- битий JSON  {"title": "Milk"
    HTTP/1.1 422 Unprocessable Entity
    {"detail":[{"type":"json_invalid","loc":["body",16],"msg":"JSON decode error","input":{},"ctx":{"error":"Expecting ',' delimiter"}}]}
    ```

    `422`, although by the letter of the RFC syntactically broken JSON is closer to `400`. **FastAPI decides for you: everything that fails the validation of parameters and body is `422`.** `loc: ["body", 16]` points to the position in the body where parsing broke.

Two more cases from the same run (the first is "JSON sent as text/plain", the second "no body"):

```text
--- JSON, надісланий як text/plain
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"model_attributes_type","loc":["body"],"msg":"Input should be a valid dictionary or object to extract fields from","input":"{\"title\": \"Milk\"}"}]}

--- без тіла
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"missing","loc":["body"],"msg":"Field required","input":null}]}
```

??? question "Think: in the second case the JSON is correct. Why is FastAPI still unhappy?"
    Because the header `Content-Type: text/plain` says that the body is **plain text**, not JSON. FastAPI does not parse it as JSON and sees a string. The model expects an object and gets a string: `model_attributes_type`. Look at `input`: the whole JSON is there as one string.

    The moral: when a `422` arrives for a "correct" body, check `Content-Type`.

And here is a "classic" `422`, the one the code was invented for: the syntax is right, but a value does not pass a rule of the model. The client sent `{"title": ""}`:

```text
HTTP/1.1 422 Unprocessable Entity
{"detail":[{"type":"string_too_short","loc":["body","title"],"msg":"String should have at least 1 character","input":"","ctx":{"min_length":1}}]}
```

??? question "Think: the outputs above say `422 Unprocessable Entity`, but the table of codes says `422 Unprocessable Content`. Which one is right?"
    Both are the same code `422`. The modern name according to RFC 9110 is **Unprocessable Content**. uvicorn takes the text after the number from Python (`http.HTTPStatus`). Python 3.12 still writes "Unprocessable Entity", and the outputs above were obtained on it. Python 3.13 writes "Unprocessable Content".

    Clients look only at the number. The text after it is for people.

So in a FastAPI project there is a simple practical rule:

| Situation | Code | Who sets it |
|---|---|---|
| type, format, `Field` constraints, a missing field, broken JSON | `422` | FastAPI itself |
| the data is correct by the schema but breaks a rule that the body schema cannot describe: "merge note 1 with note 1" (one `id` in the address, the other in the body) | `400` | you: `HTTPException(400, ...)` |
| a conflict with what is already in the database: the user name is taken | `409` | you |

??? question "Think: a team is used to `400` for all validation errors (some other frameworks do that). Can you make FastAPI answer `400` instead of `422`?"
    You can. To do that, you replace the handler of `RequestValidationError`: `@app.exception_handler(RequestValidationError)`. It is exactly this exception that FastAPI raises when validation fails.

    But what matters is not the particular number but **consistency**. The same kind of error must always come with the same code and in the same format. The only thing worse than the "wrong" code is different codes for the same errors.

The constant for the code in Python is `status.HTTP_422_UNPROCESSABLE_CONTENT`. The old name `HTTP_422_UNPROCESSABLE_ENTITY` in Starlette is deprecated and gives a warning:

```text
'HTTP_422_UNPROCESSABLE_ENTITY' is deprecated. Use 'HTTP_422_UNPROCESSABLE_CONTENT' instead.
```

## Step 5. What FastAPI answers by itself { #automatic }

Some codes you never write by hand: FastAPI sets them itself. It is useful to know which ones, so as not to be surprised. Three cases from `codes_app.py`.

??? question "Think: the function `boom()` divides by zero. What will the client see: the text of the exception, a stack trace or something else?"
    The first line of the output says "unhandled exception":

    ```text
    --- необроблений виняток (1 / 0)
    HTTP/1.1 500 Internal Server Error
    content-type: text/plain; charset=utf-8
    Internal Server Error
    ```

    Only "Internal Server Error". The stack trace is only in the server log. That is how it should be: error details tell an attacker what is inside (which libraries, which tables, which file paths).

??? question "Think: a route is declared with `status_code=204`, and the function returns `{"deleted": 1}`. What does the client get?"
    The first line says "status_code=204, but the function returned {"deleted": 1}":

    ```text
    --- status_code=204, а функція повернула {"deleted": 1}
    HTTP/1.1 204 No Content
    ```

    The body disappeared. By the standard a `204` response has no body, so FastAPI throws away what the function returned.

??? question "Think: a route is protected with `HTTPBearer`, and the client did not send an `Authorization` header. `401` or `403`?"
    The first line says "HTTPBearer, no Authorization header":

    ```text
    --- HTTPBearer, заголовка Authorization немає
    HTTP/1.1 401 Unauthorized
    www-authenticate: Bearer
    {"detail":"Not authenticated"}
    ```

    `401` and the header `WWW-Authenticate: Bearer`, exactly as the standard requires: "I do not know who you are; authenticate with a token". This is how `HTTPBearer` answers in FastAPI 0.166.

    Old versions of FastAPI returned `403` here. So in old tutorials and projects you may meet a `403` for a missing token.

## The answer to the story { #solution }

Now let's go back to the complaints of Taras's users.

??? question "Think: why did a deleted note show up as an empty card? And why did a taken name turn into a minute of waiting and "server unavailable"?"
    **Complaint 1.** Dmytro returned `{"error": "not found"}` with an ordinary `return`. So the code was `200`. Taras's client saw `2xx` and showed the "data": a dictionary without a note title. The right way: `raise HTTPException(404, ...)`, as in [chapter 2 of the notes route](../notes_tutorial/02_reading.md). Then the client sees `4xx` and shows an error.

    **Complaint 2.** The unhandled `IntegrityError` became a `500`. The client saw `5xx` and, as it should, started retrying. But the request was wrong through the **client's** fault: the name was already taken. The retries gave nothing, so after a minute the client gave up. The right way: a unique index in the database + `except IntegrityError` → `409 Conflict`. Then the client shows "this name is taken, choose another" right away.

    Both complaints have one cause: **the status code was not telling the truth**. Taras's client was right to trust the codes. It is the server that has to be fixed.

Why the database and not a check in the code? Before inserting you could ask "is there already such a name?". But two simultaneous requests will both see "no" and both insert. Only a unique index in the database will reject the second one. A check before the insert is good for a nicer message at most.

### Codes in the notes project { #notes-codes }

Here is where these codes appear in the notes route. Each row is a chapter in which Dmytro uses the code for the first time:

| Code | Where | Chapter |
|---|---|---|
| `200` | `GET /notes`, `PATCH /notes/{note_id}` | [1](../notes_tutorial/01_first_api.md), [4](../notes_tutorial/04_crud.md) |
| `201` | `POST /notes` | [3](../notes_tutorial/03_writing.md) |
| `204` | `DELETE /notes/{note_id}` | 4 |
| `404` | there is no note with this `id`; someone else's note is also `404` | [2](../notes_tutorial/02_reading.md), [16](../notes_tutorial/16_owner.md) |
| `422` | an empty `title`, `limit=1000` | [5](../notes_tutorial/05_rules_docs.md) |
| `429` + `Retry-After` | too many changes per minute | [14](../notes_tutorial/14_rate_limit.md) |
| `409` | `POST /users`: the name is already taken | [15](../notes_tutorial/15_auth.md) |
| `401` + `WWW-Authenticate: Bearer` | no token or an invalid one; a wrong password | 15 |
| `503` | the assistant (language model) is unavailable | [19](../notes_tutorial/19_llm.md) |

### Later, in the news: codes in News Hub { #news-hub }

In a harder project, News Hub, `202`, `400`, `403` and `502` appear as well: background work, other people's addresses, an admin and external services. Here is where each code appears and at which step:

| Code | Where | Step |
|---|---|---|
| `201` | `POST /api/news` | [3](../tutorials/03_sqlalchemy_alembic/index.md) |
| `202` | `POST /api/scrape/jobs` → `job_id`, status: `GET /api/scrape/jobs/{job_id}` | [4](../tutorials/04_middleware_redis/index.md) |
| `204` | `DELETE /api/news/{id}` | 3 |
| `400` | an RSS source with an address in a private network (SSRF); a Telegram webhook that carries no update | [8](../tutorials/08_security/index.md), [9](../tutorials/09_telegram_bot/index.md) |
| `401` + `WWW-Authenticate: Bearer` | no JWT or an invalid one; a wrong admin password | 8 |
| `403` | the token is valid, but the user is not an admin | 8 |
| `409` | a news item with this `url` already exists | 3 |
| `422` | everything that failed model validation | 2 |
| `429` + `Retry-After` | rate limit for collecting, LLM analysis and admin login | 4, 7, 8 |
| `502` | the LLM provider answered with an error | [7](../tutorials/07_llm_api/index.md) |
| `503` + `Retry-After` | the circuit breaker is open or there is no LLM key; `/health/ready` when the database or Redis is unavailable | 7, [10](../tutorials/10_docker/index.md) |

In News Hub the `409` comes not from a check "is there already such a news item" before the insert but from the database itself: a unique index on `url` and a caught `IntegrityError`. You have just seen why: a check before the insert does not save you from two simultaneous requests.

## Traps { #mistakes }

Every trap is a code that tells the client something untrue or leaves something unsaid. Try to predict the consequence.

### Case 1: `401` and `403` swapped { #swap-401-403 }

The server answers `403` for an expired token.

??? question "Think: what will the client do?"
    `403` means "I know you, but you have no rights". The client will not guess that all it needs is to log in again. The user sees "access denied" where they should see a login form.

    **Rule:** no credentials or invalid ones: `401` (with `WWW-Authenticate`); no rights: `403`. A `401` without `WWW-Authenticate` breaks RFC 9110: the client does not know the scheme. The right way: `HTTPException(401, ..., headers={"WWW-Authenticate": "Bearer"})`.

### Case 2: `404` for your own, `403` for someone else's { #leak-403 }

The server answers `404` for a note that does not exist and `403` for someone else's.

??? question "Think: what does an attacker learn by going through `id`s from 1 to 10,000?"
    Every `403` is an **existing** note of another person. The server itself has given away which `id`s exist, how many notes there are and how fast their number grows.

    **Rule:** if the very fact of existence is information, return `404` for someone else's resource too. This is what Dmytro does with other people's notes in [chapter 16](../notes_tutorial/16_owner.md).

### Case 3: `429` without `Retry-After` { #no-retry-after }

??? question "Think: what will a thousand clients do that got a `429` without `Retry-After` at the same moment?"
    Not knowing how long to wait, many of them will retry at once. The overload gets even worse. The same goes for `503`.

    **Rule:** `429` and `503` always come with `Retry-After: <seconds>`.

### All the traps together { #mistakes-summary }

Here are these cases together with the mistakes from the answer to the story and the deprecated constant:

| Mistake | Consequence | The right way |
|---|---|---|
| `200` with `{"error": "..."}` | clients, caches and monitoring consider the request successful | an error code `4xx`/`5xx` |
| a duplicate → an unhandled `IntegrityError` | the client gets `500`, although it is the one to blame | a unique index + `except IntegrityError` → `409` |
| "check, then insert" instead of a unique index | a duplicate on two simultaneous requests | a constraint in the database; a check only for a nice message |
| `401` and `403` swapped | a client with an expired token does not know it has to log in again | no or invalid credentials: `401`, no rights: `403` |
| `401` without `WWW-Authenticate` | breaks RFC 9110; clients do not know the scheme | `HTTPException(401, ..., headers={"WWW-Authenticate": "Bearer"})` |
| `429`/`503` without `Retry-After` | clients retry at once and deepen the overload | `Retry-After: <seconds>` |
| `404` for a resource that does not exist, `403` for someone else's | an attacker finds out by brute force which ids exist | `404` for someone else's too |
| `HTTP_422_UNPROCESSABLE_ENTITY` in new code | a deprecation warning | `HTTP_422_UNPROCESSABLE_CONTENT` |

## Debugging { #debugging }

The status code is the first hint about where to look:

- **`422`**: read `detail[].type` and `loc`. `json_invalid` is broken JSON. `missing` is a missing field. `model_attributes_type` means the body is not an object (often a wrong `Content-Type`).
- **`500`**: the reason is only in the server log. It is deliberately not in the response.
- **The code you expect and the code that arrives differ**: check `status_code=` in the decorator and `HTTPException`. Also check middleware, which may answer before your function does (for example, a `429` from a rate limit).

## Security { #security }

Status codes are also what the server tells the outside world about itself:

- **No details in `5xx`.** Traces, SQL and table names go to the log, not to the client. FastAPI behaves this way by default. Your own exception handler must not break it.
- **`404` instead of `403` for other people's resources**, if the very fact of existence is information (ids of notes, of users).
- **The same response for "no such user" and "wrong password"**: `401` with the same text. Otherwise the login form hints which logins exist. In the notes API it is `Невірне ім'я або пароль` ("Wrong name or password") in both cases.
- **`429` is part of the protection, not politeness.** Without a limit, a login form gets brute-forced with passwords, and expensive endpoints (LLM) burn through the quota.

## Summary { #summary }

1. **The first digit of the code says who is to blame:** `4xx` is the client, repeating unchanged is useless; `5xx` is the server, you can retry later.
2. **The code is the main signal.** Clients, proxies and monitoring do not read the body. A `200` with an error inside is not the truth.
3. **FastAPI answers `422` to any validation error**, even to broken JSON. `400` and `409` you set yourself: for rules that a schema cannot describe and for conflicts with the database.
4. **Some codes need headers:** `201` needs `Location`, `401` needs `WWW-Authenticate`, `429` and `503` need `Retry-After`.

## Check yourself { #questions }

1. How does `4xx` differ from `5xx` for a client deciding whether to repeat a request?
2. What will FastAPI return for syntactically broken JSON? Does it match the letter of the RFC?
3. When is `400` appropriate in a FastAPI project, if `422` does all the schema validation?
4. A user sent a request without a token. `401` or `403`? And with a valid token but no rights?
5. Why does a check "there is no such user name yet" before the insert not replace a unique index?
6. What must `429` and `503` responses contain?

??? success "Answers"

    1. `4xx`: the request is wrong, repeating it unchanged is useless. `5xx`: the server is to blame, you can retry later.
    2. `422` with `type: json_invalid`. By the RFC a syntax error is rather `400`. FastAPI deliberately answers `422` to any validation error.
    3. For rules that the body schema cannot describe: merging a note with itself. In the news, the address of an RSS source that leads into a private network, or a webhook with the wrong event type.
    4. Without a token: `401` with `WWW-Authenticate`. With a valid token but no rights: `403`.
    5. Two simultaneous requests will both see "no" and both insert. A unique index in the database rejects the second one, and its `IntegrityError` becomes `409`.
    6. The `Retry-After` header: in how many seconds to retry.

## Reference { #reference }

Copies of the chapter's tables for a quick lookup.

### Code classes { #classes-table }

| Class | Meaning | What the client does |
|---|---|---|
| `2xx` | it worked | reads the body (if there is one) |
| `3xx` | look elsewhere | follows `Location` |
| `4xx` | the **client's** error | fixes the request; repeating it unchanged is useless |
| `5xx` | the **server's** error | the request may be correct; retry later |

### Codes for most APIs { #codes-table }

| Code | When | Required or desirable in the response |
|---|---|---|
| `200 OK` | success with a body | — |
| `201 Created` | a new resource was created | `Location` |
| `202 Accepted` | accepted, running in the background | a status address |
| `204 No Content` | success without a body | no body |
| `400 Bad Request` | a client error, no more precise code | a description in `detail` |
| `401 Unauthorized` | not authenticated | `WWW-Authenticate` |
| `403 Forbidden` | no rights | — |
| `404 Not Found` | there is no resource | — |
| `405 Method Not Allowed` | the path exists, the method does not | `Allow` |
| `409 Conflict` | a conflict with the state of the resource | — |
| `422 Unprocessable Content` | the data fails validation | a list of errors |
| `429 Too Many Requests` | the rate limit was exceeded | `Retry-After` |
| `500 Internal Server Error` | an unexpected server error | no details |
| `502 Bad Gateway` | a bad response from a dependency | — |
| `503 Service Unavailable` | temporarily unavailable | `Retry-After` |

### `400`, `422` or `409` in FastAPI { #400-422-table }

| Situation | Code | Who sets it |
|---|---|---|
| type, format, `Field` constraints, a missing field, broken JSON | `422` | FastAPI itself |
| a rule that a schema cannot describe | `400` | you: `HTTPException(400, ...)` |
| a conflict with what is already in the database | `409` | you |

## What's next { #next }

Methods and codes are the vocabulary of HTTP. But how do you build a whole API out of these words, one that can stand several servers, caches and proxies between the client and you? The answer is given by the architectural style that gave the API its name: [REST API Principles Explained with Examples](rest_principles.md). The format of `422` errors from the inside: [FastAPI Request Body: Pydantic BaseModel and 422 Errors](../03_fastapi_core/request_body.md); how to set `201`, `204` and `404` in FastAPI: [FastAPI Response Model, Status Codes and HTTPException](../03_fastapi_core/responses_and_errors.md).

The outputs of `codes_app.py` were obtained on 2026-12-24 with FastAPI 0.168.4, uvicorn 0.58, Python 3.12.

**Sources:** [RFC 9110 — HTTP Semantics, §15 Status Codes](https://www.rfc-editor.org/rfc/rfc9110#name-status-codes); [RFC 6585 — 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585#section-4); FastAPI: [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/), [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/); [Starlette — `starlette/status.py`](https://github.com/Kludex/starlette/blob/main/starlette/status.py); [MDN — HTTP response status codes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Status).
