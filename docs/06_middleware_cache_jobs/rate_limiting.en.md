---
title: "Rate Limiting Algorithms: Token Bucket vs Sliding Window"
description: "Rate limiting algorithms compared on the same traffic: fixed window, sliding log and counter, token bucket, plus Redis, 429 and client IP behind nginx."
---

# Rate Limiting Algorithms: Token Bucket vs Sliding Window

**In short.** For a simple limit of N requests a minute a fixed window in Redis is enough. It lets a double burst through at the edge of two windows, and a sliding window removes that. A token bucket allows a short burst and then keeps the average rate. Past the limit answer `429` with `Retry-After`.

> **What you will take away from this chapter.** You will see how one client can take up the whole server, and how a **rate limit** (a cap on the number of requests per unit of time) protects against that. First plain Python: a counter in a dictionary, and why it breaks as soon as there is more than one process. Then four algorithms on the same traffic (fixed window, sliding log, sliding counter, token bucket), atomicity in Redis and the race, a `429` response with `Retry-After`, who the "client" is behind an nginx proxy, and where to put the limit, in nginx or in the application. At the end: the limits of News Hub. Code: [`examples/cache_jobs/rate_limit_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/rate_limit_demo.py), [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py). Versions: Redis 7.4, redis-py, fakeredis, uvicorn.

## Story: a script that presses "collect" { #story }

News Hub has a "collect news" button: `POST /api/scrape` downloads the pages of someone else's news site, parses them and saves what is new. Every press means dozens of HTTP requests to rbc.ua.

One evening Dmytro sees in the log a thousand `POST /api/scrape` requests in a minute from a single address. Someone has written a script that presses the button in a loop. The News Hub server is busy with nothing but collecting, the feed in Taras's app takes ten seconds to open, and rbc.ua is about to block the server's address for requests that come too often.

??? question "Think: how can you protect yourself without switching the button off for everyone?"
    Count each client's presses and refuse when there are too many within a certain time: "no more than 5 collections per minute from one address". An ordinary user will not notice this limit, while the script gets a refusal on the sixth request.

    Three questions remain: **whom** to count (an address? a user?), **how** to count (over which exact interval?) and **where** to keep the counter. Let's start with the simplest answer.

## Plain Python first { #plain-python }

The simplest limit is a **fixed window**: time is split into one-minute slices (0–59 s, 60–119 s, …), and for every client we count the requests in every slice. A dictionary "(client, window number) → count" ([`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py), section 5):

```python title="plain_python_demo.py (excerpt)"
class PlainLimiter:
    """Fixed window: window number + client → number of requests."""

    def __init__(self, limit: int, window: int) -> None:
        self.limit, self.window = limit, window
        self.counts: dict[tuple[str, int], int] = {}

    def hit(self, client: str, now: float) -> bool:
        key = (client, int(now // self.window))
        self.counts[key] = self.counts.get(key, 0) + 1
        return self.counts[key] <= self.limit
```

The limit is 3 requests per 60 seconds. Olena makes 5 requests, Taras makes 2, then Olena comes back at second 61. And at the end we spread Olena's same 10 requests between two "processes", each with its own `PlainLimiter`.

??? question "Think: how many of Olena's requests get through in one process? And in two? And how many keys will the dictionary have after 10,000 different clients?"
    ```text
    --- 5. rate limit простим Python: 3 запити за 60 с на клієнта
    олена: [True, True, True, False, False]
    тарас: [True, True]
    олена о 61 с: True — нове вікно, лічильник з нуля
    два процеси, у кожного свій словник: з 10 запитів Олени пройшло 6 замість 3
    розмір словника після 10 000 різних клієнтів: 10000 ключів — і він не чиститься
    ```

    The output is in Ukrainian: `олена` and `тарас` are Olena and Taras; "Olena at 61 s: True, a new window, the counter starts from zero"; "two processes, each with its own dictionary: 6 of Olena's 10 requests got through instead of 3"; "dictionary size after 10,000 different clients: 10000 keys, and it is never cleaned".

    In one process everything is right: three `True`, then refusals, and Taras has a counter of his own. At second 61 a new window began, and Olena can go again.

    But two processes let through **6** instead of 3: each counted only "its own" requests. And the dictionary only grows: nobody deletes the old windows.

So a limit in process memory has two flaws, the same as a [dictionary instead of Redis](redis_basics.md#plain-python):

- **It is not shared.** With N uvicorn processes the limit becomes N times bigger.
- **It does not clean up after itself.** Every new client and every new window is a new key forever; a restart resets everyone.

## The problem { #problem }

One client can bring the whole service down: a script that presses "collect news" a hundred times a second, password guessing, expensive LLM calls at someone else's expense. A rate limit caps how many requests a client can make over a period of time. It is easy to state: "no more than 10 per minute". But behind this sentence there are several decisions. What exactly to count: a window, a log or tokens? How not to let extra requests through when they arrive at the same time? Who is the "client" when nginx stands in front of the API? What to answer so that the client knows when to retry? And where to put the limit: in nginx or in the application?

News Hub uses a fixed window ([step 4](../tutorials/04_middleware_redis/rate_limit.md)). Here are all four common algorithms on the same traffic.

## How Redis solves it { #solution }

The counters move to Redis. Then all processes see the same counter, and the TTL removes the key together with the window: the key `rate:scrape:<address>` lives exactly 60 seconds and disappears by itself ([Redis for an API](redis_basics.md#ttl)).

An analogy: a guard at a library entrance with a notebook. Without a shared notebook (each guard has their own dictionary), a person who comes in through different doors can pass as many times as they like. A notebook for everyone is Redis. And a notebook page that you tear out and throw away every hour is the TTL.

But Redis does not decide by itself **how** to count, or how to count **without a race**. These two questions are the heart of the page.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q["request"] --> K["key<br>action + client"]
    K --> S[("state in Redis<br>counter, log, tokens")]
    S --> D{"within the limit?"}
    D -- yes --> A["on to the endpoint"]
    D -- no --> E["429<br>Retry-After"]

    class Q,K step
    class S warning
    class D decision
    class A success
    class E error
```

A rate limit consists of three independent parts:

1. **The key**: whom we count: an address, a user, an API key, together with the action (`rate:scrape:<address>`).
2. **The algorithm**: how we count, and the state that has to be kept for that.
3. **The response**: `429 Too Many Requests` with `Retry-After`.

The state must be **shared by all processes**. A counter in process memory with 4 uvicorn processes lets through four times more, so the state is kept in Redis.

## Four algorithms { #algorithms }

All four answer the same question, "is one more allowed?", but they understand "in the last minute" differently.

- **Fixed window**: the clock splits time into equal slices, and the counter resets at the boundary. Like a pass for "10 classes per calendar month": 31 January and 1 February are different months.
- **Sliding log**: records the time of every request and counts those younger than 60 seconds. Like a guard who remembers the time of every entry.
- **Sliding counter**: a compromise: two fixed window counters (the current and the previous one), where the previous one is counted partly, in proportion to how much of it still "falls" into the last 60 seconds.
- **Token bucket**: the bucket holds up to 10 tokens, and a part of a token is added every second. A request takes one token; no token means refusal. Like a gumball machine that is refilled steadily.

[`examples/cache_jobs/rate_limit_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/rate_limit_demo.py), part 1. The algorithms are implemented in memory, and time is passed as an argument, so the result is the same every time:

```python title="rate_limit_demo.py (excerpt)"
class FixedWindow:
    def hit(self, now: float) -> bool:
        bucket = int(now // self.window)               # window number: 0–59.99 s → 0, 60–119.99 → 1
        self.counts[bucket] = self.counts.get(bucket, 0) + 1
        return self.counts[bucket] <= self.limit


class SlidingLog:
    def hit(self, now: float) -> bool:
        while self.log and self.log[0] <= now - self.window:
            self.log.popleft()                          # forget requests older than the window
        if len(self.log) < self.limit:
            self.log.append(now)
            return True
        return False


class SlidingWindowCounter:
    def hit(self, now: float) -> bool:
        bucket = int(now // self.window)
        elapsed = (now % self.window) / self.window
        estimate = self.counts.get(bucket - 1, 0) * (1 - elapsed) + self.counts.get(bucket, 0)
        if estimate < self.limit:
            self.counts[bucket] = self.counts.get(bucket, 0) + 1
            return True
        return False


class TokenBucket:
    def hit(self, now: float) -> bool:
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)   # refill
        self.updated = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False
```

The demo runs all four through four scenarios. The limit is 10 per 60 s for all of them. The token bucket here has a capacity of 10 and is refilled with 10 tokens per 60 s.

??? question "Think: a client makes 10 requests at second 59 and 10 more at second 61. How many will the fixed window let through? And the sliding log?"
    ```text
    --- 1. чотири алгоритми, ліміт 10 за 60 с: пройшло (макс. за будь-які 60 с)
    сценарій                               фіксоване вікно      ковзний журнал   ковзний лічильник        token bucket
    межа вікон: 10 о 59 с, 10 о 61 с               20 (20)             10 (10)             11 (11)             10 (10)
    рівномірно: 1 запит / 4 с, 2 хв                20 (10)             20 (10)             20 (10)             29 (15)
    сплеск: 25 запитів о 0 с                       10 (10)             10 (10)             10 (10)             10 (10)
    сплеск, тиша 30 с, сплеск                      10 (10)             10 (10)             10 (10)             15 (15)
    ```

    The output is in Ukrainian. The title reads "four algorithms, limit 10 per 60 s: passed (max in any 60 s)". The columns are: scenario, fixed window, sliding log, sliding counter, token bucket. The rows are: "window boundary: 10 at 59 s, 10 at 61 s"; "steady: 1 request / 4 s, 2 min"; "burst: 25 requests at 0 s"; "burst, 30 s of silence, burst".

    The first number in a cell is how many requests got through, in brackets is the largest number let through in any 60 seconds.

    The fixed window let **20 requests through in 2 seconds**: second 59 is still window 0, second 61 is already window 1 with a new counter. The sliding log sees that all 20 requests fit into one minute and lets through only 10.

Let's go through the table column by column:

- **The fixed window** let **20 requests in 2 seconds** through at the boundary: 10 at the end of one window and 10 at the start of the next. It has no other violations.
- **The sliding log** is exact: no more than 10 in any 60 seconds. But it keeps the time of **every** request.
- **The sliding counter** approximates the log with two numbers: the previous window is counted in proportion to how much of it is still "in the window". At the boundary it let through 11, because the approximation has an error.
- **The token bucket** limits not "N per window" but the **average rate plus a burst**. With a steady 15 requests per minute it let through 29 of 30, and up to 15 in any 60 seconds: 10 tokens in reserve plus the refill. After 30 seconds of silence it allowed 5 again. This is not an error but a property: short bursts are allowed, a long excess is not.

??? question "Think: at 0 s the client spent all 10 tokens. At 30 s it came back with 10 requests. How many will get through, and what should we tell those who were refused?"
    The refill is 10 tokens per 60 s, that is, 1 token every 6 seconds. In 30 seconds 5 tokens accumulate: 5 requests get through, 5 don't. The next token appears in 6 seconds, so `Retry-After: 6`, which is exactly what the token bucket refusals showed in the [atomicity section](#atomic).

The same as a diagram:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B0 ["0 s: 10 requests"]
        direction LR
        b0a["10 tokens in the bucket"] --> b0b["10 requests took 10<br>0 left"]
    end
    subgraph B1 ["30 s: 10 more requests"]
        direction LR
        b1a["refill: 30 s × 1/6<br>= 5 tokens"] --> b1b["5 requests yes<br>5 no, 429"]
    end
    subgraph B2 ["answer to a refusal"]
        direction LR
        b2a["0 tokens, rate 1/6 per s"] --> b2b["Retry-After: 6"]
    end
    B0 --> B1 --> B2

    class b0a,b1a,b2a step
    class b0b,b1b warning
    class b2b error
```

| | fixed window | sliding log | sliding counter | token bucket |
|---|---|---|---|---|
| state per client | one number | an entry for every request in the window (sorted set) | two numbers | two numbers (tokens, time) |
| accuracy | up to 2× at a window boundary | exact | almost exact | another model: rate + burst |
| in Redis | `INCR` + `EXPIRE … NX` in `MULTI` | Lua on a `ZSET` | `INCR` of two keys + a calculation | Lua on a hash |
| when to choose | spam protection, login | the limit is part of a contract (a paid API) | large limits where a log is expensive | APIs where bursts are normal (page loading, batches of requests) |

It is also worth knowing the **leaky bucket**: requests stand in a queue that drains at a constant rate. This is how `limit_req` in nginx works, and it smooths the traffic instead of only dropping the excess. **GCRA** is mathematically the same token bucket, but with a single number of state (the "theoretical arrival time").

## Atomicity in Redis { #atomic }

An algorithm in the memory of one process is not yet a rate limit. In Redis every step "read → decide → write" must be a single atomic action ([Atomicity](redis_basics.md#atomicity)). The sliding log written the "obvious" way:

```python title="rate_limit_demo.py (excerpt)"
async def sliding_log_naive(r: Redis, key: str, limit: int, window: int) -> tuple[bool, int]:
    now_ms = int(time.time() * 1000)
    await r.zremrangebyscore(key, 0, now_ms - window * 1000)
    count = await r.zcard(key)                          # the check…
    if count >= limit:
        return False, window
    await r.zadd(key, {uuid.uuid4().hex: now_ms})       # …and the write are two separate commands
    await r.pexpire(key, window * 1000)
    return True, 0
```

The same algorithm in Lua runs on the server as a single command:

```lua title="rate_limit_demo.py (SLIDING_LOG_LUA)"
local key, now, window, limit, member = KEYS[1], tonumber(ARGV[1]), tonumber(ARGV[2]), tonumber(ARGV[3]), ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
if redis.call('ZCARD', key) >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  return {0, math.ceil((tonumber(oldest[2]) + window - now) / 1000)}   -- when a slot frees up
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, 0}
```

??? question "Think: 50 requests arrive at the same time, the limit is 10. How many will the naive log let through?"
    A real Redis:

    ```text
    --- 2. 50 одночасних запитів, ліміт 10 (Redis redis://localhost:6390/0)
    фіксоване вікно, MULTI   пройшло: 10 | Retry-After у відмовах: [60]
    ковзний журнал, наївно   пройшло: 50 | Retry-After у відмовах: []
    ковзний журнал, Lua      пройшло: 10 | Retry-After у відмовах: [60]
    token bucket, Lua        пройшло: 10 | Retry-After у відмовах: [6]
    ```

    The output is in Ukrainian: "50 concurrent requests, limit 10"; the rows are "fixed window, MULTI", "sliding log, naive", "sliding log, Lua" and "token bucket, Lua"; `пройшло` means "passed", and `Retry-After у відмовах` means "Retry-After in refusals".

    The naive log let through **all 50**: every request ran `ZCARD`, saw `0` and passed, and none of them had done its own `ZADD` yet. (On other runs it was 49 and 27: the number depends on how the clients interleaved, but it never drops to 10.)

On `fakeredis` the same section gives `пройшло: 10` ("passed: 10") for all four, because the fake does not reproduce the race ([`fakeredis` does not show the race](redis_basics.md#atomicity)). A limit under concurrent requests has to be tested on a real Redis, like the News Hub test in [step 5](../tutorials/05_api_testing/async_client.md#rate-limit).

Two more details from the code:

- **Every member of the `ZSET` is unique** (`uuid`). If you record the time, two requests in the same millisecond become one element, and the limit undercounts.
- **The time** in the demo comes from the client (`time.time()`). If there are several API servers, their clocks must be synchronized (NTP). Otherwise take the time of Redis itself: the `TIME` command inside the script.

## The response: `429` and `Retry-After` { #response }

When the limit is used up, the server answers `429 Too Many Requests`. But the status alone says only "no". A useful refusal also says **when you can try again**.

??? question "Think: the limit is 3 per 60 s, the client makes 5 requests in a row. What will it see in the `Retry-After` header on the fourth and the fifth?"
    ```text
    --- 3. 429 і Retry-After: 5 запитів з однієї адреси, ліміт 3 за 60 с
    200 Retry-After: None
    200 Retry-After: None
    200 Retry-After: None
    429 Retry-After: 60
    429 Retry-After: 60
    ```

    The heading says: "429 and Retry-After: 5 requests from one address, limit 3 per 60 s".

    For a fixed window, `Retry-After` is the TTL of the counter key, that is, how many seconds until the new window. The requests went within the same second, so 60 were left until the end of the window.

| Header | What it means | Where the value comes from |
|---|---|---|
| `Retry-After: 60` | in how many seconds to retry (or an HTTP date) | fixed window: the key's `TTL`; log: when the oldest entry disappears; token bucket: when a token appears |
| `X-RateLimit-Limit`, `X-RateLimit-Remaining` | the limit and what is left | an unofficial but common convention (GitHub, News Hub) |
| `RateLimit-Policy`, `RateLimit` | the same, in the form of a standard | an IETF draft, `httpapi-ratelimit-headers`, not yet an RFC |

`Retry-After` is what makes a `429` useful. A client (and libraries with retries) waits exactly as long as needed instead of polling the server every second. The response body is an ordinary API error ([Error Format](../01_http_and_rest/errors.md)) with a human explanation. A middleware that answers `429` must stand **inside** CORS, otherwise the browser shows a "CORS error" instead of the `429` ([FastAPI CORS Error: What It Means and How to Fix It](cors.md#errors)).

## Who the client is: the key behind a proxy { #client-key }

In production nginx stands in front of the API: it accepts connections from the internet and passes the requests on. For the application every connection now comes **from nginx**.

??? question "Think: five different people come in through nginx, the limit is 3. The limit key is `request.client.host`. What does each of them get?"
    ```text
    --- 4. за проксі: усі клієнти мають адресу nginx
    5 різних людей через nginx, ключ = request.client.host: [200, 200, 200, 429, 429]
    ```

    The output says: "behind a proxy: all clients have nginx's address | 5 different people through nginx, key = request.client.host".

    The fourth and the fifth got `429`, although each made only one request: all five share the counter of the nginx address.

The obvious idea is to take the real address from the `X-Forwarded-For` header, which the proxy adds. But how does the application know that it was the proxy that set the header?

??? question "Think: what will an attacker do if the application trusts `X-Forwarded-For` from anyone?"
    Put a new invented "address" into every request, and every request gets a fresh counter:

    ```text
    --- 5. X-Forwarded-For без перевірки: атакувальник міняє «адресу» щоразу
    10 запитів напряму, кожен з новим X-Forwarded-For: [200, 200, 200, 200, 200, 200, 200, 200, 200, 200]
    --- 6. ProxyHeadersMiddleware з довіреною адресою проксі
    5 різних людей через довірений nginx: [200, 200, 200, 200, 200]
    атакувальник напряму з підробленим X-Forwarded-For: [200, 200, 200, 429, 429]
    ```

    The headings say: "X-Forwarded-For without a check: the attacker changes the 'address' every time | 10 direct requests, each with a new X-Forwarded-For"; "ProxyHeadersMiddleware with a trusted proxy address | 5 different people through a trusted nginx | a direct attacker with a forged X-Forwarded-For".

    For the attacker the limit does not exist. And with `ProxyHeadersMiddleware`, which has been told to "trust the header only from the nginx address", people behind nginx each have their own counter, while a direct attacker has their real address and gets a `429` on the fourth request.

- **Behind a proxy** `request.client.host` is the address of nginx. Five different people share one counter, and the fourth gets a `429` for other people's requests.
- **Taking `X-Forwarded-For` as it is** is worse: it is a header from the client. An attacker puts in a new "address" every time and has no limit at all.
- **The right way** is to trust the header only from your own proxy. `ProxyHeadersMiddleware` from uvicorn (`--forwarded-allow-ips` or the `FORWARDED_ALLOW_IPS` variable) puts the address from `X-Forwarded-For` into `request.client` only when the connection came from a trusted address. The proxy itself must **overwrite** the header (`$remote_addr`), not append to it (`$proxy_add_x_forwarded_for`).

How this is set up and tested in News Hub is covered in [step 11](../tutorials/11_compose_deploy/nginx_real_ip.md). Besides an address, the key can be a **user** or an **API key**, if the request is authenticated. This is more precise: one address is often a whole office behind NAT or a mobile operator, and one user has many addresses.

## Where to put it: nginx or the application { #where }

| | nginx `limit_req` | application + Redis |
|---|---|---|
| key | address, any nginx variable | anything: user, API key, plan, action |
| state | the memory of one nginx (`zone=…:10m`) | shared by all processes and servers |
| cost of a refusal | the request never reaches Python | the request reaches the middleware and Redis |
| algorithm | leaky bucket, `burst`, `nodelay` | whatever you write |
| knows the business logic | no | yes: "LLM analysis: 10 per minute" |
| default response | `503` (changed with `limit_req_status 429`) | `429` + `Retry-After` |

??? question "Think: which of these would you limit in nginx and which in the application: a flood from one address; "10 LLM analyses per minute per user"?"
    The flood goes into nginx: a refusal there costs the least, the request does not even reach Python and Redis. "10 analyses per user" goes into the application: nginx does not know who the user is, or that this path calls a paid model.

They are combined. nginx roughly protects against a flood by address, so that Python and Redis don't work for nothing. The application is responsible for precise business limits per user and action. An example nginx configuration (News Hub does not have it, and it was not run in a demo):

```nginx
limit_req_zone $binary_remote_addr zone=api:10m rate=10r/s;   # 10 requests/s per address, state in 10 MB of memory

server {
    location /api/ {
        limit_req zone=api burst=20 nodelay;                   # up to 20 extra at once, then refuse
        limit_req_status 429;
        proxy_pass http://news_hub_api;
    }
}
```

## In News Hub { #news-hub }

!!! tip "Interactive diagram"
    [Rate limit in a middleware: 200, 429 and Retry-After](../interactive/rate_limit_flow.html){ target=_blank }

[`steps/12_ci_cd/news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/middleware.py): `RateLimiter` is a fixed window, `INCR` + `EXPIRE … NX` + `TTL` in one transaction (`PTTL` in the later steps, so that a fraction of a second is not lost); the `rate_limit` middleware answers `429` with `Retry-After` and `X-RateLimit-*`.

```python title="steps/04_middleware_redis/news_hub/middleware.py (excerpt)"
async def hit(self, client: str, action: str) -> tuple[bool, int, int]:
    key = f"rate:{action}:{client}"
    async with self._redis.pipeline(transaction=True) as pipe:      # MULTI … EXEC: all or nothing
        pipe.incr(key)
        pipe.expire(key, self.window, nx=True)                        # TTL only for a new key
        pipe.ttl(key)
        count, _, ttl = await pipe.execute()
    return count <= self.limit, count, max(ttl, 0)
```

The limits are per action, in one table, `LIMITS`:

| Action | What it limits | Limit (environment variables) | Step |
|---|---|---|---|
| `scrape` | `POST /api/scrape*`: downloading sites | `RATE_LIMIT_REQUESTS=5` per `RATE_LIMIT_WINDOW=60` s | [4](../tutorials/04_middleware_redis/rate_limit.md) |
| `analyze` | LLM calls: money and quota | `ANALYZE_RATE_LIMIT=10` per 60 s | [7](../tutorials/07_llm_api/db_cache_cost.md#rate-limit) |
| `login` | `POST /api/admin/token`: password guessing | `LOGIN_RATE_LIMIT=5` per `LOGIN_RATE_WINDOW=300` s | [8](../tutorials/08_security/admin_jwt.md) |
| `web` | web search; the `/api/search` endpoint counts it itself, only when it really goes to the network | `WEB_RATE_LIMIT=10` per 60 s | 9 |

The key is `rate:<action>:<client>`. By default the client is the address from `request.client.host`, and it becomes the real one thanks to nginx, which overwrites `X-Forwarded-For`, and `FORWARDED_ALLOW_IPS=172.28.0.10` ([step 11](../tutorials/11_compose_deploy/nginx_real_ip.md)). From step 9 the function `rate_client` refines the client by a verified token: the bot comes from one address on behalf of all its users, so with a token of role `bot` the key is the person's id from the `X-Bot-User` header, and with a Mini App token it is its `sub`. Without such a token the header is ignored, otherwise anyone would get around the limit by inventing ids. `limit_req` is not configured in the News Hub nginx.

When Redis is unavailable, the policy is written in the code explicitly, for each action separately:

| Action | Redis unavailable | Why |
|---|---|---|
| `scrape`, `analyze`, `web` | **fail-open**: the request passes without a limit, with `WARNING … Redis недоступний — запит пропущено без ліміту` ("Redis is unavailable, the request was let through without a limit") in the log | the limit protects against abuse and is not a condition for working; a failure of an auxiliary service does not switch off the main function |
| `login` | **fail-closed**: `503` with `Retry-After: 60` (`FAIL_CLOSED_ACTIONS = {"login"}`) | without an attempt counter the password gets guessed by brute force |

The tests are `test_redis_down_rate_limit_fails_open`, `test_redis_down_login_fails_closed` (`tests/integration/test_redis.py`) and `test_web_search_limit_fails_open_without_redis` (`test_search_world.py`). The price of fail-open for `analyze`: while Redis is down, only the circuit breaker and the provider quota limit LLM calls, so a Redis failure must be visible at once (`/health/ready` → `503`, a `WARNING` in the log).

A fixed window is enough: the "up to 2× the limit" boundary is not critical for protection against collection spam and password guessing ([step 4](../tutorials/04_middleware_redis/rate_limit.md#fixed-window)). A sliding window is an exercise in the [step 4 checkpoint](../tutorials/04_middleware_redis/checkpoint.md#try-yourself).

??? question "Think: `rate_limit` is a middleware. It does not receive dependencies through `Depends`. Where does it get the Redis client?"
    From `request.app.state.redis`, through the same function `get_redis(request)` that the `RedisDep` dependency uses. `lifespan` creates the client once at startup. That is why in steps 4–12 Redis deliberately lies in `app.state`, and not only in a dependency with `scope="lifespan"`, like the storage in step 1: only endpoints see the value of such a dependency, while the limit counter is needed by the middleware, the search endpoint and the background collector. They all must count in one Redis ([Middleware](middleware.md#news-hub), [Dependencies: Lifetime and Limits](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)).

## Common mistakes { #mistakes }

| Mistake | Consequence | How to do it right |
|---|---|---|
| a counter in process memory | with N processes, N× the limit; a restart resets it | Redis |
| check and write as separate commands | concurrent requests all pass (50 out of 10) | `MULTI` or Lua |
| `INCR`, then `EXPIRE` separately | a key without a TTL: the client is blocked forever | one transaction with `EXPIRE … NX` ([step 4](../tutorials/04_middleware_redis/rate_limit.md#two-commands)) |
| `X-Forwarded-For` without checking the source | the limit is bypassed with a forged header | `ProxyHeadersMiddleware` with a trusted proxy |
| `request.client.host` behind a proxy without configuration | all clients share one counter | `FORWARDED_ALLOW_IPS` + the proxy overwrites the header |
| `429` without `Retry-After` | clients retry at once and more often | `Retry-After` from the real state |
| time as a `ZSET` member | requests in one millisecond merge | a unique member (`uuid`) |
| one shared window for all actions | cheap requests eat the limit of expensive ones | the action in the key |
| a limit **after** body validation / authentication | the server can be flooded with invalid requests without restriction | the limit counts a request before parsing (in News Hub a `422` is counted too) |
| `429` outside the CORS layer | the browser shows a "CORS error" | CORS goes outermost |

## Debugging { #debugging }

- **The state of a limit:** `redis-cli GET rate:scrape:<address>` and `TTL rate:scrape:<address>`. For a log use `ZRANGE … WITHSCORES`, for a token bucket `HGETALL`.
- **"It blocks everyone":** print the key in the log (`rate limit scrape: 172.28.0.10 …` is the address of nginx, not of the client).
- **"It blocks nobody":** check that it really is a `POST`, that the path matches, and that the application does not trust `X-Forwarded-For` from everyone (`FORWARDED_ALLOW_IPS=*`).
- **Check concurrency** with `asyncio.gather` on a real Redis, as in section 2 of the demo. Sequential requests will not show a race.
- **The window boundary:** a demo with exact time, as [in step 4](../tutorials/04_middleware_redis/rate_limit.md#fixed-window).

## Security { #security }

- **A login limit** is mandatory: without it passwords are guessed by brute force. The limit is combined with a slow hash (bcrypt), so that every attempt is expensive and the number of attempts is limited ([step 8](../tutorials/08_security/admin_jwt.md)).
- **A limit by address does not stop a distributed attack** (a botnet, thousands of addresses). DDoS protection lives at the network and CDN level. A limit in the application protects resources and money from individual abuse.
- **Keys built from client data** (an IPv6 address, an API key) take memory. Each must have a TTL, and for IPv6 people often count by the `/64` subnet, otherwise one machine has billions of addresses.
- **Redis unavailable** calls for a deliberate decision: "let everyone through" switches the protection off, "refuse everyone" switches the service off. For login it is safer to refuse, for reading to let through and write it to the log. News Hub does exactly this: `login` gets a `503`, the rest are fail-open with a `WARNING` ([above](#news-hub)).
- **Limits on expensive external calls** (LLM, SMS) protect money: without them one client spends the monthly quota in a minute.

## Questions { #questions }

1. How many requests can a "10 per 60 s" fixed window let through in 2 seconds, and why?
2. How is the sliding log better, and what do we pay for it?
3. Why did the token bucket let 15 requests through in 60 seconds with a "limit of 10"? Is it an error?
4. Why did the naive sliding log let through 50 out of 50, but 10 on `fakeredis`?
5. What should `Retry-After` contain for a fixed window and for a token bucket?
6. Why can't you take the client address from `X-Forwarded-For` as it is? What is the right way?
7. What is better limited in nginx, and what in the application?
8. Why did the limit in a process dictionary let through 6 requests instead of 3?

??? success "Answers"

    1. Up to 20: 10 at the end of one window and 10 at the start of the next. The counter resets together with the key at the boundary.
    2. It is exact: no more than the limit in any 60 seconds. We pay with memory (an entry for every request) and more complex atomicity (Lua).
    3. No. A token bucket limits the average rate (10 per minute) and allows a burst up to the capacity (10 tokens). Over 60 seconds that is up to the capacity plus the refill.
    4. Between `ZCARD` and `ZADD` other requests managed to run their `ZCARD` and saw 0. `fakeredis` runs the commands without switching, so there is no race there.
    5. Fixed window: the key's `TTL` (how long until the new window). Token bucket: the time until the next token: `(1 − tokens) / rate`.
    6. It is a header from the client, and it can be forged. The right way is to trust it only from your own proxy (`ProxyHeadersMiddleware` with `FORWARDED_ALLOW_IPS`), and the proxy must overwrite the header.
    7. nginx: a rough flood by address, before Python. The application: business limits per user, action and plan, with shared state in Redis.
    8. The requests were split between two processes, and each counted only its own in its own dictionary: each let through up to three.

## Reference { #reference }

| Task | How |
|---|---|
| a simple "N per window" limit | fixed window: `INCR` + `EXPIRE key window NX` + `TTL` in `MULTI` |
| exactly "no more than N in any 60 s" | sliding log: Lua on a `ZSET`, a unique member |
| bursts allowed, average rate limited | token bucket: Lua on a hash |
| refusal | `429` + `Retry-After` (+ `X-RateLimit-Limit`, `X-RateLimit-Remaining`) |
| client address behind nginx | `ProxyHeadersMiddleware` / `FORWARDED_ALLOW_IPS=<proxy address>`, the proxy overwrites `X-Forwarded-For` |
| flood by address | nginx `limit_req` + `limit_req_status 429` |

## What's next { #next }

[FastAPI Background Tasks vs Celery: Which to Use](background_jobs.md): what to do with long work that must not run inside a request.

**Sources:** [RFC 6585 — 429 Too Many Requests](https://www.rfc-editor.org/rfc/rfc6585#section-4); [RFC 9110 — Retry-After](https://www.rfc-editor.org/rfc/rfc9110#field.retry-after); IETF — [RateLimit header fields for HTTP](https://datatracker.ietf.org/doc/draft-ietf-httpapi-ratelimit-headers/) (a draft); Redis — [INCR: rate limiter pattern](https://redis.io/docs/latest/commands/incr/), [Scripting with Lua](https://redis.io/docs/latest/develop/interact/programmability/eval-intro/); nginx — [ngx_http_limit_req_module](https://nginx.org/en/docs/http/ngx_http_limit_req_module.html); [Uvicorn — Settings: proxy headers](https://uvicorn.dev/settings/#http); Cloudflare — [How we built rate limiting capable of scaling to millions of domains](https://blog.cloudflare.com/counting-things-a-lot-of-different-things/); OWASP — [Blocking Brute Force Attacks](https://owasp.org/www-community/controls/Blocking_Brute_Force_Attacks).
