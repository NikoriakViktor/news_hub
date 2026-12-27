---
title: "FastAPI Request Lifecycle: from nginx to COMMIT and Back"
description: "What happens to one request in FastAPI: nginx, middleware order, dependencies, the endpoint, UPDATE and COMMIT, cache invalidation, headers and the log."
---

# FastAPI Request Lifecycle: from nginx to COMMIT and Back

**In short.** A request goes through nginx, middleware, dependencies and only then the endpoint, and the response goes back the same way. In this project `UPDATE` and `COMMIT` run after the endpoint: it only changes an object in memory. The cache reset, security headers and the log line are added on the way back.

> News Hub Deep Dive · page 2 of 6. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py),
> [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/middleware.py),
> [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/db.py),
> [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf).
> The run: [`examples/deep_dive/trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py).
> Theory: [Dependencies and lifespan](../03_fastapi_core/dependencies_lifecycle.md), [Part VI](../06_middleware_cache_jobs/README.md).

> **What you will take away from this page.** You will walk the whole way together with one request, from nginx to COMMIT
> and back, and at every step you will see real data: headers, log lines, SQL, Redis keys. You will understand in which
> order middleware and dependencies run and why exactly so, where every response code comes from, what happens **after**
> the response, and how to find one request in a log among thousands.

## The task { #task }

The News Hub admin panel. Dmytro notices that the news item `Реформа ЗСУ` (reform of the Armed Forces) is in the category
`Новини` (News), although it is politics. He presses "Save", and the frontend sends `PATCH /api/news/1` with the body
`{"category": "Політика"}` (Politics). 15 milliseconds later he sees the updated news item.

What happened in those 15 milliseconds? Every part of the path appeared in a separate step: middleware in step 4, a
session per request in step 3, `AdminDep` in step 8, nginx in step 11. Here is the whole path together, for one request,
in the order in which the final version runs it.

??? question "Think: before you read on, try to say what from this list happens **before** the call of the function `update_news` and what **after**: the token check, the log line, `UPDATE news`, `COMMIT`, cache reset, security headers."
    **Before**: the log timer starts, the limit check (not for `PATCH`), the token check, opening the session and the
    `SELECT` of the news item (to hand it to the endpoint ready-made), parsing the body.

    **After**: `UPDATE` and `COMMIT` (yes, after! the endpoint only changes an object in memory), the cache reset, the
    security headers, the log line.

    If you put `UPDATE` "inside" the endpoint, that is the most common mistake in how people picture SQLAlchemy. Why the
    `UPDATE` happens later and why this is good, you will see in step 7 of the trace below.

Every log line on this page comes from one run of
[`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py) (how to run it the
same way is [at the end](#reproduce)).

## The path of one request { #path }

Imagine a parcel travelling from a sorting centre to its recipient. At every point it is scanned, weighed and stamped,
and only at the end is it opened. The way back is the same, in reverse order: every point puts its own mark on the
receipt.

The request `PATCH /api/news/1` goes through **everything**: nginx, middleware, the token check, the database session,
SQL, response validation, COMMIT, cache invalidation.

```mermaid
sequenceDiagram
    participant C as client
    participant N as nginx
    participant RC as request_context
    participant SH as SecurityHeaders
    participant RL as rate_limit
    participant IC as invalidate_cache
    participant D as Depends
    participant E as update_news
    participant DB as database
    participant R as Redis
    C->>N: PATCH /api/news/1 + Bearer
    N->>RC: X-Forwarded-For = client address
    RC->>SH: request_id, start timer
    SH->>RL: wraps send, and that is all
    RL->>IC: PATCH is not an "expensive" action, no limit
    IC->>D: call_next
    D->>D: require_admin — the JWT is valid
    D->>DB: get_db — session, SELECT news WHERE id = 1
    D->>E: body: NewsPatch, row: NewsRow
    E-->>D: row (category changed in memory)
    D->>D: NewsOut from row — the response is ready
    D->>DB: get_db after yield — UPDATE + COMMIT
    D-->>IC: 200
    IC->>R: INCR news:version
    IC-->>SH: 200
    SH-->>RC: + nosniff, DENY, CSP …
    RC-->>N: X-Request-ID, X-Process-Time, log line
    N-->>C: 200 JSON
```

The real log of this request (in a local run without nginx; the SQL is visible because `sqlalchemy.engine.Engine` is
switched on in the log; the long list of columns is shortened to `…`):

```text
12:35:39 INFO sqlalchemy.engine.Engine: BEGIN (implicit)
12:35:39 INFO sqlalchemy.engine.Engine: SELECT news.id, news.url, news.title, … news.lead, news.brief
FROM news
WHERE news.id = ?
12:35:39 INFO sqlalchemy.engine.Engine: [generated in 0.00018s] (1,)
12:35:39 INFO sqlalchemy.engine.Engine: UPDATE news SET category=? WHERE news.id = ?
12:35:39 INFO sqlalchemy.engine.Engine: [generated in 0.00016s] ('Політика', 1)
12:35:39 INFO sqlalchemy.engine.Engine: COMMIT
12:35:39 INFO news_hub: t06 PATCH /api/news/1 → 200 15.2 ms
```

The response headers (all that the application added; `date`, `server`, `content-length`, `content-type` come from
uvicorn):

```text
HTTP/1.1 200 OK
x-content-type-options: nosniff
x-frame-options: DENY
referrer-policy: no-referrer
cross-origin-opener-policy: same-origin
content-security-policy: default-src 'none'; frame-ancestors 'none'
x-request-id: t06
x-process-time: 15.2ms
```

The client passed `X-Request-ID: t06`, and that is exactly what you see in the log and in the response. Without the header
`request_context` generates 8 characters from `uuid4` (in this run, `13925460`). `SecurityHeadersMiddleware` added five
security headers: they are on **every** response of the run, including `404`, `422` and `429`.

??? question "Think: why would a client send its own `X-Request-ID` if the server generates one anyway?"
    So that one id goes through **several** systems. The admin panel's frontend generates an id, writes it in its own log
    and sends it in a header. When Dmytro notices that saving failed at 12:35, he finds the id in the frontend's log and
    then the same id in the API's log (`docker compose logs api | grep t06`). Without a shared id he would have to match
    records by time, and there may be hundreds of them in one second.

## Step by step { #trace }

The same request, with the data at every step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · nginx"]
        direction LR
        A1["X-Forwarded-For<br>= $remote_addr"] --> A2["proxy_pass<br>api:8000"]
    end
    subgraph S2["2 · uvicorn"]
        direction LR
        B1["XFF from nginx<br>(by default 172.28.0.10)?"] -->|"yes"| B2["request.client.host<br>= client address"]
    end
    subgraph S3["3 · request_context"]
        direction LR
        C1["X-Request-ID: t06"] --> C2["perf_counter()<br>start"]
    end
    subgraph S4["4 · rate_limit"]
        direction LR
        D1["limited_action<br>PATCH → None"] --> D2["no counter<br>go on"]
    end
    subgraph S5["5 · Depends"]
        direction LR
        E1["require_admin<br>role = admin"] --> E2["get_news_or_404<br>SELECT … id = 1"]
    end
    subgraph S6["6 · endpoint and response"]
        direction LR
        F1["setattr(row,<br>category, Політика)"] --> F2["NewsOut<br>from_attributes"]
    end
    subgraph S7["7 · get_db after yield"]
        direction LR
        G1["UPDATE news<br>SET category"] --> G2["COMMIT"]
    end
    subgraph S8["8 · invalidate_cache"]
        direction LR
        H1["PATCH, 200,<br>/api/news…"] --> H2["INCR news:version<br>1 → 2"]
    end
    subgraph S9["9 · SecurityHeaders"]
        direction LR
        J1["http.response.start"] --> J2["+ nosniff, DENY,<br>CSP, …"]
    end
    subgraph S10["10 · request_context"]
        direction LR
        I1["X-Process-Time<br>15.2ms"] --> I2["t06 PATCH /api/news/1<br>→ 200 15.2 ms"]
    end
    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8 --> S9 --> S10

    class A1,A2,B2,C1,C2,D2,E2,F1,F2,G1,J1 step
    class B1,D1,E1,H1 decision
    class G2,H2,J2,I1,I2 success
```

| Step | Code | What happens | If it were otherwise |
|---|---|---|---|
| 1 · nginx | `nginx/nginx.conf`, `location /` | `X-Forwarded-For` is **overwritten** with `$remote_addr`, not appended to | a client could send `X-Forwarded-For: anything` itself and bypass the login limit ([step 11](../tutorials/11_compose_deploy/nginx_real_ip.md)) |
| 2 · uvicorn | `FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}` in `docker-compose.yml` | the header is trusted only from nginx; `request.client.host` is the client's address | without nginx (locally) it is the address of the connection: in the run below the keys are `rate:*:127.0.0.1` |
| 3 · `request_context` | `middleware.py:78` | the outermost middleware: sees the whole time, including other middleware | — |
| — · `SecurityHeadersMiddleware` | `middleware.py:108` | does nothing before the endpoint: only wraps `send` | — |
| 4 · `rate_limit` | `middleware.py:196`, `limited_action` at `middleware.py:159` | only `POST`: login, collection, actions with the model; everything else has no counter | over the limit → `429` **without** calling the endpoint ([below](#rate-limit)); Redis unavailable → the request goes on without a limit with a `WARNING`, login → `503` |
| — · `invalidate_cache` | `middleware.py:232` | does nothing before the endpoint, only `call_next` | — |
| 5 · `Depends` | `api.py:976`: `dependencies=[AdminDep]`, `RowDep` | the route's dependencies (`AdminDep`) **first**, then the endpoint's parameters; `get_news_or_404` → `get_repo` → `get_db` opens the session | no token → `401` before the database session; no news item → `404` and `ROLLBACK` |
| 6 · endpoint | `api.py:979` `update_news` | `model_dump(exclude_unset=True)`: only the fields that were sent; `refresh_search_text(row)`: a new search string; FastAPI builds `NewsOut` from the object right away | `{"category": null}` → `422` from the validator `not_null` (`api.py:492`) |
| 7 · COMMIT | `db.py:49` `get_db`, `api.py:329` `scope="function"` | exit from `get_db` happens **before** the response is sent; `autoflush=False`, so the `UPDATE` goes out right here, together with COMMIT | COMMIT fails → `500`, not `200` (`test_crud.py::test_failed_commit_is_500_not_200`) |
| 8 · `invalidate_cache` | `middleware.py:232` | a write method, status < 400, path `/api/news…`, `/api/scrape` or `/api/sources/…/fetch` → a new cache version | `409`, `422`, `401` do not touch the version, the cache stays valid; Redis unavailable → `WARNING`, the response is the same (`201`/`200`) |
| 9 · security headers | `middleware.py:126` `send_with_headers` | in the `http.response.start` message adds `SECURITY_HEADERS` (`middleware.py:67`) and, except for `/docs` and `/redoc`, `Content-Security-Policy`; on `/app` (the Mini App inside a Telegram frame) without `X-Frame-Options` | `setdefault`: a header that the endpoint set is not overwritten |
| 10 · log | `middleware.py:78` | one line per request: id, method, path, status, ms | an unhandled exception → the line `ERROR … → 500 <name of the exception>`, and `internal_error` (`api.py:320`) builds the `500` response with the same `X-Request-ID` |

??? question "Think: the endpoint has already returned `row`, and FastAPI has already built JSON from it. What if the `COMMIT` in step 7 fails, for example because the database is restarting just then?"
    The client gets `500`, not `200`. That is why `SessionDep` is declared with `scope="function"` (`api.py:329`): with it
    FastAPI leaves `get_db`, and runs `COMMIT`, **before** it sends the response. Without it (the default
    `scope="request"` since FastAPI 0.118) the code after `yield` would run after the response: the client would see
    `200`, Dmytro would see "saved", and the database would keep the old category. The test
    `test_crud.py::test_failed_commit_is_500_not_200` stands exactly on this boundary
    ([step 3, `scope`](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope)).

### The order of middleware { #middleware-order }

`api.py:316–319` registers the middleware from the bottom up: **the last one registered is the outermost**.

```python title="news_hub/api.py (fragment)"
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.add_middleware(SecurityHeadersMiddleware)
app.middleware("http")(request_context)
```

Imagine a matryoshka doll: first you put the smallest one on the table, then you put a bigger one over it each time. The
last one is on the outside, and your hand touches it first. `app.middleware("http")` and `app.add_middleware` add layers
to the same matryoshka, so the rule "the last one is outermost" holds for both. The request goes
`request_context → SecurityHeadersMiddleware → rate_limit → invalidate_cache → endpoint`, and the response goes the other
way.

??? question "Think: what breaks if you swap `rate_limit` and `invalidate_cache`?"
    Then `invalidate_cache` becomes **outer** to `rate_limit`. The `429` response from the limit passes through it, but
    `429 ≥ 400`, so the cache is not reset. Nothing breaks here.

    Something else breaks: the rule "a middleware that answers by itself must stand before those that react to the
    endpoint's response" stops being visible from the code. The real breakages are in other orders:

    - `request_context` inside: the `429` does not get into the log (the outer `rate_limit` returns it, and
      `request_context` never sees this request);
    - `SecurityHeadersMiddleware` inside `rate_limit`: the `429` arrives **without** security headers.

    In the run, `t18` is a `429` with the log line `t18 POST /api/scrape → 429 0.7 ms` and with `nosniff`: both layers
    stand outside, where they should. What happens if you mix them up:
    [step 4](../tutorials/04_middleware_redis/middleware.md#wrong-order).

Why the order is exactly this:

- `request_context` outside: the `429` from `rate_limit` also gets into the log;
- `SecurityHeadersMiddleware` outside `rate_limit`: the `429`, which the endpoint never saw, also gets the security
  headers;
- `rate_limit` before `invalidate_cache`: a rejected request does not reach the endpoint and does not reset the cache;
- `invalidate_cache` closest to the endpoint: it gets the response when the COMMIT has already happened.

### Why the security headers are pure ASGI { #pure-asgi }

The three other layers are functions with `call_next`: Starlette wraps each one in `BaseHTTPMiddleware`. Such a layer runs
the inner application in a separate task and passes the response outward as a stream, so every extra layer like this
changes **when** background tasks finish relative to the moment the client gets the response.

At first the security headers were a fourth such function, and in step 8 the background analysis tests
(`POST /api/analyze/jobs`, then `GET` of the status) sometimes started to fail with `KeyError: 'job_id'`. Measurements
made while fixing it: the integration tests of step 8 (`pytest -m integration`), two series of 5–15 runs:

| Variant | Failures of `pytest -m integration` (step 8) |
|---|---|
| without a headers layer | 0 of 8 |
| headers as one more `@app.middleware("http")` | 3 of 20 (2 of 5, then 1 of 15) |
| headers as pure ASGI (`SecurityHeadersMiddleware`) | 0 of 25 (0 of 10, then 0 of 15) |

This is a race, and it depends on the speed of the machine: a repeated measurement of the same
`@app.middleware("http")` variant on another machine gave 0 failures in 6 full runs. So "green on my machine" does not
prove that there is no race, and that is why the fix is in the layer, not in the tests.

`SecurityHeadersMiddleware` (`middleware.py:108`) needs neither the request body nor the response body: it replaces
`send` and adds the headers to the first message, `http.response.start`. There is no separate task, stream or copy of the
response, so the order "response → background tasks" stays the one that the three other layers give. It also lets a
WebSocket through unchanged (`scope["type"] != "http"`).

The rule: a middleware that only needs headers is pure ASGI; use `@app.middleware("http")` when you need the whole
`Request` and `Response` (like `rate_limit`, which returns its own `429`).

### The order of dependencies { #dependency-order }

For `PATCH /api/news/{news_id}` FastAPI builds a tree of dependencies and resolves it from top to bottom:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    EP["update_news<br>body: NewsPatch, row: RowDep"]
    EP --> AD["AdminDep<br>require_admin"]
    AD --> GS["get_admin_settings<br>app.state.admin"]
    AD --> BS["bearer_scheme<br>Authorization"]
    EP --> RW["RowDep<br>get_news_or_404"]
    RW --> RP["RepoDep<br>get_repo"]
    RP --> SD["SessionDep<br>get_db, scope=function"]
    EP --> BD["NewsPatch<br>JSON body"]
    GS -->|"None"| E503["503"]
    BS -->|"missing, forged, expired"| E401["401"]
    AD -->|"role is not admin"| E403["403"]
    RW -->|"None"| E404["404"]
    BD -->|"null, length"| E422["422"]

    class EP,RW,RP,BD,BS,GS step
    class AD decision
    class SD success
    class E503,E401,E403,E404,E422 error
```

A dependency that appears several times in the tree (for example, `SessionDep` in `get_repo` and `get_sources`) runs
**once** per request. So the endpoint and `get_news_or_404` have the same `AsyncSession`, and everything goes in one
transaction. This is enough for tests to replace the whole chain with one line:
`app.dependency_overrides[get_db] = …` ([What the Tests Check](test_map.md#fixtures)).

## Other requests of the same run { #run }

`PATCH` is only one of the twenty-eight requests of the run. Each of them takes its own branch, and together they show
almost every path worth knowing. The "SQL" column is what appeared in the SQLAlchemy log. (Ukrainian strings in the
responses: `"category":"Політика"` is Politics, `"недійсний токен"` is "invalid token",
`"лише для Telegram-бота"` is "only for the Telegram bot".)

| id | Request | Status | SQL | What happened |
|---|---|---|---|---|
| `t00` | `GET /health/ready` | 200 | `SELECT 1`, `COMMIT` | `{"status":"ok","checks":{"database":"ok","redis":"ok"}}` |
| `t01` | `GET /api/news?limit=2` | 200 | `SELECT … LIMIT ? OFFSET ?` | the database is empty; `X-Cache: MISS` |
| `t02` | `POST /api/admin/token` | 200 | — | 174.3 ms: this is bcrypt, 12 rounds; it runs in a thread pool (`run_in_threadpool`, `api.py:1159`), so meanwhile the event loop serves other requests; `Cache-Control: no-store` |
| `t03` | `POST /api/scrape` (`snapshot`) | 200 | one `INSERT … VALUES (…) × 168 … ON CONFLICT (url) DO NOTHING RETURNING id, title, url, lang, source, lead, brief`, `SELECT count(*)` | `news_saved: 168`; `X-RateLimit-Remaining: 4`; **after** the response, grouping into events and the WebSocket ([below](#background)) |
| `t04` | `GET /api/news?limit=2` | 200 | `SELECT …` | `X-Cache: MISS`, 3.0 ms |
| `t05` | the same | 200 | **none** | `X-Cache: HIT`, 1.2 ms: the database is not needed |
| `t06` | `PATCH /api/news/1` | 200 | `SELECT`, `UPDATE`, `COMMIT` | [the path above](#path) |
| `t07` | `GET /api/news?limit=2` | 200 | `SELECT …` | `MISS`: the cache version has changed, `"category":"Політика"` |
| `t08` | `GET /api/news/99999` | 404 | `SELECT … WHERE news.id = ?`, **`ROLLBACK`** | an exception in a dependency → `get_db` rolls back |
| `t09` | `GET /api/news?limit=0` | 422 | **none** | `"loc":["query","limit"]`, `"ctx":{"ge":1}`: it did not reach the database |
| `t10` | `POST /api/news` (the same url) | 409 | `INSERT …`, **`ROLLBACK`** | the database guarantees that `url` is unique, `IntegrityError` → 409 |
| `t11` | `POST /api/news/2/analyze` | 200 | `SELECT`, `UPDATE news SET summary=?, ai_category=?, sentiment=?, keywords=?, analyzed_at=?, search_text=?`, `COMMIT` | `"source":"llm","model":"fake"`; `X-RateLimit-Remaining: 9` |
| `t12` | the same once more | 200 | `SELECT`, `COMMIT` | `"source":"db"`: the model was not called |
| `t13` | `POST /api/scrape/jobs` | 202 | `INSERT … ON CONFLICT`, **after** the request's log line | the task runs after the response |
| `t14` | `GET /api/scrape/jobs/151934bb9b7e` | 200 | — | `"status":"done","news_found":168,"news_saved":0` |
| `t15` | `POST /api/scrape` without a token | 401 | — | `X-RateLimit-Remaining: 2` |
| `t16` | `POST /api/scrape`, `Bearer abc.def.ghi` | 401 | — | `"недійсний токен"`, `X-RateLimit-Remaining: 1` |
| `t17` | `POST /api/scrape` with a token | 200 | `INSERT … ON CONFLICT`, `SELECT count(*)` | `news_saved: 0`: the same 168 news; `Remaining: 0` |
| `t18` | `POST /api/scrape` | 429 | — | `Retry-After: 59`; the endpoint was not called |
| `t19` | `POST /api/webhooks/scrape`, HMAC signature, `X-Webhook-Delivery: dd0123456789abcd` | 202 | `INSERT …` in the background | without a JWT: its own protection is the signature; `"job_id":"af7208626bb0"` |
| `t20` | the same request again, byte for byte | 200 | — | `"job_id":"af7208626bb0"`, `"status":"running"`: the same job, no second collection |
| `t21` | the same delivery 3 s later: a new time, a **new** signature | 200 | — | `"job_id":"af7208626bb0"`, `"status":"done"`: the repeat is recognised by the delivery id, not by the signature |
| `t22` | `POST /api/admin/token`, wrong password, twice | 401, 401 | — | 172.1 and 172.4 ms: bcrypt also runs on a failed login; the counter `login:fail:…` = 2 |
| `t23` | `GET /api/features` | 200 | — | `"analysis":false`: `FakeLLM` is not a model, people are honestly told that there is no analysis |
| `t24` | `GET /api/events/top?limit=2` | 200 | `SELECT coalesce(news.event_id, news.id) …`, `SELECT … WHERE coalesce(…) IN (…)` | there are no events with 2+ sources (all 168 news come from one site), so `"events":[]`, and the single ones are in `"more"` |
| `t25` | `GET /api/subscriptions/1001` with an **admin** token | 403 | — | `"лише для Telegram-бота"`: a service endpoint of the bot |
| `t26`–`t27` | `POST`, `GET /api/subscriptions/1001` through `NewsHubClient` | 201, 200 | `INSERT … ON CONFLICT (chat_id, keyword) DO NOTHING RETURNING id` | the bot is a client of the API ([Project Architecture](architecture.md#bot-client)) |

The log of `t11`–`t25` without the SQL lines:

```text
12:35:39 INFO news_hub: t11 POST /api/news/2/analyze → 200 24.7 ms
12:35:39 INFO news_hub: t12 POST /api/news/2/analyze → 200 3.4 ms
12:35:39 INFO news_hub: t13 POST /api/scrape/jobs → 202 4.8 ms
12:35:40 INFO news_hub: t14 GET /api/scrape/jobs/151934bb9b7e → 200 3.8 ms
12:35:40 INFO news_hub: t15 POST /api/scrape → 401 1.1 ms
12:35:40 INFO news_hub: t16 POST /api/scrape → 401 1.0 ms
12:35:40 INFO news_hub: t17 POST /api/scrape → 200 26.8 ms
12:35:40 WARNING news_hub: rate limit scrape: 127.0.0.1 count=6
12:35:40 INFO news_hub: t18 POST /api/scrape → 429 0.7 ms
12:35:40 INFO news_hub: t19 POST /api/webhooks/scrape → 202 4.5 ms
12:35:40 INFO news_hub: t20 POST /api/webhooks/scrape → 200 3.8 ms
12:35:43 INFO news_hub: t21 POST /api/webhooks/scrape → 200 2.1 ms
12:35:43 INFO news_hub: t22-1 POST /api/admin/token → 401 172.1 ms
12:35:44 INFO news_hub: t22-2 POST /api/admin/token → 401 172.4 ms
12:35:44 INFO news_hub: t23 GET /api/features → 200 2.5 ms
12:35:44 INFO news_hub: t24 GET /api/events/top → 200 9.1 ms
12:35:44 INFO news_hub: t25 GET /api/subscriptions/1001 → 403 3.1 ms
```

??? question "Think: `t09` (`limit=0`) answered in 0.8 ms, `t15` (no token) in 1.1 ms, and `t02` (login) in 174 ms. What does this say about **where** on the path each response is born?"
    The earlier on the path a response is born, the cheaper it is. A `422` is born while the parameters are parsed: no
    session, no SQL. A `401` is born in the `require_admin` dependency, before the database session. And login runs
    bcrypt, a deliberately slow function, so that guessing passwords is expensive. So status codes are also a map of
    costs: [below](#status-codes) you can see at which stage each one is born.

### A repeated webhook: the same job { #webhook-replay }

`t19`–`t21` are the replay protection as it works in the final version (`api.py:1393` `scrape_webhook`):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1["1 · verify_signature"]
        direction LR
        A1["time, delivery id,<br>HMAC(time.id.body)"] --> A2{"everything<br>matches?"}
    end
    subgraph W2["2 · claim_delivery"]
        direction LR
        B1["SET webhook:delivery:id<br>job_id NX EX 600"] --> B2{"is the key<br>new?"}
    end
    subgraph W3["3 · new delivery t19"]
        direction LR
        C1["JobStore.create<br>with the same job_id"] --> C2["202<br>collection in the background"]
    end
    subgraph W4["4 · repeat t20, t21"]
        direction LR
        D1["GET the key<br>→ af7208626bb0"] --> D2{"does the job<br>exist yet?"}
    end
    A2 -->|"no"| R401["401"]
    A2 -->|"yes"| W2
    B2 -->|"yes"| W3
    B2 -->|"no"| W4
    D2 -->|"yes"| R200["200<br>the same job"]
    D2 -->|"no"| R409["409<br>still being processed"]

    class A1,B1,C1,D1 step
    class A2,B2,D2 decision
    class C2,R200 success
    class R401,R409 error
```

??? question "Think: why is the replay key the delivery id and not the signature itself? The signature is also unique for every request."
    Exactly because it is **too** unique. A sender that did not get a response repeats the delivery with a new time
    (`t21`), and therefore with a new signature. If the signature were the key, the repeat would look like a new event,
    and the collection would start a second time. That is how it used to be.

    The sender does not change the delivery id (`X-Webhook-Delivery`, like `X-GitHub-Delivery`) between repeats, and the
    id itself is part of the signature (`webhooks.py:57` `sign`: `"<time>.<id>." + body`), so you cannot forge it without
    the secret.

One more decision is `200` instead of `409` for a repeat: a sender that did not get the first response sees success and
does not repeat endlessly. `409` is left for a rare race: the second delivery arrived while the first had not yet created
the job (`test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice`,
`test_webhooks.py::test_same_delivery_is_claimed_once`).

### The cache: MISS, HIT, a new version { #cache }

`list_news` (`api.py:691`) is cache-aside: first the key, then Redis, and only on a miss the database.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1["1 · key"]
        direction LR
        A1["GET news:version<br>→ 1"] --> A2["sha1(parameters)[:12]<br>025d3dc46bc9"]
    end
    subgraph K2["2 · Redis"]
        direction LR
        B1["GET news:v1:list:025d3dc46bc9"] --> B2{"there?"}
    end
    subgraph K3["3 · miss t04"]
        direction LR
        C1["repo.find<br>SELECT … LIMIT 2"] --> C2["SET … EX 60<br>X-Cache: MISS"]
    end
    subgraph K4["4 · hit t05"]
        direction LR
        D1["ready JSON<br>no SQL"] --> D2["X-Cache: HIT<br>1.2 ms"]
    end
    K1 --> K2
    B2 -->|"no"| K3
    B2 -->|"yes"| K4

    class A1,A2,B1,C1 step
    class B2 decision
    class C2,D1,D2 success
```

After `t06` the version became `2`, and `t07` looked for `news:v2:list:025d3dc46bc9`, so it was a `MISS`. Nobody deletes
the old keys: the TTL removes them. After all the requests Redis held `news:v0:…`, `news:v1:…`, `news:v2:…` with the same
parameter hash, and `news:version` was `7`. What exactly increased it is explained in
[The Data Model → Redis](data_model.md#cache-version).

### The rate limit counts failed attempts too { #rate-limit }

`rate_limit` stands **before** the token check: the counter `rate:scrape:<client>` grows on every `POST /api/scrape*`,
with a token or without. In the run: `t03` (200) → 4, `t13` (202) → 3, `t15` (401) → 2, `t16` (401) → 1, `t17` (200) → 0,
`t18` → `429`.

??? question "Think: `t15` and `t16` are anonymous, without a valid token. Why are their attempts counted at all? Is it not fairer to count only real collections?"
    The limit protects two things: an expensive action (downloading someone else's site) and **brute force**. If failed
    attempts were not counted, guessing tokens would be free: a million attempts a minute if you like. This way every
    attempt spends the limit, and after the fifth one there is a `429` without any signature check.

    The price is that an anonymous user from the same address can spend the admin's limit. Behind nginx the address is the
    real address of the client, so "the same address" really is the same client. Why the window is fixed and where its
    border is: [step 4](../tutorials/04_middleware_redis/rate_limit.md#fixed-window).

What counts as a "client" in the key is decided by `rate_client` (`middleware.py:177`). Usually it is the address. But the
bot is a client of the API, and all its users come from one address; sharing one limit among all of them would be unfair.
So with a verified token of role `bot` the key is `tg<X-Bot-User>`, and with the token of a person from the Mini App it is
their `sub`. Without a valid token the `X-Bot-User` header is ignored: otherwise anyone could bypass the limit by making
up ids.

| Action (`limited_action`) | Which requests | Limit (`LIMITS`, `middleware.py:61`) |
|---|---|---|
| `login` | `POST /api/admin/token` | 5 per 300 s |
| `scrape` | `POST /api/scrape*`; the scheduled collector has the same limit, with the key `collector` | 5 per 60 s |
| `analyze` | `POST …/analyze`, `…/explain`, `…/analysis`, `/api/analyze*`, `/api/ask`, `/api/analytics/summary` | 10 per 60 s |
| `web` | web search from `GET /api/search`: the endpoint counts it itself, and only when it really goes to the web | 10 per 60 s |

The admin login has **two** counters. `rate_limit` counts attempts from one address (`rate:login:<address>`): it does not
notice an attack from a thousand addresses. So the endpoint also has `LoginGuard` (`security.py:133`, called at
`api.py:1154`): it counts only **failed** logins for one name from all addresses together (`login:fail:<sha256 of the
name>`, 20 per 900 s). Over the limit there is a `429` with `Retry-After`, and bcrypt is not even run; a successful login
deletes the counter ([Patterns in the Code](patterns.md#login-guard)).

### Background tasks run after the response { #background }

In `t13` the request's log line (`→ 202 4.8 ms`) stands **before** the background task's `INSERT`:

```text
12:35:39 INFO news_hub: t13 POST /api/scrape/jobs → 202 4.8 ms
INFO:     127.0.0.1:55536 - "POST /api/scrape/jobs HTTP/1.1" 202 Accepted
12:35:39 INFO sqlalchemy.engine.Engine: BEGIN (implicit)
12:35:39 INFO sqlalchemy.engine.Engine: INSERT INTO news (url, title, source, lang, category, published_time, original_title, search_text, lead, brief) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?), …
12:35:39 INFO sqlalchemy.engine.Engine: COMMIT
```

`BackgroundTasks` run when the response has already been sent. That is why `run_scrape_job` opens its **own** session
(`jobs.py:85`): the request's session is closed by then.

`t03` is a synchronous collection, but it also has a "tail" after the response. The endpoint adds `NewsFanout` as a
background task (`api.py:820`), and after the line `t03 … → 200` the log shows 168 lines of
`UPDATE news SET event_id=? WHERE news.id = ?` (grouping into events), and then a WebSocket client that connected earlier
gets a message:

```text
ws     /ws/news — type=news items=168 first={"id": 1, "title": "Реформа ЗСУ", "url": "https://www.rbc.ua/rus/news/reforma-zsu-kih-zmin-armiyi-chekati-vzhe-177764421
```

??? question "Think: why do the mailing and the WebSocket publication run as a background task **after** the response, and not simply at the end of the endpoint, before `return`?"
    Two reasons.

    1. **COMMIT.** At the end of the endpoint the transaction is not committed yet (`get_db` commits after the endpoint).
       A mailing that read the new news with another session might not see them, and the WebSocket would tell clients
       about news that are not in the database yet. A background task starts after the response, so it is guaranteed to
       run after COMMIT.
    2. **Time.** Grouping 168 news into events is 168 `UPDATE`s. The admin who pressed "collect" should not wait for this.

    The price is that nobody will see a failure in the background in the response. So every step of `NewsFanout` is wrapped
    in `try/except` with `logger.exception`: a Redis failure does not stop the mailing to subscribers, and a model failure
    in topics does not stop the WebSocket publication.

When exactly background tasks finish relative to the response also depends on the middleware layers,
[above](#pure-asgi).

## Where every response code comes from { #status-codes }

A status is born at a certain stage of the path, and the earlier the stage, the less work has been done:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    B{"body<br>> 1 MiB?"} -->|"yes"| R413["413"]
    B -->|"no"| M{"rate_limit:<br>limit used up?"}
    M -->|"yes"| R429["429<br>Retry-After"]
    M -->|"no"| RT{"is there<br>a route?"}
    RT -->|"no"| R404a["404 / 405"]
    RT -->|"yes"| DP{"dependencies<br>and validation"}
    DP -->|"not configured"| R503a["503"]
    DP -->|"token"| R401["401 / 403"]
    DP -->|"no such object"| R404["404"]
    DP -->|"query, body"| R422["422"]
    DP -->|"ok"| EN{"endpoint"}
    EN -->|"url already there"| R409["409"]
    EN -->|"too many failures<br>for the name"| R429b["429<br>Retry-After"]
    EN -->|"address forbidden"| R400["400"]
    EN -->|"LLMError"| H{"llm_error_handler"}
    H -->|"CircuitOpen"| R503b["503<br>Retry-After"]
    H -->|"other"| R502["502"]
    EN -->|"ok"| CM{"COMMIT"}
    CM -->|"error"| R500["500"]
    CM -->|"ok"| R200["200 / 201 / 202 / 204"]

    class B,M,RT,DP,EN,H,CM decision
    class R413,R429,R429b,R404a,R503a,R401,R404,R422,R409,R400,R503b,R502,R500 error
    class R200 success
```

| Status | Where it is born | Example |
|---|---|---|
| `400` | `api.py:1212` `unsafe()`: `UnsafeURL` from `safe_fetch`; `api.py:1463`: the body is not a Telegram update | `POST /api/sources` with `http://169.254.169.254/` |
| `401` | `security.py:235` `_payload`: no token, expired, invalid; `api.py:1161`: wrong password; `WebhookRejected` (`webhooks.py:39`); `api.py:1459`: the Telegram secret; `api.py:2286`: forged `initData` of the Mini App | `t15`, `t16`, `t22` |
| `403` | `security.py:247` / `:256` / `:265`: the signature is right but the role is not | `t25`; `test_admin_api.py::test_valid_token_without_admin_role_is_403` |
| `404` | `api.py:442` a news item, `:875` a collection job, `:1102` an analysis job, `:1219` a source, `:1742` a subscription, `:1822` a topic, `:2002` an event | `t08` |
| `409` | `api.py:942`: the news url already exists; `:1261`: the source already exists; `:1413`: the same webhook delivery is still being processed; `:1728`, `:1807`: too many subscriptions or topics | `t10` |
| `413` | FastAPI: `max_body_size=MAX_BODY_SIZE` (1 MiB, `api.py:238`), before the JSON is parsed and the token checked | `test_api.py` |
| `422` | FastAPI: query, path, body; `api.py:937`: `NewsItem` did not accept a news item from `POST /api/news`; `api.py:492`: `null` in `PATCH`; `:1406`: the webhook body; `:1721`, `:1810`: a word or a topic | `t09` |
| `429` | `middleware.py:196`: before the endpoint; `api.py:1157`: `LoginGuard`, too many failed logins for the name | `t18` |
| `500` | a failed COMMIT (an exception from `get_db`) and any unhandled exception; the body is `{"detail": "Internal Server Error"}` with `X-Request-ID` (`internal_error`, `middleware.py:96`) | `test_crud.py::test_failed_commit_is_500_not_200`; `test_redis.py::test_unhandled_error_is_500_with_request_id` |
| `502` | `api.py:435`: the LLM provider did not answer (`LLMUnavailable`) or answered invalidly twice (`InvalidLLMOutput`); `api.py:1333`, `:1337`: the RSS source is unavailable or is not RSS | `test_analyze_api.py::test_provider_down_502` |
| `503` | `security.py:217`: the admin access is not configured; `middleware.py:196`: login when Redis is unavailable (with `Retry-After`); `api.py:414`: no LLM key; `api.py:432`: the breaker is open (with `Retry-After`); `api.py:1354`: no `WEBHOOK_SECRET`; `api.py:1457`: the bot is switched off; `api.py:2281`: the Mini App without a bot; `api.py:649`: `/health/ready` | [a run without admin access](README.md#run) |

Two things in this table are conscious decisions, not chance:

- **"The LLM is not configured" is `503`, and a provider failure is `502`.** `503` means "we cannot right now" (with
  `Retry-After` when the breaker is open), `502` means "the one we went to answered us badly". Different statuses mean
  different actions for the client: wait or report ([step 7](../tutorials/07_llm_api/circuit_breaker.md)). The actions
  "for people" ("explain it more simply", "ask", the digest) without a model do not answer `503`: they answer `200` with
  `"analysis": false` and an explanation, so that the bot has something to show the person.
- **A wrong name and a wrong password give one `401`** with the same text
  (`test_admin_api.py::test_bad_login_is_one_answer`): the response does not hint at which one was guessed.

How to choose statuses in general: [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

## LLM analysis: what happens inside `t11` { #analyze }

`POST /api/news/2/analyze` is the longest path in the application: endpoint → wrapper with the breaker → cache → model →
answer validation → database.

```mermaid
sequenceDiagram
    participant E as analyze
    participant G as GuardedLLM
    participant B as CircuitBreaker
    participant AC as AnalysisCache
    participant L as FakeLLM
    participant R as Redis
    participant DB as database
    E->>DB: get_news_or_404 — SELECT id = 2
    E->>E: analyzed_at is None — we analyze
    E->>AC: get(title)
    AC->>R: GET llm:analysis:b5bf0e76fdebde35
    R-->>AC: not there
    E->>G: generate(prompt, schema=NewsAnalysis)
    G->>B: retry_after()
    B->>R: TTL cb:llm:open → not there
    G->>L: generate
    L-->>G: JSON, 26+49 tokens
    G->>B: record_success() — DEL cb:llm:failures
    E->>E: NewsAnalysis.model_validate_json
    E->>AC: set — EX 604800
    E->>DB: save_analysis — UPDATE (flush)
    E-->>E: AnalyzeOut source=llm
```

The response (shortened; the summary says that Putin's side declared that reaching a peace agreement with Ukraine "will
take a lot of time", `Інше` is "Other", `нейтральна` is "neutral"):

```json
{"news_id":2,"source":"llm","model":"fake","input_tokens":26,"output_tokens":49,
 "analyzed_at":"2026-12-16T12:35:39.080684Z",
 "analysis":{"summary":"У Путіна заявили, що вихід на мирну угоду з Україною \"займе багато часу\"",
             "category":"Інше","sentiment":"нейтральна","keywords":["путіна","заявили","вихід","мирну","угоду"]}}
```

The second call (`t12`) did not reach the model: `row.analyzed_at` is already there → `"source":"db"` (`api.py:1045`). The
third path is `"source":"cache"`: the news item was deleted and collected again, the row is new but the headline is the
same, so the analysis comes from Redis by the hash of the text, without a paid call
(`test_analyze_api.py::test_same_title_after_rescrape_comes_from_cache`).

??? question "Think: `FakeLLM` returned `"category":"Інше"` ("Other") and retold the headline as the summary. So why does `t23` (`/api/features`) say `"analysis": false`, although the analysis just "worked"?"
    Because `FakeLLM` is a **double for tests**, not a model. It repeats the headline and always says "Other". For checking
    code this is enough: the schema, the cache, the breaker, the `UPDATE`, everything is real. But showing this to people
    as "analysis" is dishonest: a bot with `FakeLLM` once wrote "Інше: <headline>" ("Other: <headline>") on every line of
    the digest, and it looked like analysis, although it was not.

    So for people there is a separate question, `is_real_llm(llm)` (`llm.py:399`): there is a client **and** it is not
    `fake`. The admin's `POST …/analyze` works with any client (that is how it is tested with `FakeLLM`), while
    `/api/features`, the digest and "explain it more simply" look at `is_real_llm` and honestly say `analysis: false`.

## How to reproduce it { #reproduce }

The SQL log is switched off in the application (`make_engine(..., echo=False)`). To see it without changing the code,
[`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py) starts uvicorn
from Python and switches on the SQLAlchemy logger:

```python title="examples/deep_dive/trace_run.py (starting the server)"
RUNNER = """
import logging, sys
import uvicorn
handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
sql = logging.getLogger("sqlalchemy.engine.Engine")
sql.addHandler(handler); sql.setLevel(logging.INFO); sql.propagate = False
uvicorn.run("news_hub.api:app", host="127.0.0.1", port=PORT)
"""
```

```bash
docker run -d --rm --name trace-redis -p 127.0.0.1:6391:6379 redis:7-alpine
cd steps/12_ci_cd
python ../../examples/deep_dive/trace_run.py        # migrations, server, t00…t27, Redis keys, log
docker stop trace-redis
```

The script itself creates a temporary SQLite database, applies `alembic upgrade head`, generates a password hash and
secrets, and switches on `LLM_PROVIDER=fake` and `WEB_SEARCH=off`: no network is needed.

To find one request in a log, search by `X-Request-ID`: all `news_hub` lines with it are one request. On the server:
`docker compose logs api | grep t06`.

## Reference { #reference }

| What | Where |
|---|---|
| middleware order | `api.py:316–319`: `request_context` → `SecurityHeadersMiddleware` → `rate_limit` → `invalidate_cache` |
| session and COMMIT | `db.py:49` `get_db`; `SessionDep` with `scope="function"`: COMMIT before the response |
| limits | `LIMITS` (`middleware.py:61`); the key is `rate:<action>:<client>`, the client is the address, `tg<id>` (bot) or `sub` (Mini App) |
| feed cache | `news:v<version>:list:<sha1[:12]>`, 60 s; a write → `INCR news:version` |
| after the response | `BackgroundTasks`: background collection and analysis, `NewsFanout` (events → WebSocket → subscribers), a Telegram update |
| statuses | `413` and `429` before routing; `401/403/404/422/503` in dependencies; `409/400/502` in the endpoint; `500` at COMMIT |

## What's next { #next }

[The Data Model and Redis](data_model.md): what exactly lies in the tables and keys that this request read and wrote.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) — `Depends` and `Annotated` aliases; [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/) — the response type and field filtering.
