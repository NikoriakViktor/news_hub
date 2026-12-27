---
title: "FastAPI TestClient Example and Async Tests with AsyncClient"
description: "How to test a FastAPI endpoint: TestClient, dependency_overrides for the database, lifespan in tests, 500 errors, and AsyncClient with ASGITransport."
---

# FastAPI TestClient Example and Async Tests with AsyncClient

**In short.** Create `client = TestClient(app)`, call `client.get("/notes")` and check `response.status_code` and `response.json()`. Replace the database or login through `app.dependency_overrides`. To make `lifespan` run, open the client with `with`. For async tests take `httpx.AsyncClient` with `ASGITransport`.

> **What you will take away from this chapter.** First you will test endpoints in the simplest way: you will call them as ordinary Python functions. You will see that such a test misses the main things: validation, response codes, middleware. Then `TestClient` will send a request through the whole application without a network and without a server, and `app.dependency_overrides` will replace the database and the mail without touching the endpoint code. Separately, lifespan dependencies (`Depends(..., scope="lifespan")`, like the storage in step 1): why they can be overridden only **before** startup. And the traps: a `lifespan` that did not run, an exception instead of `500`, overrides that outlived a test, `httpx.AsyncClient` for concurrent requests.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): [`newsapp/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/api.py), [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py), [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_api.py), [`tests/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_async_api.py); without pytest: [`demos/plain_call_endpoint.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_call_endpoint.py), [`demos/first_test_client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/first_test_client.py), [`demos/lifespan_deps_override.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/lifespan_deps_override.py); the traps are in [`demos/test_client_pitfalls.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_client_pitfalls.py). `X-Request-ID`, object addresses and times depend on the run.
>
> **How to read.** The chapter has "Think" questions. Answer on your own first, even if it is a guess, and only then open the hint.

## Story: "Everything Is Green in the Tests" { #story }

Dmytro wrote the news endpoints and checked them the way he already knows how to check functions: he called `create_article(...)` and `get_article(...)` in tests and compared the result. Everything is green.

Taras connects the mobile app and writes three messages in a row:

1. "I send a title of four letters and get 422 in response, but your tests say nothing about it. Is it meant to be like that?"
2. "I search `?q=` with an empty string and get 422. But in your test an empty search returns all the news."
3. "I need an `X-Request-ID` header in every response, so I can send it to you in bug reports. Is it really always there?"

Dmytro opens his tests: not one of them has ever seen a `422` or a header.

??? question "Think: the endpoint functions are the very ones that work in the application. Why do tests that call them directly not see what Taras writes about?"
    Because the validation of the body and parameters, the response codes and the headers are done not by the endpoint function but by **FastAPI around it**. When an HTTP request comes, FastAPI finds the route, parses the JSON, checks it with the Pydantic model, checks `Query(min_length=2)`, calls the dependencies, and only then the function. And the response goes through a middleware that adds `X-Request-ID`. A direct call of the function skips all of this. Let us see it live.

## First, Plain Python { #plain-python }

An endpoint in FastAPI is an ordinary Python function. So the simplest test is to call it, passing the arguments yourself: a database session, a body model, parameters.

```python title="demos/plain_call_endpoint.py (fragment)"
engine = make_engine("sqlite://")
Base.metadata.create_all(engine)

with Session(engine) as db:
    print("1. health()                       →", health())
    article = create_article(ArticleIn(title="Уряд ухвалив бюджет", source="rbc.ua"), db)
    print("2. create_article(...)            →", type(article).__name__, article.slug)
    print("3. search_articles(db, q='')      →", [a.slug for a in search_articles(db, q="")])
    try:
        get_article("немає-такої", db)
    except Exception as error:
        print("4. get_article('немає-такої', db) →", type(error).__name__, error)
    try:
        create_article({"title": "Коро", "source": "rbc.ua"}, db)
    except Exception as error:
        print("5. create_article(dict, db)       →", type(error).__name__, error)
```

??? question "Think: what will each of the five calls return? In particular: what status does `get_article` give for a news item that does not exist, and what happens with the 4-letter title?"
    The output has Ukrainian data: the slug `уряд-ухвалив-бюджет` comes from the title "Government approved the budget", and the message of call 4 means "news item not found".

    ```text
    $ python demos/plain_call_endpoint.py
    1. health()                       → {'status': 'ok'}
    2. create_article(...)            → Article уряд-ухвалив-бюджет
    3. search_articles(db, q='')      → ['уряд-ухвалив-бюджет']
    4. get_article('немає-такої', db) → HTTPException 404: новину не знайдено
    5. create_article(dict, db)       → AttributeError 'dict' object has no attribute 'title'
    ```

    There is not a single **status**. `create_article` returned an `Article` table object, not JSON with `201`. `get_article` raised an `HTTPException`: it is FastAPI, not the function, that turns it into a `404` response. The empty search returned everything, although `Query(min_length=2)` should have answered `422`. And the dictionary with a 4-letter title did not even get to Pydantic: an `AttributeError` happened, which never happens in a real application.

??? question "Think: what does this way of testing not see at all? Name at least four things."
    1. **Validation.** FastAPI checks the body (`ArticleIn`) and the parameters (`Query(min_length=2)`) before it calls the function. A direct call skips it, so the test does not see `422`.
    2. **Response codes and body.** `201`, `404`, `409` and serialization through `response_model` (`ArticleOut` without the `id` field) are done by FastAPI after the function.
    3. **Middleware.** `X-Request-ID` is added by `request_id`, which every HTTP request goes through. It does not wrap the function.
    4. **Dependencies.** We created the session `db` ourselves. The real `get_db` with its `COMMIT`/`ROLLBACK` and the `lifespan` that prepares the session factory did not run in the test.
    5. **Error handling.** What does the client see if the endpoint raises an unexpected exception: a `500` without details or a traceback with a password?

    Another obvious way is to start a real server (`fastapi dev`) and send requests over the network. It sees everything, but it is slow, needs a free port, and the database and mail in it will be real.

## The Problem { #problem }

A function is checked by calling the function. An endpoint is more than that: a route, a Pydantic check of the body, dependencies (`Depends`), middleware, error handlers, `lifespan`, serialization of the response. A test that calls the endpoint function directly checks none of this, as we just saw. Starting a real server (`uvicorn`) and sending requests over the network is slow, needs a free port, and the database and mail will be real.

We need a third way: a request that goes through the **whole** stack of the application, as from a browser, but without a network, in milliseconds, and with a test database and a fake mail service instead of the real ones.

## How FastAPI Solves It { #solution }

FastAPI (more exactly Starlette, on which it is built) gives two tools:

| Pain | What FastAPI gives |
|---|---|
| a direct function call skips validation, statuses, middleware | **`TestClient`**, a client that calls the ASGI application **as a function**, without a network, but through the whole stack |
| a real server is slow and needs a port | `TestClient` opens no port: a request is a Python call in the same process |
| a test needs a test database and a fake mail, and the endpoint code must not change | **`app.dependency_overrides`**, a dictionary "real dependency → test one", which FastAPI checks before every call of a dependency |
| a test must see the start and stop of the application (`lifespan`) | `with TestClient(app)` starts `lifespan` on entry and stops it on exit |
| concurrent requests are needed | **`httpx.AsyncClient`** with `ASGITransport`: the same, but in the event loop of the test |

This is the same principle as in the [previous chapter](test_doubles.md#mental-model): a dependency that comes from outside can be replaced. In FastAPI the "parameter" is `Depends`, and "passing a double as an argument" is `dependency_overrides`.

## How It Works Inside { #mental-model }

A request in a test goes the same way as from a browser, only without a network. Here is `POST /digest`, where the mail is replaced by a class that raises `RuntimeError`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. client"]
        direction LR
        A1["client.post('/digest',<br>json={subscribers: [...]})"] --> A2["ASGI call of app<br>no network"]
    end
    subgraph S2 ["2. middleware request_id"]
        direction LR
        B1["X-Request-ID<br>a new uuid4"]
    end
    subgraph S3 ["3. dependencies"]
        direction LR
        C1{"get_db in<br>dependency_overrides?"} -- yes --> C2["test_get_db<br>test session"]
        C3{"get_mailer in<br>overrides?"} -- yes --> C4["BrokenMailer()"]
    end
    subgraph S4 ["4. endpoint"]
        direction LR
        D1["send_digest"] --> D2["RuntimeError<br>not ConnectionError"]
    end
    subgraph S5 ["5. ServerErrorMiddleware"]
        direction LR
        E1{"raise_server_<br>exceptions?"} -- yes --> E2["the exception flies<br>into the test"]
        E1 -- no --> E3["500<br>Internal Server Error"]
    end
    S1 --> S2 --> S3 --> S4 --> S5

    class A1,A2,B1,D1 step
    class C1,C3,E1 decision
    class C2,C4 warning
    class D2,E2 error
    class E3 success
```

Compare with plain Python: a direct function call is only step 4. The test never saw steps 1–3 and 5.

The two clients we will talk about:

| | `TestClient` | `httpx.AsyncClient` + `ASGITransport` |
|---|---|---|
| test | an ordinary function | a coroutine (`@pytest.mark.asyncio`) |
| application | in its own thread and event loop (anyio portal) | in the event loop of the test |
| `lifespan` | started by `with TestClient(app)` | not started; `app.router.lifespan_context(app)` |
| application exception | flies into the test by default | flies into the test (`raise_app_exceptions=True`) |
| concurrent requests | no, one at a time | `asyncio.gather` |
| library | `httpx2` in Starlette 1.x (earlier `httpx`) | `httpx` |

## The Application We Test { #app }

```python title="newsapp/api.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = make_engine(DATABASE_URL)
    Base.metadata.create_all(engine)
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.mailer = SmtpMailer()
    yield
    engine.dispose()


def get_db(request: Request) -> Iterator[Session]:
    """A session per request: COMMIT if the endpoint succeeds, ROLLBACK if it failed."""
    with request.app.state.session_factory() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


def get_mailer(request: Request) -> Mailer:
    return request.app.state.mailer


DbDep = Annotated[Session, Depends(get_db)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
```

The endpoints: `GET /health`, `POST /articles` (`201`, `409` for a duplicate, `422` for a title without words), `GET /articles/{slug}` (`404`), `GET /articles?q=` (search), `POST /digest` (mailing through `get_mailer`). The `request_id` middleware returns the client's `X-Request-ID` if it is safe (`[A-Za-z0-9-]{1,64}`), or a new one.

Here the resources are created by the `lifespan` function, which puts them into `app.state`, and the dependencies `get_db` and `get_mailer` take them from there. This is the classic way. The storage of [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) is made differently, as a lifespan dependency `Depends(get_store, scope="lifespan")`. Both ways are tested through `dependency_overrides`, but the moment of overriding differs: there is a [separate section](#lifespan-deps) about it.

## `TestClient` { #test-client }

`TestClient` is an object with the methods `get`, `post`, `delete`…, like an HTTP client. Only the request goes not into the network but straight into `app`:

```python title="demos/first_test_client.py (fragment)"
with TestClient(app) as client:
    short = client.post("/articles", json={"title": "Коро", "source": "rbc.ua"})
    print(short.status_code, short.json())
    created = client.post("/articles", json=BUDGET)
    print(created.status_code, created.headers["X-Request-ID"], created.json())
    again = client.post("/articles", json=BUDGET)
    print(again.status_code, again.json())
    missing = client.get("/articles/немає-такої")
    print(missing.status_code, missing.json())
```

??? question "Think: these are the same calls as in plain Python. Which statuses will be printed now? Will the response have the `id` field of the table?"
    The messages are in Ukrainian: "a news item with this slug already exists" (`409`) and "news item not found" (`404`).

    ```text
    $ python demos/first_test_client.py
    422 {'detail': [{'type': 'string_too_short', 'loc': ['body', 'title'], 'msg': 'String should have at least 5 characters', 'input': 'Коро', 'ctx': {'min_length': 5}}]}
    201 ecb8f37a31f349a9851faba489f3d0a7 {'slug': 'уряд-ухвалив-бюджет', 'title': 'Уряд ухвалив бюджет', 'source': 'rbc.ua'}
    409 {'detail': 'новина з таким slug уже є'}
    404 {'detail': 'новину не знайдено'}
    ```

    Now you see everything that was missing: `422` with the exact place of the mistake (`loc: ['body', 'title']`), `201` for creation, `409` for a duplicate, `404` as a response and not an exception. In the headers there is the `X-Request-ID` from the middleware. There is no `id` field: `response_model=ArticleOut` filtered it out. Taras will see the same from his app.

`TestClient` has the interface of `httpx.Client`: `get`, `post(json=...)`, `params=`, `headers=`, `cookies`, and the response has `status_code`, `json()`, `text`, `headers`. The application runs in a separate thread with its own event loop, so the test stays an ordinary synchronous function. Constructor parameters useful in tests: `base_url`, `headers` (by default for every request; this is how News Hub adds the admin token), `raise_server_exceptions`, `follow_redirects`.

In Starlette 1.x `TestClient` works on the **`httpx2`** package; it still works with the old `httpx`, but with a warning:

```text
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
```

That is why the `requirements.txt` of the example has both: `httpx2` for `TestClient`, `httpx` for `AsyncClient` (and as an ordinary HTTP client).

### What to Check in a Response { #assertions }

```python title="tests/test_api.py (fragmentи)"
def test_create_then_get(client: TestClient) -> None:
    created = client.post("/articles", json=BUDGET)
    assert created.status_code == 201
    assert created.json() == {"slug": "уряд-ухвалив-бюджет", **BUDGET}
    assert client.get("/articles/уряд-ухвалив-бюджет").json()["title"] == BUDGET["title"]


@pytest.mark.parametrize(("body", "loc"), [
    ({"title": "Коро", "source": "rbc.ua"}, ["body", "title"]),           # min_length=5
    ({"title": "Уряд ухвалив бюджет", "source": "x" * 21}, ["body", "source"]),
    ({"title": "Уряд ухвалив бюджет"}, ["body", "source"]),               # the field is missing
], ids=["short-title", "long-source", "missing-source"])
def test_invalid_body_is_422(client: TestClient, body: dict[str, str], loc: list[str]) -> None:
    response = client.post("/articles", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == loc
```

The `client` fixture gives a ready `TestClient` with a test database and a fake mail service; how exactly is [below](#overrides).

??? question "Think: a `422` response has both `msg` (`"String should have at least 5 characters"`) and `loc` (`["body", "title"]`). Which is more reliable to check in a test, and why?"
    `loc`. The text of `msg` is written by Pydantic, and it changes between versions (wording, language, details). The path to the field is part of the API contract: the client uses it to find which field to highlight in red. A test on `msg` would turn red after a library update, although the API did not change.

- **Status and body together.** `assert (response.status_code, response.json()) == (404, {"detail": "новину не знайдено"})` is one line (the detail means "news item not found"), and on failure you see both.
- **Check `422` by `loc`** (and `type`), not by the text of `msg`.
- **`json=`, not `data=`**: `data=` sends a form, and an endpoint with a Pydantic model answers `422`.
- **One scenario, several requests.** `test_duplicate_is_409_and_first_survives`: `201`, then `409`, then `GET` of the first one gives `200`. This checks not only the response code but also that the `ROLLBACK` after the duplicate did not touch what was already saved.

## `dependency_overrides` { #overrides }

`TestClient` takes a request through the whole application, together with the real `get_db` and the real `get_mailer`. But we need a test database that is rolled back after the test, and a fake mail service that sends nothing.

??? question "Think: the endpoint `digest(data, db: DbDep, mailer: MailerDep)` does not know where `mailer` comes from: `Depends(get_mailer)` gives it. What has to change so that in a test a `FakeMailer` appears there and the endpoint code stays the same?"
    Change not the endpoint but **which function FastAPI calls** instead of `get_mailer`. If FastAPI had a dictionary "instead of this dependency call that one", the test would put `get_mailer → lambda: fake` there. There is such a dictionary: `app.dependency_overrides`.

`app.dependency_overrides` is an ordinary dictionary on the application object: **the key is the original dependency function, the value is what to call instead of it**. Before every call of a dependency FastAPI looks into this dictionary, so the endpoint code does not change.

```python title="tests/conftest.py (fragment)"
@pytest.fixture
def client(db: Session, mailer: FakeMailer) -> Iterator[TestClient]:
    """The API on top of a test session and a fake mailer; lifespan runs (with), overrides are removed."""
    def test_get_db() -> Iterator[Session]:              # the same contract as newsapp.api.get_db
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise

    app.dependency_overrides[get_db] = test_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

Here everything from the previous chapters works together: the fixtures `db` and `mailer` ([Fixtures](fixtures.md#basics-chain)), the fake mail ([Mock, Stub and Fake](test_doubles.md#spy-fake)), cleanup after `yield`.

| Rule | Why |
|---|---|
| the key is **the same** function object as in `Depends(...)` | the override is looked up by `is`; a copy or a wrapper with the same name will not work |
| the override keeps the **contract** of the original | `test_get_db` also does `commit` and `rollback`; otherwise the test checks a different application |
| the override may have its own parameters and `Depends` | FastAPI resolves it the same way as the original |
| the value is anything that can be called | `lambda: mailer`, a function, a **class** (`BrokenMailer`: FastAPI calls `BrokenMailer()`) |
| `clear()` after the test | the dictionary lives on the `app` object between tests |

The override applies to every place where the dependency is used, including nested ones (`Depends(get_db)` inside another dependency). You can also override dependencies that return settings (`get_settings`) and clients of external services: this is how the fakes from the [previous page](test_doubles.md) appear in tests.

??? question "Think: `test_get_db` in the fixture does `commit` and `rollback`, although the `db` fixture will roll back the whole transaction after the test anyway. Why these lines?"
    So that the test checks **the same** application that works in production. After an error the real `get_db` does `rollback`, and the scenario "duplicate → `409`, and the first news item is still there" stands exactly on this. An override without `rollback` would give a different result, and the test would check behavior that does not exist in production. And `commit` here closes only a savepoint, not the outer transaction of the fixture ([Tests with a Database](test_databases.md#transaction-per-test)).

!!! warning "An override that was not removed"
    A test that set `app.dependency_overrides[get_mailer] = BrokenMailer` and did not remove it breaks all the following mailing tests, and only when they run together. So overrides are set in a fixture with `yield` and `clear()` after it. The test in the example changes the override **inside** the `client` fixture, so its cleanup works for it too.

Note: `test_unexpected_error_is_500_without_details` ([below](#server-errors)) sets the `get_mailer` override **after** `with TestClient(app)` has already started the application, and it takes effect from the very next request. This is possible because `get_mailer` is an ordinary dependency: FastAPI calls it anew for every request. With a lifespan dependency this does not work.

## Lifespan Dependencies: Override Only Before Startup { #lifespan-deps }

In step 1 the news storage is not `app.state` but a **lifespan dependency**:

```python title="steps/02_typing_pydantic/news_hub/api.py (fragment)"
def get_store() -> Iterator[NewsStore]:
    store = NewsStore()                  # at application startup, before the first request
    yield store                          # the server is running here
    store.clear()                        # at shutdown


StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]
```

`scope="lifespan"` (FastAPI 0.166+) means: FastAPI calls `get_store` **once at application startup**, all requests get the same object, and the code after `yield` runs at shutdown. An everyday analogy is the storeroom of a café: it is opened in the morning, before the first visitor, and the same things are handed out from it all day; an ordinary dependency is coffee brewed anew for every order. How this dependency is made and why it is better than a global variable is in [step 1, "Storage through `Depends` and a lifespan dependency"](../tutorials/01_fastapi_basics/depends_and_lifespan.md#depends).

One rule for tests follows from this: **FastAPI takes the value of a lifespan dependency at startup**. So it reads the override at startup too. Let us check it on a small application: an SMTP connection pool is a lifespan dependency, and the `/pool` endpoint says which pool it got.

```python title="demos/lifespan_deps_override.py (fragment)"
def get_smtp_pool() -> Iterator[SmtpPool]:
    pool = SmtpPool("справжній SMTP")
    print(f"    [старт] відкрито пул: {pool.name}")
    yield pool
    print(f"    [зупинка] закрито пул: {pool.name}")


PoolDep = Annotated[SmtpPool, Depends(get_smtp_pool, scope="lifespan")]
app = FastAPI()


@app.get("/pool")
def which_pool(pool: PoolDep) -> dict[str, str]:
    return {"pool": pool.name}


def fake_pool() -> SmtpPool:
    print("    [старт] фейковий пул")
    return SmtpPool("фейк")
```

(In this code, `справжній SMTP` means "real SMTP" and `фейк` means "fake"; `[старт]` is "[startup]", `[зупинка]` is "[shutdown]".)

First, an override **before** `with TestClient(app)`, as in the fixtures of step 2:

```python
app.dependency_overrides[get_smtp_pool] = fake_pool
try:
    with TestClient(app) as client:
        print("   ", client.get("/pool").json())
        print("   ", client.get("/pool").json(), "— другий запит, пул той самий, нового старту немає")
finally:
    app.dependency_overrides.clear()
```

??? question "Think: how many times will `[старт] фейковий пул` ([startup] fake pool) be printed for two requests?"
    Once, at startup, and not for every request:

    ```text
    $ python demos/lifespan_deps_override.py
    1. підміна ДО with TestClient(app)
        [старт] фейковий пул
        {'pool': 'фейк'}
        {'pool': 'фейк'} — другий запит, пул той самий, нового старту немає
    ```

    The real `get_smtp_pool` did not run at all: there is no line "pool opened: real SMTP". FastAPI read the override exactly when it was starting the lifespan dependencies.

Now the same override, but **after** startup, inside `with`, as we did with `get_mailer`:

```python
with TestClient(app) as client:
    app.dependency_overrides[get_smtp_pool] = fake_pool
    print("   ", client.get("/pool").json())
```

??? question "Think: with `get_mailer` an override inside `with` worked from the next request. What will `/pool` answer here?"
    The real pool:

    ```text
    2. підміна ПІСЛЯ старту — усередині with
        [старт] відкрито пул: справжній SMTP
        {'pool': 'справжній SMTP'}
        [зупинка] закрито пул: справжній SMTP
    ```

    The pool was created on entry into `with`, before the test put the override. All requests of this start get the already created object, and nobody reads the `dependency_overrides` dictionary for it any more. The storeroom was opened in the morning: changing the supplier at two in the afternoon will not affect today's stock.

And the override stayed in the dictionary: the test forgot `clear()`. What will the **next** start see?

```text
3. наступний старт — підміна, що лишилась у словнику, уже діє
    [старт] фейковий пул
    {'pool': 'фейк'}
```

The override was one start "late", and it "leaked" into the next one. This is how a test that set an override at the wrong time and did not remove it breaks not itself but its neighbor.

The last case is `TestClient` without `with`:

```text
4. TestClient без with — lifespan не запущено
    DependencyScopeError: Lifespan dependency <function get_smtp_pool at 0x7062915822a0> was not initialized. Register it before startup and run the application's lifespan. In tests, use TestClient as a context manager.
```

FastAPI says at once what happened and what to do: the lifespan dependency was not created because there was no startup; "in tests, use `TestClient` as a context manager".

Hence the fixture for a lifespan dependency. This is how the test of step 1 is built, where the scraper is replaced:

```python title="steps/02_typing_pydantic/tests/test_api.py (fragment)"
@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:          # with → lifespan runs: a new empty storage
        yield c
    app.dependency_overrides.clear()
```

- **First the overrides, then `with`.** For ordinary dependencies (like `get_scrapers`) the order does not matter, for lifespan dependencies it is required. So it is easier to always set all overrides before `with`.
- **Every `with` is a new start.** `get_store` is called again, and every test gets a new empty storage, so tests do not see each other's data ([step 1, "overriding in tests"](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)).
- **Overriding a lifespan dependency** is `app.dependency_overrides[get_store] = lambda: fake` before `with`. The override can be an ordinary function without `yield`: there is nothing to clean up after a fake.

| | ordinary dependency (`get_mailer`, `get_db`) | lifespan dependency (`Depends(get_store, scope="lifespan")`) |
|---|---|---|
| when FastAPI calls it | for every request | once at startup (`with TestClient(app)`) |
| when it reads `dependency_overrides` | for every request | at startup |
| an override inside `with` | works from the next request | does not work until the next start |
| `TestClient(app)` without `with` | the request passes if the dependency does not need `lifespan` | `DependencyScopeError` |

### Why in Steps 4–12 Some Resources Stay in `app.state` { #app-state-resources }

A lifespan dependency is received by whoever declared it in parameters through `Depends`: an endpoint or another dependency. But News Hub has code that works **outside** endpoints: middleware (rate limit and cache invalidation in step 4 call `get_redis(request)` themselves, and it reads `request.app.state.redis`: [`steps/04_middleware_redis/news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py)) and background tasks that the `lifespan` function starts with `asyncio.create_task` (the news collector in [`steps/12_ci_cd/news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py) gets `app.state.redis` and `app.state.llm`). `Depends` does not work for them. So in steps 4–12 the shared resources (the Redis client, HTTP clients, the LLM) are deliberately created by the `lifespan` function and put into `app.state`, and the endpoints take them through ordinary dependencies like `get_mailer` in the example.

For tests this means two different techniques:

- **a resource from `app.state` for endpoints**: override the dependency that reads it (`get_mailer`, `get_db`, `get_llm_client`); it is ordinary, so the override works for every request;
- **a resource from `app.state` for middleware and background tasks**: `dependency_overrides` cannot reach it, because the middleware calls `get_redis(request)` as an ordinary function, without `Depends`, and FastAPI's override dictionary is not involved. It is replaced where it is created: an environment variable before startup (`REDIS_URL` set to fakeredis or a test Redis), a replaced factory, or a "factory" dependency that the background task also receives from outside (`get_session_factory` in [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py)).

### The Real Dependencies Have to Run Too { #real-dependencies }

An overridden `get_db` does not run in any test that uses `client`.

??? question "Think: somebody deleted the line `session.commit()` from `get_db`. Which of the tests that work through the `client` fixture will turn red?"
    None. They all go through `test_get_db`, an override with its own `commit`. The real `get_db` is not called in them, so they do not see a mistake in it. In production not a single news item would be saved, while the tests are green.

So at least one test goes without overrides:

```python title="tests/test_api.py (fragment)"
def test_lifespan_creates_real_dependencies() -> None:
    """No overrides: the real lifespan, the real get_db (SQLite in the application's memory)."""
    with TestClient(app) as c:
        assert isinstance(app.state.mailer, SmtpMailer)
        assert c.post("/articles", json=BUDGET).status_code == 201
        assert c.get("/articles/уряд-ухвалив-бюджет").status_code == 200     # COMMIT of the real get_db
    with TestClient(app) as c:                                                    # a new start: a new database
        assert c.get("/articles/уряд-ухвалив-бюджет").status_code == 404
```

The second `GET` in a new request sees the news item only because the real `get_db` did a `COMMIT`. And a new start of the application is a new database in memory. What this test still does not check is shown by coverage: no test calls the real `get_mailer` ([Coverage and Test Quality](quality.md#coverage)).

## `lifespan` in Tests { #lifespan }

With a lifespan dependency FastAPI says `DependencyScopeError` at once. With a classic `lifespan` and `app.state` the mistake is trickier. `TestClient(app)` **without** `with` does not run `lifespan`. Requests work, but everything that `lifespan` puts into `app.state` is missing:

```python title="demos/test_client_pitfalls.py (fragment)"
def test_without_with_no_lifespan() -> None:
    client = TestClient(app)
    assert client.post("/digest", json={"subscribers": ["olena@example.com"]}).status_code == 200
```

```text
$ pytest -q demos/test_client_pitfalls.py
E           KeyError: 'session_factory'
newsapp/api.py:43: in request_id
newsapp/api.py:50: in get_db
E           AttributeError: 'State' object has no attribute 'session_factory'
FAILED demos/test_client_pitfalls.py::test_without_with_no_lifespan - Attribu...
```

`httpx.ASGITransport` does not run `lifespan` at all. Let us see how such a test fails.

??? question "Think: we run a test with `ASGITransport` without `lifespan` twice, alone and after other tests of the file. Will the error be the same?"
    No:

    ```text
    $ pytest -q demos/test_client_pitfalls.py -k asgi
    E           AttributeError: 'State' object has no attribute 'session_factory'
    1 failed, 2 deselected in 1.24s
    $ pytest -q demos/test_client_pitfalls.py
    E       sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) no such table: articles
    FAILED demos/test_client_pitfalls.py::test_asgi_transport_without_lifespan - ...
    ```

    Alone it is an honest error: `app.state` is empty. After another test `app.state` is no longer empty: a session factory from the previous `lifespan` stayed there, its engine is already closed, and the database in memory is gone. The test sees a "half-alive" state and fails not where the mistake is, with `no such table`.

`app.state` is an attribute of the `app` object, and it outlives a test. The conclusion is the same as for lifespan dependencies: a fixture runs `lifespan` in every test.

```python title="tests/test_async_api.py (fragment)"
@pytest_asyncio.fixture
async def aclient() -> AsyncIterator[httpx.AsyncClient]:
    """ASGITransport does not run lifespan, so we run it ourselves."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
```

`app.router.lifespan_context(app)` is the same `lifespan` that uvicorn runs. An alternative is the `asgi-lifespan` package (`LifespanManager(app)`), which also checks that startup and shutdown finished in time.

## A Server Error: `500` and `raise_server_exceptions` { #server-errors }

??? question "Think: the mail raises `RuntimeError("SMTP пароль: hunter2")` (the message says "SMTP password"), and `send_digest` does not catch it (it catches only `ConnectionError`). What will a test that expects `status_code == 500` get?"
    Not a `500` but the exception itself: by default `TestClient` **passes** an unhandled exception of the application into the test.

    ```text
    $ pytest -q demos/test_client_pitfalls.py
    newsapp/api.py:43: in request_id
    newsapp/api.py:114: in digest
    newsapp/digest.py:15: in send_digest
    >       raise RuntimeError("SMTP пароль: hunter2")
    E       RuntimeError: SMTP пароль: hunter2
    FAILED demos/test_client_pitfalls.py::test_server_exception_reaches_the_test
    ```

This is handy for debugging: you see the traceback with the place of the mistake. But this way you cannot check what the **client** gets: is it a `500`, and did details get into the body. For that there is `raise_server_exceptions=False`:

```python title="tests/test_api.py (fragment)"
class BrokenMailer:
    def send(self, to: str, subject: str, body: str) -> str:
        raise RuntimeError("SMTP пароль: hunter2")        # not ConnectionError: send_digest does not catch it


def test_unexpected_error_is_500_without_details(client: TestClient) -> None:
    app.dependency_overrides[get_mailer] = BrokenMailer
    client.post("/articles", json=BUDGET)
    quiet = TestClient(app, raise_server_exceptions=False)        # a 500 response, not an exception in the test
    response = quiet.post("/digest", json={"subscribers": ["olena@example.com"]})
    assert (response.status_code, response.text) == (500, "Internal Server Error")
    assert "hunter2" not in response.text
    assert "X-Request-ID" not in response.headers      # 500 is built by ServerErrorMiddleware, outside our middleware
```

The second client does not enter a `with`: `client` has already run `lifespan`, and `quiet` works with the same `app` and the same overrides. Starlette's `ServerErrorMiddleware` answers `500` with the text `Internal Server Error`, without a traceback (as long as `debug=True` is not switched on). The test records exactly this: the secret from the exception message did not reach the client.

`httpx.ASGITransport` has the same switch: `ASGITransport(app=app, raise_app_exceptions=False)`.

## Middleware { #middleware }

Middleware is tested with requests through a client: a request goes through the whole chain, like a real one. This is what a direct function call did not see in [plain Python](#plain-python).

```python title="tests/test_api.py (fragment)"
@pytest.mark.parametrize(("sent", "kept"), [
    ("abc-123", True),
    ("", False),                              # missing: we generate one
    ("x" * 65, False),                        # too long
    ("<script>alert(1)</script>", False),     # would get into the logs as is
], ids=["valid", "missing", "too-long", "unsafe-chars"])
def test_request_id_middleware(client: TestClient, sent: str, kept: bool) -> None:
    rid = client.get("/health", headers={"X-Request-ID": sent}).headers["X-Request-ID"]
    if kept:
        assert rid == sent
    else:
        assert rid != sent and len(rid) == 32
```

??? question "Think: Taras asked for `X-Request-ID` in **every** response. The `500` test above has the line `assert "X-Request-ID" not in response.headers`. Why is the header not there?"
    Because an unhandled exception flies through `call_next` in the `request_id` middleware, so the line `response.headers["X-Request-ID"] = rid` is never reached. The `500` response is built by `ServerErrorMiddleware`, which stands **outside** all the middleware of the application. The test honestly records this limit: the application does not yet keep the promise "in every response".

- Check both paths: the header is accepted, and it is replaced. A value that comes from the client and gets into logs is input data, and it is checked just like the body.
- Check error responses. In the example `X-Request-ID` is there in `404` and `422` responses, but **not** in a `500` from an unhandled exception. If the id is needed there too (to find the request in the log), you need an `@app.exception_handler(Exception)` handler or an ASGI middleware that catches the exception itself. The order in which middleware see the request and the response is in [Part VI](../06_middleware_cache_jobs/README.md).
- Middleware that depends on time or a counter (rate limit) is also tested with concurrent requests, and for that you need `AsyncClient` ([step 5, "rate limit under concurrent requests"](../tutorials/05_api_testing/async_client.md#rate-limit)).

## `httpx.AsyncClient` + `ASGITransport` { #async-client }

`TestClient` sends requests one at a time. It cannot check whether middleware gives **different** ids to twenty concurrent requests.

```python title="tests/test_async_api.py (fragment)"
pytestmark = pytest.mark.asyncio


async def test_concurrent_requests_get_distinct_ids(aclient: httpx.AsyncClient) -> None:
    responses = await asyncio.gather(*(aclient.get("/health") for _ in range(20)))
    assert {r.status_code for r in responses} == {200}
    assert len({r.headers["X-Request-ID"] for r in responses}) == 20
```

- `base_url="http://test"` is any address; without it relative paths like `"/health"` do not work.
- `pytestmark = pytest.mark.asyncio` at module level sets the marker on all tests of the file. Without `pytest-asyncio` (or `anyio`) pytest does not run `async def` tests.
- FastAPI runs synchronous endpoints (`def`) in a thread pool here too, so "the same event loop" concerns the async code of the application and the test, not everything.

`AsyncClient` is needed when a test has to make concurrent requests or `await` the async state of the application (the Redis client from `app.state`). For the rest use `TestClient`: there is no need to rewrite working synchronous tests. How this looks with Redis and rate limit, with a diagram of the order of events, is in [step 5, "The API asynchronously"](../tutorials/05_api_testing/async_client.md).

```text
$ pytest -q tests/test_api.py tests/test_async_api.py
19 passed in 0.75s
```

## In News Hub { #news-hub }

- **The storage of step 1 is a lifespan dependency.** The tests of step 1 set the override before `with TestClient(app)`, and every `with` gives a new empty storage ([step 1, "overriding in tests"](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)).
- **The overrides of the database, background tasks and the scraper** are in one place, the `TestDatabase.install()` method: `get_db`, `get_session_factory` (background tasks write into the test database), `get_scrapers` (a stub instead of the network): [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py), [step 5](../tutorials/05_api_testing/async_client.md#test-database).
- **An admin client and an anonymous one.** `anon` is a `TestClient` without a token; `client` is the same client with `Authorization: Bearer …` in `headers` by default ([step 8](../tutorials/08_security/index.md)).
- **`raise_server_exceptions=False`** is in the test where `COMMIT` fails (`broken_commit_db` raises an exception after `yield`, in [`tests/integration/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_crud.py)): the client must get a `500`.
- **A broken dependency instead of a broken database.** The `/health/ready` tests replace `get_db` with a session to an SQLite file in a folder that does not exist, and `get_redis` with a client on a port where nobody listens. This checks the `503`, and that the path to the database did not get into the response (`"secret-name" not in response.text`): [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_health.py).
- **`lifespan` with `portal`.** `TestClient` runs the application in its own event loop, so the fixture makes async calls (`create_tables`, `redis.flushdb`) through `c.portal.call(...)`: [step 5](../tutorials/05_api_testing/async_client.md#task).
- **Overriding the LLM for the API**: the `fake_llm` fixture sets `dependency_overrides[get_llm_client]` and removes only its own key (`pop`), without touching the database overrides ([step 7](../tutorials/07_llm_api/endpoints_and_tests.md#tests)).

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| the endpoint is called as a function | validation, statuses, middleware, dependencies are not checked | requests through `TestClient` |
| `TestClient(app)` without `with` | `lifespan` did not run: `'State' object has no attribute …` or `DependencyScopeError` | `with TestClient(app) as client:` in a fixture |
| overriding a lifespan dependency inside `with` | no effect until the next start, and then it "leaks" into another test | overrides before `with`, `clear()` after |
| `ASGITransport` without `lifespan_context` | the same, or a "half-alive" `app.state` from the previous test | `async with app.router.lifespan_context(app):` |
| an override without `clear()` | breaks the following tests, only in the full run | a fixture with `yield` and `clear()` |
| the override key is the wrong object | the override silently does nothing, the test goes to the real database | import the same function as in `Depends` |
| an override without the `commit`/`rollback` of the original | the test checks a different application | keep the contract of the original |
| all tests with overrides | the real `get_db` never runs | at least one test without overrides |
| expecting a `500` with the default client | the test fails with the application's exception | `raise_server_exceptions=False` |
| `data=` instead of `json=` | `422`: the body came as a form | `json=` |
| checking the text of `msg` in a `422` | breaks with a new Pydantic version | check `loc` and `type` |

## Debugging { #debugging }

- **You do not know what the server returned:** `print(response.status_code, response.headers, response.text)` before the `assert`; pytest will show the output for a failed test.
- **The application's exception "hides" behind a `500`:** remove `raise_server_exceptions=False`, and the traceback appears in the test.
- **An override does not work:** `print(app.dependency_overrides)` in the test; the key must be the same object as in the signature of the endpoint (`is`). For a lifespan dependency also check **when** the override was set: before `with` or inside it.
- **`DependencyScopeError: Lifespan dependency … was not initialized`** means a request without startup: `TestClient` without `with` or `ASGITransport` without `lifespan_context`.
- **A test passes alone and fails together with others:** look for `app.state` and `app.dependency_overrides`: they live on one `app` object for all tests of the process.
- **`RuntimeError: ... attached to a different loop`** in async tests means a resource (a Redis client, an engine) was created in one event loop and used in another. Create them in a fixture of the same scope as the loop (`asyncio_default_fixture_loop_scope`).

## Security { #security }

- **A `500` test checks that details did not leak:** the text of an exception, SQL, a file path, a connection string.
- **Test secrets are explicit and fake.** `JWT_SECRET`, passwords and tokens in tests are set in `conftest.py` to values like `test-…`, not read from the developer's `.env`.
- **Check both refusal and access.** For protected endpoints write a test without a token (`401`), with someone else's rights (`403`) and with a correct token.
- **Headers from the client are input data**: `X-Request-ID` and `X-Forwarded-For` are also tested with boundary and malicious values.

## Check Yourself { #questions }

1. What does a test that calls an endpoint function directly not check? Name four things.
2. How does `TestClient` differ from a real HTTP request to uvicorn?
3. What happens to `app.state` if you create `TestClient(app)` without `with`? And to a lifespan dependency?
4. Why did the test with `ASGITransport` without `lifespan` fail differently alone and together with others?
5. What is the key in `app.dependency_overrides`? What happens if you put a copy of the function there?
6. Why does an override of `get_mailer` work inside `with`, and an override of a lifespan dependency does not?
7. Why are Redis and the LLM in steps 4–12 in `app.state` and not in lifespan dependencies?
8. Why does `test_get_db` in the example do `commit` and `rollback`, although the fixture rolls back the transaction anyway?
9. Why use `raise_server_exceptions=False`, if without it you see the traceback?
10. When should you take `httpx.AsyncClient`, and when `TestClient`?
11. Why is it better to check a `422` by `loc` and not by `msg`?

??? success "Answers"

    1. Validation of the body and parameters, response codes and `response_model`, middleware, the real dependencies and `lifespan`, error handling (`500`).
    2. There is no network and no server: the client calls the ASGI application as a function, but through the whole stack: routes, dependencies, middleware, error handlers.
    3. `lifespan` does not run, and everything it puts into `app.state` is missing: `AttributeError: 'State' object has no attribute …`. The lifespan dependency is not created: `DependencyScopeError`.
    4. `app.state` lives on the `app` object: after another test a session factory from the previous `lifespan` stayed there with an already closed database, hence `no such table`.
    5. The original dependency function, compared by identity. A copy will not work, and the request will go to the real dependency.
    6. FastAPI calls `get_mailer` for every request and looks into `dependency_overrides` every time. A lifespan dependency is created once at startup, and FastAPI reads the override exactly then.
    7. Middleware and background tasks use them, and they get no arguments through `Depends`; `app.state` is available to them directly.
    8. So that the test checks the same contract as in production: `409` after `rollback` and the first news item kept; this is exactly what is checked.
    9. To check what the client gets: the status `500` and no details in the body.
    10. `AsyncClient` for concurrent requests and `await` of the async state of the application; `TestClient` for the rest.
    11. The text of Pydantic messages changes between versions; the path to the field and the type of error are stable.

## What's Next { #next }

[pytest Database Testing: SQLite, PostgreSQL and Rollback](test_databases.md): what stands behind the `db` fixture and why SQLite in memory is not the same database.

**Sources:** FastAPI: [Testing](https://fastapi.tiangolo.com/tutorial/testing/), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/), [Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [Async Tests](https://fastapi.tiangolo.com/advanced/async-tests/); Starlette: [Test Client](https://starlette.dev/testclient/); HTTPX: [ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport); [pytest-asyncio](https://pytest-asyncio.readthedocs.io/); [asgi-lifespan](https://github.com/florimondmanca/asgi-lifespan).
