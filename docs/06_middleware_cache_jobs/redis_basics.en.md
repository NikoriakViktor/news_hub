---
title: "Redis in Python: Data Types, TTL, Pipeline and FastAPI"
description: "Redis in Python with examples: data types, TTL, atomic INCR, pipeline and transactions, SCAN, redis.asyncio in FastAPI, fakeredis in tests and Pub/Sub."
---

# Redis in Python: Data Types, TTL, Pipeline and FastAPI

**In short.** Redis is a server that keeps key–value data in memory and answers very fast. It is used for caches, counters, queues and sessions when an application has several processes. In Python connect through `redis.asyncio`, and always give temporary keys a lifetime (TTL).

> **What you will take away from this chapter.** You will see why an ordinary Python dictionary is not good enough as shared memory for an API as soon as there is more than one process, and what Redis is: a server that keeps a big "key → value" dictionary in RAM and answers all processes at once. Then, step by step: strings and numbers, the lifetime of a key (TTL), five data structures, atomicity and races, pipelines and `MULTI` transactions without rollback, `WATCH` and Lua, `SCAN`, the client in FastAPI, `fakeredis` in tests, Pub/Sub, memory and disk. The [cache](caching.md), [rate limit](rate_limiting.md) and [queues](background_jobs.md) rest on this. Code: [`examples/cache_jobs/redis_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/redis_demo.py), [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py). Versions: Redis 7.4, redis-py, fakeredis.

## Story: a counter that counts the wrong thing { #story }

Dmytro wants to limit the "collect news" button: no more than five clicks per minute from one address. The simplest way is a dictionary in memory: `counts[address] += 1`. Locally everything works.

To handle the load, Dmytro runs the API in four uvicorn processes (the `WEB_CONCURRENCY=4` variable or four containers; how News Hub is scaled is told in step 11). And suddenly the limit lets through not five but up to twenty clicks.

??? question "Think: why do four processes let through four times more?"
    Because each process has **its own** memory, and therefore its own dictionary. A request goes to whichever process is free, and each of the four counts only "its own" clicks up to five.

    We need memory that is **shared by all processes**, and even by several servers. Let's check this first in plain Python.

## First, plain Python { #plain-python }

Two processes (`multiprocessing`) increase a "shared" counter 100 times each:

```python title="plain_python_demo.py (fragment)"
COUNTER: dict[str, int] = {}


def count_hits(name: str, hits: int, out: "multiprocessing.Queue[str]") -> None:
    for _ in range(hits):
        COUNTER["hits"] = COUNTER.get("hits", 0) + 1
    out.put(f"{name}: hits = {COUNTER['hits']}")
```

??? question "Think: what will each process print? And what will the main process see in its `COUNTER`?"
    ```text
    --- 2. словник у пам'яті: у кожного процесу свій
    ['процес 1: hits = 100', 'процес 2: hits = 100']
    головний процес: hits = None — разом 200 запитів, а «бачить» кожен лише свої
    ```

    In the output, `процес` is "process", `головний процес` is "the main process"; the last line says "200 requests in total, but each one "sees" only its own".

    Each process got a **copy** of the dictionary and counted in it. There were 200 requests in total, and not one process knows it. The main process sees none of them.

What else hurts about a dictionary, apart from not being shared:

- **It disappears with the process.** A server restart, and the counters, cache and task statuses are reset.
- **It has no lifetime.** You have to clean up a "per minute" counter yourself, otherwise the dictionary only grows (section 5 of the same demo: after 10,000 different clients there are 10,000 keys that nobody cleans, see [Rate Limiting](rate_limiting.md#plain-python)).

## The problem { #problem }

PostgreSQL is the **source of truth**: news, users, money. But an API also has data of another kind. The "how many requests per minute" counter is updated on every request and nobody needs it tomorrow. A ready feed JSON is cheaper to serve from memory than to compute in the database again. The status of a background task lives for a day. Putting that into a database is expensive and slow. Putting it into the process's dictionary does not work, as we have just seen.

## How Redis solves it { #solution }

For such data you put **Redis** next to the database: a server that keeps a big "key → value" dictionary in RAM and answers in microseconds. All the API processes connect to one Redis over the network, so they see **the same** keys. Each key can have a lifetime: Redis deletes it itself when the time is up.

An analogy: a dictionary in a process is a notebook in each waiter's pocket. Redis is a board in the kitchen that all the waiters see at once, with chalk notes on a timer: after a minute they erase themselves.

But just putting data into Redis is not enough. A key without a TTL stays forever, `GET` followed by `SET` from several processes loses updates, a Redis transaction does not roll back, and tests on `fakeredis` do not notice such a race. This page explains the Redis model with examples.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    API["API: several uvicorn<br>processes"] -- "cache, limits,<br>task statuses" --> R[("Redis<br>memory, :6379")]
    API -- "news, users" --> PG[("PostgreSQL<br>disk, :5432")]
    W["queue worker"] -- "takes tasks" --> R

    class API,W step
    class R warning
    class PG success
```

| | PostgreSQL | Redis |
|---|---|---|
| where the data is | on disk | in RAM (a copy on disk depends on the settings) |
| model | tables, relationships, SQL | key → a value of one of the types |
| speed | milliseconds | microseconds (plus the network) |
| queries | any: `JOIN`, `GROUP BY` | only by key and the commands of its type |
| guarantees | `CHECK`, foreign keys, ACID | atomicity of a single command, `MULTI` without rollback |
| what for | **the source of truth** | what can be **restored** (a cache) or **lives briefly** (a counter, a task) |

One more property on which the rest of the page relies: **Redis executes commands one at a time**. While one command runs, no other can squeeze in, so every single command is atomic ("atomic" means it runs as a whole, and nobody sees half of it). But two commands in a row from one client are no longer atomic.

What to put into Redis and what into the database:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q["new data"] --> L{"is losing it a disaster?<br>news, money"}
    L -- yes --> PG["PostgreSQL"]
    L -- no --> R{"can it be restored<br>or does it live briefly?"}
    R -- "a copy from the database" --> C["Redis cache with TTL"]
    R -- "a counter, a status" --> T["Redis with TTL"]
    R -- "a background task" --> QU["Redis queue"]

    class Q step
    class L,R decision
    class PG success
    class C,T,QU warning
```

## Step 1. Strings, numbers, `decode_responses` { #strings }

[`examples/cache_jobs/redis_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/redis_demo.py) by default runs on `fakeredis`, a Redis that lives in the memory of the Python process itself (details [below](#fakeredis)). With `REDIS_URL=redis://localhost:6390/0` it runs on a real server (a temporary container is in the [README of the example](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/README.md)). The outputs below were obtained on Redis 7.4. Where `fakeredis` behaves differently, it is said separately.

```python title="redis_demo.py (fragment)"
r = Redis.from_url("redis://localhost:6390/0", decode_responses=True)   # redis.asyncio
await r.set("demo:courier:1:name", "Тарас")
await r.get("demo:courier:1:name")
await r.set("demo:counter", 7)
await r.get("demo:counter"), await r.incr("demo:counter")
```

??? question "Think: we wrote the number `7`. What will `GET` return: `7` or `'7'`? And what happens to Cyrillic without `decode_responses=True`?"
    ```text
    --- 1. рядки, числа, decode_responses
    decode_responses=True : 'Тарас'
    decode_responses=False: b'\xd0\xa2\xd0\xb0\xd1\x80\xd0\xb0\xd1\x81'
    немає ключа: None | EXISTS двох ключів: 1
    число повертається рядком: '7' | INCR: 8
    ```

    In the output, `'Тарас'` is the name "Taras" in Ukrainian; the lines say "no such key", "EXISTS of two keys: 1" and "a number comes back as a string".

- Redis stores **bytes**. Without `decode_responses=True` the client returns `bytes`, with it `str` in UTF-8.
- There is no number type: `SET 7` stores the string `"7"`, and `GET` returns `'7'`. `INCR` understands a string as an integer, and for `int()` in Python your code is responsible.
- `GET` of a key that does not exist returns `None`. `EXISTS` counts how many of the given keys exist.
- The colons in names (`demo:courier:1:name`) are a convention, not syntax. A prefix for a part of the app (`news:`, `rate:`, `job:`) lets you search keys with `SCAN` and not mix them up.

## Step 2. TTL: the lifetime of a key { #ttl }

**TTL** (time to live) is how many seconds a key has left. When the TTL reaches zero, Redis deletes the key itself. This is what the dictionary lacked.

??? question "Think: a key has a TTL of 300 seconds. You overwrite it with an ordinary `SET` without `EX`. How long will it live now?"
    Forever. `SET` without `EX` **erases** the TTL:

    ```text
    --- 2. TTL: -1, -2, і SET, що стирає TTL
    SET … EX 300 → TTL 300
    ключ без TTL → TTL -1 | немає ключа → TTL -2
    SET без EX поверх ключа з TTL → TTL -1 (ключ став вічним)
    SET … KEEPTTL → TTL 300
    EXPIRE NX на ключ з TTL: False → TTL 300
    INCR не ставить TTL → TTL -1
    ```

    In English: `ключ без TTL` is "a key without TTL", `немає ключа` is "no key", and "the key became permanent".

| Command | What it does with the TTL |
|---|---|
| `SET key v EX 300` | write and set the TTL in one command |
| `SET key v` | **erases** the TTL: the key becomes permanent |
| `SET key v KEEPTTL` | keeps the existing TTL (Redis 6+) |
| `EXPIRE key 60` | sets the TTL (replaces the existing one) |
| `EXPIRE key 60 NX` | only if there is no TTL yet (Redis 7+) |
| `INCR`, `HSET`, `RPUSH`, `SADD`… | do not change the TTL; a new key is created **without** a TTL |
| `TTL key` | `-1` is no TTL, `-2` is no key |

The two most common Redis mistakes hide here. The first is overwriting a cache with `SET` without `EX`: the entry becomes permanent. The second is creating a counter with `INCR` and setting `EXPIRE` with a separate command: if the process crashes between them, the key stays without a TTL. How this blocked a client forever and how it was fixed with a single `INCR` + `EXPIRE … NX` transaction is analyzed in [step 4](../tutorials/04_middleware_redis/rate_limit.md#two-commands).

## Step 3. Data structures { #types }

A value in Redis is not only a string. There are several types, and each has its own commands.

```text
--- 3. структури даних
list  RPUSH×3, LPOP → задача 1 | LLEN 2
hash  HGETALL → {'status': 'running', 'news_found': '168'}
set   SADD Олена Тарас Олена → 2 нових | SCARD 2
zset  ZREVRANGE 0 1 → [('Олена', 2130.0), ('Дмитро', 1940.0)] | ZREVRANK Дмитро: 1
команда не того типу: WRONGTYPE Operation against a key holding the wrong kind of 
```

In the output, `задача` means "task", `2 нових` is "2 new", `команда не того типу` is "a command of the wrong type"; the names are Olena, Taras and Dmytro.

| Type | Python counterpart | Main commands | For an API |
|---|---|---|---|
| string | `str` / a counter | `SET`, `GET`, `INCR`, `SET … NX EX` | JSON cache, a limit counter, a lock, "already processed" |
| list | `collections.deque` | `RPUSH`, `LPOP`, `BLPOP`, `LMOVE`, `LRANGE` | a task queue |
| hash | `dict` in one key | `HSET`, `HGETALL`, `HINCRBY` | a task status, an object card |
| set | `set` | `SADD`, `SISMEMBER`, `SCARD`, `SMEMBERS` | unique visitors, cache tags |
| sorted set | a heap / a `dict` sorted by value | `ZADD`, `ZINCRBY`, `ZRANGE`, `ZREMRANGEBYSCORE` | a leaderboard, a sliding limit window, delayed tasks |

??? question "Think: `SADD Олена Тарас Олена` (Olena, Taras, Olena) returned `2`, not `3`. Why? And what will `HGETALL` return for the field `news_found=168`: a number or a string?"
    A set keeps each value once, like `set` in Python: the second `Олена` added nothing. And hash fields are strings again: `'168'`, not `168`.

Each key has **one** type. A command of another type returns `WRONGTYPE` instead of converting the value. Redis itself also knows streams (`XADD`/`XREADGROUP`, a queue with acknowledgements and consumer groups), bitmaps, HyperLogLog and geo indexes, but for the API in this part the five types from the table are enough.

## Step 4. Atomicity: why `GET` + `SET` loses updates { #atomicity }

Let's return to the counter from the story. Four clients at once, 500 times each, increase a counter in two ways:

```python title="redis_demo.py (fragment)"
async def buggy(c: Redis) -> None:            # 4 clients at once, 500 times each
    for _ in range(500):
        current = int(await c.get("demo:buggy") or 0)
        await c.set("demo:buggy", current + 1)

async def atomic(c: Redis) -> None:
    for _ in range(500):
        await c.incr("demo:atomic")
```

??? question "Think: the result should be 2000. What will each way give?"
    ```text
    --- 4. гонитва: GET + SET проти INCR, 4 клієнти × 500 (Redis redis://localhost:6390/0)
    очікували 2000 | GET+SET: 681 | INCR: 2000
    ```

    In English: case 4, "a race: GET + SET against INCR, 4 clients × 500"; `очікували` is "expected".

    (In another run `GET+SET` gave 661. The number is different every time, but always far from 2000.)

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph G1 ["1. both clients read"]
        direction LR
        a1["client 1: GET → 7"] --> a2["client 2: GET → 7"]
    end
    subgraph G2 ["2. both write"]
        direction LR
        b1["client 1: SET 8"] --> b2["client 2: SET 8"]
    end
    subgraph G3 ["3. result"]
        direction LR
        c1["8 instead of 9<br>one update lost"]
    end
    subgraph G4 ["INCR: one command"]
        direction LR
        d1["client 1: INCR 7 → 8"] --> d2["client 2: INCR 8 → 9"]
    end
    G1 --> G2 --> G3
    G3 ~~~ G4

    class a1,a2,b1,b2 step
    class c1 error
    class d1,d2 success
```

Between the `GET` and the `SET` of one client, others manage to read the old value. Two thirds of the updates disappeared. This is called a **race condition**: the result depends on who got ahead of whom. A `Lock` from `threading` or `asyncio` will not help here: the processes are different, and each has its own lock. The rule: **"read → change → write" in Redis is done with one command** (`INCR`, `HINCRBY`, `SET … NX`, `LMOVE`), with a transaction with `WATCH`, or with a Lua script.

!!! warning "`fakeredis` does not show the race"
    The same section on `fakeredis` gives `GET+SET: 2000`. The fake runs a command immediately, without giving control back to the event loop, so the clients do not interleave. Tests on `fakeredis` catch logic, but not a race. The News Hub test of concurrent requests ([step 5](../tutorials/05_api_testing/async_client.md#rate-limit)) makes sense only on a real Redis.

## Step 5. Pipeline and `MULTI`/`EXEC` { #pipeline }

Each command is a network request and a wait for the answer. A **pipeline** sends a batch of commands in one exchange, like taking all the orders of a table to the kitchen at once, not one by one.

??? question "Think: 1000 `INCR` commands one by one and the same 1000 in a batch. How big is the difference?"
    ```text
    --- 5. pipeline: 1000 команд (Redis redis://localhost:6390/0)
    по одній: 557 ms | pipeline: 9 ms | останнє значення 2000
    ```

    In the output, `по одній` is "one by one" and `останнє значення` is "the last value".

    The same 1000 `INCR` one by one took half a second, because Redis in Docker on WSL answers in about half a millisecond. In a batch they fit into 9 ms. On `fakeredis` there is no network, so there the difference is only 68 ms versus 28.

In redis-py, `pipeline()` is by default also **transactional**: the commands are wrapped in `MULTI … EXEC` and run in a row, without commands of other clients between them. But it is not a database transaction:

```python title="redis_demo.py (fragment)"
async with r.pipeline(transaction=True) as pipe:
    pipe.incrby("demo:balance", -30)
    pipe.lpush("demo:job:42", "x")             # a type error inside the transaction
    pipe.incr("demo:ops")
    results = await pipe.execute(raise_on_error=False)
```

??? question "Think: the second command will fail with a type error. Will Redis roll back the first one, as PostgreSQL would?"
    No:

    ```text
    --- 6. MULTI/EXEC — разом, але без відкату
    результати: [70, 'ResponseError', 1]
    після EXEC: balance = 70 | ops = 1 — решта команд виконалась
    ```

    In English: case 6, "MULTI/EXEC: together, but without rollback"; `результати` is "results"; after `EXEC` the balance is 70, ops is 1, "the other commands ran".

    The balance went down, the operation counter went up, and the faulty command only returned an error in the list of results.

| | `pipeline(transaction=False)` | `pipeline()` = `MULTI`/`EXEC` | PostgreSQL transaction |
|---|---|---|---|
| one network exchange | yes | yes | no |
| nobody squeezes in between commands | no | yes | depends on the isolation level |
| rollback on error | no | **no**: the other commands run | yes |
| read a result in the middle and decide | no | no: results arrive only after `EXEC` | yes |

The last row of the table matters. In `MULTI` you cannot do "read the balance and, if there is enough, withdraw", because the result of `GET` arrives only after `EXEC`. For conditional changes there are `WATCH` and Lua.

## Step 6. Conditional change: `WATCH` and Lua { #check-and-set }

The task: ten clients at once withdraw 30 each from a balance of 100. Three withdrawals must succeed, and the balance cannot become negative.

```python title="redis_demo.py (fragment)"
async def watched(c: Redis) -> bool:                     # optimistic locking
    async with c.pipeline(transaction=True) as pipe:
        while True:
            try:
                await pipe.watch("demo:balance")         # EXEC will not run if the key changed after WATCH
                balance = int(await pipe.get("demo:balance") or 0)
                if balance < 30:
                    await pipe.unwatch()
                    return False
                pipe.multi()
                pipe.decrby("demo:balance", 30)
                await pipe.execute()
                return True
            except WatchError:                           # someone got there first: try again
                continue

script = r.register_script("""
    local balance = tonumber(redis.call('GET', KEYS[1]) or '0')
    if balance < tonumber(ARGV[1]) then return 0 end
    redis.call('DECRBY', KEYS[1], ARGV[1])
    return 1
""")                                                     # the whole script is one atomic operation
```

??? question "Think: the "naive" version reads the balance, compares and does `DECRBY`. How many of the ten withdrawals will go through?"
    More than three, and the balance goes negative:

    ```text
    --- 7. «зняти, якщо вистачає»: наївно, WATCH, Lua — 10 одночасних зняттів по 30 з балансу 100 (Redis redis://localhost:6390/0)
    наївно  успішних зняттів: 10 | баланс: -200
    WATCH   успішних зняттів: 3 | баланс: 10 | повторів після WatchError: 22
    Lua     успішних зняттів: 3 | баланс: 10
    ```

    In English: case 7, ""withdraw if there is enough": naive, WATCH, Lua, 10 concurrent withdrawals of 30 from a balance of 100". `наївно` is "naive", `успішних зняттів` is "successful withdrawals", `повторів після WatchError` is "retries after WatchError".

    (How many slip through naively depends on the run: in another one there were 5 withdrawals and `-50`. The naive result is never correct.)

- **Naive** ("read, compare, `DECRBY`"): all ten read `100`, and the balance went to `-200`.
- **`WATCH`** is optimistic locking: Redis cancels `EXEC` if the key changed after `WATCH`, and the client tries again. The result is correct, but it took 22 retries. The more competition, the more wasted work. On `fakeredis` there are 0 retries: there is no race there.
- **Lua** runs on the server as one command. There are no retries and there is one network exchange. This is how the sliding window and the token bucket are built in the [rate limit](rate_limiting.md#atomic). The script must be short: while it runs, Redis serves nobody else. On `fakeredis` scripts need the `fakeredis[lua]` package.

## Step 7. `SCAN` instead of `KEYS` { #scan }

```text
--- 8. SCAN замість KEYS
SCAN знайшов 1000 ключів кількома викликами, не блокуючи сервер на весь прохід
```

In the output: "SCAN found 1000 keys in several calls, without blocking the server for the whole pass".

`KEYS demo:*` walks all the keys of the database in one command, and with millions of keys Redis stops for all clients during that time. Remember, commands run one at a time. `SCAN` (`scan_iter` in redis-py) returns keys in portions, with a cursor. But `SCAN` + `DEL` by a pattern is also not a way to reset a cache: every invalidation requires looking through the whole database. How to do without it is shown in [Redis Cache Strategies: Cache-Aside and Invalidation](caching.md#invalidation).

## The `redis.asyncio` client in FastAPI { #client }

```python
from redis.asyncio import Redis

redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)   # a connection pool inside
await redis.ping()
...
await redis.aclose()                                                        # on application shutdown
```

??? question "Think: where in a FastAPI app should you create this client: in every endpoint, in a dependency for every request, or once?"
    Once per process. Inside the client there is a connection pool, and each command takes a free one from it. A new `Redis(...)` for every request opens a connection every time and leaves unclosed ones.

    The demo creates the client in `lifespan` (the code before `yield` runs once at startup, the code after it at shutdown), puts it into `app.state`, and endpoints receive it through a typed dependency:

    ```python title="redis_demo.py (fragment)"
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.redis = make_redis()          # once at startup: a connection pool inside
        yield
        await app.state.redis.aclose()          # once at shutdown


    def get_redis(request: Request) -> Redis:
        return request.app.state.redis


    RedisDep = Annotated[Redis, Depends(get_redis)]
    app = FastAPI(lifespan=lifespan)


    @app.post("/visits")
    async def visit(redis: RedisDep) -> dict[str, int]:
        return {"visits": await redis.incr("demo:visits")}
    ```

    ```text
    --- 12. клієнт у lifespan + залежність RedisDep
    [1, 2, 3] | клієнтів створено: 1
    lifespan: клієнт закрито
    ```

    In the output: "client in lifespan + the RedisDep dependency", "clients created: 1", "the client is closed".

    Three requests, one client.

!!! note "Why `app.state`, and not only a dependency"
    News Hub keeps Redis (and also the LLM client and the bot) in `lifespan` + `app.state`, because this client is needed not only by endpoints. [Middleware](middleware.md#news-hub) (rate limit, cache invalidation) and background tasks work outside `Depends` and take it from `request.app.state`. Endpoints get the same object through the typed dependency `RedisDep`. The newer FastAPI way, a dependency that lives the whole time the app runs, `Depends(..., scope="lifespan")`, is analyzed in [Dependencies: Lifetime and Limits](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

- **One client per process**, created in `lifespan` and closed after `yield`. Inside the client there is a connection pool, and each command takes a free one from it. A new `Redis(...)` for every request opens a connection every time and leaves unclosed ones.
- **In FastAPI, only `redis.asyncio`.** The synchronous `redis.Redis` in `async def` blocks the event loop on every command ([Part IV](../04_async/README.md)).
- **Timeouts.** By default the client waits for a connection with no limit. `socket_connect_timeout` and `socket_timeout` do not let a request hang when Redis is unavailable.
- **The database number** in the URL (`/0`, `/15`) separates data on one server. The News Hub tests with `TEST_REDIS_URL` use database `15` and do `FLUSHDB` only in it.

## `fakeredis` in tests { #fakeredis }

`fakeredis.FakeAsyncRedis` is a Redis in the memory of the process with the same API. No server has to be installed for tests.

??? question "Think: the app created its own `FakeAsyncRedis()`, the test created its own. Will the test see the app's keys?"
    No:

    ```text
    --- 9. fakeredis: окремий сервер на кожен клієнт, якщо не передати спільний
    два FakeAsyncRedis() без параметрів — b бачить: None
    зі спільним FakeServer — d бачить: з клієнта c
    ```

    In English: "fakeredis: a separate server for each client, unless you pass a shared one"; without parameters `b` sees `None`; with a shared `FakeServer`, `d` sees "from client c".

    This is the same "each process has its own dictionary" from [plain Python](#plain-python), only inside one process.

What you need to know:

- **Each instance without `server=` is a separate "server".** If the app and the test create clients separately, the test will not see the app's keys. Use either a shared `FakeServer()` or the same client object (like `app.state.redis` in News Hub).
- **There is no race** (see [above](#atomicity)): concurrency is checked on a real Redis.
- **Lua** needs an extra package: `fakeredis[lua]`.
- **There is no network**: measurements of time and timeouts on the fake mean nothing.

## Pub/Sub { #pubsub }

**Pub/Sub** (publish/subscribe) is message broadcasting: one publishes to a channel, and everyone subscribed to the channel receives it.

??? question "Think: the demo publishes a message "before subscribing", then subscribes and publishes `нова новина #104` ("new news item #104"). How many messages will the subscriber get?"
    One:

    ```text
    --- 10. Pub/Sub: хто не слухав — не отримав
    PUBLISH повернув підписників: 1 | отримано: нова новина #104
    ```

    In English: "whoever was not listening did not receive"; `PUBLISH` returned 1 subscriber; received: "new news item #104".

`PUBLISH` delivers a message to those who are subscribed **right now**, and stores it nowhere. Nobody received the "before subscribing" message from the demo. Pub/Sub suits live notifications, for example broadcasting between WebSocket processes ([WebSocket](../01_http_and_rest/api_styles.md#websocket)). For tasks that must not be lost, you need a [queue](background_jobs.md#queue).

## Memory and disk { #memory }

```text
--- 11. налаштування сервера
maxmemory: 0 | maxmemory-policy: noeviction
appendonly: no | save: 3600 1 300 100 60 10000
```

In the output, `налаштування сервера` is "server settings". These are the values of the official `redis:7-alpine` image without configuration:

- **`maxmemory 0`**: no limit: Redis will take memory until the system takes it away.
- **`noeviction`**: when `maxmemory` is reached, write commands get an error. **`allkeys-lru`** throws out the keys that have not been used for the longest time. For a cache server this is just what you need, but for a task queue it is dangerous: tasks will disappear. So the cache and the queues are often kept in different Redis instances.
- **`save 3600 1 300 100 60 10000`**: an RDB snapshot of memory to disk: after an hour if there was at least one change; after 5 minutes if there were 100 changes; after a minute if there were 10,000. After a crash everything that changed since the last snapshot is lost. **`appendonly yes`** (AOF) writes a log of every command: smaller losses, a bigger file.

Even with AOF, Redis does not give PostgreSQL's guarantees. So news, users and money are in the database, and Redis keeps what you can afford to lose.

## In News Hub { #news-hub }

!!! tip "Interactive diagram"
    [The feed cache in Redis: HIT, MISS, invalidation, Redis unavailable](../interactive/cache_flow.html){ target=_blank }

Redis appears in [step 4](../tutorials/04_middleware_redis/cache.md#client): `make_redis()` creates the client in `lifespan`, and `REDIS_URL=fakeredis://` turns on the fake for tests and local runs. Keys and types:

| Key | Type | TTL | Who writes |
|---|---|---|---|
| `news:version` | string (counter) | none | `NewsCache.invalidate()`: `INCR` |
| `news:v<версія>:<name>:<хеш>` | string (JSON) | 60 s | `NewsCache.set()`: `SET … EX` |
| `rate:<дія>:<адреса>` | string (counter) | the limit window | `RateLimiter.hit()`: `INCR` + `EXPIRE … NX` in `MULTI` |
| `job:<id>` | hash | a day | `JobStore._save()`: `HSET` + `EXPIRE` in `MULTI` |
| `llm:analysis:<хеш>` | string (JSON) | 7 days | `AnalysisCache` ([step 7](../tutorials/07_llm_api/db_cache_cost.md#cache)) |
| `webhook:seen:<підпис>` | string | 2 × the window | replay protection: `SET … NX EX` ([step 8](../tutorials/08_security/webhooks.md#change)) |

In the key names, `версія` means "version", `хеш` "hash", `дія` "action", `адреса` "address" and `підпис` "signature". `news:version` is the only key without a TTL, and this is intended: it is the generation number of the cache, not data. In Compose ([step 11](../tutorials/11_compose_deploy/index.md)) Redis starts with the image's settings, that is, with `noeviction` and without `maxmemory`. For an aggregator with a TTL on all data this is enough. If the cache starts to grow, the first step is `maxmemory` and `allkeys-lru`.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a dictionary in process memory as shared state | each process sees only its own; a restart resets it | Redis |
| `SET key value` over a cache | the TTL is erased, the key is permanent | `SET … EX` or `KEEPTTL` |
| `INCR`, then `EXPIRE` separately | a crash between them leaves a key without a TTL | `MULTI` with `EXPIRE … NX`, or `SET key 0 EX … NX` before `INCR` |
| `GET` + `SET` for a counter | lost updates (681 of 2000) | `INCR` / `HINCRBY` |
| a condition inside `MULTI` | the result of `GET` arrives after `EXEC` | `WATCH` or Lua |
| counting on a `MULTI` rollback | some of the commands ran | check types in advance; Lua for logical "all or nothing" |
| `KEYS pattern` in production | Redis stops for the whole pass | `SCAN`; better, keys you do not have to search for |
| `redis.Redis` (synchronous) in `async def` | the event loop is blocked | `redis.asyncio.Redis` |
| a new client for every request | connections are not closed | one client in `lifespan` |
| two `FakeAsyncRedis()` in tests | the test does not see the app's data | a shared `FakeServer` or the same client |
| a queue and a cache in one Redis with `allkeys-lru` | Redis throws out tasks | separate instances, or `volatile-lru` + TTL only on the cache |

## Debugging { #debugging }

- **`redis-cli --raw`** shows Cyrillic as it is, without `\xd0…`. `TTL key`, `TYPE key` and `OBJECT ENCODING key` answer "why did the key not disappear" and "what is in it".
- **`MONITOR`** prints every command the server receives. This shows what the app really does. Do not run it in production: it slows the server down.
- **`SLOWLOG GET 10`** shows commands that ran longer than the threshold (10 ms by default): `KEYS`, big `HGETALL`s and long Lua scripts end up there.
- **`INFO memory`**, **`INFO keyspace`**: how much memory and how many keys are in each database, and how many of them have a TTL (`expires=`).
- **If you suspect a race**, repeat the same scenario on a real Redis, like section 4 of the demo: `fakeredis` will not reproduce it.

## Security { #security }

- **Redis must not be open to the internet.** The image has no password by default: anyone can read the data and wipe it with `FLUSHALL`, and in Redis before version 7 also take over the server through `CONFIG SET` and `MODULE LOAD`. In the News Hub Compose file Redis has no `ports:` and is reachable only in the `backend` network. If you need access from outside, use `requirepass` or ACL and TLS.
- **Keys built from user data** (`rate:<address>`, `cache:<query>`): limit or hash them. A long string from a client takes up memory, and new keys for every request get around the memory limit.
- **Write Lua scripts** with `KEYS`/`ARGV`, do not put data into the text of the script: it is the same injection as in SQL.
- **Do not put secrets and personal data into Redis** without need: RDB snapshots and AOF files lie on disk in plain text.

## Questions { #questions }

1. What will `TTL` return for a key without a lifetime and for a key that does not exist?
2. What happens to the TTL of a cache if you update the value with an ordinary `SET`?
3. Why does `GET` + `SET` lose updates, but `INCR` does not?
4. Will `MULTI`/`EXEC` roll back the other commands if one of them failed?
5. Why can you not do "withdraw if there is enough" in `MULTI`, and what are the two solutions?
6. Why does a test of concurrent requests on `fakeredis` pass even with a non-atomic counter?
7. Why is `KEYS` dangerous in production?
8. Which `maxmemory-policy` do you choose for a Redis cache, and why not for a queue?

??? success "Answers"

    1. `-1` and `-2`.
    2. The TTL is erased: the key becomes permanent. You need `SET … EX` or `KEEPTTL`.
    3. Between the two commands other clients manage to read the old value. `INCR` is one command, and Redis executes commands one at a time.
    4. No. The other commands run, and the faulty one returns an error in the list of results.
    5. Results of commands in `MULTI` arrive only after `EXEC`, so you cannot check the balance in the middle. Solutions: `WATCH` with a retry on `WatchError`, or a Lua script.
    6. `fakeredis` runs a command without giving control back to the event loop, so the clients do not interleave and there is no race.
    7. It walks all keys in one command and blocks the server for all clients during that time.
    8. `allkeys-lru`: a cache can be restored, so throwing out what has not been needed for a while is safe. Tasks cannot be restored: a queue with such a policy will lose them.

## Reference { #reference }

| Task | Command |
|---|---|
| write with a lifetime | `SET key value EX 60` |
| a counter | `INCR key`; with TTL: `INCR` + `EXPIRE key 60 NX` in `MULTI` |
| "only if it does not exist yet" (a lock, "already done") | `SET key 1 NX EX 30` |
| a batch of commands in one exchange | `pipeline(transaction=False)` |
| in a row, with no one else's commands between them | `pipeline()` = `MULTI`/`EXEC` (no rollback) |
| "read and change on a condition" | `WATCH` + retry, or Lua |
| find keys | `SCAN` (`scan_iter`), not `KEYS` |
| the client in FastAPI | one `redis.asyncio.Redis` in `lifespan`, `RedisDep` for endpoints |

## What's next { #next }

[Redis Cache Strategies: Cache-Aside and Invalidation](caching.md): cache-aside, invalidation without `KEYS`, the race between reading and writing, cache stampede.

**Sources:** Redis: [Data types](https://redis.io/docs/latest/develop/data-types/), [Transactions](https://redis.io/docs/latest/develop/interact/transactions/), [Pipelining](https://redis.io/docs/latest/develop/use/pipelining/), [Scripting with Lua](https://redis.io/docs/latest/develop/interact/programmability/eval-intro/), [SET](https://redis.io/docs/latest/commands/set/), [EXPIRE](https://redis.io/docs/latest/commands/expire/), [KEYS](https://redis.io/docs/latest/commands/keys/), [SCAN](https://redis.io/docs/latest/commands/scan/), [Key eviction](https://redis.io/docs/latest/develop/reference/eviction/), [Persistence](https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/), [Security](https://redis.io/docs/latest/operate/oss_and_stack/management/security/); [redis-py: asyncio](https://redis.readthedocs.io/en/stable/examples/asyncio_examples.html); [fakeredis](https://fakeredis.readthedocs.io/); FastAPI: [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/); the [redis image on Docker Hub](https://hub.docker.com/_/redis).
