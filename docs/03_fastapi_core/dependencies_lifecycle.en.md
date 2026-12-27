---
title: "FastAPI Lifespan and Depends with yield: When Cleanup Runs"
description: "When the code after yield in a FastAPI dependency runs, how to keep resources in lifespan while the server works, and how max_concurrency limits calls."
---

# FastAPI Lifespan and Depends with yield: When Cleanup Runs

**In short.** By default the code after `yield` in a dependency runs **after** the response has gone to the client, so a `commit()` there can fail when the client has already seen success. Create resources for the whole life of the server in `lifespan`, and limit simultaneous calls of a dependency with `max_concurrency`.

> **What you will take away from this chapter.** In the [previous chapter](dependencies.md) a dependency lived for one request: opened a connection, handed it over, closed it. Here are three harder questions that arise as soon as the application goes into use. **When exactly** does the cleanup after `yield` run: before the response or after? How do you keep a resource **for the whole time the server runs** (a connection pool, an HTTP client)? And how do you stop fifty requests from grabbing five database connections at the same time? Code: [`examples/fastapi_limits/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_limits).

## Story: `201`, but the note is not in the database { #story }

In the notes every storage method does `commit()` itself: created, saved; changed, saved ([chapter 10](../notes_tutorial/10_orm.md)). Dmytro gets tired of the repetition and tries to move `commit()` into one place: into the `get_session` dependency, after `yield`. The endpoint finished, the dependency saved everything together.

Olena writes a new note on her phone. The server answers `201 Created`, the screen cheerfully shows "Saved". And a minute later the note is not in the list.

In the server log there is a `COMMIT` error that happened **after** the response. The code after `yield` is written as in the [previous chapter](dependencies.md#yield). The code is correct, the result is not.

??? question "Think: what if the code after `yield` runs after the client has already received the response?"
    Then the client learns about success before it has happened. If `COMMIT` fails, the `201` response is already gone, and it cannot be corrected. That is exactly how it is by default: see below, with measurements. Everything in this chapter is about **when** a dependency lives and **how many** of its copies work at the same time.

## When exactly does the code after `yield` run { #yield-timing }

The code after `yield` runs after the endpoint. But **before or after the client has received the response?** Since FastAPI 0.118 it is **after**, unless said otherwise. A check on a real server (uvicorn), where the cleanup takes 1.5 s:

```python
def slow_cleanup():
    yield "res"
    time.sleep(1.5)


@app.get("/slow")
def slow(r: Annotated[str, Depends(slow_cleanup)]) -> dict: ...


@app.get("/slow-fn")
def slow_fn(r: Annotated[str, Depends(slow_cleanup, scope="function")]) -> dict: ...
```

```text
$ curl -w "перший байт %{time_starttransfer}s" localhost:8000/slow
slow:    перший байт 0.009s
slow-fn: перший байт 1.639s
```

(`перший байт` means "first byte".)

| `scope` | Cleanup | What for |
|---|---|---|
| `"request"` (default) | after the response is sent | close a file, return a connection to the pool: the client does not wait |
| `"function"` (FastAPI ≥ 0.121) | after the endpoint, **before** the response | `COMMIT`: the client must find out if it failed |
| `"lifespan"` (FastAPI ≥ 0.166) | when the application stops; before `yield`, once at startup | a pool, an HTTP client, an ML model: [below](#lifespan-deps) |

For a database this is crucial. In Dmytro's attempt `get_session` does `commit()` after `yield`. With `scope="request"` Olena got `201 Created`, the `COMMIT` failed only afterwards, and the note is not in the database. The cure is one word where the dependency is attached:

```python
SessionDep = Annotated[Session, Depends(get_session, scope="function")]
```

Now `COMMIT` runs before the response, and if it fails, Olena will see an error, not "Saved". The other way is the one that was there at the start and remains in the notes route: `commit()` in the storage, that is, still while the endpoint is running; then only closing the session is left after `yield`, and the default `scope` is safe.

## `lifespan`: resources for the whole time the server runs { #lifespan }

A dependency lives for one request. What has to live longer (a connection pool, an HTTP client, a storage) is created in `lifespan`, and a dependency only hands it over from `app.state`:

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.storage = NoteStorage()    # once at startup
    yield                                # the server is running
    app.state.storage.clear()            # once at shutdown


app = FastAPI(lifespan=lifespan)


def get_storage(request: Request) -> NoteStorage:
    return request.app.state.storage
```

`NoteStorage` here is the in-memory note storage, as in [chapter 7 of the notes](../notes_tutorial/07_project.md) (the `clear` method means "forget everything"). If it were created in an ordinary dependency, every request would get a new, empty storage, and a freshly created note would disappear.

| | `lifespan` | a dependency with `yield` |
|---|---|---|
| how many times | once for the whole time the server runs | for every request |
| what is created there | a connection pool, a Redis client, an HTTP session, an ML model | a database session from the pool, a transaction |
| cleanup | when the server stops | after the endpoint: after the response (`scope="request"`) or before it (`scope="function"`) |

`@app.on_event("startup")` / `"shutdown"` is the old way, deprecated in FastAPI. `lifespan` keeps startup and shutdown in one function, so the resource and its closing are seen side by side.

In tests `lifespan` runs only with `with TestClient(app) as c:`.

### Lifespan dependencies: `Depends(scope="lifespan")` { #lifespan-deps }

Since FastAPI 0.166 the same resource can be declared as a **dependency that lives for the whole time the application runs**. The FastAPI documentation now recommends exactly this, and the `lifespan` function for ready-made handlers from third-party libraries ([Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/)):

- `Depends(f, scope="lifespan")`: FastAPI calls `f` **once at startup**, and all requests get the value;
- if `f` has `yield`, the code after it runs **at shutdown**;
- a lifespan dependency can depend on other lifespan dependencies (settings → pool), but not on the request;
- `FastAPI(dependencies=[Depends(f, scope="lifespan")])` runs `f` at startup even if no endpoint needs the value (create tables, warm up a cache).

**Task.** There is one connection pool per application, and every request takes its own session from it. Code: [`examples/fastapi_limits/lifespan_deps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/lifespan_deps_demo.py):

```python
def database_url() -> str:
    return "postgresql://db/notes"


def get_pool(url: Annotated[str, Depends(database_url, scope="lifespan")]) -> Iterator[Pool]:
    pool = Pool(url)            # before yield: at application startup
    yield pool
    pool.close()                # after yield: at shutdown


PoolDep = Annotated[Pool, Depends(get_pool, scope="lifespan")]


def get_session(pool: PoolDep) -> Iterator[str]:      # an ordinary dependency: for every request
    yield pool.session()


SessionDep = Annotated[str, Depends(get_session)]


def create_tables(pool: PoolDep) -> None: ...


app = FastAPI(dependencies=[Depends(create_tables, scope="lifespan")])


@app.get("/notes")
def list_notes(session: SessionDep, pool: PoolDep) -> dict[str, str | int]: ...
```

```text
1) Старт застосунку: with TestClient(app) запускає lifespan
  [lifespan] database_url()
  [pool] відкрито пул до postgresql://db/notes
  [lifespan] create_tables() через пул postgresql://db/notes
   — старт завершено, далі три запити
  [request] видано сесія №1
  [request] видано сесія №2
  [request] видано сесія №3
   {'session': 'сесія №1', 'pool_id': 7872}
   {'session': 'сесія №2', 'pool_id': 7872}
   {'session': 'сесія №3', 'pool_id': 7872}
   той самий пул у всіх запитах: True
  [pool] пул закрито, видано сесій: 3
   — вийшли з with: зупинка
```

(In the output: "application startup: `with TestClient(app)` runs lifespan"; `відкрито пул` "pool opened"; `старт завершено, далі три запити` "startup finished, then three requests"; `видано сесія №1` "handed out session #1"; `той самий пул у всіх запитах` "the same pool in all requests"; `пул закрито, видано сесій: 3` "pool closed, sessions handed out: 3"; `вийшли з with: зупинка` "left the with block: shutdown".)

The startup order goes from a dependency to what depends on it: first `database_url`, then the pool, then `create_tables`. Compared with `app.state`:

| | `lifespan` + `app.state` | `Depends(scope="lifespan")` |
|---|---|---|
| where the resource is created | in the `lifespan` function | in the dependency itself, next to whoever uses it |
| how to get it in an endpoint | `request.app.state.pool`, with no type for mypy | `pool: PoolDep`, typed |
| override in tests | `app.state.pool = fake` or monkeypatch | `app.dependency_overrides[get_pool]` |
| from which FastAPI version | any | 0.166 |

**Tests.** FastAPI looks up lifespan dependencies **at startup**, so the override is set **before** `with TestClient(app)` ([Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/)):

```python
app.dependency_overrides[get_pool] = lambda: FakePool("memory://")
try:
    with TestClient(app) as client:
        print(client.get("/notes").json()["session"])
finally:
    app.dependency_overrides.clear()
```

```text
  [pool] відкрито пул до memory://
  [lifespan] create_tables() через пул memory://
  [request] видано фейкова сесія
   фейкова сесія
```

(`фейкова сесія` means "fake session".)

**A mistake FastAPI catches right away.** A lifespan dependency is created before the first request, so it has no request. An attempt to get `Request` fails already when the route is declared, not on the first request:

```text
DependencyScopeError: Lifespan dependency "request_path" requires "request" to be a dependency with scope="lifespan".
```

Two more limits from the documentation:

- routes from `include_router()` belong to the main application: a lifespan dependency is initialized at its startup, even if only one route of the router uses it. A **mounted** sub-application (`app.mount`) has its own lifespan, and the startup of the main one does not run it;
- every worker process (`uvicorn --workers 4`) has its own instance of the resource.

In the notes Dmytro uses exactly this way: the in-memory storage, and later the database `engine`, are lifespan dependencies `Depends(get_storage, scope="lifespan")` ([chapter 7](../notes_tutorial/07_project.md)) and `Depends(get_engine, scope="lifespan")` ([chapter 10](../notes_tutorial/10_orm.md)). The `lifespan` function is needed when the resource is used not only by endpoints but also by middleware or background tasks: `Depends` does not reach them.

## A concurrency limit: `max_concurrency` { #max-concurrency }

**Task.** The database pool has 5 connections, and there are 50 simultaneous requests. Without a limit 50 sessions will wait for a connection from the pool at the same time, and some will fail with a pool timeout. Since FastAPI 0.163 a dependency can be limited: `Depends(get_session, max_concurrency=5)` allows no more than five simultaneous calls, the rest **wait** without occupying a thread ([Limit dependency concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency)).

Code: [`examples/fastapi_limits/concurrency_limit_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_limits/concurrency_limit_demo.py). A "session" lasts 0.2 s, 6 simultaneous requests arrive:

```python
LimitedSession = Annotated[str, Depends(get_session, max_concurrency=2)]   # ONE Depends object: one limit


@app.get("/a")
async def route_a(session: LimitedSession) -> str: ...


@app.get("/b")
async def route_b(session: LimitedSession) -> str: ...


@app.get("/c")
async def route_c(session: Annotated[str, Depends(get_session, max_concurrency=2)]) -> str: ...   # its own limit
```

```text
Без ліміту:
  6 запитів ['/no-limit']: коди {200}, одночасно сесій ≤ 6, 0.2 с
max_concurrency=2, один SessionDep на /a і /b — ліміт спільний:
  6 запитів ['/a', '/b']: коди {200}, одночасно сесій ≤ 2, 0.6 с
/a через SessionDep і /c з власним Depends(..., max_concurrency=2) — ліміти окремі:
  6 запитів ['/a', '/c']: коди {200}, одночасно сесій ≤ 4, 0.4 с
```

(In the output: `Без ліміту` "without a limit"; `6 запитів` "6 requests"; `коди` "status codes"; `одночасно сесій ≤ 6` "at most 6 sessions at once"; "one `SessionDep` on /a and /b: the limit is shared"; "/a through `SessionDep` and /c with its own `Depends(..., max_concurrency=2)`: the limits are separate".)

What you can see:

- **Requests are not rejected**, they wait: all six get `200`, but with a limit of 2 they go in three waves (0.6 s instead of 0.2). This is not a rate limit and not `429`.
- **The limit belongs to the `Depends` object, not to the function.** `/a` and `/b` through one `LimitedSession` share two slots. `/c` writes a new `Depends(get_session, max_concurrency=2)` and has its own two slots, although the function is the same: 4 together.
- **A dependency with `yield` holds its slot until the code after `yield` has run.** When that happens is decided by `scope`: `"request"` is after the response is sent, `"function"` is before it. For `scope="lifespan"` a limit makes no sense: the value is created once. Limit the dependency that hands out a session per request, not the pool.

Limits the documentation warns about:

- the limit is **separate for each process and event loop**: `--workers 2` with `max_concurrency=5` means up to 10 sessions together. FastAPI does not know the size of the database pool: choose the limit to match the number of connections and leave a reserve for other parts of the application;
- **deadlock:** `Depends(get_session, max_concurrency=1, use_cache=False)` twice in one request: the second call waits until the first is closed, and the first is closed only at the end of the request. If a request needs several limited resources, always take them in the same order.

## Later, in the news project { #news-hub }

In the news aggregator `commit()` has been in the dependency from the start, exactly the way Dmytro wanted to do it in the notes: `get_db` does it after `yield`. That is why from [step 3](../tutorials/03_sqlalchemy_alembic/index.md) the session is attached as `Depends(get_db, scope="function")`, and the test `test_failed_commit_is_500_not_200` checks that a failed `COMMIT` gives the client `500`.

News Hub uses both ways, and each has its reason. The storage in step 1 is needed only by endpoints, so it is a lifespan dependency `Depends(get_store, scope="lifespan")`. The Redis client from step 4 and the LLM client from step 7 are also needed by middleware and background tasks, which `Depends` does not reach. So the `lifespan` function creates them and puts them into `app.state`, and the endpoints get them through ordinary dependencies (`get_redis`, `get_llm_client`). The `lifespan` function + `app.state` remains a supported way, and it works in any FastAPI version.

| What | Where |
|---|---|
| `SessionDep` → `get_db` with `yield`, `scope="function"`: `COMMIT` before the response | [step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |
| `StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]`: a storage for the whole time of work | [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) |
| `lifespan` + `app.state`: a Redis client (needed by middleware too), an LLM client (needed by the background collector too) | [step 4](../tutorials/04_middleware_redis/cache.md), [step 7](../tutorials/07_llm_api/index.md) |
| the test `test_failed_commit_is_500_not_200` | [step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `commit()` after `yield` without `scope="function"` | the client gets `201`, and `COMMIT` fails after the response | `Depends(get_session, scope="function")` |
| a server-wide resource in a per-request dependency | a new connection pool for every request | the pool in `lifespan` or `Depends(..., scope="lifespan")`, a connection from the pool in a per-request dependency |
| `dependency_overrides` for a lifespan dependency after entering `with TestClient(app)` | the override has no effect: lifespan dependencies were already created at startup | set the override before `with` |
| a new `Depends(get_session, max_concurrency=5)` in every route | every route has its own 5 slots, together more than there are connections in the pool | one alias `SessionDep = Annotated[..., Depends(..., max_concurrency=5)]` for all routes |
| `@app.on_event("startup")` | a deprecated way, `DeprecationWarning` | `lifespan` or `Depends(..., scope="lifespan")` |
| `TestClient(app)` without `with` | the application does not start: for a lifespan dependency `DependencyScopeError: Lifespan dependency ... was not initialized`, for `app.state` `AttributeError: 'State' object has no attribute ...` | `with TestClient(app) as client:` |

## Check yourself { #questions }

1. When does the code after `yield` in a dependency run by default? And with `scope="function"`? And after `yield` in `lifespan`?
2. Dmytro moved `commit()` into `get_session`, after `yield`. Why is `scope="function"` needed now?
3. How does `lifespan` + `app.state` differ from `Depends(..., scope="lifespan")`?
4. Why does `max_concurrency` not reject extra requests but make them wait? How does that differ from a rate limit?
5. Two routes must share one limit of 5 sessions. How do you write it?

??? success "Answers"

    1. By default (`scope="request"`) after the response is sent; with `scope="function"` after the endpoint but before the response. In `lifespan`, when the server stops.
    2. The `COMMIT` after `yield` must happen before the response: if it fails, the client has to get `500`, not `201`.
    3. In the first, the resource is created in the `lifespan` function and taken from `request.app.state` without a type. In the second, the resource is declared as a dependency next to those who use it, with a type for mypy and with overriding through `dependency_overrides`.
    4. `max_concurrency` protects a resource (a connection from the pool): the request gets it a little later. A rate limit protects the server from the client and answers `429`: [Rate limit](../06_middleware_cache_jobs/rate_limiting.md).
    5. One alias, for example `SessionDep = Annotated[str, Depends(get_session, max_concurrency=5)]`, in the parameters of both routes.

## What's next { #next }

[FastAPI Project Structure: APIRouter in a Bigger App](routers.md): when there are too many endpoints for one file.

**Sources:** FastAPI — [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/), [Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/lifespan/), [Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [Advanced Dependencies: max_concurrency](https://fastapi.tiangolo.com/advanced/advanced-dependencies/#limit-dependency-concurrency).
