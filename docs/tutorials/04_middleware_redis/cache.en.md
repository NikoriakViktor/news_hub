---
title: "FastAPI Cache Invalidation in Redis: Version Keys and INCR"
description: "A FastAPI response cache in Redis: a key from the parameters, TTL, the X-Cache header, invalidation by version with INCR after COMMIT, and Redis failures."
---

# FastAPI Cache Invalidation in Redis: Version Keys and INCR

**In short.** The simplest way to reset the whole cache of a list is to add a version number to the key and increase it with `INCR` after a write. Nobody reads the old keys any more, and TTL removes them. Do it only after `COMMIT`, otherwise old data gets into the cache again.

> Step 4 · section 2 of 4. Code: [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/cache.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py).
> Theory: [Part VI. Middleware, Cache and Background Tasks](../../06_middleware_cache_jobs/README.md).

> **What you will take away from this section.** You will learn to serve repeated reads of the feed without the database, from a cache in Redis. You will understand what **cache-aside**, **hit** and **miss** are, why every cache entry needs a **TTL** and how to build a key from the request parameters. And most important, how to "forget" the outdated feed after a write: not by deleting keys but by increasing the cache **version**, and exactly **after COMMIT**. You will see all of this on a real Redis 7.

## Story: a feed computed hundreds of times { #task }

The aggregator works. The bot and the news page ask for the feed every minute, and every new visitor opens it a few more times. In an hour `GET /api/news` arrives hundreds of times. And the news changed only once in that hour, during a collection.

`GET /api/news` and `/api/news/stats` read the same data hundreds of times, while it changes only during a collection or an edit. Every read is an SQL query, and for `stats` it is three `GROUP BY` queries as well.

`GROUP BY` is SQL grouping: the database counts the news separately for every category, language and source. Hundreds of times the database counts the same thing and gets the same result.

The obvious idea is to remember the answer and serve it again. But then a second problem appears. An editor added a news item by hand through `POST /api/news`. If we serve the remembered feed, the new item is not in it. The editor refreshes the page once, twice, and writes: "The news item has disappeared."

We have to serve repeated reads without the database and still not show an outdated feed after a write.

??? question "Think: you have remembered the response of `GET /api/news`. Which two questions do you have to solve so that this “memory” does not become a problem?"
    1. **How long do you trust the copy?** A copy may become outdated even if we never learn about it. We need a limit after which the copy disappears by itself.
    2. **How do you forget the copy right after a write?** Waiting until it becomes outdated on its own is bad: the editor wants to see their news now.

    These two questions are the whole difficulty of caching. TTL solves the first one, the cache version solves the second.

## Idea: an information desk with cards { #cache-aside }

!!! tip "Interactive diagram"
    [The feed cache in Redis: HIT, MISS, invalidation, Redis unavailable](../../interactive/cache_flow.html){ target=_blank }

Picture an information desk. People keep asking the clerk the same thing: "What is the train timetable to Kyiv?" Every time the clerk goes to the archive, looks for the table and copies it out. That takes long.

A clever clerk does it differently. The first time they go to the archive, copy the answer onto a **card** and put it on the desk. To the next visitor they simply show the card. The archive is not needed.

On every card they write "valid until 10:01". After that time the card is thrown away, even if nobody said the timetable had changed. And when the timetable really changes, the clerk does not go through all the cards on the desk. They just write "edition no. 2" on the board. Nobody takes the cards marked "edition no. 1" any more.

Let's translate this into the language of caching:

| At the desk | In the cache |
|---|---|
| the archive | the database |
| a card on the desk | an entry in the cache (in Redis) |
| the note on the card "what exactly was asked" | the cache **key** |
| "valid until 10:01" | **TTL**, the time to live of the entry |
| there is a card, show it | **hit** |
| there is no card, go to the archive | **miss** |
| "edition no. 2" on the board | the cache **version** |

A **cache** is a copy of a result that is kept nearby so as not to compute it again. It is always only a copy. The real data is in the database.

**Cache-aside**: the application itself decides when to read the cache and when to fill it.

1. Look for the answer in the cache by its key.
2. It is there (**hit**): return it, the database is not needed.
3. It is not (**miss**): compute from the database, put it into the cache **with a TTL** and return it.

"Aside" means that the cache does not stand between the application and the database. The database knows nothing about the cache. The application itself looks into the cache, goes to the database and puts the result into the cache.

??? question "Think: why have a TTL if we will “forget” the cache after every write anyway?"
    Because invalidation is code, and code may fail to work. A write could bypass the API (somebody changed the database by hand), the process could crash between COMMIT and invalidation. Without a TTL such a copy would stay forever.

    The TTL is insurance: even the worst invalidation mistake corrects itself after TTL seconds.

A TTL is obligatory: a cache is a copy, and it becomes outdated. The TTL limits how much: here 60 seconds is the most the feed can "lag behind" the database, even if invalidation did not work for some reason.

### Redis: the commands we need { #redis-commands }

We keep the cache in **Redis**. It is a separate server that stores "key → value" pairs in memory. A key is a string, for example `news:version`. A value is also a string (or a number that Redis can increase). Redis deletes a key itself when its TTL runs out.

Five commands are enough for this page:

| Command | What it does | Where in the code |
|---|---|---|
| `GET key` | returns the value or "nothing" (`None` in Python) | `cache.get(key)`, reading the version |
| `SET key value EX 60` | writes a value with a TTL of 60 seconds | `cache.set(key, payload)` |
| `INCR key` | increases the number by 1 and returns the new one; if the key was missing, it counts as `0` | `cache.invalidate()` |
| `TTL key` | how many seconds the key has left to live | a manual check |
| `KEYS pattern` | all keys matching a pattern | only for looking around, not in the code |

`TTL` returns more than seconds. There are two special values. Let's check on Redis 7:

```python
import asyncio

from redis.asyncio import Redis


async def ttl_demo() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    await redis.set("demo:with_ex", "[...]", ex=60)
    await redis.set("demo:no_ex", "[...]")
    print("з EX:  ", await redis.ttl("demo:with_ex"))
    print("без EX:", await redis.ttl("demo:no_ex"))
    print("немає: ", await redis.ttl("demo:missing"))
    await redis.delete("demo:with_ex", "demo:no_ex")
    await redis.aclose()


asyncio.run(ttl_demo())
```

??? question "Think: what will `TTL` print for a key without `EX` and for a key that does not exist?"
    In the output `з EX` means "with EX", `без EX` "without EX", `немає` "does not exist":

    ```text
    з EX:   60
    без EX: -1
    немає:  -2
    ```

    `-1`: the key exists but has no time to live, so it will live forever. `-2`: there is no key at all. Remember `-1`: it is the sign of a trap we will come back to ([case 1](#forever-key)).

## Change 1: a Redis client in `lifespan` { #client }

To talk to Redis the application needs a **client**, an object that holds a connection to the Redis server and sends commands to it. It is created once for the whole time the server runs:

```python title="news_hub/cache.py (fragment)"
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_CONNECT_TIMEOUT = 2.0         # seconds: Redis on another machine does not answer — do not wait for minutes


def make_redis(url: str = REDIS_URL) -> "Redis":
    if url.startswith("fakeredis://"):
        import fakeredis
        return fakeredis.FakeAsyncRedis(decode_responses=True)
    return Redis.from_url(url, decode_responses=True, socket_connect_timeout=REDIS_CONNECT_TIMEOUT)


def get_redis(request: Request) -> "Redis":
    redis: Redis = request.app.state.redis
    return redis
```

```python title="news_hub/api.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.redis = make_redis()       # the tables are created by a migration: alembic upgrade head
    yield
    await app.state.redis.aclose()       # after the stop — close the connection to Redis
    await engine.dispose()               # and the database connection pool
```

Line by line:

1. `REDIS_URL` is the address of Redis from an environment variable. `redis://localhost:6379/0` means: a server on this computer, port 6379, database number 0.
2. `make_redis` creates the client. If the address starts with `fakeredis://`, it takes a Redis in the memory of the process instead of a real server.
3. `lifespan` is code that FastAPI runs once at startup (before `yield`) and once at shutdown (after `yield`).
4. `app.state.redis`: the client lies in the application state, available from every request.
5. `get_redis(request)` is a dependency: it takes the client from the application state for an endpoint.
6. After `yield`, close the connection to Redis and the database connection pool.

??? question "Think: why not simply create the client as a module global, `redis = Redis.from_url(...)`? It is shorter."
    A global variable is hard to replace and impossible to close at the right time:

    - **tests** want `fakeredis`, not a real server. The `get_redis` dependency is replaced with one line of `dependency_overrides`, a global variable is not;
    - **server shutdown**: in `lifespan` there is a place "after `yield`" where the client is closed. A global variable has no such place, the connections are simply cut off.

The same pattern as the storage in step 1: a resource for the whole run of the server is created in `lifespan`, lies in `app.state`, and endpoints get it through `Depends(get_redis)`. Typical starter code keeps the client in a module global, and such a client can be neither replaced in tests nor closed at shutdown.

| Code | What it means |
|---|---|
| `redis.asyncio.Redis` | an asynchronous client: every command is an `await`, the event loop is not blocked |
| `decode_responses=True` | Redis returns `str`, not `bytes` |
| `Redis.from_url(...)` | the client keeps a connection pool; create it once, not on every request |
| `socket_connect_timeout=2.0` | Redis does not answer: an error after 2 s instead of endless waiting; what the cache does next is in [Redis unavailable](#redis-down) |
| `fakeredis://` | `FakeAsyncRedis`, a Redis in the memory of the process with the same commands; `conftest.py` puts it into `REDIS_URL` before importing `news_hub` |

A **connection pool** is a set of already open connections to Redis that the client hands out to commands in turn. Opening a connection is an exchange of messages over the network; doing it on every request would cost more than the `GET` command itself.

## Change 2: `NewsCache` { #news-cache }

All the cache logic is in one class. Endpoints do not know how the keys and the TTL work. They only say "give me" and "put this":

```python title="news_hub/cache.py (fragment)"
class NewsCache:
    """Cache-aside: GET → found (hit) — return it; missing (miss) — compute, SET with TTL, return.

    Redis unavailable → every method behaves like a miss: key() gives a key, get() — None, set() and
    invalidate() do nothing. One instance — for one request (Depends), and key() is always the first
    call, so after its error get() and set() in this request no longer touch Redis.
    """

    TTL = 60                        # seconds: how far the feed may "lag behind" the database
    VERSION_KEY = "news:version"

    def __init__(self, redis: "Redis") -> None:
        self._redis = redis
        self.available = True

    def _down(self, action: str, error: RedisError) -> None:
        self.available = False
        logger.warning("кеш: Redis недоступний (%s), працюємо без кешу: %s", action, error)

    async def key(self, name: str, params: dict[str, Any]) -> str:
        version = "0"
        try:
            version = _text(await self._redis.get(self.VERSION_KEY)) or "0"
        except RedisError as error:
            self._down("версія", error)
        digest = hashlib.sha1(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
        return f"news:v{version}:{name}:{digest}"

    async def get(self, key: str) -> str | None:
        if not self.available:
            return None
        try:
            return _text(await self._redis.get(key))
        except RedisError as error:
            self._down("GET", error)
            return None

    async def set(self, key: str, payload: str) -> None:
        if not self.available:
            return
        try:
            await self._redis.set(key, payload, ex=self.TTL)
        except RedisError as error:
            self._down("SET", error)

    async def invalidate(self) -> int | None:
        """A new version — none of the old cache keys is read any more. None — Redis is unavailable."""
        try:
            version: int = await self._redis.incr(self.VERSION_KEY)
        except RedisError as error:
            self._down("інвалідація", error)
            return None
        return version
```

Method by method:

- `key(name, params)` builds the key. First it reads the current version (`GET news:version`; if there is no key yet, `"0"`). Then it turns the parameters into JSON and takes a SHA-1 **hash** of it.
- `get(key)` reads the ready response or `None`.
- `set(key, payload)` stores the response **with a TTL** of 60 s (`ex=self.TTL` is the `EX 60` from the command table).
- `invalidate()` is `INCR news:version`: a new version.
- `except RedisError` in every method and the `available` flag: without Redis the cache becomes a miss, not a `500`. Why, and what the client sees then, is in the section [Redis unavailable](#redis-down).

A **hash** is a short "fingerprint" of data: the same text always gives the same hash, different text gives a different one. We take the first 12 characters to keep the key short. `_text` is a small helper: it turns `bytes` into `str` in case Redis returns bytes. (The warning strings in the code are Ukrainian: "cache: Redis is unavailable (…), working without the cache"; `версія` is "version", `інвалідація` is "invalidation".)

??? question "Think: why `sort_keys=True` in `json.dumps`? The parameters are the same, how could the key differ?"
    It could. `json.dumps({"lang": "uk", "limit": 3})` and `json.dumps({"limit": 3, "lang": "uk"})` give **different** strings, because the order of the fields in the dictionary differs. Different strings, different hashes: two cache entries for one and the same request.

    `sort_keys=True` sorts the fields by name before the conversion. Then the order in which the parameters arrived does not matter.

A key looks like `news:v1:list:c2e167a04a88`:

| Part | Where from | Why |
|---|---|---|
| `news:` | prefix | all keys of the news cache in one "namespace" |
| `v1` | the value of `news:version` (`0` if there is no key) | [invalidation](#invalidation) without deleting keys |
| `list` / `stats` | which endpoint | different responses, different keys |
| `c2e167a04a88` | the first 12 characters of the SHA-1 of the parameters in JSON | different filters, different entries; `sort_keys=True`, so the order of parameters does not matter |

Let's check which keys `NewsCache` builds. The parameters are the same ones that `list_news` passes for `?lang=uk&limit=3` (the rest are default values). Redis is `fakeredis`, run from the step folder:

```python
import asyncio

import fakeredis

from news_hub.cache import NewsCache


async def keys() -> None:
    cache = NewsCache(fakeredis.FakeAsyncRedis(decode_responses=True))
    params = {"skip": 0, "limit": 3, "category": "", "source": "", "lang": "uk"}
    print(await cache.key("list", params))
    print(await cache.key("list", dict(reversed(params.items()))))
    print(await cache.key("list", {**params, "lang": "ru"}))
    print(await cache.key("stats", {}))
    print("invalidate →", await cache.invalidate())
    print(await cache.key("list", params))


asyncio.run(keys())
```

??? question "Think: which of the six lines will be the same? And what changes in the key after `invalidate()`?"
    ```text
    news:v0:list:f0f06916a656
    news:v0:list:f0f06916a656
    news:v0:list:c2e167a04a88
    news:v0:stats:bf21a9e8fbc5
    invalidate → 1
    news:v1:list:f0f06916a656
    ```

    - The first two are the same: the parameters are the same, only in another order. That is the work of `sort_keys=True`.
    - `lang=ru` gives another hash: another filter, another entry.
    - There is no version yet, hence `v0`. After `invalidate()` the version became `1`, and the key for **the same** parameters is now different: `v1`. The hash did not change.

    So the key from the example above, `c2e167a04a88`, is the `lang=ru` feed, and the `lang=uk` feed is `f0f06916a656`.

## Change 3: the cache in `list_news` { #endpoint }

Now let's build cache-aside into the endpoint. Here is what changed compared with step 3:

```diff title="news_hub/api.py: GET /api/news, крок 3 → крок 4"
-) -> list[NewsRow]:
-    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`."""
-    return await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+) -> Response:
+    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`. Відповідь кешується в Redis на 60 с."""
+    key = await cache.key("list", {"skip": skip, "limit": limit, "category": category,
+                                   "source": source, "lang": lang or ""})
+    if (cached := await cache.get(key)) is not None:
+        return cached_json(cached, "HIT")                       # база не потрібна
+    rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+    payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
+    await cache.set(key, payload)
+    return cached_json(payload, "MISS")
```

(In the diff the docstrings say "News with filters and pagination" and "The response is cached in Redis for 60 s"; the comment says "the database is not needed".)

These are exactly the three steps of cache-aside: key → `get` (hit: return) → database, `set`, return. The helper parts:

```python title="news_hub/api.py (fragment)"
NEWS_LIST = TypeAdapter(list[NewsOut])


def cached_json(payload: str | bytes, state: str) -> Response:
    return Response(content=payload, media_type="application/json", headers={"X-Cache": state})


def get_cache(redis: RedisDep) -> NewsCache:
    return NewsCache(redis)


CacheDep = Annotated[NewsCache, Depends(get_cache)]
```

??? question "Think: what exactly should go into Redis, a list of `NewsRow` objects or something else?"
    Redis stores strings, not Python objects. Besides, a `NewsRow` is tied to a database session, which closes together with the request. So the cache gets the **ready JSON**, exactly what goes to the client. On a hit this string is returned without any processing.

- **The cache holds ready JSON.** Redis stores strings, while `NewsRow` objects are tied to a session and are not serialized. On a hit the string is returned as it is: no database, no Pydantic.
- **The endpoint returns a `Response` itself**, so FastAPI does not convert the result through `response_model`. `response_model=list[NewsOut]` stayed in the decorator for the schema in `/docs`; the shape of the JSON is set by `NEWS_LIST.dump_json(...)`, a `TypeAdapter` for a list of models.
- **`X-Cache: HIT | MISS`** is a header for people and tests: it shows where the response came from.
- `news_stats` is changed in the same way, the key is `cache.key("stats", {})`.

**Serialization** is turning an object into a string (here, into JSON). `TypeAdapter` is a Pydantic tool that can validate and serialize not only a model but any type, for example `list[NewsOut]`.

Step by step, a request `GET /api/news?lang=uk&limit=3` after collecting the snapshot (the version is `1`). The key in the diagram is from the run above:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1 ["1. key from the parameters"]
        direction LR
        p1["skip=0, limit=3,<br>lang=uk, …"] --> p2["GET news:version<br>→ 1"] --> p3["news:v1:list:<br>f0f06916a656"]
    end
    subgraph K2 ["2. cache.get(key)"]
        direction LR
        g1{"in Redis?"}
    end
    subgraph K3 ["3a. hit"]
        direction LR
        h1["JSON string from Redis"] --> h2["200, X-Cache: HIT<br>no database needed"]
    end
    subgraph K4 ["3b. miss"]
        direction LR
        m1["repo.find(...)<br>SELECT"] --> m2["NEWS_LIST.dump_json"] --> m3["SET key, EX 60"] --> m4["200, X-Cache: MISS"]
    end
    K1 --> K2
    K2 -- yes --> K3
    K2 -- no --> K4

    class p1,p2,m1,m2,m3 step
    class p3,g1 decision
    class h1,h2 success
    class m4 warning
```

## The result: MISS, then HIT { #result }

The server of the step with Redis 7, the database and the cache are empty. We collect the snapshot, ask for the same feed three times, then for another one, and for the same one with another order of parameters:

```python
api.post("/api/scrape", json={"source": "snapshot"})            # 168 news items in the database
for attempt in (1, 2, 3):
    response = api.get("/api/news", params={"lang": "uk", "limit": 3})
    print(attempt, response.headers["X-Cache"], len(response.json()), "новини")
print("інші параметри:", api.get("/api/news", params={"lang": "ru", "limit": 3}).headers["X-Cache"])
print("порядок параметрів:", api.get("/api/news?limit=3&lang=uk").headers["X-Cache"])
```

??? question "Think: what value of `X-Cache` will be in each of the five lines?"
    In the output `новини` means "news items", `інші параметри` "other parameters", `порядок параметрів` "order of parameters":

    ```text
    1 MISS 3 новини
    2 HIT 3 новини
    3 HIT 3 новини
    інші параметри: MISS
    порядок параметрів: HIT
    ```

    The first request found no entry and went to the database (MISS). The second and third got the ready JSON from Redis (HIT). `lang=ru` is another key, so MISS.

`?limit=3&lang=uk` is the same entry as `?lang=uk&limit=3`: the key is built from the function parameters, not from the URL string.

What lies in Redis:

```python
import asyncio

from redis.asyncio import Redis


async def show_cache_keys() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    print("news:version =", await redis.get("news:version"))
    for key in sorted(await redis.keys("news:v[0-9]*")):
        print(key, "TTL", await redis.ttl(key), "с")
    await redis.aclose()


asyncio.run(show_cache_keys())
```

??? question "Think: we have not edited anything yet. What will `news:version` be: `None`, `0` or `1`?"
    (`с` in the output means seconds.)

    ```text
    news:version = 1
    news:v1:list:c2e167a04a88 TTL 60 с
    news:v1:list:f0f06916a656 TTL 60 с
    ```

    `1`. Collecting the snapshot is also a write to the database, and it increased the version.

- The version is already `1`, not `0`: the first `POST /api/scrape` was a write and increased it.
- Two keys, two sets of parameters (`uk` and `ru`).

!!! warning "`KEYS` is only for looking around"
    `KEYS` goes through **all** keys of the database and blocks Redis for all clients for that time. On a few keys you do not notice it, on millions the server stands still. There is no `KEYS` in the application code; to walk through keys in production there is `SCAN`.

## Invalidation: the cache version { #invalidation }

**Invalidation** means "declaring the cache invalid". After a write the cache must "forget" the old feed.

??? question "Think: the simplest way is to find all `news:*` keys and delete them. What is wrong with that?"
    Two problems:

    1. **Slow.** To find keys by a pattern, Redis has to go through all keys (`KEYS`), and for that time it is busy with nothing else.
    2. **Not atomic.** "Find" and "delete" are separate steps. While we are deleting, a parallel request is already putting new keys with old data.

You could delete the keys by a pattern (`KEYS news:*` → `DEL`), but that is slow (see above) and not atomic: while we delete, somebody is already putting new ones.

Instead, the key contains a **version**. A write → `INCR news:version` → new requests build keys `news:v2:…`, the old `news:v1:…` are simply not read by anyone, and the TTL removes them. One command, no walking through keys.

This is the same "edition no. 2" from the desk. We do not throw away the old cards, we change the edition number, and the old cards become useless by themselves. Later the TTL removes them from the desk.

An **atomic** operation is one that is carried out as a whole, and nobody can wedge into the middle of it. `INCR` is one Redis command, so it is atomic: two simultaneous `INCR` give `2` and `3`, not `2` twice.

## When to increase the version: after COMMIT { #commit }

Now the most delicate place of the page. The version has to be increased after a write. But **when exactly** after it?

??? question "Think: intuitively, increase the version in the `POST /api/news` endpoint itself, right after `repo.create`. Remember from step 3 when COMMIT happens. What can go wrong?"
    COMMIT is done by `get_db` **after** the endpoint. So the version increases while the news item is not yet visible to others. If a parallel `GET` arrives right at this moment, it:

    1. builds a key with the **new** version (`v2`), there is nothing there, a miss;
    2. reads the **old** feed from the database, since COMMIT has not happened yet;
    3. puts the old feed under the **new** key for 60 seconds.

    The invalidation happened, but the cache is outdated all the same. And nobody will increase the version a second time.

Intuitively, you do it in the endpoint, right after the write. The problem: COMMIT is done by `get_db` **after** the endpoint (step 3). Between "version +1" and COMMIT a parallel `GET` can still read the **old** data from the database and put it into the cache under the **new** version, and for 60 seconds everyone gets an outdated feed:

```mermaid
sequenceDiagram
    participant W as POST /api/news
    participant R as GET /api/news
    participant C as Redis
    participant DB as Database

    Note over W,DB: bad: version in the endpoint, before COMMIT
    W->>DB: INSERT (not yet visible to others)
    W->>C: INCR news:version → 2
    R->>C: GET news:v2:list → miss
    R->>DB: SELECT → old feed
    R->>C: SET news:v2:list = old feed, 60 s
    W->>DB: COMMIT
    Note over W,DB: good: version in middleware, after COMMIT
    W->>DB: INSERT
    W->>DB: COMMIT (get_db, scope=function)
    W->>C: INCR news:version → 3 (invalidate_cache)
    R->>C: GET news:v3:list → miss
    R->>DB: SELECT → new feed
```

Such a situation is called a **race condition**: the result depends on which of two parallel requests gets there first. It is hard to catch with a test: it happens only when the requests coincide in time to within milliseconds. That is why it is cut off by the order of actions, not by a check.

That is why the version is increased by a middleware: it gets the response when COMMIT has already happened.

Why exactly a middleware? From the [previous section](middleware.md) you know: a middleware wraps the whole request. The line after `await call_next(request)` runs when the endpoint and all its dependencies have already finished. And `Depends(get_db, scope="function")` from step 3 guarantees that COMMIT is part of that work, so it is already behind us.

```python title="news_hub/middleware.py (fragment)"
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


async def invalidate_cache(request: Request, call_next: CallNext) -> Response:
    """After a successful write — a new cache version.

    Why here and not in the endpoint: COMMIT is done by get_db (step 3) only AFTER the endpoint. Invalidation in
    the endpoint would run before COMMIT, and a parallel GET could cache old data under the new version.
    The middleware gets the response when COMMIT has already happened (scope="function").
    """
    response = await call_next(request)
    path = request.url.path
    if (request.method in WRITE_METHODS and response.status_code < 400
            and (path.startswith("/api/news") or path == "/api/scrape")):
        await NewsCache(get_redis(request)).invalidate()
    return response
```

The condition is three checks together:

| Check | Why |
|---|---|
| the method is `POST`, `PATCH`, `PUT` or `DELETE` | `GET` changes nothing |
| `status_code < 400` | `409` (such a `url` already exists) or `422` (invalid body): there was no write, we do not touch the cache |
| the path is `/api/news…` or exactly `/api/scrape` | `POST /api/scrape/jobs` answers before the collection: the [background task](background_jobs.md) itself increases the version after its COMMIT |

??? question "Think: what if the race goes the other way? A parallel `GET` read version `1`, then a write was committed and the version became `2`, and the `GET` wrote old data under `news:v1:…`. Is that a problem?"
    No. The old data went under the old version, and nobody reads that one any more: all new requests build `v2` keys. This entry will just lie there until its TTL ends.

    That is exactly why the version is read **before** reading the database: an outdated entry can only land under an old version.

And what if a parallel `GET` read version `1`, then a write was committed and the version became `2`, and the `GET` wrote old data under `news:v1:…`? Nothing terrible: nobody reads the `v1` keys any more.

## The result: a write drops the cache, a `409` does not { #invalidation-result }

Let's check on the same server: two reads of the statistics, creating a news item, a read, an attempt to create it a second time (`409`), a read:

```python
print("до:   ", api.get("/api/news/stats").headers["X-Cache"], api.get("/api/news/stats").headers["X-Cache"])
created = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                      "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
stats = api.get("/api/news/stats")
print("після:", created.status_code, stats.headers["X-Cache"], "total =", stats.json()["total"])
again = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                    "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("409:  ", again.status_code, api.get("/api/news/stats").headers["X-Cache"])
```

(The title of the news item means "The National Bank kept the key rate unchanged"; `до` is "before", `після` "after".)

??? question "Think: what will `X-Cache` show after the `201`? And after the `409`?"
    ```text
    до:    MISS HIT
    після: 201 MISS total = 169
    409:   409 HIT
    ```

    After the `201` it is MISS: the version increased, and the statistics were computed again (`total = 169`, with the new item). After the `409` it is HIT: there was no write, the condition `status_code < 400` was not met, the version is the same.

And the keys after this (`show_cache_keys()` once more):

```text
news:version = 2
news:v1:list:c2e167a04a88 TTL 60 с
news:v1:list:f0f06916a656 TTL 60 с
news:v1:stats:bf21a9e8fbc5 TTL 60 с
news:v2:stats:bf21a9e8fbc5 TTL 60 с
```

The old `v1` keys are still there, but nobody will read them; in a minute the TTL removes them. The `stats` key with the same parameters has the same hash in both versions: only the version tells them apart.

All results on this page were checked again on 2026-12-10 on Redis 7, FastAPI 0.166 and redis-py 8.2: the output matched line by line.

The same is checked by the tests `test_cache_miss_then_hit`, `test_write_invalidates_cache` and `test_failed_write_keeps_cache` in [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py).

## Redis unavailable: a miss, not a `500` { #redis-down }

A cache is a **copy** of data that is already in the database. So without Redis the feed can be served all the same: more slowly, but correctly. Redis is a speed-up, not the source of truth, so its failure must not become a failure of the API.

??? question "Think: Redis does not answer. What should happen with `GET /api/news` and with a `POST /api/news` that has already done COMMIT?"
    `GET`: go to the database and return `200`, as if it were a cache miss. `POST`: answer `201`, since the news item is already in the database and the client has to know it. A failed invalidation spoils nothing: while Redis is down nobody reads the cache, and when it comes back the old keys live no longer than the TTL.

That is why `NewsCache` catches `RedisError` (the base class of all redis-py errors: `ConnectionError`, `TimeoutError`…):

| Method | Redis unavailable | Consequence |
|---|---|---|
| `key()` | version `0`, the key is built all the same | the endpoint does not know about the failure |
| `get()` | `None` | miss → database |
| `set()` | nothing | the response goes to the client without being written to the cache |
| `invalidate()` | `None` | the write is already committed; the old keys disappear by TTL |

The `available` flag switches Redis off until the end of the request: a `NewsCache` is created for every request (`Depends(get_cache)`), `key()` is always the first call in it, and after its error `get` and `set` no longer wait for two more timeouts. A `WARNING` goes into the log: the failure is visible in the logs and on `/health/ready` ([step 10](../10_docker/health_shutdown.md)), not in the responses to readers.

Let's check on the real server of the step: the database is an SQLite file after `alembic upgrade head`, `REDIS_URL=redis://127.0.0.1:6399/0` is a port where nothing is listening:

```python
print("scrape:", api.post("/api/scrape", json={"source": "snapshot"}).status_code)
for attempt in (1, 2):
    response = api.get("/api/news", params={"lang": "uk", "limit": 3})
    print(attempt, response.status_code, response.headers["X-Cache"], len(response.json()), "новини")
created = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                      "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("створено:", created.status_code, "count =", api.get("/api/news/count").json()["count"])
```

??? question "Think: what will the client print? And what will appear in the server log?"
    (`створено` means "created".)

    ```text
    scrape: 200
    1 200 MISS 3 новини
    2 200 MISS 3 новини
    створено: 201 count = 169
    ```

    The server log (the warnings say "Redis is unavailable … the request is let through without a limit" and "working without the cache"):

    ```text
    WARNING news_hub: rate limit scrape: Redis недоступний (Error 111 connecting to 127.0.0.1:6399. Connection refused.) — запит пропущено без ліміту
    WARNING news_hub: кеш: Redis недоступний (інвалідація), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: b5bb359f POST /api/scrape → 200 42.1 ms
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: f31cfcb0 GET /api/news → 200 4.0 ms
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: 0a28a6aa GET /api/news → 200 2.3 ms
    WARNING news_hub: кеш: Redis недоступний (інвалідація), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: a96c2d8c POST /api/news → 201 13.2 ms
    INFO news_hub: 45533308 GET /api/news/count → 200 1.8 ms
    ```

    Both reads are a `MISS` from the database, not a single HIT: there is no cache. `POST /api/news` is `201`, the news item is in the database (`count = 169`). The cache warns once per request: after the first error `NewsCache` does not touch Redis. `POST /api/scrape` has two warnings, because the first one comes from the rate limit. Why `POST /api/scrape` went through without a limit is in the [next section](rate_limit.md#redis-down).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph D1 ["1. cache.key: version"]
        direction LR
        d1["GET news:version"] --> d2["ConnectionError"] --> d3["WARNING in the log<br>available = False"]
    end
    subgraph D2 ["2. cache.get: Redis is not touched"]
        direction LR
        g1["available = False"] --> g2["None — a miss"]
    end
    subgraph D3 ["3. database"]
        direction LR
        b1["repo.find(...)<br>SELECT"] --> b2["cache.set — skipped"]
    end
    subgraph D4 ["4. response"]
        direction LR
        r1["200, X-Cache: MISS<br>3 news items from the database"]
    end
    D1 --> D2 --> D3 --> D4

    class d1,b1 step
    class d2 error
    class d3,g1,b2 warning
    class g2 decision
    class r1 success
```

The same is checked by the tests `test_redis_down_feed_comes_from_db`, `test_redis_down_write_succeeds`, `test_cache_works_again_when_redis_is_back` and `test_news_cache_each_call_degrades_to_miss` in [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py): in them Redis "goes down" through `fakeredis.FakeServer` with `connected = False`, so every command raises `ConnectionError`.

## What to cache and what not { #what-to-cache }

A cache is not free. Every entry takes Redis memory, and every one may be outdated. So you cache only what is read often and is expensive to compute.

??? question "Think: why not cache the search `/api/news/search?q=...` too? It is also read."
    Because `q` is any text. Every new search query gives a new key, and almost every one will be a miss. The cache fills with entries that nobody reads a second time, and there is no gain.

    Caching is worth it where there are **many identical** requests.

| We cache | We do not cache |
|---|---|
| `GET /api/news`, read most often | `/api/news/search`: `q` is any text, there would be as many keys as requests |
| `/api/news/stats`: three `GROUP BY` | `/api/news/count`: one cheap `COUNT` |
| | error responses (`404`, `422`): a news item created a second later would look missing for 60 s |

## Traps { #mistakes }

Each trap here is a broken rule from this page. Try to predict the consequence.

### Case 1: a cache that is never forgotten { #forever-key }

Somebody rewrote `NewsCache.set` "more simply": `await self._redis.set(key, payload)`. Without `ex=self.TTL`.

??? question "Think: invalidation by version works. What will happen to the cache entries?"
    Every entry becomes eternal: its `TTL` is `-1` (you saw this [above](#redis-commands)). The version makes the old keys useless, but it is the TTL that **removes** them. Without it the keys `v1`, `v2`, `v3`… pile up, and Redis memory only grows.

    And if invalidation ever fails, the outdated feed stays forever.

    **Rule:** every cache entry gets a TTL.

### Case 2: invalidation in the endpoint { #invalidate-in-endpoint }

Somebody decided that the middleware is unnecessary here and moved `await cache.invalidate()` into `create_news`, right after `repo.create(item)`.

??? question "Think: the tests are green. Why do users still sometimes see a feed without the new item for a whole minute?"
    This is the race from the section ["When to increase the version"](#commit). The version grows before COMMIT. A parallel `GET` in this gap puts the **old** feed under the **new** version, and it lives for the whole TTL. The tests do not see it: their requests go one after another, not at the same time.

    **Rule:** increase the version after COMMIT, in a middleware that sees the ready response.

### Case 3: "let's delete everything by pattern" { #keys-del }

Instead of a version, invalidation was done like this: `KEYS news:*`, then `DEL` for every key found.

??? question "Think: in tests with ten keys everything is fast. What happens in production with a million keys?"
    `KEYS` goes through all keys, and while it works, Redis answers **nobody**: neither the cache, nor the rate limit, nor the task statuses. Besides, between `KEYS` and `DEL` a parallel request has time to put a new entry with old data.

    **Rule:** drop the cache with a new version (`INCR`), not by deleting keys.

### Case 4: a cache for search { #search-cache }

Somebody decided to "speed up everything" and added the same cache-aside to `GET /api/news/search`.

??? question "Think: how many of these entries will be read a second time?"
    Almost none. Search queries rarely repeat word for word: "нбу", "НБУ ставка", "ставка нбу" (variations of the words for the National Bank rate) are three different keys. Every query is a miss, plus an extra `SET` in Redis. The memory is taken, and the database works just as without a cache.

    **Rule:** cache what is read often and identically, and is expensive to compute.

### Case 5: the cache as a condition of working { #cache-as-dependency }

`NewsCache` without `except RedisError`: Redis restarts for a minute, and `GET /api/news` answers `500`, while `POST /api/news` has committed the news item but also returns `500`, because `INCR` failed after COMMIT. The client repeats the request and gets `409`.

**Rule:** a Redis error in the cache is a miss (a `WARNING` in the log), not a request error ([Redis unavailable](#redis-down)).

### All the traps together { #mistakes-summary }

| Mistake | Consequence | The right way |
|---|---|---|
| `SET` without `EX` | the entry is eternal (`TTL = -1`), Redis memory grows | `set(key, payload, ex=TTL)` |
| `INCR news:version` in the endpoint | a race: the old feed under the new version for the whole TTL | invalidation in middleware, after COMMIT |
| `KEYS` + `DEL` for invalidation | Redis is blocked; not atomic | a version in the key, `INCR` |
| a cache for free-form search | almost all requests are misses, memory is taken | cache frequent identical reads |
| a cache without `except RedisError` | Redis is down → `500`, although the database works; `POST` committed but answered `500` | `RedisError` → miss and `WARNING` |
| the Redis client in a global variable | cannot be replaced in tests, cannot be closed at shutdown | `lifespan` + `app.state` + `Depends(get_redis)` |

## Summary and rule { #rule }

1. **Cache-aside:** the cache first; found (hit), return it; missing (miss), go to the database, put it into the cache with a TTL, return it.
2. **The cache holds a ready response (JSON)**, and the key is built from the request parameters (`sort_keys=True`: the order does not matter).
3. **TTL is insurance:** even if invalidation fails, the copy is outdated by no more than the TTL.
4. **Invalidation is a new version** (`INCR news:version`), not deleting keys. Nobody reads the old keys, the TTL removes them.
5. **The version is increased after COMMIT** and only for successful writes, which is why a middleware does it.
6. **Redis unavailable is a miss, not a `500`:** the cache speeds things up, but the data is served by the database.

!!! tip "Rule"
    Cache the ready response (JSON), build the key from the request parameters, give every entry a TTL. Drop the cache with a **new version** (`INCR`), not by deleting keys, and only **after the COMMIT** of a successful write.

## Check yourself { #questions }

1. A client asks twice in a row for `GET /api/news?limit=3&lang=uk`, and then for `GET /api/news?lang=uk&limit=3`. How many times does the server go to the database?
2. Why does a `POST /api/news` answered with `409` not change the cache version?
3. The process crashed right after COMMIT, and `INCR news:version` did not run. For how long can users see the old feed?
4. Why is the cache key built from the function parameters and not from the URL string?
5. Why does the middleware not increase the version for `POST /api/scrape/jobs`?

??? success "Answers"

    1. Once: the first request is a MISS, the others are HITs. The order of parameters does not matter: the key is built from the function parameters with `sort_keys=True`.
    2. Because there was no write: the condition `status_code < 400` in `invalidate_cache` is not met, and the cache stays valid.
    3. No longer than the TTL, 60 seconds. After that the entries disappear, and the next read goes to the database.
    4. In the URL string the same parameters can come in another order (`?limit=3&lang=uk` and `?lang=uk&limit=3`) or be left out. The function parameters already have default values and always look the same.
    5. Because it answers `202` before the collection: at the moment of the response nothing has changed in the database. The background task itself increases the version after its COMMIT ([Background collection](background_jobs.md#run-job)).

## What next { #next }

Repeated reads now do not reach the database. But there is a request that the cache will not save: `POST /api/scrape`. Every time it downloads seven pages of somebody else's site, and nothing stops you from calling it in a loop. The next section is about how to limit how often such requests can come.

**Next:** [FastAPI Rate Limiting Middleware with Redis INCR, EXPIRE](rate_limit.md).

Caching strategies, their limits and other ways of invalidation are in [Part VI: caching](../../06_middleware_cache_jobs/caching.md).

**Official documentation:** [redis-py](https://redis.io/docs/latest/develop/clients/redis-py/) — the Python client; [Redis: EXPIRE](https://redis.io/docs/latest/commands/expire/) — the time to live of a key.
