---
title: "FastAPI Rate Limiting Middleware with Redis INCR, EXPIRE"
description: "Rate limiting in a FastAPI middleware: a counter in Redis, INCR and EXPIRE in one transaction, 429 with Retry-After, X-RateLimit and Redis failures."
---

# FastAPI Rate Limiting Middleware with Redis INCR, EXPIRE

**In short.** For a limit of 5 requests a minute from one address a counter in Redis is enough: `INCR` and `EXPIRE … NX` in one transaction, so that the key never stays without a lifetime. Past the limit the middleware itself answers `429` with a `Retry-After` header, and the request does not reach the endpoint or the database.

> Step 4 · section 3 of 4. Code: [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py).
> Theory: [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md).

> **What you will take away from this section.** You will limit how often the most expensive request of the aggregator can come: no more than 5 collections per minute from one address. You will understand how a counter with a TTL in Redis works, why `INCR` and `EXPIRE` have to go **in one transaction** and what happens if they do not. You will learn to answer `429 Too Many Requests` with `Retry-After` right from a middleware, without reaching the endpoint. And you will see in a run the weak spot of a fixed window: on the border of two windows it lets through almost twice the limit.

## Story: a script that keeps calling the collection { #task }

One of the users wrote a small script: "call `POST /api/scrape` every second, so as to always have the freshest news." The script runs all night.

`POST /api/scrape` is the most expensive request of the aggregator: a live collection downloads seven pages of rbc.ua. A script that calls it in a loop will load our server and make us flood somebody else's site with requests.

In one night that is tens of thousands of collections and hundreds of thousands of downloaded pages. Our server is busy with nothing else, and rbc.ua sees a stream of requests from our address. The other site may simply block us, and then the collection stops working for everyone.

We have to limit the frequency: **no more than 5 `POST /api/scrape*` per 60 seconds from one address**. Above the limit, a refusal with the status `429 Too Many Requests` and a hint of how long to wait.

Such a restriction is called a **rate limit**, a limit on frequency. `429 Too Many Requests` is the standard HTTP code exactly for this case: "too many requests, slow down".

??? question "Think: the server has received a request. What does it need to know to decide whether to let it through or refuse it?"
    Three things:

    1. **Who** sends the request, otherwise you cannot count "from one address".
    2. **How many** requests this client has already made.
    3. **Over what time**: "5 requests" without a time means nothing, since 5 per minute and 5 per year are different things.

    So we need a counter for every client that resets itself after some time. This is exactly what Redis can do.

## Idea: a guard with a notebook { #idea }

Picture a guard at the entrance to a reading room. The rule: no more than 5 visits per minute for one person.

The guard keeps a notebook. When a person comes for the **first time**, the guard opens a page for them, writes the time "until 10:01" on it and writes "1". Every next visit is one more mark: "2", "3"… If there are already 5 marks and the time has not passed yet: "Please wait another 40 seconds." When the time on the page passes, the guard tears it out. The next visit is a new page, starting with "1" again.

Notice two details:

- the time "until 10:01" is set **once**, on the first visit. Later visits do not extend it;
- "another 40 seconds" is not a guess but the time left until the end of the page.

Now the same thing in Redis. For every pair "action + client address" there is a key in Redis, for example `rate:scrape:127.0.0.1`:

- every request does `INCR`: Redis increases the number by 1 and returns the new value (if the key was missing, it creates it from `0` and returns `1`);
- on the first `INCR` of a window we set a TTL of 60 s: in a minute the key disappears, and the counter starts from zero;
- a value above the limit means `429`.

Limits for different actions are different keys: `rate:scrape:…` will not interfere with, say, `rate:create:…`.

| In the reading room | In Redis |
|---|---|
| a notebook page for a person | the key `rate:scrape:<address>` |
| the mark "one more visit" | `INCR` |
| "until 10:01" on the page | the TTL of the key |
| tearing out the page when the time has passed | Redis deletes the key itself after the TTL |
| "wait another 40 seconds" | the header `Retry-After: 40` |

These 60 seconds during which the counter lives are called the **window**. Our algorithm is a **fixed window**: the window starts with the first request and does not move. We will look at its limit [at the end](#fixed-window).

??? question "Think: “set a TTL on the first `INCR`” is two separate actions: increase the counter and set the time. What happens if the process crashes exactly between them?"
    The key already exists with the value `1`, but it has no time to live. The next `INCR` calls give `2`, `3`, `4`… and nobody will set a TTL any more, because that was done only "on the first one". The key will never disappear, and after five requests the client is blocked forever.

    This is not theory: below you will see such a breakage on a real Redis. That is why the two actions have to be **one transaction**.

## Change 1: `RateLimiter`, one transaction { #limiter }

A **transaction in Redis** is a group of commands that Redis runs one after another without letting other commands in between. It is written as `MULTI` (start the group) … commands … `EXEC` (run everything). In the redis-py client it is `pipeline(transaction=True)`.

```python title="news_hub/middleware.py (fragment)"
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "5"))
RATE_LIMIT_WINDOW = int(os.getenv("RATE_LIMIT_WINDOW", "60"))      # seconds


class RateLimiter:
    """Fixed window: a counter per key that lives for RATE_LIMIT_WINDOW seconds."""

    def __init__(self, redis: Redis, limit: int = RATE_LIMIT_REQUESTS, window: int = RATE_LIMIT_WINDOW) -> None:
        self._redis, self.limit, self.window = redis, limit, window

    async def hit(self, client: str, action: str) -> tuple[bool, int, int]:
        """+1 to the counter; returns (allowed?, how many requests in the window, seconds until a new window)."""
        key = f"rate:{action}:{client}"
        async with self._redis.pipeline(transaction=True) as pipe:      # MULTI … EXEC: together or not at all
            pipe.incr(key)
            pipe.expire(key, self.window, nx=True)                        # TTL only for a new key
            pipe.ttl(key)
            count, _, ttl = await pipe.execute()
        return count <= self.limit, count, max(ttl, 0)
```

Line by line:

1. `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW`: the limit and the length of the window from environment variables; by default 5 requests per 60 seconds.
2. `key = f"rate:{action}:{client}"` is the key of the counter, for example `rate:scrape:127.0.0.1`.
3. `pipeline(transaction=True)` starts a group of commands. Inside `async with` the commands are only **collected**, not sent yet.
4. `incr`, `expire(..., nx=True)`, `ttl` are the three commands of the group.
5. `await pipe.execute()` sends the whole group at once and gets three results.
6. `return`: allowed (`count <= limit`), how many requests are in the window, how many seconds until a new window.

Typical starter code (for example, a message limit in a Telegram bot) does this with two separate commands:

```diff title="rate limit: дві команди → одна транзакція"
-count = await self._redis.incr(key)
-if count == 1:
-    await self._redis.expire(key, config.RATE_LIMIT_WINDOW)
-is_allowed = count <= config.RATE_LIMIT_REQUESTS
+async with self._redis.pipeline(transaction=True) as pipe:      # MULTI … EXEC: разом або ніяк
+    pipe.incr(key)
+    pipe.expire(key, self.window, nx=True)                        # TTL лише новому ключу
+    pipe.ttl(key)
+    count, _, ttl = await pipe.execute()
+return count <= self.limit, count, max(ttl, 0)
```

(The diff title means "two commands → one transaction", the comments mean "together or not at all" and "TTL only for a new key".)

| Code | What it means |
|---|---|
| `pipeline(transaction=True)` | the commands are collected and sent together in `MULTI … EXEC`: Redis runs them one after another, no other command can wedge in |
| `expire(key, window, nx=True)` | `EXPIRE … NX`: set a TTL **only if there is none yet**: the first request of the window sets it, later ones do not extend it |
| `ttl(key)` | how many seconds are left until the end of the window, which becomes `Retry-After` |
| `count, _, ttl = await pipe.execute()` | the results of the three commands in the same order |

??? question "Think: the old version set the TTL only when `count == 1`. The new one sets it **on every** request, but with `NX`. Why is that more reliable?"
    The old version had a single chance to set the TTL, on the first request. If it missed it, there would be no other chance.

    The new one tries on every request. `NX` guarantees that an existing TTL does not change: the window is not extended. But if a key is suddenly left without a TTL, the very next request sets one. The counter "heals" itself.

### Why two commands are bad { #two-commands }

If `INCR` and `EXPIRE` are two separate requests and the process crashes between them (a restart, a broken connection), the key stays **without a TTL**. The next `INCR` calls give 2, 3, 4… The condition `count == 1` never fires again, the key never disappears. The client is blocked forever.

Let's check on a real Redis. We imitate the "crash" simply by not calling `EXPIRE` after the first `INCR`:

```python
import asyncio

from redis.asyncio import Redis

from news_hub.middleware import RateLimiter


async def old_vs_new() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    await redis.delete("rate:old", "rate:scrape:crashed")

    await redis.incr("rate:old")                   # INCR… and the process "crashed" before EXPIRE
    for _ in range(3):
        count = await redis.incr("rate:old")
        if count == 1:                             # never runs
            await redis.expire("rate:old", 60)
    print("окремо:     count =", await redis.get("rate:old"), "| TTL =", await redis.ttl("rate:old"))

    await redis.set("rate:scrape:crashed", 99)     # the same "leftover" without a TTL
    allowed, count, ttl = await RateLimiter(redis).hit("crashed", "scrape")
    print("транзакція: count =", count, "| дозволено:", allowed, "| TTL =", ttl)
    await redis.aclose()


asyncio.run(old_vs_new())
```

??? question "Think: what TTL will the key `rate:old` have? And `rate:scrape:crashed` after one call of `RateLimiter.hit`?"
    In the output `окремо` means "separately", `транзакція` "transaction", `дозволено` "allowed":

    ```text
    окремо:     count = 4 | TTL = -1
    транзакція: count = 100 | дозволено: False | TTL = 60
    ```

    `rate:old` has `TTL = -1`, and `rate:scrape:crashed` got a TTL of 60 seconds after one `hit`.

`TTL = -1` means "a key without a time to live": blocked forever. `EXPIRE … NX` sets a TTL **if there is none**, in the same transaction as `INCR`, so even a "leftover" after a failure disappears by itself in a minute. The test `test_rate_limit_key_without_ttl_heals` checks this; with the old logic it fails.

## Change 2: the `rate_limit` middleware { #middleware }

!!! tip "Interactive diagram"
    [Rate limit in middleware: 200, 429 and Retry-After](../../interactive/rate_limit_flow.html){ target=_blank }

The counter is ready. Now we have to decide **where** to call it. We want to refuse before the expensive work, the collection, even starts. So the decision is taken by a middleware: it sees the request before the endpoint does and can answer itself, without calling `call_next` at all.

```python title="news_hub/middleware.py (fragment)"
async def rate_limit(request: Request, call_next: CallNext) -> Response:
    """A limit on "expensive" actions. Redis unavailable — the limit cannot be counted; the policy is fail-open: the request
    goes through without a limit (without the X-RateLimit-* headers), a warning in the log. For a news API availability
    matters more than the counter; a Redis that is down is visible in the log and monitoring, not as a 500 for readers.
    """
    if request.method != "POST" or not request.url.path.startswith("/api/scrape"):
        return await call_next(request)
    limiter = RateLimiter(get_redis(request))
    client = request.client.host if request.client else "unknown"
    try:
        allowed, count, ttl = await limiter.hit(client, "scrape")
    except RedisError as error:
        # fail-open: see the docstring
        logger.warning("rate limit scrape: Redis недоступний (%s) — запит пропущено без ліміту", error)
        return await call_next(request)
    headers = {"X-RateLimit-Limit": str(limiter.limit),
               "X-RateLimit-Remaining": str(max(limiter.limit - count, 0))}
    if not allowed:
        logger.warning("rate limit: %s count=%s", client, count)
        return JSONResponse(status_code=429, headers={**headers, "Retry-After": str(ttl)},
                            content={"detail": f"забагато запитів: {limiter.limit} за {limiter.window} с; "
                                               f"спробуй через {ttl} с"})
    response = await call_next(request)
    response.headers.update(headers)
    return response
```

(The `429` message says "too many requests: … per … s; try again in … s"; the warning says "Redis is unavailable, the request is let through without a limit".)

Line by line:

1. Not a `POST`, or the path is not `/api/scrape…`: pass it on without any limit.
2. `request.client.host` is the address of whoever connected. This is the "who" from our task.
3. `limiter.hit(client, "scrape")` adds `+1` to the counter. If Redis is unavailable (`RedisError`), the request goes on without a limit and a warning goes into the log ([Redis unavailable](#redis-down)).
4. `headers` are two informational headers that **every** response to a collection gets.
5. Not allowed: a log entry and a `429` with `Retry-After`. `call_next` is not called: neither the endpoint nor the database works.
6. Allowed: further along the chain, and the headers are added to the ready response.

Step by step, the sixth `POST /api/scrape` in a window (the limit is 5):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1 ["1. do we limit this request"]
        direction LR
        a1{"POST and path<br>/api/scrape*?"} -- no --> a2["call_next<br>no limit"]
    end
    subgraph R2 ["2. MULTI … EXEC"]
        direction LR
        b1["INCR rate:scrape:127.0.0.1<br>→ 6"] --> b2["EXPIRE 60 NX<br>TTL already set — unchanged"] --> b3["TTL → 60"]
    end
    subgraph R3 ["3. decision"]
        direction LR
        c1{"6 <= 5?"}
    end
    subgraph R4 ["4a. no: answers itself"]
        direction LR
        d1["429, Retry-After: 60<br>X-RateLimit-Remaining: 0"] --> d2["endpoint and database<br>do not run"]
    end
    subgraph R5 ["4b. yes: further along the chain"]
        direction LR
        e1["call_next"] --> e2["+ X-RateLimit-Limit,<br>X-RateLimit-Remaining"]
    end
    R1 -- yes --> R2 --> R3
    R3 -- no --> R4
    R3 -- yes --> R5

    class a2,b1,b2,b3,e1 step
    class a1,c1 decision
    class d1 error
    class d2 warning
    class e2 success
```

- **The path with `startswith("/api/scrape")`**: the limit covers both `POST /api/scrape` and `POST /api/scrape/jobs`, with **one** counter (the action `"scrape"`): a background collection is the same collection.
- **The limit counts a request before the body is checked.** Middleware runs earlier than FastAPI parses the JSON, so an invalid request (`422`) also spends the limit. This is intended: otherwise the server could be flooded with wrong requests without any restriction.
- **`GET` is not limited**: reading is cheap, the [cache](cache.md) takes care of it.

??? question "Think: a client sends `POST /api/scrape` with a wrong body `{"source": "nope"}`. They get `422`. Will their limit go down?"
    Yes. Checked on the server of the step with Redis 7, the counter reset, two invalid requests in a row (`залишилось` means "remaining"):

    ```text
    422 залишилось: 4
    422 залишилось: 3
    ```

    The middleware counted the request before FastAPI parsed the body. For protection this is right: invalid requests load the server too.

## The result: `429`, `Retry-After`, `X-RateLimit-*` { #result }

The server of the step with Redis 7, the counter for this address is reset. Seven collections in a row, then a `GET` and a background collection:

```python
for attempt in range(1, 8):
    response = api.post("/api/scrape", json={"source": "snapshot"})
    print(attempt, response.status_code, "ліміт:", response.headers.get("X-RateLimit-Limit"),
          "залишилось:", response.headers.get("X-RateLimit-Remaining"),
          "| Retry-After:", response.headers.get("Retry-After"))
print(response.json())
print("GET не обмежується:", api.get("/api/news/count").status_code)
print("jobs теж під лімітом:", api.post("/api/scrape/jobs", json={"source": "snapshot"}).status_code)
```

??? question "Think: on which request will `429` appear for the first time? And what will `POST /api/scrape/jobs` get after that?"
    In the output `ліміт` means "limit", `залишилось` "remaining", `GET не обмежується` "GET is not limited", `jobs теж під лімітом` "jobs are under the limit too":

    ```text
    1 200 ліміт: 5 залишилось: 4 | Retry-After: None
    2 200 ліміт: 5 залишилось: 3 | Retry-After: None
    3 200 ліміт: 5 залишилось: 2 | Retry-After: None
    4 200 ліміт: 5 залишилось: 1 | Retry-After: None
    5 200 ліміт: 5 залишилось: 0 | Retry-After: None
    6 429 ліміт: 5 залишилось: 0 | Retry-After: 60
    7 429 ліміт: 5 залишилось: 0 | Retry-After: 60
    {'detail': 'забагато запитів: 5 за 60 с; спробуй через 60 с'}
    GET не обмежується: 200
    jobs теж під лімітом: 429
    ```

    On the sixth. `POST /api/scrape/jobs` gets `429` too: it shares the counter `rate:scrape:…` with the ordinary collection.

In the server log there is a warning for every refusal:

```text
21:09:41 WARNING news_hub: rate limit: 127.0.0.1 count=8
21:09:41 INFO news_hub: 8580d3bf POST /api/scrape/jobs → 429 1.3 ms
```

- `Retry-After: 60`, because all seven requests went through within a fraction of a second of the first one; the further from the start of the window, the smaller the number.
- `count=8`: rejected requests are counted too, but the window is **not extended** by this: `EXPIRE … NX` does not touch an existing TTL.
- In a minute the key disappears, and the first request of the new window gets `залишилось: 4` again.

That `Retry-After` really goes down you can see if you wait. Five collections in a row, a pause of 3 seconds, the sixth collection:

```text
429 Retry-After: 57
```

The window started with the first request, and after 3 seconds 57 were left until its end.

Both results above were checked again on 2026-12-10 on Redis 7 and FastAPI 0.166: the responses to the client matched line by line. In the server log only the time and `X-Request-ID` differed.

| Header | Value | For whom |
|---|---|---|
| `Retry-After` | seconds until a new window (only in a `429`) | a standard HTTP header: clients and retry libraries know how long to wait |
| `X-RateLimit-Limit` | the limit per window | the client sees the rules |
| `X-RateLimit-Remaining` | how many more are allowed in this window | the client can slow down before a `429` |

`Retry-After` is described in the HTTP standard. `X-RateLimit-*` is a convention that many APIs follow: the `X-` prefix marks non-standard headers.

## Fixed window: the edge { #fixed-window }

This algorithm is a **fixed window**: the counter lives as long as the key does and is reset together with it. In the starter code it was called a "Sliding Window Counter", which is wrong: there is no sliding window here.

??? question "Think: the limit is 3 requests per 2 seconds. Can a client make more than three successful requests in half a second?"
    Yes, if that half second falls on the border of two windows. At the end of the old window there is still room in the counter, and right after its end a new window with the full limit begins. Let's check how many exactly.

The difference shows on the border of two windows: what is left of the old window plus a whole new one. The limit is 3 per 2 seconds, the first request opened the window, we wait for its end and send a request every 50 ms for half a second:

```python
import time


async def window_edge() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    await redis.delete("rate:edge:demo")
    limiter = RateLimiter(redis, limit=3, window=2)
    await limiter.hit("demo", "edge")                                  # the 1st request opened the window
    while await redis.pttl("rate:edge:demo") > 150:                    # wait for the end of the window
        await asyncio.sleep(0.05)
    start, allowed = time.perf_counter(), 0
    while time.perf_counter() - start < 0.5:                           # half a second — a request every 50 ms
        allowed += (await limiter.hit("demo", "edge"))[0]
        await asyncio.sleep(0.05)
    print(f"за 0.5 с пройшло {allowed} запитів при ліміті 3 за 2 с")
    await redis.aclose()


asyncio.run(window_edge())
```

`pttl` is the same as `ttl`, but in milliseconds. The loop waits until less than 150 ms are left until the end of the window. The output line means "in 0.5 s, 5 requests went through with a limit of 3 per 2 s":

```text
за 0.5 с пройшло 5 запитів при ліміті 3 за 2 с
```

(Three runs in a row gave the same result.) Two requests filled up the old window, three opened the new one. On the border a fixed window lets through almost twice the limit.

A repeated run on 2026-12-10, three times in a row, gave the same line all three times.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1 ["window 1: 0 – 2 s"]
        direction LR
        w1a["0.00 s: first request<br>count 1"] --> w1b["last ~150 ms: two more<br>count 2, 3 — yes"]
    end
    subgraph W2 ["window 2: from ~2.0 s"]
        direction LR
        w2a["the key is gone<br>count from zero"] --> w2b["next three<br>count 1, 2, 3 — yes"] --> w2c["the rest<br>count 4+ — no"]
    end
    subgraph RES ["result"]
        direction LR
        r1["in ~0.5 s on the border<br>5 went through with a limit of 3"]
    end
    W1 --> W2 --> RES

    class w1a,w2a step
    class w1b,w2b warning
    class w2c error
    class r1 decision
```

A **sliding window** is another algorithm. It remembers the time of every request and each time counts only those made in the last N seconds. It has no window border: the window "moves" together with time.

| | Fixed window (here) | Sliding window |
|---|---|---|
| how it counts | an `INCR` counter on a key with a TTL | the time of every request in a sorted set; counts those of the last N seconds |
| memory | one number per client | one entry per request in the window |
| on the border of windows | up to 2× the limit | no more than the limit in any N seconds |
| when to take it | protection from spam, as here | where the limit is part of a contract (a paid API) |

A **sorted set** is a Redis data type: a set of values, each with a numeric "score", ordered by it. For a sliding window the score is the time of the request.

For protection from spam collections a fixed window is enough: simplicity matters more. A sliding window is a task in the [checkpoint](checkpoint.md#try-yourself).

## Redis unavailable: fail-open { #redis-down }

The counter lives in Redis. When Redis does not answer, the request cannot be counted, and the middleware has to choose one of two:

| Policy | What the client sees | What we pay |
|---|---|---|
| **fail-open**: let through without a limit | the collection works | while Redis is down, the collection can be called without limits |
| **fail-closed**: refuse | `503` on every collection | a failure of a helper service switches off the main function |

For the news aggregator **fail-open** was chosen: the limit protects against abuse, it is not a condition for the API to work. The decision is written down explicitly, in the docstring of `rate_limit` and in `except RedisError`, and every request let through leaves a `WARNING` in the log. For the admin login in [step 8](../08_security/admin_jwt.md) the policy is different: without a counter the password could be guessed by brute force.

The server of the step with `REDIS_URL` pointing to a port where nothing is listening, seven collections in a row with a limit of 5:

```python
responses = [api.post("/api/scrape", json={"source": "snapshot"}) for _ in range(7)]
print([r.status_code for r in responses])
print("X-RateLimit-Remaining" in responses[-1].headers)
```

??? question "Think: what will the client print?"
    ```text
    [200, 200, 200, 200, 200, 200, 200]
    False
    ```

    All seven went through: the limit was not counted, so there are no `X-RateLimit-*` headers either. In the server log there are seven lines:

    ```text
    WARNING news_hub: rate limit scrape: Redis недоступний (Error 111 connecting to 127.0.0.1:6399. Connection refused.) — запит пропущено без ліміту
    ```

The test is `test_redis_down_rate_limit_fails_open` in [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py).

## Behind a proxy { #proxy }

??? question "Think: nginx was put in front of the aggregator, and all requests come from it. Whose address does `request.client.host` see now?"
    The address of nginx, the same for all clients. All users will share one counter. Five collections of one user, and everybody gets a `429`.

`request.client.host` is the address of whoever opened the TCP connection. When nginx stands in front of the application, it is the address of nginx: all clients will share one counter, and five collections of one user will block everyone. The proxy passes on the real address in the `X-Forwarded-For` header, but you may trust it only from **your own** proxy, otherwise a client puts anything there and gets around the limit. How this is configured is in [step 11](../11_compose_deploy/index.md).

A **proxy** (here nginx) is an intermediary server: it takes a request from a client and passes it to the application on its own behalf. A **TCP connection** is the channel along which the bytes of an HTTP request travel; its address is the address of whoever connected directly.

## Traps { #mistakes }

Each trap is a broken rule of the counter. Try to predict the consequence.

### Case 1: `INCR`, then `EXPIRE` separately { #case-two-commands }

The counter is written with two commands: `count = await redis.incr(key)`, and if `count == 1`, `await redis.expire(key, 60)`. The server was restarted exactly between them.

??? question "Think: what happens to the client whose request was the first in the window?"
    The key stays without a TTL (`TTL = -1`), and the condition `count == 1` never holds again. After the fifth request the client is blocked **forever**, until somebody deletes the key by hand. The run is [above](#two-commands).

    **Rule:** `INCR` and `EXPIRE … NX` in one transaction.

### Case 2: `EXPIRE` without `NX` { #no-nx }

Somebody removed `nx=True`: "let the TTL just be set on every request, that is even simpler."

??? question "Think: a client sends a request every half second, the window is 2 seconds. When will their counter be reset?"
    Never. Every request sets the TTL to the full 2 seconds again, so the key never manages to disappear. Checked on Redis 7: the same transaction with `nx=True` and with `nx=False`, a window of 2 s, a request every 0.5 s for 5 s:

    ```python
    import asyncio

    from redis.asyncio import Redis


    async def hit(redis: Redis, key: str, nx: bool) -> int:
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(key)
            pipe.expire(key, 2, nx=nx)          # nx=False — the TTL is renewed on every request
            count, _ = await pipe.execute()
        return count


    async def nx_demo() -> None:
        redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
        for nx in (True, False):
            key = f"rate:nx:{nx}"
            await redis.delete(key)
            counts = []
            for _ in range(10):                   # a request every 0.5 s for 5 s, window 2 s
                counts.append(await hit(redis, key, nx))
                await asyncio.sleep(0.5)
            print(f"nx={nx}:", counts)
        await redis.aclose()


    asyncio.run(nx_demo())
    ```

    ```text
    nx=True: [1, 2, 3, 4, 1, 2, 3, 4, 1, 2]
    nx=False: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
    ```

    With `NX` the counter is reset every 2 seconds. Without `NX` it only grows: the window is extended every time, and a client who once went over the limit will not get out of the block until they make a pause longer than the window. (The exact place where `nx=True` returns to `1` depends on how the requests fall relative to the end of the window, and it differed a little between three runs. The `nx=False` line was the same all three times.)

    **Rule:** only the first request of a window sets the TTL, `EXPIRE … NX`.

### Case 3: a limit by the proxy's address { #case-proxy }

The aggregator moved behind nginx, and the limit code stayed the same.

??? question "Think: what will users see after the very first active user?"
    A `429` for everyone: `request.client.host` is now the address of nginx, and all of them share one counter ([Behind a proxy](#proxy)). And if you "fix" this by simply trusting `X-Forwarded-For` from anyone, a client puts a random address there and gets around the limit.

    **Rule:** take the real address from `X-Forwarded-For` only from your own proxy.

### Case 4: a limit in the endpoint, after the body check { #case-endpoint }

Somebody moved the limit check into the `scrape` endpoint itself, as its first line.

??? question "Think: what happens now with invalid requests?"
    The endpoint is called only after FastAPI has checked the body. An invalid request gets `422` and does **not** get into the counter. A script with a mistake in the body can flood the server without any restriction. And you would have to copy the limit into every limited endpoint.

    **Rule:** the limit goes into middleware, before the endpoint and before the body is parsed.

### Case 5: a limit with no decision about a Redis failure { #case-redis-down }

`limiter.hit` is called without `try`: Redis is unavailable, and every `POST /api/scrape` answers `500`. The limit that was meant to protect the collection switches it off itself, and nobody chose a policy.

**Rule:** decide explicitly what the limit does without Redis: fail-open with a `WARNING` or fail-closed with a `503` ([Redis unavailable](#redis-down)).

### All the traps together { #mistakes-summary }

| Mistake | Consequence | The right way |
|---|---|---|
| `INCR`, then `EXPIRE` as a separate command | a key without a TTL, the client is blocked forever | one transaction `INCR` + `EXPIRE … NX` |
| `EXPIRE` without `NX` | the window is extended with every request | `EXPIRE … NX` |
| a limit by `request.client.host` behind a proxy | all clients share one counter | `X-Forwarded-For` only from your own proxy |
| a limit in the endpoint | invalid requests (`422`) are not counted | middleware |
| `limiter.hit` without `except RedisError` | Redis is down → `500` on every limited request | an explicit policy: fail-open + `WARNING` (login is fail-closed, `503`) |
| calling a fixed window sliding | people expect "no more than the limit in any N seconds", but on the border it can be 2× | know the edge of your algorithm |

## Summary and rule { #rule }

1. A **rate limit** is a counter in Redis per pair "action + address" with the TTL of the window. Above the limit, `429`.
2. **`INCR` and `EXPIRE … NX` are one transaction** (`MULTI … EXEC`): the key is never left without a TTL, and the window is not extended.
3. **The middleware answers itself** without calling `call_next`: the endpoint and the database do not work, invalid requests are counted too.
4. **`Retry-After`** is how many seconds are left until a new window; `X-RateLimit-*` are the rules and what is left.
5. **A fixed window** lets through up to 2× the limit on the border. For protection from spam that is enough.
6. **Redis unavailable means fail-open:** the collection runs without a limit, a `WARNING` goes into the log. The policy is chosen explicitly.

!!! tip "Rule"
    A limit counter is `INCR` and `EXPIRE … NX` **in one transaction**, so that a key is never left without a TTL. Above the limit, `429` with `Retry-After`, and the middleware answers itself without reaching the endpoint. Know the edge of your algorithm: a fixed window lets through up to 2× the limit at the joint.

## Check yourself { #questions }

1. A client made 5 collections at 10:00:00, and the sixth at 10:00:45. What `Retry-After` will they get?
2. Why do rejected requests (`429`) not extend the window, although their `count` grows?
3. Are `POST /api/scrape` and `POST /api/scrape/jobs` two limits of 5 or one shared limit?
4. Why does `RateLimiter.hit` return `max(ttl, 0)` and not just `ttl`?
5. In what way is a fixed window worse than a sliding one, and why was it chosen here?

??? success "Answers"

    1. About `15`: the window started with the first request at 10:00:00 and lasts 60 seconds.
    2. Because `EXPIRE … NX` sets a TTL only for a key that has none yet. An existing TTL does not change.
    3. One shared limit: both paths start with `/api/scrape`, and the middleware counts them under the action `"scrape"`: a background collection is the same collection.
    4. `TTL` can return a negative number (`-1` is a key without a TTL, `-2` is no key). `Retry-After` has to be a non-negative number of seconds.
    5. On the border of two windows it lets through up to 2× the limit. But it is simple and takes one number per client, and protection from spam collections does not need the precision of a sliding window.

## What next { #next }

Now the collection cannot be called without limits. But every allowed collection still keeps the client waiting while seven pages are downloaded one after another. The next section is about how to answer at once and collect after the response.

**Next:** [FastAPI Long Running Task: Background Status with 202](background_jobs.md).

Four rate limit algorithms on the same traffic, and where to put the limit, in nginx or in the application, are in [Part VI: rate limiting](../../06_middleware_cache_jobs/rate_limiting.md).

**Official documentation:** [Redis: INCR](https://redis.io/docs/latest/commands/incr/) — counter and rate limit; [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/) — code around every request.
