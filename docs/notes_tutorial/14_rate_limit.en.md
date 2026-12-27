---
title: "FastAPI Rate Limiting with Redis: 429 and Retry-After"
description: "FastAPI rate limiting with Redis: a counter with a fixed window, the 429 Too Many Requests answer, the Retry-After header and one dependency for a router."
---

# FastAPI Rate Limiting with Redis: 429 and Retry-After { #rate-limit }

**In short.** Rate limiting controls how many requests a client may make in a period of time. In FastAPI a dependency for the whole router is a convenient place for it: a counter in Redis grows with every change, and past the limit the server answers `429 Too Many Requests` with a `Retry-After` header.

> The [“Zero to Hero: Notes”](index.md) route · chapter 14 of 24 · [← 13. Redis: Cache](13_cache.md) · [15. JWT: Login and Passwords →](15_auth.md)
> Code: [`mw_04_rate_limit/notes_app/rate_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/notes_app/rate_limit.py), [`mw_04_rate_limit/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/notes_app/main.py), [the step's tests](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/tests/test_main.py).
> Theory: [Rate limiting](../06_middleware_cache_jobs/rate_limiting.md), [algorithms](../06_middleware_cache_jobs/rate_limiting.md#algorithms), [atomicity in Redis](../06_middleware_cache_jobs/rate_limiting.md#atomic), [the `429` response](../06_middleware_cache_jobs/rate_limiting.md#response).

> **What you will take away from this chapter.** You will limit the number of note changes from one client: five a minute, and the sixth gets `429 Too Many Requests` with a `Retry-After` header. The counter will live in Redis, and the three commands `INCR`, `EXPIRE … NX`, `TTL` will go as one transaction, and you will understand why they must not be sent one by one. You will learn to connect a dependency to **all** the endpoints of a router without touching the router itself, and you will explain why a dependency is better than middleware here. At the end: the weak spot of the “fixed window”, and how the same thing is done in Django REST framework.

## Where we are { #where }

After [chapter 13](13_cache.md) the project has Redis: the list of notes is cached, and every change drops the cache. Around every request there is the middleware from [chapter 12](12_middleware.md): the request number and the processing time.

## Story: a thousand notes a minute { #story }

Monday morning. Dmytro opens `GET /notes?limit=100` and sees a hundred notes “test”, “test”, “test”… In the console there is a `POST /notes` every few milliseconds.

Taras apologizes: in the new version of the app, the “Save” button repeated the request in a loop, with no pause, when the internet was poor. A few test phones created thousands of notes overnight. Every `POST` is an `INSERT`, a `COMMIT` and a cache drop, so the cache from chapter 13 stopped helping too: it was dropped more often than it had a chance to be useful.

??? question "Think: Taras will fix his app. Why does Dmytro still have to protect himself on the server?"
    Because a server cannot rely on the honesty and faultlessness of **every** client. A bug in another version of the app, somebody's script, a deliberate attack: the result is the same, one client takes up the server and the database at everyone's expense. The protection must be where all the requests arrive: on the server.

## Idea: a turnstile with a counter { #idea }

There is a turnstile at the entrance of a swimming pool: one season ticket, no more than five passes an hour. The turnstile writes down how many times you have passed since the beginning of this hour. The sixth time you get a red light and a sign: “the next pass in 23 min”. When the new hour begins, the counter starts from zero.

- **The season ticket** is the client's address (IP).
- **The hour** is the window (`RATE_WINDOW`, 60 s).
- **The five passes** are the limit (`RATE_LIMIT`).
- **The sign “in 23 min”** is the `Retry-After` header.

This is the **fixed window**, the simplest rate limit algorithm.

## Theory: a fixed window in Redis { #theory }

For every change from a client there is a counter in Redis:

```text
rate:write:127.0.0.1  →  1, 2, 3 …   (TTL 60 с; ключ зник — нове вікно, лічба з нуля)
```

The note in brackets says: TTL 60 s; when the key is gone, a new window begins and counting starts from zero.

Three commands:

| Command | What it does |
|---|---|
| `INCR key` | +1; if there was no key, creates it with the value 1 |
| `EXPIRE key 60 NX` | sets a TTL of 60 s, **only if there is no TTL yet** (`NX`) |
| `TTL key` | how many seconds are left until the end of the window → `Retry-After` |

`NX` matters: without it every request would **extend** the window by another 60 seconds, and a client that keeps knocking without a pause would never get a new window.

### Why together: a `MULTI … EXEC` transaction { #atomic }

It would be simpler like this:

```python
count = redis.incr(key)
if count == 1:
    redis.expire(key, 60)        # a TTL only for a new key
```

??? question "Think: what happens if the server crashes (or the connection to Redis breaks) exactly between `incr` and `expire`?"
    The key already exists with the value 1, but **without a TTL**. It will never disappear. The next requests will see `count == 2, 3, …`: the condition `count == 1` will not be true again, and a TTL will never appear. A client that reaches the limit will be blocked **forever**.

That is why the three commands go **as one transaction**: Redis runs them one after another, without mixing in commands of other clients, either all of them or none. In `redis-py` this is `pipeline(transaction=True)`:

```python
with self.redis.pipeline(transaction=True) as pipe:        # MULTI … EXEC
    pipe.incr(key)
    pipe.expire(key, self.window, nx=True)
    pipe.ttl(key)
    count, _, ttl = pipe.execute()
```

And `EXPIRE … NX` instead of the condition `if count == 1` also makes a repeated call safe: the TTL is set if there is none, whether on the first request or on the hundredth. (`NX` for `EXPIRE` exists in Redis 7+.)

### How to answer: `429` and headers { #theory-response }

| What | Meaning | For whom |
|---|---|---|
| status `429 Too Many Requests` | “too many requests” | any HTTP client understands it without documentation |
| `Retry-After: 37` | in how many seconds to try again | Taras's app can show a timer and not retry too early |
| `X-RateLimit-Limit: 5` | how many are allowed in a window in total | for the client's developer |
| `X-RateLimit-Remaining: 2` | how many are still left | the client can slow down in advance |

`Retry-After` is a standard header ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After)), `X-RateLimit-*` is a widespread convention, not a standard.

## Code change: `rate_limit.py` { #change }

A new file in the step [`mw_04_rate_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_04_rate_limit):

```python
RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "5"))       # how many changes
RATE_WINDOW = int(os.environ.get("RATE_WINDOW", "60"))    # in how many seconds


class RateLimiter:
    """A counter for the key "action + client address" that lives window seconds."""

    def __init__(self, redis: Redis, limit: int = RATE_LIMIT, window: int = RATE_WINDOW) -> None:
        self.redis, self.limit, self.window = redis, limit, window

    def hit(self, client: str, action: str) -> tuple[bool, int, int]:
        """+1 to the counter. Returns (allowed?, how many requests in the window, seconds to the new window)."""
        key = f"rate:{action}:{client}"
        with self.redis.pipeline(transaction=True) as pipe:        # MULTI … EXEC
            pipe.incr(key)
            pipe.expire(key, self.window, nx=True)
            pipe.ttl(key)
            count, _, ttl = pipe.execute()
        log_step(f"Redis  INCR {key} → {count}   TTL {ttl} с   (ліміт {self.limit})")
        return count <= self.limit, count, ttl


def limit_writes(request: Request, response: Response, redis: RedisDep) -> None:
    """A dependency of all /notes endpoints. Lets GET through; counts changes; over the limit: 429."""
    if request.method == "GET":
        return
    limiter = RateLimiter(redis)
    client = request.client.host if request.client else "unknown"
    allowed, count, ttl = limiter.hit(client, "write")
    remaining = max(limiter.limit - count, 0)
    if not allowed:
        log_step(f"залежність limit_writes: ліміт для {client} вичерпано → 429")
        raise HTTPException(
            status_code=429,
            detail=f"Забагато змін: не більше {limiter.limit} за {limiter.window} с. Спробуй через {ttl} с.",
            headers={"Retry-After": str(ttl), "X-RateLimit-Limit": str(limiter.limit), "X-RateLimit-Remaining": "0"},
        )
    # response here is a "draft" of headers: FastAPI will move them into the real response of the endpoint
    response.headers["X-RateLimit-Limit"] = str(limiter.limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
```

The log message `ліміт для … вичерпано` means “the limit for … is used up”. The `detail` text says: “Too many changes: no more than N in M seconds. Try again in T seconds.”

| Line | What it is for |
|---|---|
| `redis: RedisDep` | the same Redis client as in [chapter 13](13_cache.md), a `scope="lifespan"` dependency |
| `if request.method == "GET": return` | we do not limit reading: the cache already protects it |
| `request.client.host` | the client's address. Behind a proxy (nginx) it will be the address of the proxy; see [Rate limiting: who is the client](../06_middleware_cache_jobs/rate_limiting.md#client-key) |
| `raise HTTPException(429, headers=...)` | stops the processing: the endpoint and the other dependencies are not called |
| `response: Response` | a “draft” parameter: FastAPI moves the headers added here into the real response ([official](https://fastapi.tiangolo.com/advanced/response-headers/#use-a-response-parameter)) |

## Code change: `main.py`, a dependency for the whole router { #change-main }

```python
# A dependency for all endpoints of the router: the router itself does not change
app.include_router(
    notes.router,
    dependencies=[Depends(limit_writes)],
    responses={429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)
```

The description means: “Too many changes: wait as many seconds as the `Retry-After` header says”.

With `dependencies=[...]` in `include_router`, the dependency runs before **every** endpoint of the router, and its result is not passed to the endpoints. `responses={429: ...}` is a description for `/docs`: in Swagger a `429` response appears next to every `/notes` endpoint. Once again `routers/notes.py` did not change ([official](https://fastapi.tiangolo.com/tutorial/bigger-applications/#include-an-apirouter-with-a-custom-prefix-tags-responses-and-dependencies)).

### Why a dependency and not middleware { #why-dependency }

A rate limit “for every request” sounds like a job for the middleware of [chapter 12](12_middleware.md). But:

| | Middleware | A dependency in `include_router` |
|---|---|---|
| where it works | on all addresses, including `/docs`, `/health`: you have to filter them out | only on `/notes` |
| access to Redis | no `RedisDep`; the client has to be obtained some other way | `redis: RedisDep`, as everywhere |
| synchronous `redis-py` | middleware is `async def`; a synchronous call would **block** the whole server, you need `redis.asyncio` | FastAPI runs a `def` dependency in a thread pool |
| visible in `/docs` | no | yes: `responses={429: ...}` |
| order relative to the others | before the route search, even for a `404` | after the route search, before the other dependencies |

The book's news aggregator does the rate limit precisely with **middleware**, because all the code there is asynchronous (`redis.asyncio`) and the limit stands on `POST /api/scrape*`, the expensive news collection. Compare: [Rate limit in the news aggregator](../tutorials/04_middleware_redis/rate_limit.md#middleware). Both solutions are right, each for its own code.

## Result { #result }

```bash
docker run -d --rm --name notes-redis -p 6379:6379 redis:7-alpine
REDIS_URL=redis://localhost:6379/0 RATE_LIMIT=3 fastapi dev
```

The limit is 3 for now, so as not to print too much. (Below, Redis is on port 6392 and the server on 8446.)

```text
$ for i in 1 2 3 4; do curl -s -o /dev/null -X POST http://127.0.0.1:8446/notes -H "Content-Type: application/json" -d "{\"title\": \"№$i\"}" -w "%{http_code}  Limit=%header{x-ratelimit-limit}  Remaining=%header{x-ratelimit-remaining}  Retry-After=%header{retry-after}\n"; done
201  Limit=3  Remaining=2  Retry-After=
201  Limit=3  Remaining=1  Retry-After=
201  Limit=3  Remaining=0  Retry-After=
429  Limit=3  Remaining=0  Retry-After=60
$ curl -i -X PATCH http://127.0.0.1:8446/notes/1 -H "Content-Type: application/json" -d '{"done": true}'
HTTP/1.1 429 Too Many Requests
retry-after: 60
x-ratelimit-limit: 3
x-ratelimit-remaining: 0
content-length: 104
content-type: application/json
x-process-time: 3.3ms
x-request-id: d35873c3
vary: Origin

{"detail":"Забагато змін: не більше 3 за 60 с. Спробуй через 60 с."}
$ curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8446/notes
200
$ redis-cli GET rate:write:127.0.0.1
5
$ redis-cli TTL rate:write:127.0.0.1
60
```

The response body says: “Too many changes: no more than 3 in 60 s. Try again in 60 s.” `PATCH` is a change too, and it also gets `429`. `GET` goes through. The counter is 5: blocked attempts are counted too. `X-Request-ID` and `X-Process-Time` are present in the `429` response as well: the middleware wraps it too.

The server console:

```text
──► POST /notes   тіло: {"title": "№1"}
  middleware add_request_id: ДО — номер запиту e9217e66
  middleware add_process_time: ДО — запускаємо секундомір
    Redis  INCR rate:write:127.0.0.1 → 1   TTL 60 с   (ліміт 3)
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='№1', done=False, content=''))
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('№1', 0, '')
    SQL  COMMIT
    ...
    Redis  INCR notes:version → 1   (старі списки більше не читаються)
◄── 201 POST /notes · 32.1 мс

──► POST /notes   тіло: {"title": "№4"}
  middleware add_request_id: ДО — номер запиту 0d9bc973
  middleware add_process_time: ДО — запускаємо секундомір
    Redis  INCR rate:write:127.0.0.1 → 4   TTL 60 с   (ліміт 3)
    залежність limit_writes: ліміт для 127.0.0.1 вичерпано → 429
  middleware add_process_time: ПІСЛЯ — 1.2 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 429 POST /notes · 1.5 мс

──► PATCH /notes/1   тіло: {"done": true}
    ...
    Redis  INCR rate:write:127.0.0.1 → 5   TTL 60 с   (ліміт 3)
    залежність limit_writes: ліміт для 127.0.0.1 вичерпано → 429
◄── 429 PATCH /notes/1 · 3.8 мс
```

Notice the order: `Redis INCR` comes **before** `get_session`. The router's dependency runs first, and on a `429` the database session is not even opened, there is no `SQL`. A blocked request costs the server one transaction in Redis and 1.5 ms.

A new window, with `RATE_WINDOW=5`:

```text
$ RATE_LIMIT=3 RATE_WINDOW=5 fastapi dev --port 8447
POST 1 → 201  Retry-After=
POST 2 → 201  Retry-After=
POST 3 → 201  Retry-After=
POST 4 → 429  Retry-After=5
$ sleep 6
POST 5 → 201  Remaining=2
```

The key lived for 5 seconds and disappeared: counting started from zero.

??? question "Think: on `PATCH /notes/99` (there is no such note), will the server answer `404` or `429` if the limit is already used up? And if it is not, will this attempt be counted?"
    If the limit is used up, `429`: the router's dependency runs before `get_note_or_404`, so things never get as far as looking for the note. If there is still some limit left, the attempt is counted (the `INCR` has already happened), and then `get_note_or_404` answers `404`. The limit counts **attempts to change**, not successful changes.

### The weak spot of a fixed window { #fixed-window-edge }

A fixed window counts requests “since the beginning of the window”, not “in the last 60 seconds”. At the end of the old window a client can use what is left of the limit, and right after it ends, the whole new limit. A check of this step's `RateLimiter` with a limit of 3 in 2 seconds: we waited for the end of the window and sent a request every 50 ms for half a second. The output says “5 requests got through in 0.5 s with a limit of 3 in 2 s”:

```text
за 0.5 с пройшло 5 запитів при ліміті 3 за 2 с
```

At the border between windows it is almost a **double** limit. For notes this is not a problem: the goal is to stop an endless loop, not to count every request precisely. Where more precision is needed, there are the sliding log, the sliding counter and the token bucket: [Rate limiting: algorithms](../06_middleware_cache_jobs/rate_limiting.md#algorithms), [the fixed window at the border in the news aggregator](../tutorials/04_middleware_redis/rate_limit.md#fixed-window).

## The rule { #rule }

- The limit is counted on the server, in a place shared by all processes: Redis.
- `INCR` + `EXPIRE … NX` + `TTL` go as one transaction: a key without a TTL would block a client forever.
- The answer is `429` with `Retry-After`; preferably also `X-RateLimit-Limit` and `X-RateLimit-Remaining`.
- A limit for a group of endpoints is a dependency in `include_router(dependencies=[...])`; the router does not change, and `429` is visible in `/docs`.
- A fixed window is simple, but at the border it lets through up to 2× the limit.

## How Django does it { #django }

Django itself has **no** rate limit: neither middleware nor a decorator. Most often people take **throttling** from Django REST framework:

```python
# settings.py
REST_FRAMEWORK = {
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "5/min", "notes_write": "5/min"},
}

# or for a single view
class NoteViewSet(viewsets.ModelViewSet):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "notes_write"
```

| What | Django + DRF | FastAPI (this step) |
|---|---|---|
| where it lives | `throttle_classes` in a view / `DEFAULT_THROTTLE_CLASSES` | the `limit_writes` dependency in `include_router` |
| level | a view (like a dependency), **not** `MIDDLEWARE` | a router / an endpoint |
| the limit | a string `"5/min"` in the settings | `RATE_LIMIT`, `RATE_WINDOW` from environment variables |
| where the counter is | Django's cache (`CACHES`), the same Redis | Redis directly |
| the response | `429` with `Retry-After` | `429` with `Retry-After`, `X-RateLimit-*` |
| who is the client | the IP (`X-Forwarded-For` + `NUM_PROXIES`) or the user | the IP (`request.client.host`) |

So DRF also decided that a rate limit is a matter for particular views, not for the whole site. Official: [DRF Throttling](https://www.django-rest-framework.org/api-guide/throttling/), [how to set the policy](https://www.django-rest-framework.org/api-guide/throttling/#setting-the-throttling-policy), [ScopedRateThrottle](https://www.django-rest-framework.org/api-guide/throttling/#scopedratethrottle).

## Compare with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/mw_03_redis_cache/notes_app examples/notes_api/mw_04_rate_limit/notes_app
```

```text
 .../notes_app/main.py                              | 37 ++++++------
 .../mw_04_rate_limit/notes_app/rate_limit.py       | 69 ++++++++++++++++++++++
 2 files changed, 89 insertions(+), 17 deletions(-)
```

| File | Change |
|---|---|
| `rate_limit.py` | **new**: `RateLimiter`, the `limit_writes` dependency |
| `main.py` | `include_router(..., dependencies=[Depends(limit_writes)], responses={429: ...})` |
| `routers/notes.py`, `storage.py`, `cache.py`, `middleware.py` | **no changes** |

## Things to try { #try }

1. Open `/docs`: a `429` response has appeared next to `POST /notes`.
2. Remove `nx=True` in `expire`, set `RATE_WINDOW=5` and send a `POST` every 2 seconds. Will a new window ever come?
3. Replace the transaction with “`incr`, and then `if count == 1: expire`”, and create a key without a TTL in Redis: `redis-cli SET rate:write:127.0.0.1 99`. What does the server answer, and when will it end?
4. Add a limit for `GET` too, but a softer one: 60 a minute (a separate key `rate:read:...`).
5. Run `pytest -q`: the test `test_window_key_always_has_ttl` checks that the key always has a TTL.

## Check yourself { #questions }

??? question "What does `NX` in `EXPIRE key 60 NX` mean, and what happens without it?"
    “Set a TTL only if there is none yet”. Without `NX` every request would extend the window by 60 seconds, and a client that keeps knocking without a pause would never get a new window.

??? question "Why are `INCR` and `EXPIRE` in one transaction?"
    So that no key without a TTL can appear between them: a crash of the process or a broken connection between two separate commands would leave an eternal counter and an eternal block.

??? question "Why is there no `залежність get_session: відкрили сесію` (“opened the session”) line in the console on a `429`?"
    The `limit_writes` dependency is connected at the router level and runs first. It raises `HTTPException(429)`, and the other dependencies (the session, the search for the note) are no longer called.

??? question "Why is the rate limit a dependency here, and middleware in the news aggregator?"
    Here only the `/notes` endpoints need the limit, the Redis client is synchronous (in a `def` dependency it does not block the server), and `429` is visible in `/docs`. In the news aggregator all the code is asynchronous (`redis.asyncio`), and middleware with a filter on `POST /api/scrape*` is the natural place.

??? question "The limit is 5 in 60 s. How many changes can a client make in 2 seconds if they fall on the border of two windows?"
    Up to 10: 5 at the end of the old window and 5 at the beginning of the new one. This is the weak spot of a fixed window; sliding algorithms count “in the last 60 seconds” and do not let this through.

## What's next { #next }

**Growth point.** The notes now have everything a small real API needs: a database with migrations, a log and request numbers, a cache, and protection from clients that try too hard. One big hole is left: the API does not know **who** is making the request. Anyone can read, change and delete any note. Taras wants only himself to see his notes: that is [chapter 15](15_auth.md), with passwords, login and tokens.

Documentation: [`INCR`](https://redis.io/docs/latest/commands/incr/) (the rate limiter pattern is there too), [`EXPIRE`](https://redis.io/docs/latest/commands/expire/), [Redis transactions](https://redis.io/docs/latest/develop/interact/transactions/), [`429` on MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/429), [router dependencies](https://fastapi.tiangolo.com/tutorial/bigger-applications/#include-an-apirouter-with-a-custom-prefix-tags-responses-and-dependencies).
