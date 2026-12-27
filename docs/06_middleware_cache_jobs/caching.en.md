---
title: "Redis Cache Strategies: Cache-Aside and Invalidation"
description: "Cache strategies with Redis and Python: cache-aside, write-through, invalidation by key, version and tags, cache stampede, and working without Redis."
---

# Redis Cache Strategies: Cache-Aside and Invalidation

**In short.** Caching means keeping a ready answer so that it is not computed again. The most common strategy is cache-aside: look in the cache, and if there is nothing, take the data from the database and put it into the cache for a limited time. The main difficulty is resetting the cache in time when the data changes.

> **What you will take away from this chapter.** You will see how a cache makes a slow response instant, and why from that very moment the API may start to lie. First plain Python: `functools.lru_cache` and a dictionary with a time to live. Then a server-side cache in Redis following the cache-aside pattern, three ways to reset it (delete a key, a version, tags), the race between a read and a write, write-through, the cache stampede (a hundred requests for one cold key), running without Redis, and what is worth caching at all. At the end: how all of this is arranged in News Hub and why the Redis client for the cache lives in `app.state`. Code: [`examples/cache_jobs/cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/cache_demo.py), [`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py). Versions: Redis 7.4, redis-py, fakeredis.

## Story: a feed that takes two seconds { #story }

Taras opens the News Hub mobile app and waits. The feed appears after two seconds. He writes to Dmytro: "Users are complaining. Everyone who opens the app sees the same first page. Why compute it from scratch every time?"

Dmytro looks at the log. Indeed: hundreds of identical `GET /api/news` requests arrived within a minute, and each of them went to the database with the same `SELECT`. The database computes the same thing every time, and the answer is the same every time.

??? question "Think: what would you do if you were asked the same thing a hundred times a minute?"
    You would remember the answer and repeat it without working it out again. That is a **cache**: the result of expensive work, saved so that you can give it to the next one who asks the same thing.

    But a second question appears at once: what if the answer changed during that minute? Dmytro fixed a headline, new news was collected, and you keep repeating the old one. The rest of this page is about living with this second question.

## Plain Python first { #plain-python }

Python's standard library already has a cache: the decorator `functools.lru_cache` remembers the result of a function for each set of arguments. Let's try it on a "database" that thinks for 200 ms ([`plain_python_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/plain_python_demo.py), section 3). The strings are Ukrainian: `"Стара назва"` means "old title" and `"Нова назва"` means "new title".

```python title="plain_python_demo.py (excerpt)"
DB = {"news:1": "Стара назва"}


def slow_read(key: str) -> str:
    global DB_READS
    DB_READS += 1
    time.sleep(0.2)                               # the "database" thinks for 200 ms
    return DB[key]


@functools.lru_cache(maxsize=128)
def cached_read(key: str) -> str:
    return slow_read(key)
```

We read three times, then change the "database" and read once more.

??? question "Think: how long will each of the three reads take? And what will `cached_read` return after the new title appears in the database?"
    ```text
    --- 3. кеш простим Python: lru_cache
    1: Стара назва за 200 ms
    2: Стара назва за 0 ms
    3: Стара назва за 0 ms
    звернень до бази: 1 | CacheInfo(hits=2, misses=1, maxsize=128, currsize=1)
    після зміни в базі: з кешу 'Стара назва', у базі 'Нова назва'
    ```

    The first read is a **miss**: the cache is empty, so we had to go to the database. The second and third are **hits**: no database needed. And after the change the cache returns the old title, and will keep returning it as long as the process lives: `lru_cache` has no time to live.

Let's add a time to live ourselves: a dictionary where next to each value lies the moment until which it is fresh (section 4):

```python title="plain_python_demo.py (excerpt)"
class TTLCache:
    def get(self, key: str, now: float) -> str | None:
        item = self.data.get(key)
        if item is None or item[0] <= now:       # missing or expired
            return None
        return item[1]

    def set(self, key: str, value: str, now: float) -> None:
        self.data[key] = (now + self.ttl, value)
```

??? question "Think: a value was written at moment 0 with a TTL of 60 seconds. What will `get` return at seconds 10, 59, 60 and 61?"
    ```text
    --- 4. словник з часом життя (TTL): застаріле зникає само
    t=10 с: Стара назва
    t=59 с: Стара назва
    t=60 с: None
    t=61 с: None
    ```

    Exactly at second 60 the value expires, and the next read goes to the database. Now the cache does not lie forever, but for 60 seconds at most.

What hurts in a cache inside the process, even with a TTL:

- **Every process has its own cache.** Four uvicorn processes mean four separate copies, four misses for the same page and four different "truths" at once ([Redis for an API](redis_basics.md#plain-python)).
- **You cannot reset it from outside.** The endpoint `PATCH /api/news/42` runs in one process, while the stale copies sit in the other three.
- **It is the memory of the API server.** The cache grows with the process, and a restart wipes everything.

## The problem { #problem }

A cache is the simplest way to speed up an API: compute once, then serve from memory. But a cache is a **copy**, and from the first day there are questions that did not exist without it. What to do when the data changes? How to reset a hundred feed keys with different parameters? What happens if a write and a read arrive at the same time? And if a popular key disappears and a hundred requests go to the database together? And what happens to the API when Redis itself is unavailable?

How News Hub caches the feed is shown in [step 4](../tutorials/04_middleware_redis/cache.md). Here we look at the strategies themselves: why that one was chosen and where its limits are.

## How Redis solves it { #solution }

The cache is moved out of the API process into Redis, a memory shared by all processes ([Redis for an API](redis_basics.md#solution)). Then all four processes see the same copy, any of them can reset it, and Redis counts the TTL by itself (`SET … EX 60`).

An analogy: a kitchen where one dish is ordered dozens of times in an evening. The cook prepares a pot and puts it on the serving counter with a sign "cooked at 18:00, serve until 18:30". Waiters take from the pot instead of asking to cook it again. When the cook changes the recipe, they either pour the pot out or hang a new sign "batch No. 2", and nobody uses the old batch any more. This "batch No. 2" is exactly what will be called the cache **version** below.

But Redis removes only the first pain. The questions "when to reset", "what to do about the race" and "what if the cache disappears for everyone at once" remain. That is what the strategies are for.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    C["client"] --> HC["HTTP cache<br>browser, CDN, proxy"]
    HC --> API["API"]
    API --> SC[("server cache<br>Redis")]
    API --> DB[("database<br>source of truth")]

    class C,API step
    class HC,SC warning
    class DB success
```

There are two kinds of cache, and they solve different things:

| | HTTP cache | server-side cache (Redis) |
|---|---|---|
| where it lives | browser, CDN, proxy | next to the API |
| who decides | the client, by `Cache-Control`, `ETag` | the server code |
| what it saves | network and requests to the server altogether | database work and computation |
| reset after a write | impossible: the copy is already in other people's hands, you can only wait for `max-age` | any time: it is your Redis |
| personal data | only `private` or `no-store` | the key must contain the user |

??? question "Think: Taras's browser cached the feed for 5 minutes (`Cache-Control: max-age=300`). Dmytro fixed a mistake in a headline. How can he make Taras's browser forget the old copy?"
    He cannot. The copy sits on Taras's phone, and the server cannot reach it: the browser will not ask the server until `max-age` passes. That is why an HTTP cache is used carefully and for a short time, while a server-side cache is yours and can be reset at any time.

The HTTP cache and `ETag` with `304 Not Modified` are covered in Part I ([Cacheability](../01_http_and_rest/rest_principles.md#caching)). From here on we talk about the server-side cache.

Any strategy answers three questions:

1. **When to fill it?** On a read (cache-aside) or on a write (write-through).
2. **How to reset it?** TTL, deleting a key, a version, tags.
3. **What to do when there is no cache?** A cold key, a stampede, Redis unavailable.

## Cache-aside { #cache-aside }

!!! tip "Interactive diagram"
    [The feed cache in Redis: HIT, MISS, invalidation, Redis unavailable](../interactive/cache_flow.html){ target=_blank }

**Cache-aside** ("a cache on the side") is the most common pattern. The cache stands beside the database, and the code decides when to look there: first ask the cache, and if there is nothing there, compute in the database and put it into the cache. It is the same `lru_cache`, only done by hand and in Redis.

[`examples/cache_jobs/cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/cache_demo.py). The "database" in the demo is a dictionary whose read takes 200 ms and is counted:

```python title="cache_demo.py (excerpt)"
async def cache_aside(r: Redis, db: SlowDB, key: str, ttl: int = 60) -> dict[str, object]:
    cached = await r.get(f"demo:cache:{key}")
    if cached is not None:                            # hit
        return json.loads(cached)
    value = await db.read(key)                        # miss
    await r.set(f"demo:cache:{key}", json.dumps(value, ensure_ascii=False), ex=ttl)
    return value
```

??? question "Think: we read a news item three times, then change it in the database and do nothing to the cache. What will the next reader see?"
    ```text
    --- 1. cache-aside: miss, потім hit
    1: Стара назва за 201 ms
    2: Стара назва за 0 ms
    3: Стара назва за 0 ms
    звернень до бази: 1 | TTL: 60
    --- 2. запис у базу без інвалідації — кеш бреше до кінця TTL
    у базі: Нова назва | з кешу: Стара назва
    ```

    The headings in the output read: "miss, then hit" and "a write to the database without invalidation: the cache lies until the TTL ends". The line below says "in the database: … | from the cache: …".

    The same as with `lru_cache`, with one difference: after 60 seconds Redis deletes the key itself, and the lie ends.

```mermaid
sequenceDiagram
    participant A as API
    participant R as Redis
    participant D as database
    A->>R: GET demo:cache:news:1
    R-->>A: nil (miss)
    A->>D: read (200 ms)
    D-->>A: row
    A->>R: SET … EX 60
    Note over A,R: the next 60 s
    A->>R: GET demo:cache:news:1
    R-->>A: JSON (hit), no database needed
```

The one who reads fills the cache, and only with what is really read. That is why cache-aside is the default strategy. We pay for it with two things: the first read is slow, and after a write the cache lies until it is reset or the TTL passes.

**A TTL is mandatory, even if invalidation is set up.** It limits the damage from anything that goes wrong: a forgotten invalidation, a mistake in a key, the race from the next section. How many seconds of staleness are acceptable is a business decision. A news feed a minute behind is fine, an account balance is not.

## Invalidation { #invalidation }

**Invalidation** means resetting the cache after the data has changed. For one news item it is simple: one key, one `DEL`. But the feed `GET /api/news?page=&category=` produces as many keys as there are parameter combinations, and after a write you have to reset them all.

The demo puts 9 feed pages into the cache (3 pages × 3 categories) and tries to reset them in three ways. The first is to delete the key of the first page, because "a news item appears at the top". The second is a **version**: a generation number built into every key. The third is **tags**: a set of keys per category.

```python title="cache_demo.py (excerpt): version"
async def versioned_key(p: dict[str, object]) -> str:
    version = await r.get("demo:news:version") or "0"
    return f"demo:news:v{version}:list:{p['page']}:{p['category']}"

await r.incr("demo:news:version")     # invalidation: old keys simply stop being read
```

```python title="cache_demo.py (excerpt): tags"
async with r.pipeline(transaction=True) as pipe:          # write to the cache + register the key in a tag
    pipe.set(key, "[...]", ex=60)
    pipe.sadd(f"demo:tag:{p['category']}", key)
    pipe.expire(f"demo:tag:{p['category']}", 60)
    await pipe.execute()
```

??? question "Think: after a `DEL` of one key, how many stale pages remain? And after an `INCR` of the version, how many old keys will still lie in memory?"
    ```text
    --- 3. інвалідація стрічки з багатьма комбінаціями параметрів
    DEL demo:list:1:all — лишилось застарілих ключів: 8 з 9
    INCR версії — влучань у кеш після запису: 0; старих ключів у пам'яті до кінця TTL: 9
    тег sport скинуто: видалено 3 ключі, лишились 6 — інші категорії не зачеплено
    ```

    The output says: "DEL of one key left 8 stale keys out of 9"; "after INCR of the version there were 0 cache hits after the write, and 9 old keys stay in memory until the TTL ends"; "tag sport reset: 3 keys deleted, 6 left, other categories untouched".

    `DEL` removed one page out of nine, and the other eight lie. The version reset everything with one command: no old key is read any more. But the old keys themselves did not go anywhere: all 9 lie in memory until the TTL removes them. Tags reset only the `sport` category and did not touch the others.

Why does a version work although it deletes nothing? Because the key is **computed** from the version. After `INCR` the reader builds the key `v1:…`, which does not exist yet: a miss, fresh data from the database. Nobody will ask for the old `v0:…` again, and in 60 seconds Redis removes it by itself. This is the "batch No. 2" sign from the kitchen.

| Method | How | Pros | Cons |
|---|---|---|---|
| TTL only | do nothing, wait | the simplest | data is stale for up to `TTL` seconds |
| `DEL` of a key | delete after a write | precise | you must know **all** the keys; for the feed 8 out of 9 were left |
| `SCAN` + `DEL` by pattern | find and delete | you don't need to know the keys | a pass over the whole database on every write ([`SCAN` instead of `KEYS`](redis_basics.md#scan)) |
| **version** | a generation number in the key; a write does `INCR` | one command, resets everything; [has no race with writes](#race) | old keys take memory until the TTL; resets **everything**, even what did not change |
| tags | a set of keys per tag; reset with `SMEMBERS` + `DEL` | resets only the needed part | you have to maintain the sets; the same race as with `DEL` |

One more classic option is a version **per entity** (`news:42:version`) for caching individual cards. A write of news item 42 resets only that one, and the feed separately.

## The read and write race { #race }

The sneakiest flaw of cache-aside. A reader got a miss and went to the database. While it is reading, a writer changes the database and deletes a key that does not exist yet. Then the reader writes the **old** value into the cache, and it lives until the TTL ends.

```python title="cache_demo.py (excerpt)"
async def reader() -> None:
    k = await key()                           # the key (and version) is fixed BEFORE reading the database
    if await r.get(k) is None:
        value = await db.read("news:1")       # reads «Стара назва» (old title), 200 ms
        await r.set(k, json.dumps(value, ensure_ascii=False), ex=60)

async def writer() -> None:
    await asyncio.sleep(0.05)                 # the reader is already in the database
    await db.write("news:1", title="Нова назва")
    if strategy == "DEL":
        await r.delete("demo:cache:news:1")   # nothing is cached yet, nothing to delete
    else:
        await r.incr("demo:v:version")
```

??? question "Think: the reader started reading the database at 0 ms, the writer changed it and reset the cache at 50 ms, the reader wrote its result into the cache at 200 ms. What will the next readers find in the cache, with `DEL` and with a version?"
    ```text
    --- 4. гонитва читання й запису: DEL проти версії
    DEL     у базі: Нова назва | у кеші для наступних читачів: Стара назва
    версія  у базі: Нова назва | у кеші для наступних читачів: (порожньо — наступний читач піде в базу)
    ```

    In the output, `у базі` means "in the database", `у кеші для наступних читачів` means "in the cache for the next readers", `версія` means "version", and `(порожньо — наступний читач піде в базу)` means "(empty: the next reader will go to the database)".

    With `DEL` the writer deleted an empty spot, and the reader put the old value there afterwards. With a version the reader put the old value under the key `v0`, which nobody reads after the `INCR`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T0 ["0 ms: reader"]
        direction LR
        r1["key: v0:news:1<br>GET → miss"] --> r2["reads the database<br>«Стара назва»"]
    end
    subgraph T1 ["50 ms: writer"]
        direction LR
        w1["UPDATE in the database"] --> w2{"how does it reset?"}
        w2 -- "DEL" --> w3["DEL news:1<br>no key yet"]
        w2 -- "version" --> w4["INCR → v1"]
    end
    subgraph T2 ["200 ms: the reader writes"]
        direction LR
        s1["SET … «Стара назва»"]
    end
    subgraph T3 ["the next readers"]
        direction LR
        n1["DEL: they read news:1<br>«Стара назва» until the TTL ends"]
        n2["version: they read v1:news:1<br>miss → fresh data"]
    end
    T0 --> T1 --> T2 --> T3

    class r1,r2,w1,s1 step
    class w2 decision
    class w3,n1 error
    class w4,n2 success
```

A version protects from this race because the reader fixed the key **before** reading the database. Its stale write landed under the old version, which nobody reads any more.

??? question "Think: what if you increase the version in the `PATCH` endpoint, before the database transaction is committed (COMMIT)?"
    Then the race comes back from the other side. A parallel reader already sees the **new** version, gets a miss, goes to the database and reads the **old** data, because the change is not committed yet. The old value lands under the new version and lives until the TTL ends.

Hence the second half of the rule: the version is increased **after the COMMIT**, not in the endpoint before it. In News Hub a middleware does this: it receives the response when the COMMIT has already happened ([step 4](../tutorials/04_middleware_redis/cache.md#commit)).

## Write-through { #write-through }

The opposite approach: the **write** updates the cache. First the change in the database, then the new value in the cache. The cook does not wait for a waiter to come with an empty plate, but puts a new pot on the counter right away.

??? question "Think: a write now does two things, to the database and to the cache. What becomes slower, and what becomes faster?"
    ```text
    --- 5. write-through: запис оновлює і базу, і кеш
    запис зайняв 201 ms (база + кеш) | читання після запису: Назва після редагування | звернень до бази при читанні: 0
    ```

    The output says: "the write took 201 ms (database + cache) | read after the write: title after editing | database calls during the read: 0".

    The write became a little longer (there is also a `SET` into the cache), but the first read after it is already a hit with fresh data.

| | cache-aside | write-through |
|---|---|---|
| who fills it | a read (miss) | a write |
| the first read after a write | slow | fast |
| write | fast | slower: also the cache |
| in the cache | only what is read | everything that was written, even if nobody reads it |
| for aggregates (feed, statistics) | natural | hard: what exactly to recompute after one write? |

Write-through suits the cache of a **single entity** that is often read right after a write (a profile, settings). For a feed with filters and statistics with `GROUP BY` you don't know what to recompute, so there it is cache-aside with a version. There is also **write-behind**: the write goes into the cache first, and into the database later, in a batch. It is fast, but the cache temporarily becomes the source of truth, and a crash of Redis loses writes. For an API with a database this is rarely justified.

## Cache stampede { #stampede }

A popular key disappeared (the TTL passed, a version reset it), and a hundred concurrent requests got a miss. All of them go to the database together, that is, exactly when the cache is needed most. This is a **cache stampede**: like a crowd that rushes to a single ticket window at once, because the "closed" sign has just been taken down.

The demo sends 50 concurrent requests for a cold key in three ways. Without protection. With **single-flight**: within a process the first request computes, and the rest wait for the same result. And with a **lock in Redis**: the one who set the key first with `SET … NX` computes:

```python title="cache_demo.py (excerpt): lock in Redis"
for _ in range(100):
    cached = await r.get("demo:cache:news:1")
    if cached is not None:
        return
    if await r.set("demo:lock:news:1", "1", nx=True, ex=5):   # only one gets the lock; 5 s in case the owner crashes
        try:
            value = await db.read("news:1")
            await r.set("demo:cache:news:1", json.dumps(value, ensure_ascii=False), ex=60)
        finally:
            await r.delete("demo:lock:news:1")
        return
    await asyncio.sleep(0.02)                                 # the rest wait and read the cache again
```

??? question "Think: how many times will each method call the database?"
    ```text
    --- 6. cache stampede: 50 одночасних запитів на холодний ключ
    без захисту    звернень до бази: 50 | усі 50 відповіли за 212 ms
    single-flight  звернень до бази:  1 | усі 50 відповіли за 202 ms
    Redis-замок    звернень до бази:  1 | усі 50 відповіли за 231 ms
    ```

    (The output is from a real Redis; on `fakeredis` the number of calls is the same. The rows of the output are: `без захисту` = "no protection", `single-flight`, `Redis-замок` = "Redis lock"; `звернень до бази` = "database calls", `усі 50 відповіли за` = "all 50 answered in".)

    Without protection there are 50 identical requests to the database. The demo "database" is a dictionary, and it cannot be overloaded, so the time hardly differs. A real database under 50 concurrent heavy `SELECT`s would slow down for everyone. Both protections bring the load down to one call. The lock is a little slower: the other requests learn that the cache is ready by polling every 20 ms.

| Protection | How | Limit |
|---|---|---|
| **single-flight** | in the process: the first request computes, the rest wait for the same `Future` | only within one process; 4 uvicorn processes make 4 calls |
| **`SET NX EX` lock** | between processes: the one who took the lock computes | waiting by polling; the lock TTL must be longer than the computation time |
| **TTL jitter** | `ex=60 + random.randint(0, 12)` | keeps keys created together from disappearing together |
| **early refresh** | recompute shortly before the TTL ends (with a probability that grows towards the end) | more complex; the computation time must be stored in the entry |
| **serve stale** | keep the value longer than the "freshness" TTL, serve the old one and refresh in the background | the client sees old data for a while |

??? question "Think: after warming up the cache, 1000 keys were created at the same time, each with `ex=60`. What happens exactly a minute later?"
    All 1000 disappear in the same second, and the requests for them go to the database together: a mass stampede. TTL jitter cures this:

    ```text
    --- 7. розкид TTL: ключі, створені разом, не мають зникати разом
    TTL 60 для всіх: різних моментів зникнення 1 | 60 + randint(0, 12): 13 (від 60 до 72 с)
    ```

    The output says: "TTL 60 for all: 1 distinct moment of disappearance | 60 + randint(0, 12): 13 (from 60 to 72 s)".

    Instead of one instant there are 13 different seconds, and the load is spread out.

The lock in the demo is released with a plain `DEL`. If the computation takes longer than 5 seconds, the lock expires, another request takes it, and the first one deletes **someone else's** lock. It is safer to use a random token as the value and delete only your own (`redis.lock()` in redis-py does exactly that), or a computation that is guaranteed to be shorter than the lock TTL.

## When Redis is unavailable { #redis-down }

Redis is a separate server, and it can crash, restart or become unreachable because of the network.

??? question "Think: Redis does not answer. What should happen to `GET /api/news`: a `500`, or a slow but correct response from the database?"
    If the cache only speeds things up, the right answer is a slow response from the database. The demo shows both variants:

    ```text
    --- 8. Redis недоступний: кеш — прискорення, а не умова роботи
    cache-aside без обробки → ConnectionError — запит упаде з 500
    з try/except RedisError → Стара назва з бази
    ```

    The output says: "cache-aside without handling → `ConnectionError`: the request fails with 500" and "with `try/except RedisError` → the old title from the database".

An unavailable cache is just a miss. A `try/except RedisError` around `get` and `set` keeps the API working, more slowly, but working. Always with `socket_connect_timeout`: without a timeout the request hangs until the OS gives up. Invalidation after the COMMIT is the same: the record is already in the database, and the client must get a `201`, not a `500`. While Redis is down nobody reads the cache, and after it comes back the old keys live no longer than the TTL. This is how `NewsCache` in News Hub works ([step 4](../tutorials/04_middleware_redis/cache.md#redis-down)): every Redis error is a `WARNING` in the log and a miss, and after the first error the other calls in the same request no longer touch Redis.

For limits and queues the decision is different, and it is a deliberate one: "Redis is unavailable, let everyone through" switches the protection off exactly when something has gone wrong. So the policy is chosen explicitly for each action: a `503`, or letting through with a log record ([Rate limit](rate_limiting.md#security)).

## What to cache { #what-to-cache }

| Cache | Don't cache |
|---|---|
| expensive reads that are often repeated with the same parameters | arbitrary queries with a huge number of variants (the `?q=` search): there are as many keys as there are requests |
| a ready serialized response (a JSON string) | ORM objects: they are tied to a session and cannot be serialized |
| results of paid external calls (LLM) by a hash of the input | errors (`404`, `422`) without a separate short TTL: a news item created a second later would look missing |
| public data | personal data in a key without the user: you would give one user another user's data |

??? question "Think: a database query takes 3 ms, a read from Redis takes 1 ms. Is it worth caching?"
    Almost certainly not. The gain is 2 ms, and the price is the question "is the data fresh?", invalidation and one more server that can crash. Before you add a cache, **measure**. A cache is justified where a read is expensive (hundreds of milliseconds, a `GROUP BY` over the whole table, a paid LLM call) and often repeated.

## In News Hub { #news-hub }

[`steps/04_middleware_redis/news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/cache.py) is cache-aside with a version:

- the key is `news:v<version>:<name>:<sha1 of the parameters>`, TTL 60 s, the cache holds ready JSON, and there is an `X-Cache: HIT/MISS` header;
- invalidation is `INCR news:version` in the `invalidate_cache` middleware, **after** the COMMIT and only for successful writes ([step 4](../tutorials/04_middleware_redis/cache.md#invalidation));
- the background collection task does its own COMMIT and `invalidate()` ([step 4](../tutorials/04_middleware_redis/background_jobs.md#run-job)).

The `GET /api/news` endpoint follows the same scheme as `cache_aside` from the demo, only the key is built from all the request parameters:

```python title="steps/04_middleware_redis/news_hub/api.py (excerpt)"
key = await cache.key("list", {"skip": skip, "limit": limit, "category": category,
                               "source": source, "lang": lang or ""})
if (cached := await cache.get(key)) is not None:
    return cached_json(cached, "HIT")                       # no database needed
rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
await cache.set(key, payload)
return cached_json(payload, "MISS")
```

??? question "Think: `NewsCache` is needed in three different places: the `GET /api/news` endpoint, the `invalidate_cache` middleware and the background collection task. Where does each of them get the Redis client?"
    From one and the same object, which `lifespan` creates once at startup and puts into `app.state.redis`:

    - the **endpoint** receives it through a dependency: `CacheDep` → `RedisDep = Annotated[Redis, Depends(get_redis)]`, and `get_redis(request)` returns `request.app.state.redis`;
    - the **middleware** has no dependencies (it runs before routing), so it calls `get_redis(request)` directly;
    - the **background task** runs after the response, outside `Depends`, so the endpoint passes the client to it as an argument.

    That is why in steps 4–12 the Redis client deliberately lives in `app.state`, and not only in a dependency with `scope="lifespan"`, like the storage in step 1: only endpoints see a dependency, while the cache is needed by all three ([Redis for an API](redis_basics.md#client), [Dependencies: Lifetime and Limits](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)).

What from this page applies to News Hub:

| Property | In News Hub |
|---|---|
| read and write race | closed by the version: `key()` reads the version before the repository |
| old keys | stay for up to 60 s after each write; for an aggregator that is not much |
| stampede | no protection; a concurrent miss of the feed means several identical `SELECT`s, which is acceptable for a 60-second TTL and an aggregator |
| TTL jitter | none: all feed keys after a write are created at different times, so disappearing at once is unlikely |
| Redis unavailable | a miss: `NewsCache` catches `RedisError`, writes a `WARNING`, the feed comes from the database, a write answers `201`; the same for `AnalysisCache` ([step 7](../tutorials/07_llm_api/db_cache_cost.md#cache)). `/health/ready` honestly says `503` meanwhile |
| HTTP cache | News Hub does not set `Cache-Control`/`ETag` |

`AnalysisCache` caches by a **hash of the text**, not by the news id, with a TTL of 7 days: the same headline, after being deleted and collected again, does not cost one more paid LLM call.

## Common mistakes { #mistakes }

| Mistake | Consequence | How to do it right |
|---|---|---|
| a cache without a TTL | stale data forever, memory grows | a TTL on every entry, even with invalidation |
| `DEL` of one key for a feed with parameters | the other combinations lie until the TTL | a version or tags |
| `KEYS news:*` + `DEL` | Redis stops for the pass | a version |
| invalidation before the COMMIT | old data under the new version | after the COMMIT (a middleware, as in News Hub) |
| a key without the request parameters | `?page=2` gets the first page | all parameters that affect the response in the key |
| a key without the user for personal data | a user sees someone else's data | the user (or role) in the key; better not to cache |
| caching `None` and then checking `if cached:` | an empty answer counts as a miss every time | a separate "nothing there" marker with a short TTL |
| the same TTL for a batch of keys | they disappear at once, a stampede | TTL jitter |
| the cache goes down together with Redis | a `500` instead of a slow response | `try/except RedisError` and timeouts |
| `lru_cache` or a dictionary as a cache in several processes | every process has its own copy, you cannot reset them all | Redis |

## Debugging { #debugging }

- **The `X-Cache: HIT/MISS` header** (as in News Hub) shows in `curl -i` and DevTools where the response came from.
- **The hit ratio** is in `INFO stats`: `keyspace_hits` and `keyspace_misses`. A low ratio means that the keys are too specific or the TTL too short.
- **"The data does not update"**: run `redis-cli GET news:version` before and after a write. If it did not change, invalidation did not run (an error, a `4xx`, another path).
- **"Sometimes old data"**: look for a race, that is, invalidation before the COMMIT or `DEL` instead of a version.
- **A stampede** is visible in the database log: a burst of identical queries right after a write or the end of a TTL.

## Security { #security }

- **Personal data in a shared cache** is the most common leak through a cache. Either the user goes into the key, or don't cache at all. For the HTTP cache use `Cache-Control: private` or `no-store` ([Part I](../01_http_and_rest/rest_principles.md#security)).
- **Cache poisoning**: if the response depends on a header (`Host`, `Accept-Language`) that is not in the key, an attacker puts their version into the cache for everyone with a single request.
- **Hash keys made from arbitrary input** (like the `sha1` of the parameters in News Hub). This limits the key length and keeps foreign characters out of key names.
- **A cache as a DoS amplifier**: requests with unique parameters always miss and fill up the memory. You need parameter limits (`limit ≤ 100`), a rate limit and `maxmemory`.

## Questions { #questions }

1. How does an HTTP cache differ from a server-side one, and why can't an HTTP cache be reset after a write?
2. Why does a cache need a TTL even with invalidation?
3. How do you reset the feed cache with all parameter combinations without `KEYS`?
4. Describe the race "the reader got a miss, the writer deleted the key". Why does a version protect from it?
5. When is write-through better than cache-aside?
6. What is a cache stampede, and how does single-flight differ from a lock in Redis?
7. What should an API do if the Redis cache is unavailable? And the rate limit?
8. Why is `lru_cache` not suitable as a cache for an API running in four processes?

??? success "Answers"

    1. An HTTP cache lives in the browser, CDN and proxies, and the client manages it by headers. A server-side cache lives next to the API, and the code manages it. A copy in an HTTP cache is already in other people's hands, so you can only wait for `max-age`.
    2. A TTL limits the damage from anything that goes wrong: a forgotten invalidation, a race, a mistake in a key.
    3. With a version: a number in every key, and a write does `INCR`. Old keys stop being read, and the TTL removes them.
    4. The reader read the old value from the database, the writer changed the database and deleted a key that did not exist yet, the reader wrote the old value. With a version the reader puts the old value under the old version, which nobody reads any more.
    5. For a single entity that is often read right after a write, and when the write can afford to be slower.
    6. A concurrent miss of a popular key: all requests go to the database together. Single-flight merges requests only within one process, while a `SET NX EX` lock works across all processes and servers.
    7. The cache: work without it, treating unavailability as a miss (`try/except RedisError` and timeouts). The limit: a deliberate decision (`503`, or let through with a log), because "let everyone through" switches the protection off.
    8. Every process has its own copy: four misses instead of one, and the cache can be reset after a write only in the process that handled the write. The other three keep serving old data.

## Reference { #reference }

| Task | How |
|---|---|
| read with a cache | cache-aside: `GET`; miss → database → `SET … EX ttl` |
| reset a feed with many parameters | a version in the key + `INCR` after the COMMIT |
| reset a part | tags: `SADD tag key`, then `SMEMBERS` + `DEL` |
| fresh right after a write | write-through (for single entities) |
| protection from a stampede | single-flight in the process, `SET lock NX EX` between processes, TTL jitter |
| Redis unavailable | `try/except RedisError` + `socket_connect_timeout`: the cache is a miss; `WARNING … Redis недоступний` ("Redis is unavailable") in the log |

## What's next { #next }

[Rate limit](rate_limiting.md) is the second main way to use Redis in an API: algorithms, atomicity, the client key behind a proxy.

**Sources:** Redis — [Caching](https://redis.io/solutions/caching/), [SET (NX, EX)](https://redis.io/docs/latest/commands/set/), [Distributed locks](https://redis.io/docs/latest/develop/use/patterns/distributed-locks/); [redis-py — Lock](https://redis.readthedocs.io/en/stable/lock.html); Python — [functools.lru_cache](https://docs.python.org/3/library/functools.html#functools.lru_cache); AWS — [Caching best practices](https://aws.amazon.com/caching/best-practices/); Vattani, Chierichetti, Lowenstein — [Optimal Probabilistic Cache Stampede Prevention](https://www.vldb.org/pvldb/vol8/p886-vattani.pdf) (VLDB 2015); [RFC 9111 — HTTP Caching](https://www.rfc-editor.org/rfc/rfc9111); MDN — [HTTP caching](https://developer.mozilla.org/en-US/docs/Web/HTTP/Caching).
