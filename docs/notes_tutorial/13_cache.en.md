---
title: "FastAPI Redis Cache Example and How to Invalidate It"
description: "How to add a Redis cache to FastAPI: the key and TTL, a repeated request without SQL, stale data, resetting the cache with one INCR, and Django's cache."
---

# FastAPI Redis Cache Example and How to Invalidate It { #cache }

**In short.** Redis keeps ready answers in memory, so a repeated request does not go to the database. Build the key from all the request parameters, give the entry a lifetime (TTL), and reset the cache after every change of data. The easiest way is a version number in the key, which one `INCR` command increases.

> The [“Zero to Hero: Notes”](index.md) route · chapter 13 of 24 · [← 12. Middleware: Code Around a Request](12_middleware.md) · [14. Rate Limiting: Error 429 →](14_rate_limit.md)
> Code: [`mw_03_redis_cache/notes_app/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/notes_app/cache.py), [`mw_03_redis_cache/notes_app/dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/notes_app/dependencies.py), [the step's tests](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/tests/test_main.py); Django for comparison: [`django_mw/notes/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/django_mw/notes/views.py).
> Theory: [Redis: the basics](../06_middleware_cache_jobs/redis_basics.md), [Caching](../06_middleware_cache_jobs/caching.md), [cache invalidation](../06_middleware_cache_jobs/caching.md#invalidation).

> **What you will take away from this chapter.** You will get to know **Redis**, a “key → value” store in memory, and put the list of notes into it: a second identical request will do without any SQL at all. You will learn to build a cache key so that the order of parameters does not matter, and to drop a stale cache with a single `INCR` instead of searching for keys and deleting them. You will see a “stale cache” live, and understand why you can cache only where you know when the data changes. And again: the endpoints will not change by a single character. At the end, the same thing with Django's built-in cache.

## Where we are { #where }

After [chapter 12](12_middleware.md) every response has `X-Process-Time`. Taras looks at these numbers and notices (the comment `1-й раз` means “the 1st time”):

```text
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 1-й раз
200 18.4ms
```

Every `GET /notes` is a `SELECT` in the database, even when nobody has touched the notes for an hour.

## Story: “The list opens every time as if it were the first” { #story }

“My app refreshes the list of notes every time the user comes back to the main screen,” Taras explains. “That is dozens of times a minute. And every time the server acts as if it sees this request for the first time.”

Dmytro: “What if we remember the response? The first time it comes from the database, and we put it aside. The next times, from what we put aside. And when a note is changed, we throw away what we remembered.”

And he catches himself doing the very same with the news feeds: he refreshes the same sites several times an hour, although nothing has changed there. The future bot will need the same thing: collect once, and serve from what was remembered.

??? question "Think: why not simply keep the list in a Python variable inside the server, like the notes dictionary back then?"
    Three reasons. First: a server usually runs several processes (`fastapi run --workers 4`), each with its own memory, and so with its own “remembered” list. Process 1 has dropped its list after a change, and process 3 is still serving the old one. Second: a variable disappears on restart, just as the notes once disappeared ([chapter 8](08_raw_sql.md)). Third: you have to clean a variable by time yourself, otherwise the memory keeps growing.

    What is needed is one **shared** place for all the processes, fast and with a built-in “expiry date”. That is Redis.

## Idea: a sticky note on the fridge { #idea }

Dmytro's family has a rule: whoever is the first to find out today's bus timetable writes it on a sticky note and puts it on the fridge. The others do not call the information line, they look at the note. The note is written for today: tomorrow it is worth nothing, and it is thrown away.

- **The information line** is the database: it knows everything exactly, but every call takes time.
- **The note on the fridge** is the cache: fast, visible to everyone in the flat, but it can get out of date.
- **“For today”** is the TTL, the lifetime of an entry.
- **The bus changed its timetable**: whoever finds out tears the note off. This is cache invalidation.

??? question "Think: what happens if the timetable has changed and nobody tore the note off?"
    Everyone will travel by the old timetable all day. A cache is **fast, but it can lie**. So the hardest part of caching is not writing into it or reading from it, but throwing things away in time. We will catch this “lie” live in the [result](#stale).

## Theory: Redis { #theory-redis }

**Redis** is a separate server that keeps data **in memory** as “key → value” pairs. A key is a string; a value is a string, a number, a list, a set. Reading and writing take fractions of a millisecond. Several API processes connect to one Redis and see the same keys.

The commands we will need:

| Command | What it does | Python (`redis-py`) |
|---|---|---|
| `SET key value EX 60` | write, and set a lifetime of 60 s | `redis.set(key, value, ex=60)` |
| `GET key` | read; no such key: `nil` | `redis.get(key)` → `None` |
| `INCR key` | +1 to a number; no such key: create it with 1 | `redis.incr(key)` |
| `TTL key` | how many more seconds the key will live | `redis.ttl(key)` |
| `KEYS pattern` | which keys exist (only for learning and debugging: slow on a big database) | `redis.keys(pattern)` |

Starting a real Redis on your computer is one Docker command:

```bash
docker run -d --name notes-redis -p 6379:6379 redis:7-alpine
```

And if you have no Docker? For learning and tests there is **fakeredis**, a library that behaves like Redis but lives in the memory of the Python process. From the outside it is the same client with the same methods. For more, see [Redis: fakeredis](../06_middleware_cache_jobs/redis_basics.md#fakeredis).

### How we cache: cache-aside { #theory-cache-aside }

The most common scheme is **cache-aside** (“a cache on the side”): the application itself looks into the cache and fills it itself.

```mermaid
flowchart TD
    req["GET /notes?..."] --> key["build a key<br>from the parameters"]
    key --> get{"Redis GET key"}
    get -->|found: HIT| hit["answer from the cache<br>no SQL"]
    get -->|not found: MISS| sql["SELECT in the database"]
    sql --> set["Redis SET key EX 60"]
    set --> resp["answer the client"]
    write["POST / PATCH / DELETE"] --> commit["COMMIT in the database"]
    commit --> incr["Redis INCR notes:version<br>old keys are not read any more"]
    class req,key,sql,set,write,commit step;
    class get decision;
    class hit,resp success;
    class incr warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

### The key: version + parameters { #theory-key }

`GET /notes`, `GET /notes?search=мол` and `GET /notes?done=true` are different lists. So the key contains **all the parameters** the response depends on:

```text
notes:list:v0:done=None&limit=10&search=&skip=0
```

The parameters are sorted: `?limit=10&skip=0` and `?skip=0&limit=10` give the same key.

And `v0` is the **version number** of the cache. It lives in a separate key, `notes:version`. When the notes change, we do `INCR notes:version`, and all new requests build keys with `v1`. Nobody will ever read the old `v0` keys again, and Redis will delete them by itself when their TTL runs out.

??? question "Think: why not delete the old keys right away, by finding all `notes:list:*` and doing `DEL`?"
    To delete them, you first have to **find** them. There can be thousands of different lists (every search query is its own key), and searching for keys by a pattern (`KEYS`, `SCAN`) goes through the whole of Redis, which is slow and blocks the others. One `INCR` is one action that “drops” all the lists at once, be there ten or a million. The price: the old keys take up memory for up to 60 more seconds. For other ways and their traps, see [Caching: invalidation](../06_middleware_cache_jobs/caching.md#invalidation).

## Code change: `cache.py` { #change-cache }

A new file in the step [`mw_03_redis_cache`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_03_redis_cache). Three parts.

**The connection to Redis** is a dependency that is created once at startup (`scope="lifespan"`), like the database engine in [chapter 9](09_engine.md):

```python
def get_redis() -> Iterator[Redis]:
    """At startup: connect to Redis. At shutdown: close."""
    url = os.environ.get("REDIS_URL")
    if url:
        client = Redis.from_url(url, decode_responses=True)    # decode_responses: str instead of bytes
        client.ping()                                         # Redis is not running → an error right at startup
        log_step("залежність get_redis: підключились до Redis", url=url)
    else:
        client = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
        log_step("залежність get_redis: REDIS_URL не задано — Redis у пам'яті процесу (fakeredis)")
    try:
        yield client
    finally:
        client.close()
        log_step("залежність get_redis: закрили підключення (зупинка сервера)")


RedisDep = Annotated[Redis, Depends(get_redis, scope="lifespan")]
```

The three log messages mean: “connected to Redis”, “`REDIS_URL` is not set, Redis lives in the memory of the process (fakeredis)” and “closed the connection (server shutdown)”.

If `REDIS_URL` is set, it is a real Redis. If not, it is fakeredis: the server starts right away, and the tests do not need Docker. `FakeServer()` is a new empty “store” for every start, like a fresh Redis.

**`NoteCache`** builds the key, reads, writes and drops:

```python
class NoteCache:
    """Saved lists of notes. A value in Redis is a JSON string."""

    VERSION_KEY = "notes:version"

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    def key(self, **params: object) -> str:
        """The key = version + request parameters. sorted: the order of parameters does not affect the key."""
        version = int(self.redis.get(self.VERSION_KEY) or 0)
        return f"notes:list:v{version}:" + urlencode(sorted(params.items()))

    def get(self, key: str) -> list[dict] | None:
        raw = self.redis.get(key)
        log_step(f"Redis  GET {key} → {'є (HIT)' if raw is not None else 'немає (MISS)'}")
        return None if raw is None else json.loads(raw)

    def set(self, key: str, notes: list[dict]) -> None:
        self.redis.set(key, json.dumps(notes, ensure_ascii=False), ex=CACHE_TTL)
        log_step(f"Redis  SET {key} EX {CACHE_TTL}")

    def invalidate(self) -> None:
        version = self.redis.incr(self.VERSION_KEY)
        log_step(f"Redis  INCR {self.VERSION_KEY} → {version}   (старі списки більше не читаються)")
```

In the log, `є` means “found”, `немає` means “not found”, and `старі списки більше не читаються` means “the old lists are not read any more”.

Redis stores strings, so the list of notes goes there as JSON (`json.dumps`) and comes back with `json.loads`.

**`CachedNoteStorage`** is the same storage as in [chapter 10](10_orm.md), but with a cache:

```python
class CachedNoteStorage(NoteStorage):
    """NoteStorage with a cache. The endpoints know nothing about it: for them it is the same storage."""

    def __init__(self, session: Session, cache: NoteCache) -> None:
        super().__init__(session)
        self.cache = cache

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        key = self.cache.key(search=search, done=done, skip=skip, limit=limit)
        cached = self.cache.get(key)
        if cached is not None:
            return [Note(**note) for note in cached]              # no SQL
        notes = super().list(search=search, done=done, skip=skip, limit=limit)
        self.cache.set(key, [note.model_dump() for note in notes])
        return notes

    # Writing: first the database (commit is inside the method), then drop the cache.
    def create(self, data: NoteCreate) -> Note:
        note = super().create(data)
        self.cache.invalidate()
        return note
    # update and delete: the same way, super(), then invalidate()
```

`CachedNoteStorage` **inherits** from `NoteStorage`: everything that is not overridden (for example, `get` by id) works as before. And `list`, `create`, `update`, `delete` do the “new” part and hand the basic work to `super()`.

??? question "Think: why does `invalidate()` come AFTER `super().create(...)` and not before it?"
    If you drop the cache **before** the write, another request can slip in between `INCR` and `COMMIT`: it sees the new version, misses (`MISS`), reads the **old** list from the database (the new note is not there yet) and puts it into the cache under the new version. Then the stale list lives the full 60 seconds. We drop the cache **after** `COMMIT`, and the first miss after that is guaranteed to see the new data. The `create` method has already done `commit()` inside ([chapter 10](10_orm.md)), so `invalidate()` comes after it. For the details of such a race, see [Caching: the race](../06_middleware_cache_jobs/caching.md#race).

## Code change: `dependencies.py` { #change-deps }

```python
def get_cached_storage(session: SessionDep, redis: RedisDep) -> NoteStorage:
    """The storage for one request: this request's session + the cache in Redis (one client per server)."""
    return CachedNoteStorage(session, NoteCache(redis))


# The name StorageDep is the same, so routers/notes.py did not change by a single character
StorageDep = Annotated[NoteStorage, Depends(get_cached_storage)]
```

One thing changed: which function `StorageDep` calls. The router, the endpoints and `NoteDep` are unchanged. Just as in chapters 8–11, when under the endpoints the dictionary was replaced by SQLite, and SQLite by the ORM.

??? question "Think: why was the cache not made a middleware? Middleware also sees every `GET /notes` and could remember the response."
    Middleware knows only HTTP: the address, the headers, the body. It **does not know** when the notes have changed: say, `PATCH /notes/2` changes the list, and `GET /health` does not; a `POST /notes` that fails with `422` changes nothing either. The knowledge of which requests change what would have to be duplicated in the middleware. The storage, however, knows exactly: as soon as `create` has done `COMMIT`, the list is out of date. We cache where it is known **both what we read and when we change it**. (The book's news aggregator does drop the cache in middleware, but with the condition “a successful write to the news”, see [chapter 24](next.md).)

## Result { #result }

We start a real Redis and the server:

```bash
docker run -d --rm --name notes-redis -p 6379:6379 redis:7-alpine
REDIS_URL=redis://localhost:6379/0 fastapi dev
```

(Below, Redis was on port 6392 and the server on 8444; all the outputs come from one run. `1-й раз` is “the 1st time”, `2-й раз` “the 2nd time”.)

```text
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 1-й раз
200 18.4ms
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 2-й раз
200 1.7ms
$ curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8444/notes?limit=10&skip=0"
200
$ redis-cli KEYS "*"
notes:list:v0:done=None&limit=10&search=&skip=0
$ redis-cli TTL "notes:list:v0:done=None&limit=10&search=&skip=0"
60
$ redis-cli GET "notes:list:v0:done=None&limit=10&search=&skip=0"
[{"id": 1, "title": "Купити молоко", "done": false, "content": ""}, {"id": 2, "title": "Вивчити FastAPI", "done": false, "content": ""}, {"id": 3, "title": "Подзвонити мамі", "done": true, "content": ""}]
```

(`redis-cli` is run through `docker exec notes-redis redis-cli ...`. The three titles are “Buy milk”, “Learn FastAPI” and “Call mum”.) 18.4 ms → 1.7 ms. There is one key in Redis: the third request, with an explicit `?limit=10&skip=0`, hit the same one, because FastAPI had filled in the same default values, and the key is built from parameters that are already validated.

The server console (`залежність` means “dependency”, `ендпоінт` is “endpoint”, `параметри` is “parameters”):

```text
    залежність get_redis: підключились до Redis(url='redis://localhost:6392/0')

──► GET /notes
  middleware add_request_id: ДО — номер запиту 8ece3577
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='', done=None)
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE (notes.title LIKE '%' || ? || '%') ORDER BY notes.id LIMIT ? OFFSET ?   параметри: ('', 10, 0)
    Redis  SET notes:list:v0:done=None&limit=10&search=&skip=0 EX 60
  middleware add_process_time: ПІСЛЯ — 18.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes · 18.9 мс

──► GET /notes
  middleware add_request_id: ДО — номер запиту ba82424a
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='', done=None)
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → є (HIT)
  middleware add_process_time: ПІСЛЯ — 1.7 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes · 2.0 мс
```

The second request has **not a single `SQL` line**. The session is opened (the `get_session` dependency knows nothing about the cache), but an SQLAlchemy session takes a database connection only when it has a query to run. Here there is none.

Without `REDIS_URL` the same server starts with fakeredis:

```text
    залежність get_redis: REDIS_URL не задано — Redis у пам'яті процесу (fakeredis)
...
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
```

### The cache lies: a change that bypasses the API { #stale }

Now Dmytro adds a note **straight into the database**, bypassing the API, as another script or an administrator would (the title `Повз API` means “Past the API”):

```text
$ sqlite3 notes.db "INSERT INTO notes (title, done, content) VALUES ('Повз API', 0, '')"
$ curl -s http://127.0.0.1:8444/notes | python -c "import json,sys; print([n[\"title\"] for n in json.load(sys.stdin)])"
['Купити молоко', 'Вивчити FastAPI', 'Подзвонити мамі']
```

The note is in the database, but the API does not show it: the response comes from the cache (the console says `HIT`). The storage did not know about this change, so it did not drop the cache. Now let's create a note **through the API** (`Через API` means “Through the API”):

```text
$ curl -s -X POST http://127.0.0.1:8444/notes -H "Content-Type: application/json" -d '{"title": "Через API"}'
{"id":5,"title":"Через API","done":false,"content":""}
$ curl -s http://127.0.0.1:8444/notes | python -c "…"
['Купити молоко', 'Вивчити FastAPI', 'Подзвонити мамі', 'Повз API', 'Через API']
$ redis-cli KEYS "*"
notes:list:v1:done=None&limit=10&search=&skip=0
notes:version
notes:list:v0:done=None&limit=10&search=&skip=0
$ redis-cli GET notes:version
1
```

```text
──► POST /notes   тіло: {"title": "Через API"}
    ...
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('Через API', 0, '')
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (5,)
    Redis  INCR notes:version → 1   (старі списки більше не читаються)
◄── 201 POST /notes · 19.8 мс

──► GET /notes
    ...
    Redis  GET notes:list:v1:done=None&limit=10&search=&skip=0 → немає (MISS)
    SQL  SELECT notes.id, ...
    Redis  SET notes:list:v1:done=None&limit=10&search=&skip=0 EX 60
◄── 200 GET /notes · 4.6 мс
```

`INCR` after `COMMIT` → the new version `v1` → a miss → a fresh `SELECT`, and **both** notes appeared in the list, including `Повз API`. The old `v0` key is still there, but nobody reads it; in a minute Redis will remove it. The id of the new note is 5: number four was taken by `Повз API`.

??? question "Think: `Повз API` would have stayed invisible for up to 60 seconds if nobody had created anything. Is this a bug in the code?"
    It is **the price of a cache**, not a bug: the cache knows only about changes that went through the storage. So the TTL is the insurance “do not lie longer than N seconds”, and the main rule is that **all writes go through one place**, which drops the cache. The test `test_list_is_cached_until_write` pins down exactly this behaviour.

## The rule { #rule }

- A cache is shared by all processes, so it lives in a separate server (Redis), not in a Python variable.
- The key contains everything the response depends on; the parameters are sorted.
- Every write to the cache has a TTL (`EX 60`): even a forgotten cache disappears some day.
- We drop the cache **after** `COMMIT`; a version number in the key drops all the lists with one `INCR`.
- A cache lives where it is known when the data changes: in the storage, not in an endpoint and not in middleware.

## How Django does it { #django }

In Django a cache is **built in**: `from django.core.cache import cache`. The backend is set in `settings.CACHES`. Here is [`django_mw/notes_site/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/django_mw/notes_site/settings.py):

```python
if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": os.environ["REDIS_URL"]}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
```

And the list view does the same as `CachedNoteStorage`, and the `runserver` console shows the same `MISS → HIT → incr` (`створили 4` means “created 4”):

```text
    view notes (GET): cache.get notes:list:v0:limit=10&search= → немає (MISS)
    view notes (GET): cache.set notes:list:v0:limit=10&search= timeout=60
...
    view notes (GET): cache.get notes:list:v0:limit=10&search= → є (HIT)
...
    view notes (POST): створили 4; cache.incr notes:version → 1
```

| What | Django | FastAPI |
|---|---|---|
| where the cache is | built in: `django.core.cache.cache` | your own choice: `redis-py` (here), `cashews`, `fastapi-cache2`… |
| the Redis backend | `RedisCache` in `CACHES` (Django 4+) | `Redis.from_url(REDIS_URL)` in a `scope="lifespan"` dependency |
| without Redis | `LocMemCache` (process memory) | fakeredis |
| read / write | `cache.get(key)` / `cache.set(key, value, timeout=60)` | `redis.get(key)` / `redis.set(key, json, ex=60)` |
| serialization | Django does it (pickle) | we do: `json.dumps` / `json.loads` |
| key versions | built in: `cache.set(..., version=2)`, `cache.incr_version(key)` | a version number in the key, by hand |
| caching one view | the `@cache_page(60)` decorator | nothing built in |
| caching the whole site | **middleware**: `UpdateCacheMiddleware` + `FetchFromCacheMiddleware` | nothing built in |

Interestingly, Django offers a cache of **whole responses** precisely as middleware. It works for pages that are the same for everyone, and it is dropped only by time: it knows nothing about notes. For an API with frequent changes Django developers also choose `cache.get/set` in the code, as we did.

Official: [Django cache: Redis](https://docs.djangoproject.com/en/5.2/topics/cache/#redis), [the low-level API](https://docs.djangoproject.com/en/5.2/topics/cache/#basic-usage), [versions](https://docs.djangoproject.com/en/5.2/topics/cache/#cache-versioning), [the per-site cache](https://docs.djangoproject.com/en/5.2/topics/cache/#the-per-site-cache), [the per-view cache](https://docs.djangoproject.com/en/5.2/topics/cache/#the-per-view-cache). In the Django book: [Caching in Django](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_cache_full/).

## Compare with the previous step { #diff }

```bash
git diff --no-index --stat examples/notes_api/mw_02_builtin/notes_app examples/notes_api/mw_03_redis_cache/notes_app
```

```text
 .../notes_api/mw_03_redis_cache/notes_app/cache.py | 111 +++++++++++++++++++++
 .../notes_app/dependencies.py                      |  40 +++++---
 .../notes_app/main.py                              |  34 +++----
 3 files changed, 150 insertions(+), 35 deletions(-)
```

| File | Change |
|---|---|
| `cache.py` | **new**: `get_redis`, `NoteCache`, `CachedNoteStorage` |
| `dependencies.py` | `StorageDep` → `get_cached_storage` |
| `main.py` | only the description and the run commands |
| `requirements.txt` | + `redis`, `fakeredis` |
| `routers/notes.py`, `storage.py`, `middleware.py` | **no changes** |

## Things to try { #try }

1. Without `REDIS_URL`: `GET /notes` twice: `MISS`, then `HIT`. Restart the server, and it is `MISS` again (fakeredis lives in the memory of the process).
2. With Redis in Docker: restart only the API server, and the first `GET /notes` is already a `HIT` (the cache survived the API restart, because it lives in another process).
3. `GET /notes?search=мол` and `GET /notes?search=Мол`: how many keys appeared in Redis, and why?
4. Change `CACHE_TTL` to 5, make a `GET`, wait 6 seconds, `redis-cli KEYS "*"`.
5. Move `self.cache.invalidate()` in `create` **before** `super().create(data)` and think about which race this opens.
6. Do a `PATCH` of a note that does not exist (`/notes/99`). Did `notes:version` change? Why?

## Check yourself { #questions }

??? question "Why is the cache in Redis and not in a Python dictionary?"
    Redis is a separate server, shared by all API processes and independent of their restarts. Each process has its own dictionary, and after a change in one process the others would serve old data.

??? question "What is a TTL, and why is it needed if we drop the cache after a write anyway?"
    A TTL is the lifetime of a key; after it, Redis deletes the key by itself. It is needed as insurance against changes that bypass the storage (like `Повз API`), and so that old key versions do not take up memory forever.

??? question "How does one `INCR` “delete” thousands of saved lists?"
    The version number is part of every key. After `INCR notes:version` new requests look for keys with the new number and do not find the old ones. The old keys are of no use to anyone and will disappear by TTL.

??? question "Why does `GET /notes/{id}` not use the cache in this step?"
    `CachedNoteStorage` overrides only `list` and the writing methods; `get` by id is inherited from `NoteStorage` and goes to the database every time. We cache the most frequent and the most expensive request, the list.

??? question "What do `UpdateCacheMiddleware` and `FetchFromCacheMiddleware` do in Django, and why don't we do it that way?"
    They cache **whole HTTP responses** at the middleware level for the whole site, for a period of time. Middleware knows nothing about notes or about the moment they change: it cannot drop the cache right after a `PATCH`. We cache in the storage, which knows when the data has changed.

## What's next { #next }

**Growth point.** The cache protects the database from frequent **reads**. But what if someone starts to **write**: a script with a bug that creates a note in an endless loop? Every `POST` is an `INSERT`, a `COMMIT` and a cache drop. In [chapter 14](14_rate_limit.md) Redis comes in handy once more: to count the changes of each client and to answer the sixth one in a minute with `429`.

Documentation: [redis-py](https://redis.readthedocs.io/en/stable/), [`INCR`](https://redis.io/docs/latest/commands/incr/), [`EXPIRE`](https://redis.io/docs/latest/commands/expire/), [`TTL`](https://redis.io/docs/latest/commands/ttl/), [fakeredis](https://fakeredis.readthedocs.io/en/latest/), [dependencies with `yield` and `scope`](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/). The same in the news aggregator (async): [Caching the feed](../tutorials/04_middleware_redis/cache.md).
