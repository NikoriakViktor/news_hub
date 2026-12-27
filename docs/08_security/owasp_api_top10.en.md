---
title: "OWASP API Top 10 Explained with FastAPI Examples"
description: "The OWASP API Security Top 10 in plain words: ten API risks, how each looks in FastAPI and how to close it, the 2023 edition vs the OWASP Top 10."
---

# OWASP API Top 10 Explained with FastAPI Examples

**In short.** The OWASP API Security Top 10 is a list of the ten most common API risks; the current edition is from 2023. First place goes to access to other people's records: the server checked who came but not whose record it is. Go through the list item by item and find a check for each one in your own code.

> **What you will take away from this chapter.** This page gathers the whole of Part VIII into one map. You will learn what OWASP is and how its two lists, for web applications and for APIs, differ, and you will go through the ten API risks item by item: what each is in simple words, how it looks in FastAPI, on which page of this part the mechanism is explained, and the honest state of News Hub: what is covered, what partly, and what is not. Four items that the other pages do not show (resource limits, configuration mistakes, route inventory, other people's APIs) come with code and real output. Code: [`examples/security/owasp_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/owasp_demo.py), versions: FastAPI 0.168.1, Pydantic 2.

## Story: What Did We Forget? { #story }

One day is left before the News Hub release. Dmytro has gone through the whole part: passwords are hashed, JWT is checked, admin routes are closed, SSRF, webhooks, secrets, headers. And still he cannot sleep: "What if I forgot something I do not even know about?"

You can make a checklist of "what I have already done", but it will only show what Dmytro **managed to remember**. Something else is needed: a list of what **usually gets broken** in APIs, compiled not by him but by people who have been analyzing real break-ins for years. And go through it item by item: "we have this covered, here is the test", "this does not concern us, here is why", "this is open, here is where".

??? question "Think: how does a "risk map" differ from a "tick ten boxes" checklist?"
    A checklist ends at the tenth item: everything is ticked, so it is safe. A map shows **where to look** and for every item requires proof: a test, a line of code, a deliberate decision "we do not do it, because…". A map also honestly marks "partly" and "not covered". A tick "API4: done" says nothing; a line "`le=` on parameters, 1 MB of body in nginx, a limit on login, and here are the tests" does. So in the table below "covered" means "there is a defense and a test for it", not "there are no vulnerabilities".

## What OWASP Is and Why There Are Two Lists { #what-is-owasp }

**OWASP** (Open Worldwide Application Security Project) is a non-profit community that collects knowledge about application security: cheat sheets (all pages of this part link to them), tools and rankings of the most common risks. A ranking is compiled from data on real vulnerabilities and surveys of specialists and updated once every few years.

There are two such lists, and for an API both matter:

| | **OWASP Top 10** (2025 edition) | **OWASP API Security Top 10** (2023 edition) |
|---|---|---|
| for what | web applications in general: pages, forms, sessions | APIs: JSON, ids in URLs, tokens, integrations |
| labels | `A01`–`A10` | `API1`–`API10` |
| what is separate | supply chain, logs, exception handling | levels of authorization (object, fields, function), inventory, other people's APIs |

An API has no pages and forms, but it has ids in URLs, JSON bodies and integrations with other services, so a separate list was made for it. The main part of this page goes through that one; [at the end](#owasp-top10-2025) there is the general list.

## The Problem { #problem }

Security checked "by eye" comes down to what the author managed to remember. You need a map: which risks exist in APIs at all, which of them the framework covers itself, which our code does, and which nobody does. OWASP keeps two such lists: **Top 10** for web applications (2025 edition) and **API Security Top 10** (2023 edition), specifically for APIs, where there are no pages and forms but there are ids in URLs, JSON bodies and integrations with other services. This page goes through the second list item by item: what it is in FastAPI, on which pages of this part the mechanism is explained, and the honest state of News Hub: what is covered, what partly, and what is not.

## Mental Model { #mental-model }

Imagine a request as a visitor of a bank. The guard asks who you are (authentication). Then whether you may enter this department (function), whether this is your safe deposit box (object), and what you may take from it (fields). Separately, how many times a day you may come (limits). When the bank calls somebody itself, it checks where it is calling and whether the answer can be trusted. And there is everything around: whether the windows are closed and whether the bank knows about all its doors.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    IN["request"] --> A2{"API2<br>who are you?"}
    A2 --> A5{"API5<br>this function?"}
    A5 --> A1{"API1<br>this object?"}
    A1 --> A3{"API3<br>these fields?"}
    A3 --> A4["API4, API6<br>how much, how often?"]
    A4 --> OUT["server goes outward"]
    OUT --> A7["API7 SSRF"]
    OUT --> A10["API10 others'<br>responses"]
    ALL["everything around"] --> A8["API8 configuration"]
    ALL --> A9["API9 inventory"]

    class IN,OUT,ALL step
    class A2,A5,A1,A3 decision
    class A4,A7,A10 warning
    class A8,A9 warning
```

The first four are the gates every request passes: authentication, then three levels of authorization. API4 and API6 are about quantity. API7 and API10 are when the server itself is a client. API8 and API9 are not the code of an endpoint but everything around it.

## Map: Risk → Page → News Hub { #map }

| Risk | Where it is explained | News Hub (step 12) |
|---|---|---|
| **API1** Broken Object Level Authorization | [Authorization: BOLA](authorization.md#bola) | **does not apply**: there are no objects of individual users; bot subscriptions go by `chat.id` from the update |
| **API2** Broken Authentication | [Passwords](passwords.md), [Authentication](authentication.md) | **covered for one admin**: bcrypt in the thread pool, the same time and answer, HS256 from the code, `require exp`, login limit per IP and per name, `no-store` on the token; no refresh and revocation |
| **API3** Broken Object Property Level Authorization | [Authorization: BOPLA](authorization.md#bopla), [Mass assignment](../02_typing_and_pydantic/config_dict.md#mass-assignment) | **covered**: separate request and response models; `PATCH` only the fields of `NewsPatch` |
| **API4** Unrestricted Resource Consumption | [below](#api4) | **partly**: `le=` on parameters, `max_length`, 1 MB of body in nginx, limits on collection, analysis and login, 2 MB and 10 s on RSS |
| **API5** Broken Function Level Authorization | [Authorization: BFLA](authorization.md#bfla) | **covered**: `AdminDep` on 14 operations + a "nothing forgotten" test |
| **API6** Unrestricted Access to Sensitive Business Flows | [below](#api6) | **partly**: expensive actions (LLM, collection) are for the admin only and limited, the same for the API and the bot |
| **API7** Server Side Request Forgery | [SSRF Attack Explained: How to Prevent It in Python](ssrf_and_outbound.md) | **covered for RSS sources** (`safe_fetch`); `scraper.py` goes without checking redirects |
| **API8** Security Misconfiguration | [below](#api8), [Secrets and Headers](secrets_and_headers.md) | **covered for a JSON API**: fail fast for secrets, `debug` off, CORS not needed, security headers on every response, `/docs` off on the server, `server_tokens off`; no `TrustedHost` |
| **API9** Improper Inventory Management | [below](#api9) | **covered by a test**: a list of routes in the tests; one API version |
| **API10** Unsafe Consumption of APIs | [below](#api10), [Webhooks](webhooks_and_signatures.md) | **covered**: RSS → `NewsItem`, LLM → `NewsAnalysis(extra="forbid")`, webhook: the signature before parsing, a repeat by delivery id does not start a second collection |

"Covered" here means "there is a defense and a test for it", not "there are no vulnerabilities".

The English names are official; in simple words: **broken** means the check is missing or wrong; **unrestricted** means "without limits"; **inventory** is "accounting", knowing which endpoints exist at all.

## API1, API3, API5: Authorization { #api1-api3-api5 }

The three levels, function, object, property, with the examples `/v1` (vulnerable) and `/v2` (fixed) are explained on the [Authorization](authorization.md) page. In short, what each catches:

| | Vulnerability | Defense in FastAPI |
|---|---|---|
| API1 | `GET /notes/2` returns someone else's note | a dependency that returns only an allowed object; a filter in SQL; someone else's is `404` |
| API3 | `PATCH` with `owner_id` in the body; `password_hash` in the response | a request model with an allowlist (`extra="forbid"`), `response_model` |
| API5 | `DELETE /users/1` from an ordinary user | `Security(..., scopes=[...])` or `dependencies=[...]` on the router; a route test |

??? question "Think: the endpoint has `user: CurrentUserDep`, that is, without a token it gives `401`. Why does this not protect against API1?"
    `CurrentUserDep` answers only "who are you". If the note is then taken by id without the condition "the owner is this user", anyone with a token reads anything: the "no token → 401" test is green, and other people's data is open. That is why the three levels of authorization are checked **separately** from authentication, and with separate tests.

## API2: Authentication { #api2 }

**Broken Authentication** is everything that lets the wrong person in: weak passwords in the database, guessing, tokens that are not checked properly.

It includes: weak password storage, guessing without a limit, a login that hints "no such name", tokens without a lifetime, accepting `alg: none`, a default secret, tokens in the URL. The mechanisms are on the [Passwords](passwords.md) and [Authentication](authentication.md) pages, the login limit in [Secrets and Headers](secrets_and_headers.md#login-rate-limit). How News Hub added a counter of failed logins per name to the per-IP limit (before → after) is [in the same place](secrets_and_headers.md#news-hub-fixes). Attacks on the News Hub token as tests: [API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#attacks).

## API4: Resource Limits { #api4 }

**Unrestricted Resource Consumption**: one request (or many cheap ones) makes the server spend disproportionately much: memory, processor, time, money for paid APIs. Like an "all you can eat" buffet with no rule "no more than one plate at a time".

Every parameter that decides "how much" gets an upper bound. [`examples/security/owasp_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/owasp_demo.py):

```python title="owasp_demo.py (fragment)"
@app.get("/v1/items")
def items_v1(limit: int = 20) -> dict[str, int]: ...


@app.get("/v2/items")
def items_v2(limit: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, int]: ...


class Tags(BaseModel):
    tags: list[Annotated[str, Field(max_length=30)]] = Field(max_length=10)
```

??? question "Think: `limit: int = 20`: the type is checked, the default is reasonable. Why is it a vulnerability?"
    Because the default applies only when the client did **not** send the parameter. And it can send any integer, and the server will honestly try to return a million rows: read them from the database, hold them in memory, serialize them to JSON. A few such requests in parallel, and the process runs out of memory. `le=100` in `Query` stops the request before the function is even called:

    ```text
    --- 1. API4: межі параметрів і тіла
       GET /v1/items?limit=1000000 → {'returned': 1000000}
       GET /v2/items?limit=1000000 → 422 less_than_equal {'le': 100}
       POST /v2/tags, 10 000 тегів → 422 too_long ['body', 'tags']
    ```

    (`межі параметрів і тіла` means "limits of parameters and body".)

    The same for the body: a list without `max_length` accepts 10,000 elements, and with `Field(max_length=10)` it gives `422 too_long`.

| Resource | Limit |
|---|---|
| page size | `Query(le=...)`; cursor pagination instead of `offset` on millions ([Collections](../01_http_and_rest/collections.md)) |
| body size | `max_body_size` in FastAPI 0.164+ (application, router, endpoint) and in the proxy (`client_max_body_size`); without them FastAPI reads a body of any size ([Middleware: body limit](../06_middleware_cache_jobs/middleware.md#body-limit)) |
| strings and lists in the body | `max_length` in the model, and for every element of a list |
| expensive operations (bcrypt, LLM, downloading a URL) | rate limit per user/IP, a queue with a bounded number of tasks |
| time | timeouts on all outgoing requests and database queries |
| money | a limit on calls to paid APIs (LLM, SMS) per user and per day |

**In News Hub:** `GET /api/news` has `limit: Annotated[int, Query(ge=1, le=1000)] = 50`, search has `q` from 2 to 60 characters and `limit ≤ 100`; `ScrapeRequest.pages` up to 20 URLs; analysis `limit ≤ 200`; `password` up to 1000 characters; nginx `client_max_body_size 1m`; a rate limit on collection, analysis (LLM) and login ([step 4](../tutorials/04_middleware_redis/rate_limit.md), [step 8](../tutorials/08_security/admin_jwt.md#login-limit)); `safe_fetch` 2 MB and 10 s; the bot: 20 messages per minute from a user and no more than 3 new LLM analyses per digest.

## API6: Sensitive Business Flows { #api6 }

**Unrestricted Access to Sensitive Business Flows** is abuse not of a hole in the code but of the very purpose of a function.

It is not a bug in the code but a scenario that is abused automatically: a bot buying up all the tickets, registering a thousand accounts for a bonus, sending spam through "invite a friend". Every single request is legal; the harm is in the quantity and automation. The defense comes from business logic: limits on the **action** (not only per IP), delays, CAPTCHA, device checks, manual moderation for the suspicious ones.

??? question "Think: how does API6 differ from API4 if both are about "too much"?"
    API4 is about the **server's** resources: one request with `limit=1000000` does harm by itself. In API6 every request is cheap and correct: "buy one ticket", "invite one friend". The harm is to the **business**, and only in total: a bot bought all the tickets, a spammer sent thousands of invitations. So the limit is put not on a parameter but on an action per person or account per period, and it is chosen knowing how honest users use the function.

**In News Hub** the most expensive process is analysis of news with a paid model. It is available only to the admin, has its own rate limit and a result cache, and for the bot a ceiling on new analyses per digest (`DIGEST_ANALYZE = 3`). Collection through the bot takes its limit from the same `LIMITS["scrape"]` table as `POST /api/scrape*`. Earlier the bot had only the general limit of 20 messages per minute ([before → after](authorization.md#news-hub-two-entries)). There are no public "business processes" (registration, purchase).

## API7: SSRF { #api7 }

**SSRF** (Server-Side Request Forgery): the user gives a URL, and the server itself goes to it, including to places the user cannot reach: `localhost`, the internal network, cloud metadata.

It is explained on the [SSRF Attack Explained: How to Prevent It in Python](ssrf_and_outbound.md) page; the News Hub implementation is in [step 8](../tutorials/08_security/ssrf.md). The Top 10:2025 for web applications has no separate SSRF item: it went into A01 Broken Access Control (CWE-918).

## API8: Configuration Mistakes { #api8 }

**Security Misconfiguration**: the code is right, the settings around it are not: debug mode on, a default secret, open documentation, extra CORS. Like a solid lock on a door somebody forgot to shut.

```python title="owasp_demo.py (fragment)"
broken = FastAPI(debug=debug)

@broken.get("/boom")
def boom() -> None:
    raise RuntimeError("connection to postgresql://news:S3cr3t@db:5432/news failed")
```

??? question "Think: the function `boom` failed with an exception. What will the client see with `debug=True` and with `debug=False`?"
    ```text
    --- 2. API8: debug=True і текст винятку
       debug=True  → 500 text/plain пароль у відповіді: True | 'Traceback (most recent call last):'
       debug=False → 500 text/plain пароль у відповіді: False | 'Internal Server Error'
       HTTPException(detail=str(error)) → {'detail': 'connection to postgresql://news:S3cr3t@db:5432/news failed'}
    ```

    (`debug=True і текст винятку` means "debug=True and the exception text", `пароль у відповіді` "password in the response".)

    With `debug=True`, the full traceback together with the exception text, and in it the database address with the password `S3cr3t`. With `debug=False`, only `Internal Server Error`. And the third line is a trap: even with `debug` off, code that writes `detail=str(error)` gives the same thing away by hand.

- **`debug=True`** gives the client the full traceback, with paths, code and the exception text, which often holds the database address with the password. It is `False` by default; turn it on only locally.
- **`detail=str(error)`** does the same by hand, and no setting saves you from it. A general message outward, the details into the log.
- The other typical items are in [Secrets and Headers](secrets_and_headers.md): default secrets, `FORWARDED_ALLOW_IPS=*`, missing security headers, `/docs` in production, and also [CORS with `["*"]` and `allow_credentials`](../06_middleware_cache_jobs/cors.md#wildcard-credentials) and a container running as root ([step 10](../tutorials/10_docker/index.md)).

**In News Hub:** `FastAPI(...)` without `debug`; secrets without default values and checked at startup; the container runs as user `app` (UID 10001); CORS is not connected because it is not needed. Earlier `/docs` and `/openapi.json` were available to everyone, and there were no security headers. Now `SecurityHeadersMiddleware` sets `nosniff`, `X-Frame-Options`, `Referrer-Policy` and CSP, Compose turns the documentation off (`DOCS_ENABLED=false`), and nginx does not show its version ([before → after](secrets_and_headers.md#news-hub-fixes)); tests: `test_security_headers_on_every_answer`, `test_docs_enabled`, the `smoke.sh` checks. A `502` during RSS collection contains the text of the `aiohttp` error: convenient for the admin, and the endpoint is available only to them.

## API9: Inventory { #api9 }

**Improper Inventory Management**: the team does not know for sure which endpoints are running. Like forgotten keys to the back door that only the former caretaker remembers.

An endpoint nobody counted is an unprotected endpoint: an old version that still works, a "temporary" debugging route, a route hidden from `/docs`. The inventory in FastAPI is `app.routes`, not `/docs`:

```python title="owasp_demo.py (fragment)"
for route in notes_app.routes:
    if not isinstance(route, APIRoute):
        continue
    for method in sorted(route.methods):
        flags = [] if (method, route.path) in documented else ["немає в /docs"]
        flags += [] if protected(route) else ["без перевірки"]
        if route.path.startswith("/v1"):
            flags.append("стара версія")
```

A walk through the application from the [Authorization](authorization.md) page:

```text
--- 3. API9: інвентар маршрутів
   GET    /v1/notes/{note_id}    стара версія
   GET    /v2/notes/{note_id}    ok
   PATCH  /v1/notes/{note_id}    стара версія
   PATCH  /v2/notes/{note_id}    ok
   DELETE /v1/users/{user_id}    немає в /docs, стара версія
   DELETE /v2/users/{user_id}    ok
   GET    /v1/users/me           стара версія
   GET    /v2/users/me           ok
   службові маршрути (не APIRoute): ['/docs', '/docs/oauth2-redirect', '/openapi.json', '/redoc']
```

(`стара версія` means "old version", `немає в /docs` "not in /docs", `службові маршрути` "service routes".)

??? question "Think: why is the inventory taken from `app.routes` and not from `/docs` or `/openapi.json`?"
    Because `/docs` shows only what the author **wanted** to show. `DELETE /v1/users/{user_id}` is declared with `include_in_schema=False`: it is not in `/openapi.json`, but it works on the network. `app.routes` is what the application really handles, together with the service routes `/docs` and `/openapi.json`. An inventory from the documentation would have missed exactly the most dangerous route.

All `/v1` routes are formally "protected" (they require a token), but each of them is vulnerable (BOLA, mass assignment, BFLA, excessive data on the [authorization page](authorization.md)). An inventory will not find a vulnerability, but it shows **where to look**: old versions, hidden routes, routes without a check. `DELETE /v1/users/{user_id}` is not in `/docs`, and so it will be forgotten first. How to keep versions and remove old ones: [Versioning](../01_http_and_rest/versioning.md).

**In News Hub:** one version (`/api/...`); a test walks all routes and compares the unprotected ones with the explicit list `PUBLIC` ([API Security Testing in Python: Attacks as pytest Tests](../tutorials/08_security/security_tests.md#public)); a new route without `AdminDep` or without an entry in `PUBLIC` fails the test.

## API10: Other People's APIs Are Untrusted Input { #api10 }

**Unsafe Consumption of APIs**: we check users' requests carefully, but accept answers from partners, RSS or an LLM as they are.

A partner API's answer, an RSS feed, LLM output, a webhook body are data from beyond your control. They are trusted more than users ("it is our partner"), and a hacked or substituted partner is a convenient way inside.

```python title="owasp_demo.py (fragment)"
class PartnerNews(BaseModel):
    model_config = ConfigDict(extra="ignore")
    title: str = Field(min_length=1, max_length=300)
    url: HttpUrl
```

??? question "Think: the partner always sent `{"title": …, "url": …}`. What can arrive if they are hacked, and what of it will the model let through?"
    Anything: a link `javascript:alert(document.cookie)` (a click in the app will execute the script), a megabyte title, a missing field. The model rejects all three and silently ignores a new unknown field (`debug`):

    ```text
    --- 4. API10: відповідь чужого API — недовірений вхід
       звичайна           → прийнято: {'title': 'Новина', 'url': 'https://partner.example/n/1'}
       javascript: в url  → відхилено: [('url_scheme', ('url',))]
       заголовок 1 МБ     → відхилено: [('string_too_long', ('title',))]
       немає url          → відхилено: [('missing', ('url',))]
    ```

    (In the output, `відповідь чужого API — недовірений вхід` means "another API's answer is untrusted input", `звичайна` "ordinary", `прийнято` "accepted", `відхилено` "rejected", `немає url` "no url".)

- **Validation with a model**, as for a request body: types, length limits, URL scheme. `extra="ignore"`: the partner adds a field and we do not fall over.
- **Limits on the request itself**: timeout, size, content type, redirects, as in the [hygiene of outgoing requests](ssrf_and_outbound.md#outbound-hygiene).
- **Escaping on the way out.** A title from a partner shown in HTML or in a Telegram message with `parse_mode=HTML` is XSS or broken markup.
- **LLM output is other people's data too**, and the news text that goes into the request to the model may contain instructions for it (prompt injection). The model's answer only through a strict schema.

**In News Hub:** HTML pages and RSS go through `parse_*` → `NewsItem` (lengths, `HttpUrl`, an allowlist of news domains); the LLM answer is `NewsAnalysis` with `extra="forbid"` and enumerations of topics and sentiment ([step 7](../tutorials/07_llm_api/index.md)); news texts in bot messages go through `esc` (`html.escape`) ([step 9](../tutorials/09_telegram_bot/html_replies.md)); webhook: the signature before parsing.

## OWASP Top 10:2025 for Web Applications { #owasp-top10-2025 }

The list for web applications is wider than the API one: it includes the supply chain, logs, exception handling. The **supply chain** is everything by others that your application is made of: packages from PyPI, the base Docker image, CI actions. Hack one package and you have hacked everyone who installed it.

| Top 10:2025 risk | What it is for FastAPI | News Hub |
|---|---|---|
| **A01** Broken Access Control (together with SSRF, CSRF) | API1, API3, API5, API7; CSRF for cookies | `AdminDep` + test; `safe_fetch`; no cookies |
| **A02** Security Misconfiguration | API8 | above, [API8](#api8) |
| **A03** Software Supply Chain Failures | dependencies, images, CI | `requirements.txt` has `>=` ranges, CI checks the lowest and the newest; the step 12 image is installed from `requirements.lock` (70 packages with sha256, `pip install --require-hashes`); the `supply-chain` job checks that the lock matches `requirements.txt`, runs `pip-audit` on the lock and gitleaks on the git history, and without it the image is not published |
| **A04** Cryptographic Failures | password hash, secrets, TLS | bcrypt, secrets ≥ 32 characters, HMAC-SHA256; TLS in front of nginx |
| **A05** Injection | SQL, HTML, commands, prompt injection | SQLAlchemy with parameters; `esc` in the bot; a strict schema for the LLM |
| **A06** Insecure Design | limits missing in the design itself | limits and "admin only" for expensive actions are built into the design of steps 4, 7, 8 |
| **A07** Authentication Failures | API2 | [API2](#api2) |
| **A08** Software or Data Integrity Failures | unsigned data and updates, deserialization | webhook with a signature and delivery id; image dependencies with hashes in `requirements.lock`; the image from `ghcr.io` from CI; `pickle` is not used |
| **A09** Security Logging and Alerting Failures | no security events in the log | `rate limit` and `/scrape` from a non-admin are a `warning` in the log; failed logins and per-name lockouts are visible only as `401`/`429` in the `request_context` line, there is no separate event |
| **A10** Mishandling of Exceptional Conditions | `500` with details, "fail open" | fail fast at startup; a general `500` with `X-Request-ID`; Redis unavailable: login closed (`503`), cache: a miss; LLM: timeouts, retries, circuit breaker |

??? question "Think: what is "fail open" in line A10, and why does News Hub choose "fail fast"?"
    "Fail open" is when a check broke and the system **lets through**: Redis with the limit counter is unavailable, "well, then no limit"; there is no secret, "let us take an empty one". "Fail fast" is the opposite: an application without `JWT_SECRET` or with a short secret does not start at all and says what is missing. Better a visible error at deploy than an invisible hole in operation.

    While running, the decision is made for each check separately and written explicitly in the code. The **login** limit without Redis is fail-closed: `503`, because otherwise a password could be brute-forced (`FAIL_CLOSED_ACTIONS` in `middleware.py`). The collection and analysis limits are fail-open with a `WARNING` in the log: they protect against abuse, they do not open access, and a Redis failure should not switch off the feed ([Rate limiting](../06_middleware_cache_jobs/rate_limiting.md#news-hub)).

What the same risks look like in a Django application (`check --deploy`, CSRF middleware, `ALLOWED_HOSTS`): [OWASP Top 10 in the Django book](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/owasp_top_10_full/).

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| "there is authentication, so it is protected" | API1, API3, API5 | three levels of authorization separately |
| `limit: int` without an upper bound | one request dumps the whole table | `Query(le=...)` |
| `debug=True` or `detail=str(error)` on the server | tracebacks and passwords in the response | `debug` from the settings, a general message outward |
| old versions and temporary routes live "for now" | an uncounted attack surface | an inventory from `app.routes` in tests |
| a partner's answer without validation | XSS, unexpected types, overflow | a Pydantic model, limits, escaping on the way out |
| Top 10 as a "tick the boxes" checklist | security ends at the tenth item | a map for searching, not a complete list |

## Debugging { #debugging }

- **An access matrix as a test**: roles × endpoints × "own / foreign / nonexistent" object → the expected code. A new role or endpoint is a new row.
- **The list of routes**: `[(sorted(r.methods), r.path) for r in app.routes if isinstance(r, APIRoute)]`, compare with what you believe is in the API.
- **Try it as an attacker** on a local copy: someone else's id, an extra field, `limit=1000000`, `Host: evil.example`, `X-Forwarded-For`, a token with `alg: none`. The examples in this folder and the News Hub tests do exactly that.

## Security and Limits { #security }

- **Top 10 is the most common, not everything.** The business logic of a particular application (refunds, promo codes, roles in a team) will not get into any list.
- **The "covered" state ages.** Every new endpoint, integration or dependency version opens the question again; security tests are what make "covered" last.
- **Code review catches what tests do not**: constant-time comparison, secrets in logs, rules written twice.

## Check Yourself { #questions }

1. How does API1 differ from API5? Give an example of each.
2. Why is `include_in_schema=False` an API9 problem and not a defense?
3. What limits should a list endpoint have so as not to fall into API4?
4. Why is `debug=True` a configuration question and `detail=str(error)` a code question, although the consequence is the same?
5. Why is a partner API's answer validated the same way as a request body?
6. Where in Top 10:2025 did SSRF go?
7. What in News Hub remains open from this list?
8. How does the OWASP Top 10 differ from the OWASP API Security Top 10?

??? success "Answers"

    1. API1 is access to **someone else's object** through an allowed function (`GET /notes/2` of someone else's note). API5 is access to a **function** that does not belong to you (`DELETE /users/1` from an ordinary user).
    2. The route works but is not in the documentation and inventory: it gets forgotten and stays without updates and checks.
    3. An upper bound on `limit`, length limits on strings and lists in filters, a database query timeout, cursor pagination for large tables, a rate limit for expensive queries.
    4. `debug` is one flag switched on or off for an environment. `detail=str(error)` gives out the exception text regardless of settings: it has to be fixed in the code.
    5. It is data from beyond our control: a partner can be hacked or substituted, and their mistake becomes ours (XSS, unexpected types, overflow).
    6. To A01 Broken Access Control (CWE-918); in the API Security Top 10 2023 it is a separate item, API7.
    7. `scraper.py` without a redirect check (API7), there is no `TrustedHostMiddleware` (no consequences so far), failed logins are not logged as a separate event (A09); refresh and revocation of admin tokens are deliberately not implemented. Security headers, `/docs`, the per-name login limit, webhook replay, one admin rule for the API and the bot, a lock file with hashes and scanners in CI are already covered (before → after on the pages [Secrets and Headers](secrets_and_headers.md#news-hub-fixes), [Webhooks](webhooks_and_signatures.md#news-hub-replay), [Authorization](authorization.md#news-hub-two-entries)).
    8. Top 10 (2025, `A01`–`A10`) is for web applications in general, with the supply chain, logs and exception handling. API Security Top 10 (2023, `API1`–`API10`) is for APIs: three levels of authorization separately, resource limits, route inventory and other people's APIs.

## What's Next { #next }

[Part VIII. API Security](README.md): the other chapters of the part. In practice, all the News Hub defenses are in [step 8](../tutorials/08_security/index.md); then [step 9](../tutorials/09_telegram_bot/index.md) adds a bot, one more entrance to which the same rules apply. The next part is [Part IX. Integrations](../09_integrations/README.md): the server starts talking to other systems, WebSocket, LLM, Telegram, and each of them becomes a new door to which the rules of this part apply.

**Sources:** [OWASP API Security Top 10 2023](https://owasp.org/API-Security/editions/2023/en/0x11-t10/) — [API1](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/), [API2](https://owasp.org/API-Security/editions/2023/en/0xa2-broken-authentication/), [API3](https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/), [API4](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/), [API5](https://owasp.org/API-Security/editions/2023/en/0xa5-broken-function-level-authorization/), [API6](https://owasp.org/API-Security/editions/2023/en/0xa6-unrestricted-access-to-sensitive-business-flows/), [API7](https://owasp.org/API-Security/editions/2023/en/0xa7-server-side-request-forgery/), [API8](https://owasp.org/API-Security/editions/2023/en/0xa8-security-misconfiguration/), [API9](https://owasp.org/API-Security/editions/2023/en/0xa9-improper-inventory-management/), [API10](https://owasp.org/API-Security/editions/2023/en/0xaa-unsafe-consumption-of-apis/); [OWASP Top 10:2025](https://owasp.org/Top10/2025/); FastAPI — [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/); the Django book — [OWASP Top 10](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/owasp_top_10_full/).
