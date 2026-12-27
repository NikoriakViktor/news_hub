---
title: "FastAPI Shared Resource: Depends with Lifespan Scope"
description: "How to create a resource once in FastAPI and give it to every endpoint: a yield dependency with lifespan scope, test overrides, and why not a global."
---

# FastAPI Shared Resource: Depends with Lifespan Scope

**In short.** Create a resource that every request needs in a dependency with `yield` and `scope="lifespan"`: the code before `yield` runs when the server starts, the code after it when the server stops. An endpoint asks for it through `Depends`, and a test replaces it in one line with `dependency_overrides`. A global variable cannot do that.

> Step 1 · section 2 of 7. Code: [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/store.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/api.py).
> Theory: [Dependencies: `Depends` and `lifespan`](../../03_fastapi_core/dependencies.md).

> **What you will take away from this section.** You will understand why an endpoint should not create a storage or a database client itself. You will see how one function with `yield` creates the storage when the server starts and cleans it up when it stops, and how `Depends` hands it out to endpoints. And you will replace a dependency in a test with one line.

## The task { #task }

In the previous section `list_news` got `store: StoreDep` and simply used it. Where did the storage come from? To answer, let us first look at how it was in the prototype.

In the prototype every endpoint fetched the database itself: `db = get_db()` → `db.news.find(query)`. Such an endpoint knows about MongoDB, and it cannot be tested without MongoDB.

??? question "Think: you want to check with a test that `GET /api/news?lang=uk` filters correctly. What will you need if the endpoint calls `get_db()` inside itself?"
    A real MongoDB: running, with test data, and preferably separate from the working one. The endpoint gives no way to say "take another storage". It decides itself where to take the data from.

    A test that needs a running database to check a filter is slow and fragile. And in step 3 we want to replace the storage with SQLAlchemy. Then every endpoint would have to be rewritten, because every one knows about MongoDB.

So the task is: an endpoint must **not know** where the news lies, only use it. Then another storage can be slipped in during tests, and a database in step 3, without touching the endpoints.

## Idea: a pantry and handing out { #idea }

Remember the restaurant from the [step introduction](index.md#idea). The cook does not run to the shop for every order. In the morning the steward **opens the pantry** and lays out the groceries. In the evening they **close** it and tidy up. And during the day the cook says "I need flour", and the steward **hands it out**.

There are three separate roles here:

- **what is in the pantry**: the list of groceries you can use. For us this is the `NewsStore` class with its methods;
- **who opens and closes the pantry**, once for the whole working day. For us this is the function `get_store` with `yield`: FastAPI runs the code before `yield` when the server starts, and after `yield` when it stops;
- **who hands out on request**, every time the cook asks. For us this is `Depends`: before calling an endpoint, FastAPI fetches the storage for it.

The most important thing: the cook **does not know** where the groceries in the pantry come from. Today from the market, tomorrow from another supplier: the cook asks for "flour" all the same. Likewise an endpoint asks for "the storage" all the same, whether it is a dictionary in memory or a database.

## Change 1: a class with a contract { #store }

A **contract** is the list of what an object can do: its methods with parameters and results. Whoever uses the object relies only on the contract, not on how it is built inside.

We move "where the news lies" into a class. Its methods are all that the endpoints need from a storage:

```python title="news_hub/store.py"
LANG_IN_URL = {"uk": "/ukr/", "ru": "/rus/"}


def guess_lang(item: dict) -> str:
    """The language, by a substring in the URL."""
    return next((lang for lang, part in LANG_IN_URL.items() if part in item["url"]), "")


def guess_source(item: dict) -> str:
    """The domain is the third piece after split("/"): https: / '' / www.rbc.ua."""
    return item["url"].split("/")[2].removeprefix("www.")


class NewsStore:
    def __init__(self) -> None:
        self._items: dict[str, dict] = {}         # url → news item: the same url is not stored twice

    def add_many(self, items: Iterable[dict]) -> int:
        """Adds only new ones; returns how many were added."""
        saved = 0
        for item in items:
            if item["url"] not in self._items:
                self._items[item["url"]] = item
                saved += 1
        return saved

    def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
             lang: str = "") -> list[dict]:
        found = [item for item in self._items.values()
                 if (not category or item["category"] == category)
                 and (not source or guess_source(item) == source)
                 and (not lang or guess_lang(item) == lang)]
        return found[skip:skip + limit]

    def count(self) -> int: ...
    def stats(self) -> dict[str, dict[str, int]]: ...
    def clear(self) -> int: ...
```

Let us read it part by part:

- `self._items` is a dictionary where the key is the `url` of a news item and the value is the item itself (also a dictionary, as the parser gave it). The underscore at the start of the name means "internal, do not touch from outside".
- `add_many` adds a news item only if there is no such `url` yet, and counts how many it really added. In Mongo `$setOnInsert` + `upsert` did the same.
- `find` filters: the condition `not category or item["category"] == category` means "if no category is given, let everything through, otherwise only a match". The slice `[skip:skip + limit]` at the end is the pagination.
- The dictionary from the parser has no language or source. So `guess_lang` and `guess_source` **guess** them from the URL string. This works on the snapshot, but it is a patch: where it breaks is shown in [Why Not dict: 5 Problems](pains.md).
- `count`, `stats`, `clear`: how many news items, statistics by category, language and source, clearing (returns how many were deleted).

??? question "Think: you collected the same 168 news items from the snapshot twice in a row. How many news items will be in the storage, and what will the second `add_many` return?"
    168 in the storage, and the second `add_many` returns `0`. The dictionary key is `url`. So collecting the same news again duplicates nothing: `add_many` returns how many are **really new**. The run through the API is in [section 4](scrape_endpoint.md#result): `вдруге: {'news_found': 168, 'news_saved': 0, 'news_total': 168}` (the first word means "the second time").

Compare how the endpoint `GET /api/news` changed:

```diff title="GET /api/news: prototype → step 1"
 @app.get("/api/news")
-async def list_news(skip: int = Query(default=0, ge=0), limit: int = ..., category: str = ..., ...):
-    db = get_db()
-    query: dict = {}
-    if category:
-        query["category"] = category
-    ...
-    cursor = db.news.find(query).sort("scraped_at", -1).skip(skip).limit(limit)
-    docs = await cursor.to_list(length=limit)
-    return [_doc_to_item(d) for d in docs]
+async def list_news(store: StoreDep, skip: Annotated[int, Query(ge=0)] = 0, limit: ..., ...) -> list[dict]:
+    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

Before: the endpoint fetched the database itself, built a MongoDB query and turned documents into news. After: one line, "ask the storage to find". All knowledge about storing moved into `NewsStore`.

## Change 2: one function creates, `Depends` delivers { #depends }

Two questions remain: **who** creates `NewsStore` and **how** an endpoint gets it. The answer is in five lines of code:

```python title="news_hub/api.py (fragment)"
def get_store() -> Iterator[NewsStore]:
    store = NewsStore()                  # at application startup, before the first request
    yield store                          # the server works here
    store.clear()                        # at shutdown


StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]
```

Let us take it apart from the simple to the complex.

**Step 1: a function with `yield`.** `get_store` does not `return` the storage, it `yield`s it. You have seen such functions in Python: they are generators, which stop at `yield` and continue later. FastAPI uses this as follows:

- everything **before** `yield` is preparation: create the storage;
- `yield store` itself is "here is the storage, use it"; here the function waits, be it an hour or a month;
- everything **after** `yield` is cleanup: clear the storage.

Opening and closing stand side by side, in one function. You do not have to search the file for where a resource is created and where it is closed.

**Step 2: `Depends(get_store)`.** This is an instruction for FastAPI: "before calling the endpoint, call `get_store` and pass the result into the parameter". The endpoint `list_news(store: StoreDep, ...)` creates nothing itself.

??? question "Think: `get_store` is not called anywhere in our code. Who calls it, and when?"
    FastAPI. Before calling `list_news` it reads the signature, sees `store: StoreDep`, and in `StoreDep` there is `Depends(get_store, ...)`. Then it calls `get_store` itself and passes what it gave through `yield` into the parameter `store`.

    The endpoint declares **what** it needs, not **where** to take it from. Where from is known by `get_store`.

**Step 3: `scope="lifespan"`, when exactly.** Without this parameter FastAPI would call `get_store` on **every request**: every request would get a new empty storage, and the next one would not see the news collected by the previous one. `scope="lifespan"` says: "call it once for the **whole lifetime of the application** (the *lifespan*)". The code before `yield` runs when the server starts, after `yield` when it stops, and all requests in between get **the same** object.

??? question "Think: the server started, two requests came, the server was stopped. How many times will `NewsStore` be created, and when?"
    Once, and even **before** the first request. Let us check: we add a `print` to the creation and cleanup of the storage and start the application through `TestClient` (it starts the application the same way a server does, only without a network):

    ```python
    print("до with")
    with TestClient(app) as c:
        print("сервер працює, запитів ще не було")
        c.get("/api/news/count"); c.get("/api/news/count")
        print("два запити")
    print("після with")
    ```

    ```text
    до with
    старт: NewsStore()
    сервер працює, запитів ще не було
    два запити
    зупинка: store.clear()
    після with
    ```

    The lines mean: "before with", "start: NewsStore()", "the server is working, no requests yet", "two requests", "shutdown: store.clear()", "after with". `NewsStore()` was created at startup, before any requests. Both requests got the same object. `clear()` ran once, at shutdown.

**Step 4: `Annotated` and the alias `StoreDep`.** `Annotated[NewsStore, Depends(...)]` holds two things in one notation: the type for a human and mypy, and the instruction for FastAPI. `StoreDep` is a short name, so that this notation is not repeated in every endpoint.

The full theory of these notations:

| Notation | What it means |
|---|---|
| a function with `yield` | a dependency with setup and cleanup: before `yield` create the resource, `yield` hands it over, after `yield` close it |
| `Depends(get_store)` | "before calling the endpoint, call `get_store` and pass the result". The endpoint declares *what* it needs, not *where* to take it from |
| `scope="lifespan"` | the dependency lives the whole time the application runs: created once at startup, closed at shutdown. Without it, on every request |
| `Annotated[NewsStore, Depends(...)]` | a type for mypy and `/docs` plus an instruction for FastAPI in one notation |
| `StoreDep` | an alias, so that `Annotated[...]` is not repeated in every endpoint |

??? question "Think: why `Annotated[NewsStore, Depends(...)]` and not simply `store = Depends(get_store)`?"
    `Annotated` holds two things in one notation. The first is the type `NewsStore`: mypy knows that `store` has a method `find` and will point out a typo. The second is the instruction `Depends(get_store, ...)` for FastAPI: Python ignores it, and FastAPI reads it. And the alias `StoreDep` lets you write this once and use it in all five endpoints that need the storage. This is exactly what the FastAPI documentation advises.

### How it was done before: `on_event` and a `lifespan` function { #lifespan-function }

FastAPI can prepare resources "for the whole running time" in three ways. You will meet all three in other people's code, so here is a short word on each, starting with the oldest.

**1. `@app.on_event("startup")`**: two separate functions, one for startup and one for shutdown.

??? question "Think: what will FastAPI 0.166 say if you use `@app.on_event('startup')`?"
    It works, but it issues a warning. The real text:

    ```text
    on_event is deprecated, use lifespan dependencies instead.
    ```

    `on_event` split startup and shutdown into two separate functions, and it was easy to move them to different corners of a file. FastAPI directly advises replacing it with "lifespan dependencies", exactly what we have just written.

**2. A `lifespan` function passed to `FastAPI(lifespan=...)`**: one function with `yield` for the whole application, and the resource is put into `app.state` (the application's "pocket"):

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.store = NewsStore()        # before the first request
    yield                                # the server works here
    app.state.store.clear()              # after shutdown


def get_store(request: Request) -> NewsStore:
    return request.app.state.store       # get it back for the endpoint
```

This works, and many projects are written this way. But there are two steps here where one is enough: first put the resource into `app.state`, then a separate function gets it back. And mypy does not know what lies in `app.state`: anything can be there.

**3. A lifespan dependency `Depends(..., scope="lifespan")`**: our way, it appeared in FastAPI 0.166. The resource is created, handed over and closed in one function, without `app.state`.

??? question "Think: why then know about the `lifespan` function and `app.state` at all, if there are lifespan dependencies?"
    Because a lifespan dependency is seen only by those that `Depends` calls: endpoints and other dependencies. And in step 4 **middleware** will appear, code that wraps every request even before an endpoint is chosen, and background tasks that run without any request. `Depends` does not reach them. So the resources they need too (a Redis client, an LLM client) News Hub creates in a `lifespan` function and puts into `app.state`. From step 3 the database connection pool is closed there too.

    The rule of choice: a resource is needed **only by endpoints** → a lifespan dependency. It is needed **also by middleware or background tasks** → a `lifespan` function + `app.state`. The full comparison is in [Lifespan dependencies](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

The path of one request `GET /api/news?lang=uk`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["server startup: get_store up to yield"]
        direction LR
        L1["NewsStore()"] --> L2["yield store<br>once"]
    end
    subgraph S1 ["request: FastAPI reads the signature of list_news"]
        direction LR
        Q1["store: StoreDep"] --> Q2["scope=lifespan"] --> Q3["the same storage<br>without a new call"]
    end
    subgraph S2 ["query string parameters"]
        direction LR
        P1["lang=uk<br>Literal ok"] ~~~ P2["skip=0, limit=50<br>default values"]
    end
    subgraph S3 ["calling the endpoint"]
        direction LR
        E1["list_news(store, skip, limit, …)"] --> E2["store.find(lang='uk')"] --> E3["list[dict] → JSON"]
    end
    S0 --> S1 --> S2 --> S3

    class L1,Q1,Q2,P2,E1,E2 step
    class L2,Q3 decision
    class P1 warning
    class E3 success
```

Note: the block `S0` runs **once** at startup, and the blocks `S1`–`S3` run on **every** request. There is one storage for all requests, so the news collected by one request is seen by the next.

## Result: replacing it in tests { #tests }

Now the payoff for which all of this was done. Live scraping goes to the network, and tests do not need the network: it is slow, and rbc.ua may be unreachable. `app.dependency_overrides` replaces a dependency for the time of a test:

```python title="tests/test_api.py (fragment)"
async def fake_scraper(pages: list[str] | None) -> ScrapeOutcome:
    page = PageResult(url=(pages or ["https://www.rbc.ua/ukr/news/"])[0], start=0.0, end=0.1, count=2)
    return ScrapeOutcome(pages=[page], news=FAKE_NEWS, total_time=0.1)


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:          # with → the lifespan runs: a new empty storage
        yield c
    app.dependency_overrides.clear()
```

- The key of `dependency_overrides` is the dependency function itself (`get_scrapers`), the value is what to replace it with.
- `fake_scraper` is a fake: it has the same signature as the real scraper but returns two prepared news items `FAKE_NEWS` right away.
- `TestClient` sends requests straight into the application, without uvicorn and the network.
- `app.dependency_overrides.clear()` after the test returns the real dependencies, so that the replacement does not "leak" into other tests.

The same works for the storage. We replace `get_store` with a storage holding three news items:

```python
fake = NewsStore()
fake.add_many(load_snapshot()[:3])
app.dependency_overrides[get_store] = lambda: fake
with TestClient(app) as c:
    print("override:", c.get("/api/news/count").json())
app.dependency_overrides.clear()
```

```text
override: {'count': 3}
```

The endpoint `news_count` did not change by a single character, yet it answers from another storage.

??? question "Think: what happens if you create `TestClient(app)` without `with` and send a request right away?"
    `with TestClient(app)` is the "server startup": only then does FastAPI run the lifespan dependencies. Without `with` nobody has created the storage yet:

    ```python
    c = TestClient(app)          # без with
    c.get("/api/news/count")
    ```

    ```text
    DependencyScopeError: Lifespan dependency <function get_store at 0x7ce8cf4d1d00> was not initialized. Register it before startup and run the application's lifespan. In tests, use TestClient as a context manager.
    ```

    Nobody opened the pantry: the code before `yield` did not run. FastAPI itself suggests the solution in the last sentence: "In tests, use TestClient as a context manager", that is, through `with`.

!!! warning "Replace a lifespan dependency before `with`"
    FastAPI creates a lifespan dependency **at startup**. So `app.dependency_overrides[get_store] = ...` has to be written **before** `with TestClient(app)`, as in the example above. A replacement inside `with` takes effect only from the next startup.

    ```python
    with TestClient(app) as c:
        app.dependency_overrides[get_store] = lambda: fake      # запізно: сховище вже створене
        print("підміна всередині with:", c.get("/api/news/count").json())
    with TestClient(app) as c:
        print("наступний старт:", c.get("/api/news/count").json())
    ```

    ```text
    підміна всередині with: {'count': 0}
    наступний старт: {'count': 3}
    ```

    The lines mean "replacement inside with" and "next startup".

??? question "Think: the first test collected 168 news items. The second test opens a new `with TestClient(app)`. How many news items will it see?"
    Zero. Each `with` is a new "server startup", that is, a new call of `get_store` and a new empty `NewsStore()`. A run (the labels mean "first" and "second"):

    ```text
    перший: 168
    другий: {'count': 0}
    ```

    Tests do not see each other's data. That is exactly what is needed: the result of a test does not depend on which tests ran before it.

Testing an API in full is [step 5](../05_api_testing/index.md).

## Why not a global variable { #why-not-global }

It would seem simpler to write `store = NewsStore()` at module level and use it directly. Why a function with `yield`, `scope="lifespan"` and `Depends`?

??? question "Think: two tests in a row with a global `store = NewsStore()`. The first collects the snapshot, the second expects an empty storage. What will the second one see?"
    168 news items. Here is a small application with a global variable (it is not in the repository, we wrote it only for this experiment):

    ```python
    store = NewsStore()                      # глобальна змінна: створюється при імпорті
    app = FastAPI()


    @app.post("/api/scrape")
    async def scrape() -> dict[str, int]:
        return {"news_saved": store.add_many(load_snapshot())}


    @app.get("/api/news/count")
    async def news_count() -> dict[str, int]:
        return {"count": store.count()}


    with TestClient(app) as client:          # «тест 1» збирає знімок
        print("тест 1:", client.post("/api/scrape").json())
    with TestClient(app) as client:          # «тест 2» чекає порожнє сховище
        print("тест 2:", client.get("/api/news/count").json())
    ```

    ```text
    тест 1: {'news_saved': 168}
    тест 2: {'count': 168}
    ```

    The output lines mean "test 1" and "test 2". A global variable is created once, when the module is imported, and lives as long as the process. `with TestClient` does not reset it. The second test sees the news of the first. If you swap the tests, the result changes, which is the worst kind of tests.

The full comparison:

| Global variable | lifespan dependency `Depends(get_store, scope="lifespan")` |
|---|---|
| the endpoint is tightly bound to `NewsStore` | the endpoint knows only the type; FastAPI supplies the implementation |
| the storage lives between tests: one test sees another's news | each `with TestClient(app)` is a new empty storage |
| can be replaced only with `monkeypatch` | `dependency_overrides[get_store] = ...` |
| created on import, even if the server does not start | created at startup, closed at shutdown |

In step 3 `get_store` will give way to a database session, and the endpoints will stay the same: they will go on receiving "something with the methods `find`, `add_many`, `count`…".

## The rule { #rule }

!!! tip "Rule"
    Create a resource that lives longer than a request (a storage, a connection pool, an HTTP client) in a dependency with `yield` and `scope="lifespan"`: create it before `yield`, close it after. An endpoint asks for the resource through `Depends` rather than creating it. Then a test replaces the resource with one line. If the resource is also needed by middleware or background tasks, use a `lifespan` function + `app.state` ([above](#lifespan-function)).

## Summary { #summary }

1. **A storage's contract is its methods.** Endpoints rely only on them, so the implementation can be replaced.
2. **A dependency with `yield` and `scope="lifespan"` is code for the startup (before `yield`) and shutdown (after `yield`) of the server.** The resource is created once, all requests get the same one.
3. **`Depends` means "before calling the endpoint, get me this".** The endpoint says what it needs, FastAPI decides where from.
4. **`dependency_overrides` replaces a dependency in a test with one line**, and `with TestClient(app)` gives each test a new storage.
5. **A global variable lives between tests** and ties an endpoint tightly to one implementation.

## Check yourself { #check }

1. You added the line `print("start")` to `get_store` before `yield`. How many times will it be printed if 100 requests come to the server? And if you remove `scope="lifespan"`?
2. A test fails with `DependencyScopeError: Lifespan dependency ... was not initialized`. What will you check first?
3. How do you replace the scraper in a test so that it does not go to the network? What must you do after the test?
4. Why will the endpoints not change when the storage becomes a database in step 3?

??? success "Answers"

    1. Once: with `scope="lifespan"` the code before `yield` runs at startup, not on every request. Without `scope="lifespan"`, 100 times, and each request gets a new empty storage.
    2. Whether `TestClient` is created in a `with`. Without `with` the application does not start and lifespan dependencies are not created.
    3. `app.dependency_overrides[get_scrapers] = lambda: {...}` with a fake; after the test, `app.dependency_overrides.clear()`.
    4. They get the storage through `Depends` and use only its methods (`find`, `add_many`, `count`…). `get_store` and the storage class will change, not the endpoints.

**Next:** [Python News Scraper Example with BeautifulSoup](parser.md). There is a storage, but where does the news in it come from? First we will take apart `parse_rbc_news`, which gets it from an rbc.ua page, and then give Taras a "refresh" button.

**Official documentation:** [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends` and `Annotated` aliases; [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/): opening and closing a resource, `scope`; [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/): application startup and shutdown; [Advanced Dependencies](https://fastapi.tiangolo.com/advanced/advanced-dependencies/): `scope`, `max_concurrency`.
