---
title: "httpx AsyncClient in FastAPI Tests: Parallel Requests"
description: "How to test FastAPI with httpx.AsyncClient: ASGITransport, running lifespan, ten requests at once with asyncio.gather and checking a 429 rate limit."
---

# httpx AsyncClient in FastAPI Tests: Parallel Requests

**In short.** When a test needs parallel requests or `await`, use `httpx.AsyncClient(transport=ASGITransport(app=app))` instead of `TestClient`. Send the requests together with `asyncio.gather`. Remember that `AsyncClient` does not run `lifespan` by itself; the test has to do it.

> Step 5 · chapter 5 of 7. Code: [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/conftest.py), [`tests/integration/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_async_api.py), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/middleware.py).
> Theory: [Testing FastAPI](../../07_testing/testing_fastapi.md); FastAPI: [Async Tests](https://fastapi.tiangolo.com/advanced/async-tests/); HTTPX: [ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport).
> Examples for this chapter: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_asgi_call.py`, `aclient_no_lifespan.py`).

> **What you will take away from this chapter.** You will learn to test an API with an asynchronous client: the test coroutine and the application work in one event loop, so Redis can be called with a plain `await`, and ten requests can be sent at once with `asyncio.gather`. You will see that an ASGI application is just an async function, and you will understand why `httpx.AsyncClient` does not run `lifespan` by itself. And at the end you will check the rate limit of step 4 under concurrent load.

## The task { #task }

In the [previous chapter](fake_server.md#fakeredis-limit) we found out that the rate limit has to be checked with **concurrent** requests. Ten requests arrive together: exactly five must pass, the rest must get `429`. This is where races hide.

But all the API tests since step 2 work through `TestClient`:

```python title="tests/integration/conftest.py (fragment): client"
with TestClient(app) as c:
    c.portal.call(db.create_tables)         # in the application's event loop, where the engine will work
    c.portal.call(app.state.redis.flushdb)  # a clean Redis (for TEST_REDIS_URL, a separate database 15)
    yield c
```

`TestClient` is **synchronous**. A test is an ordinary function: `client.get(...)` waits for the response and only then returns. Meanwhile the application runs in a separate thread with its own event loop. To talk to the application's Redis, the test cannot just write `await app.state.redis.get(...)`: the Redis client lives in somebody else's event loop. Hence `client.portal.call(...)`: "run this in the application's loop and bring me the result".

??? question "Think: how would you send 10 requests at the same time through `TestClient`? What do you get if you write `for _ in range(10): client.post(...)`?"
    You get 10 requests **one after another**: each `client.post` waits for its response before the next one starts. While the first is being processed, the second has not been sent yet. The race we are looking for cannot be reproduced this way: "at the same time" means that the second request arrives while the first is still in progress.

    You could go into threads (`ThreadPoolExecutor`), but then the test gets more complicated, and the application still runs them in its one event loop through the portal. It is more natural to make the **test** asynchronous and live in one loop with the application.

We need two things that `TestClient` does not give:

- **concurrent requests**: `asyncio.gather` of ten calls;
- **the async state of the application with a plain `await`**, without `portal`.

## The idea: a conversation in one room { #idea }

`TestClient` is like talking to a colleague in another office through a secretary. You write a note, the secretary carries it, waits for the answer and comes back. You want to find something out from their cupboard (Redis): again through the secretary (`portal`). And you cannot hand over ten notes at once: there is one secretary, and they walk one trip at a time.

`httpx.AsyncClient` with `ASGITransport` is when the colleague sits in the same room with you. You can speak to them directly (`await`), look into their cupboard yourself, and ten people can talk to them at once. But there is a price: when you come into the room, you have to switch on the light yourself, that is, run `lifespan`. The secretary did that for you.

| Office | API test |
|---|---|
| a colleague in another office, through a secretary | `TestClient`: the application in a separate thread, `portal.call` |
| notes one at a time | requests one by one |
| a colleague in the same room | `httpx.AsyncClient` + `ASGITransport`: one event loop |
| ten people speaking at once | `asyncio.gather(*requests)` |
| switching on the light as you walk in | running `lifespan` yourself |

## First, plain Python { #plain-python }

What does "calling an application without a network" mean? A FastAPI application is an **ASGI application**, and an ASGI application is just an async function with three arguments: `scope` (a dictionary describing the request), `receive` (where to read the body from) and `send` (where to write the response). It can be called by hand (`examples/testing/step05/plain_asgi_call.py`, from the step folder: `PYTHONPATH=. python ../../examples/testing/step05/plain_asgi_call.py`):

```python
import asyncio
from typing import Any

from news_hub.api import app


async def call(path: str) -> None:
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [(b"host", b"test")], "client": ("127.0.0.1", 5000), "server": ("test", 80),
             "scheme": "http", "http_version": "1.1", "root_path": "", "asgi": {"version": "3.0"}}
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(scope, receive, send)
    status = sent[0]["status"]
    body = b"".join(m.get("body", b"") for m in sent[1:])
    print(f"GET {path} → {status} {body.decode()}")


async def main() -> None:
    await call("/health")
    try:
        await call("/api/news")
    except Exception as error:
        print(f"GET /api/news → {type(error).__name__}: {error}")

asyncio.run(main())
```

??? question "Think: `/health` needs nothing. What happens to `/api/news`, which reads the cache from Redis?"
    The output:

    ```text
    GET /health → 200 {"status":"ok"}
    GET /api/news → AttributeError: 'State' object has no attribute 'redis'
    ```

    Nobody ran `lifespan`, and it is `lifespan` that puts the Redis client into `app.state.redis`. The call `app(scope, receive, send)` handles **one request**; it does not start or stop the application. The server (uvicorn) does that with separate ASGI events, `lifespan.startup` and `lifespan.shutdown`.

This experiment shows that "a request without a network" is not magic: it is a function call with correctly built dictionaries. But building `scope` by hand, assembling the response from the `send` messages and encoding JSON into `body` is long and error-prone. That is what `httpx.ASGITransport` does for us: it turns an ordinary `client.get("/api/news")` into a call of `app(scope, receive, send)` and assembles a `Response` object from `send`. And `lifespan`, as in our script, is left to us.

## Change 1: a shared `TestDatabase` { #test-database }

The second client fixture needs the same preparation as `client`: a test database, tables, replacements of `get_db` and of the scraper. In step 4 the `client` fixture did all of it itself. A second fixture would repeat the same code, and two copies would sooner or later diverge. So the shared part was moved into a class:

```diff title="tests/integration/conftest.py: client (step 4) → TestDatabase + client + aclient (step 5)"
-@pytest.fixture
-def client() -> Iterator[TestClient]:
-    extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
-    engine = make_engine(TEST_DATABASE_URL, **extra)
-    ...
-    app.dependency_overrides[get_db] = test_db
+class TestDatabase:
+    """A test database + replacement of application dependencies. Shared by `client` (sync) and `aclient` (async)."""
+    def __init__(self) -> None: ...                  # the engine and the session factory
+    async def create_tables(self) -> None: ...
+    async def get_db(self) -> AsyncIterator[AsyncSession]: ...
+    def install(self) -> None: ...                   # dependency_overrides
+
+@pytest.fixture
+def client() -> Iterator[TestClient]: ...           # as before, through TestDatabase
+
+@pytest_asyncio.fixture
+async def aclient() -> AsyncIterator[httpx.AsyncClient]: ...
```

```python title="tests/integration/conftest.py (fragment)"
class TestDatabase:
    def __init__(self) -> None:
        # in-memory SQLite lives while the connection is open → StaticPool: one connection for the whole test
        extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
        self.engine = make_engine(TEST_DATABASE_URL, **extra)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    def install(self) -> None:
        app.dependency_overrides[get_db] = self.get_db
        app.dependency_overrides[get_session_factory] = lambda: self.factory   # background tasks go to the test database too
        app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
```

Three replacements are the three places where the application reaches the outside world through dependencies: the database session for endpoints, the session factory for background tasks, and the scraper.

??? question "Think: the class is called `TestDatabase`, it starts with `Test`. Will pytest not try to collect it as a set of tests?"
    No. pytest looks for test classes only in files matching the pattern `test_*.py` (or `*_test.py`). `conftest.py` does not match this pattern, so pytest does not collect the classes in it. If `TestDatabase` lived in `test_api.py`, pytest would try to collect it and would warn `PytestCollectionWarning: cannot collect test class 'TestDatabase' because it has a __init__ constructor`.

## Change 2: the `aclient` fixture { #aclient }

```python title="tests/integration/conftest.py (fragment)"
@pytest_asyncio.fixture
async def aclient() -> AsyncIterator[httpx.AsyncClient]:
    """An asynchronous client (step 5): the test and the application are in one event loop, without portal.

    ASGITransport does not run lifespan, so we run it ourselves to get app.state.redis.
    """
    db = TestDatabase()
    db.install()
    async with app.router.lifespan_context(app):
        await db.create_tables()
        await app.state.redis.flushdb()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
        await db.engine.dispose()
    app.dependency_overrides.clear()
```

Let us read it line by line:

| Code | What it means |
|---|---|
| `@pytest_asyncio.fixture` | an async fixture: it runs in the same event loop as the test |
| `app.router.lifespan_context(app)` | the same `lifespan` that uvicorn runs: before `yield` is the startup (the Redis client in `app.state.redis`), after it the shutdown |
| `await app.state.redis.flushdb()` | a clean Redis: just `await`, without `portal` |
| `httpx.ASGITransport(app=app)` | the request does not go to the network: httpx calls the ASGI application as a function, which is what we did by hand in [plain Python](#plain-python) |
| `base_url="http://test"` | any address; needed so that you can write `aclient.get("/health")` |
| `request.client.host` | for `ASGITransport` it is `127.0.0.1`; the rate limit builds its key from this address |

??? question "Think: what happens if you remove `async with app.router.lifespan_context(app):` and keep only the client?"
    The same as in plain Python: `lifespan` will not run, and `app.state.redis` will not appear. The check (`examples/testing/step05/aclient_no_lifespan.py`):

    ```python
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        print("без lifespan: /health →", (await c.get("/health")).status_code)
        try:
            await c.get("/api/news")
        except Exception as error:
            print(f"без lifespan: /api/news → {type(error).__name__}: {error}")

    async with app.router.lifespan_context(app):
        print("з lifespan: app.state.redis =", type(app.state.redis).__name__)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            await c.get("/health")
            r = await c.post("/api/scrape", json={"source": "ftp"})
            print("з lifespan: POST /api/scrape {source: ftp} →", r.status_code,
                  "X-RateLimit-Remaining:", r.headers.get("X-RateLimit-Remaining"))
    ```

    ```text
    без lifespan: /health → 200
    без lifespan: /api/news → AttributeError: 'State' object has no attribute 'redis'
    з lifespan: app.state.redis = FakeRedis
    з lifespan: POST /api/scrape {source: ftp} → 422 X-RateLimit-Remaining: 4
    ```

    (`без lifespan` means "without lifespan", `з lifespan` "with lifespan".)

    Notice: the error does not turn into a `500` response, it flies straight into the test. By default `ASGITransport` passes application exceptions up (`raise_app_exceptions=True`), just like `TestClient`. This is convenient: the test shows the real cause at once.

### Why Redis is in `app.state` and not in a lifespan dependency { #why-app-state }

In [step 1](../01_fastapi_basics/depends_and_lifespan.md) the news storage became a dependency `Depends(get_store, scope="lifespan")`: FastAPI itself creates it at startup and closes it at shutdown, and `app.state` is not needed. Then why is the Redis client of step 4 still in `app.state`?

??? question "Think: who, besides the endpoints, uses the Redis client in `news_hub`? And can they get a dependency through `Depends`?"
    The `rate_limit` middleware. It wraps **every** request and counts it in Redis before FastAPI even starts resolving the endpoint's dependencies:

    ```python title="news_hub/middleware.py (fragment)"
    async def rate_limit(request: Request, call_next: CallNext) -> Response:
        ...
        limiter = RateLimiter(get_redis(request))
    ```

    ```python title="news_hub/cache.py (fragment)"
    def get_redis(request: Request) -> "Redis":
        redis: Redis = request.app.state.redis
        return redis
    ```

    `Depends` works only for endpoints (and their dependencies). Middleware is a layer **around** routing: it has only the `request` and no dependency resolution. So a resource shared by middleware, background tasks and endpoints deliberately stays in `app.state`: `lifespan` creates it, and everyone takes it through `request.app.state`. Endpoints get the same client through `Depends(get_redis)`, which makes it easy to replace in tests.

For tests this means: `aclient` has to run `lifespan` itself, because it is `lifespan` that fills `app.state`.

How one test with `aclient` goes, from startup to shutdown:

```mermaid
sequenceDiagram
    participant T as test coroutine
    participant F as aclient fixture
    participant A as FastAPI app
    participant R as fakeredis
    F->>A: lifespan_context: startup
    A->>R: make_redis → app.state.redis
    F->>R: await flushdb()
    F-->>T: yield AsyncClient
    T->>A: await aclient.get("/api/news")
    A->>R: GET news:version, GET of the cache key
    A-->>T: 200, X-Cache: MISS
    T->>R: await app.state.redis.get(...)
    Note over T,R: one event loop: no portal
    F->>A: lifespan_context: shutdown
```

## The result: three tests { #result }

```python title="tests/integration/test_async_api.py (fragment)"
pytestmark = pytest.mark.asyncio


async def test_same_api_async(aclient: httpx.AsyncClient) -> None:
    assert (await aclient.get("/health")).json() == {"status": "ok"}
    created = await aclient.post("/api/news", json={"title": "Уряд затвердив новий бюджет на рік",
                                                    "url": "https://www.rbc.ua/ukr/news/budget-1.html"})
    assert created.status_code == 201
    assert (await aclient.get("/api/news/count")).json() == {"count": 1}


async def test_cache_state_is_awaited_directly(aclient: httpx.AsyncClient) -> None:
    """Without portal: the same Redis client as in the application, just await."""
    assert (await aclient.get("/api/news")).headers["X-Cache"] == "MISS"
    assert (await aclient.get("/api/news")).headers["X-Cache"] == "HIT"
    assert await app.state.redis.get("news:version") is None                  # no writes yet
    await aclient.post("/api/scrape", json={"source": "snapshot"})
    assert await app.state.redis.get("news:version") == "1"
```

`pytestmark = pytest.mark.asyncio` at module level puts the marker on all tests of the file, so there is no need to write `@pytest.mark.asyncio` above each one.

The first test repeats requests from the synchronous tests (`/health`, `POST /api/news` → `201`, `/api/news/count`): the client is different, but the responses are the same. The second one does what `portal` was needed for before: it reads the cache version straight from the application's Redis and sees how writing news changes it (the invalidation from [step 4](../04_middleware_redis/cache.md)).

```text
$ pytest -q -p no:cacheprovider tests/integration/test_async_api.py
...                                                                      [100%]
3 passed in 0.40s
```

## Change 3: the rate limit under concurrent requests { #rate-limit }

Now the main thing, the reason we did all this:

```python title="tests/integration/test_async_api.py (fragment)"
async def test_concurrent_requests_hit_rate_limit_exactly(aclient: httpx.AsyncClient) -> None:
    total = RATE_LIMIT_REQUESTS * 2
    responses = await asyncio.gather(*(aclient.post("/api/scrape", json={"source": "ftp"}) for _ in range(total)))
    statuses = sorted(r.status_code for r in responses)
    assert statuses == [422] * RATE_LIMIT_REQUESTS + [429] * RATE_LIMIT_REQUESTS
    assert await app.state.redis.get("rate:scrape:127.0.0.1") == str(total)
```

`RATE_LIMIT_REQUESTS` is 5 (`middleware.py`), so the test sends 10 requests at once. Exactly 5 must go further, the rest must get `429`. `sorted` is needed because concurrent responses arrive in an arbitrary order.

??? question "Think: the body `{"source": "ftp"}` is wrong, there is no such source. Why does the test send a bad request on purpose, and why does it expect `422` and not `200`?"
    The `422` response proves the order: the rate limit counts a request **before** the body is checked. The middleware fires before validation, so even a faulty request uses up one of the five attempts. Otherwise the server could be flooded with faulty requests without any limit, and each of them costs work for parsing and validation.

    Besides, the wrong body makes the test cheap: no request reaches the real news scrape. The last line of the test proves that the counter counted all 10, both the 5 that passed and the 5 that got `429`.

Atomicity here is provided by the `MULTI … EXEC` transaction from step 4: "+1 and learn the result" is one action:

```python title="news_hub/middleware.py (fragment)"
async with self._redis.pipeline(transaction=True) as pipe:      # MULTI … EXEC: all together or nothing
    pipe.incr(key)
    pipe.expire(key, self.window, nx=True)                        # TTL only for a new key
    pipe.ttl(key)
    count, _, ttl = await pipe.execute()
```

!!! warning "On fakeredis this test does not prove atomicity"
    fakeredis does not give up control to the event loop between commands, so races do not happen on it: this test would pass with a "naive" `GET` → `SET` counter too. The analysis and a run on a real Redis are in the chapter [The limit of a fake](fake_server.md#fakeredis-limit). So for this test the real run is `TEST_REDIS_URL=redis://localhost:6379/15 pytest`.

## Which one to use when { #when }

| | `TestClient` | `httpx.AsyncClient` + `ASGITransport` |
|---|---|---|
| test | an ordinary function | a coroutine, `@pytest.mark.asyncio` |
| `lifespan` | runs it itself (`with TestClient(app)`) | you run it (`app.router.lifespan_context`) |
| Redis / database in the test | `client.portal.call(redis.get, …)` | `await redis.get(…)` |
| concurrent requests | no, one by one | `asyncio.gather` |
| when | most API tests | concurrency, async state of the application |

In step 5 both clients live side by side: 34 test functions in `test_api.py`, `test_crud.py` and `test_redis.py` (41 tests with parametrization) stayed on `TestClient`, the three new ones are on `aclient`. There is no need to rewrite working synchronous tests.

??? question "Think: if `AsyncClient` can do everything `TestClient` can and more, why not move all the tests to it?"
    Because "can do more" is not the same as "better for every test". A synchronous test is simpler: no `async`, `await` or marker, no risk of forgetting an `await` and checking a coroutine instead of a response. For "sent a request, checked the response" `TestClient` is fully sufficient. We take the asynchronous client where you cannot do without it: concurrent requests and a direct `await` on the application state.

## The rule { #rule }

!!! tip "The rule"
    By default an API test uses `TestClient`. When you need concurrent requests or an `await` on the application state, take `httpx.AsyncClient` with `ASGITransport` and run `lifespan` yourself. Keep the shared preparation of the database and the replacements in one place (`TestDatabase`), so that both clients see the same application.

## Summary { #summary }

1. **`TestClient` is synchronous:** requests go one by one, and the application state is reached through `portal.call`.
2. **An ASGI application is an async function** `app(scope, receive, send)`. `httpx.ASGITransport` calls it instead of using the network.
3. **Calling a request does not run `lifespan`.** The server runs it; in a test with `AsyncClient` you do it yourself, with `app.router.lifespan_context(app)`.
4. **Redis is in `app.state` on purpose:** the middleware uses it, and middleware has no `Depends`.
5. **Concurrent requests are `asyncio.gather`:** 10 requests → `[422]*5 + [429]*5`. Only a real Redis proves atomicity.

## Check yourself { #check }

1. Why can a test not just write `await app.state.redis.get(...)` when it works with `TestClient`?
2. What does `httpx.ASGITransport` do if it does not open a connection?
3. Without `lifespan_context` the test fails with `AttributeError: 'State' object has no attribute 'redis'`. Why exactly like that?
4. Why can the Redis client not be made `Depends(get_redis, scope="lifespan")`, like the storage in step 1?
5. Why are the statuses sorted before the comparison in the rate limit test?

??? success "Answers"

    1. The Redis client belongs to the event loop of the application, which runs in another thread. A coroutine of this client has to be executed in its loop, and `client.portal.call(...)` is for that.
    2. It builds an ASGI `scope` from the request, calls `app(scope, receive, send)` and assembles the response from the `send` messages, the same thing we did by hand in plain Python.
    3. `lifespan` creates `app.state.redis`. `ASGITransport` only handles requests, it does not run the application startup, so there is no `redis` attribute in `app.state`.
    4. Because the `rate_limit` middleware uses the client, and middleware does not resolve dependencies: it has only the `request`. The shared resource lives in `app.state`, and endpoints take it through an ordinary `Depends(get_redis)`.
    5. `asyncio.gather` returns the responses in the order of the requests, but **which** request reaches the counter first is chance. The five `422` can end up in any positions; after sorting the list is always the same.

**Next:** [pytest-cov Report: Missing Lines, Branches, SQLAlchemy](coverage.md): red lines as questions. We already have 92 tests, and every chapter found a new bug. But is there still code that no test runs? A coverage report will answer, if you set it up correctly.
