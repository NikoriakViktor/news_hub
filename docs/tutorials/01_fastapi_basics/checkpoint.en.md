---
title: "FastAPI Practice Exercises: Your Own Endpoint and Bugs"
description: "FastAPI practice after the first step: check the project with tests, common errors, a worked example, your own endpoint and a bug hunt in someone's code."
---

# FastAPI Practice Exercises: Your Own Endpoint and Bugs

**In short.** To practise FastAPI, first run the project tests, then change a ready example, write your own endpoint and find a bug in someone else's code. The exercises go from a worked one to independent ones. At the end there is a table of the step's ideas and questions to check yourself.

> **What you will take away from this section.** You will check that the step works, and close the story of the step: did Taras get his news. Then practice with growing independence: a worked example, a change to the example, your own endpoint and finding an error in someone else's code.

## Check that the step works { #check }

From the folder `steps/01_fastapi_basics`:

```text
$ pytest -q -p no:cacheprovider
...............                                                          [100%]
15 passed in 1.06s
```

API tests: an empty storage, collecting from the snapshot and filters, collecting again, the `422` cases, a foreign site, clearing, the list of paths in OpenAPI. And three `test_pain_*` tests. They are green too, and that is bad news: they record that the server gives out garbage, `/docs` does not know the fields of a news item, and the language is guessed from a substring. The analysis is in [Why Not dict: 5 Problems](pains.md). Step 2 turns these tests around.

??? question "Think: the API tests send requests to the server, and among them is a live collection. Why do they pass in a fraction of a second and without a network?"
    Because `TestClient` sends requests straight into the application, without uvicorn and a network. And the tests replace the live scraper through `app.dependency_overrides[get_scrapers]` with a fake that returns two prepared news items right away ([section 2](depends_and_lifespan.md#tests)). Each test opens `with TestClient(app)`, so it gets a new empty storage.

## The step's story solved { #story-solved }

At the start of the step Taras asked: "Where do I send requests?" And we set the service three requirements ([step introduction](index.md#problem)). Check what closed each one:

| Requirement | What closed it | Where we checked |
|---|---|---|
| check everything that comes from outside | parameter types, `Query(...)`, `Literal`, the `ScrapeRequest` body, a manual domain check; a violation → `422` | [section 1](fastapi_app.md#errors), [section 4](scrape_endpoint.md#result) |
| describe itself | `/openapi.json`, `/docs`, `/redoc` from the code; a Postman collection | [section 5](openapi_and_postman.md#openapi) |
| not stop during collection | `async def` + `aiohttp`, pages at the same time through `gather` | [section 6](async_measurements.md#results), [section 4](scrape_endpoint.md#live) |

Now Taras has the address `GET /api/news`, a "refresh" button `POST /api/scrape` and a menu `/docs` that will not go stale.

But there is one thing the service does not check at all: **the data it gives out**. What came from someone else's site goes to Taras as it is. This is not a requirement we forgot but the limit of what FastAPI can do on its own: [Why Not dict: 5 Problems](pains.md).

## Checklist { #checklist }

- [ ] `fastapi dev` starts, `/health` answers `{"status": "ok"}`.
- [ ] `POST /api/scrape` with `{"source": "snapshot"}` → `news_saved: 168`; the second time → `news_saved: 0`.
- [ ] `GET /api/news?lang=uk&limit=2` returns two news items; `?limit=0` → `422` with `loc: ["query", "limit"]`.
- [ ] `/docs` has three groups: `news`, `scrape`, `system`.
- [ ] The Postman collection passes: 7 requests, 12 checks.
- [ ] You can show in `/docs` why Taras does not learn from the description which fields a news item has.
- [ ] You can explain why `/sync-broken` takes ~20 s for 10 requests, and `/sync-safe` ~2 s.

## Common errors { #mistakes }

Each error below is a small detective case: the symptom, the cause, what to do. First try to guess the cause yourself.

??? question "Think: you run `fastapi dev` in the repository root and see `Could not find a default file to run`. The code is in place. What is the matter?"
    `fastapi dev` looks for the application relative to the **current folder**. The step folder holds `pyproject.toml` with the line `entrypoint = "news_hub.api:app"`, and the command takes the address from there. The repository root has no such file, nor a `main.py`, so there is nothing to look for. The output (FastAPI 0.168):

    ```text
     ⚡️ Starting FastAPI in development mode

        Could not find a default file to run, please provide an explicit path
    ```

    The same with the old way of starting: `uvicorn news_hub.api:app` not from the step folder ends with `ModuleNotFoundError: No module named 'news_hub'`.

    Older versions of uvicorn wrote the same differently: `Error loading ASGI app. Could not import module "news_hub.api"`. There is one solution: `cd steps/01_fastapi_basics`.

??? question "Think: the server does not start with `address already in use`, although you “did not run anything”. What happened?"
    Another process is already listening on the port: often your own uvicorn, started earlier in another terminal. The output:

    ```text
    ERROR:    [Errno 98] error while attempting to bind on address ('127.0.0.1', 8000): address already in use
    ```

    Stop the old process or start on another port: `uvicorn ... --port 8010`.

All common errors together:

| Symptom | Cause | What to do |
|---|---|---|
| `Could not find a default file to run` (with `uvicorn`: `ModuleNotFoundError: No module named 'news_hub'`) | `fastapi dev` was not run from the step folder: there is no `pyproject.toml` with `entrypoint` | `cd steps/01_fastapi_basics`, then `fastapi dev` |
| `DependencyScopeError: Lifespan dependency ... was not initialized` in a test | `TestClient(app)` without `with`: the application did not start, the lifespan dependency was not created | `with TestClient(app) as client:` |
| `422` for a request that is "certainly correct" | the parameter was sent to the wrong place: a model goes in the JSON body, a simple type in the query string | look at `loc`: `["query", …]` or `["body", …]` |
| `422` with `loc: ["body"]` and `Field required` on `POST /api/scrape` | the body was not sent at all | send at least `{}` |
| `POST /api/scrape` returns pages with `error: ClientResponseError: 403` | the site does not let requests from your network through | work with the snapshot: `{"source": "snapshot"}` |
| `[Errno 98] address already in use` (Windows: `[WinError 10048]`) | port 8000 is taken by another process | `uvicorn ... --port 8010` |

## Practice { #practice }

### Worked example: `GET /api/news/sources` { #worked-example }

The task: a list of sources with the number of news items, `{"rbc.ua": 167, "auto.rbc.ua": 1}`.

We solve it in three steps. It is worth asking these three questions before every new endpoint.

1. **Path and method.** We read, so `GET`; the resource is the news sources → `/api/news/sources`.
2. **Where the data comes from.** `store.stats()["source"]` already counts the sources, no new logic is needed.
3. **What we return.** `dict[str, int]`: the annotation of the result becomes the schema in `/docs` at once.

??? question "Think: does the new endpoint need counting logic of its own, or is there something in `NewsStore` already?"
    There is already. `NewsStore.stats()` returns the dictionaries `category`, `lang` and `source` with the number of news items. We need only the third. An endpoint is a thin layer over the storage: it translates an HTTP request into a method call.

```python
from fastapi.testclient import TestClient
from news_hub.api import StoreDep, app


@app.get("/api/news/sources", tags=["news"])
async def news_sources(store: StoreDep) -> dict[str, int]:
    """Джерела новин і скільки новин з кожного."""
    return store.stats()["source"]


with TestClient(app) as client:
    client.post("/api/scrape", json={"source": "snapshot"})
    print(client.get("/api/news/sources").json())
    print("/api/news/sources" in client.get("/openapi.json").json()["paths"])
```

??? question "Think: what will the second `print` show? We did not write any documentation for the new endpoint."
    ```text
    {'rbc.ua': 167, 'auto.rbc.ua': 1}
    True
    ```

    The new route appeared in the OpenAPI description at once, and therefore in `/docs`. No documentation was written: FastAPI put it together from the code.

The order of routes matters. If the application had a route `/api/news/{news_id}` declared **earlier**, the request `/api/news/sources` would fall into it with `news_id="sources"`. Declare concrete paths before paths with parameters ([more](../../03_fastapi_core/path_and_query.md#route-order)).

### Change the example { #modify }

1. Add to `/api/news/sources` the parameter `min_count: Annotated[int, Query(ge=1)] = 1`: return only sources with at least `min_count` news items. Check `422` for `min_count=0`.
2. Add to the Postman collection a request "8. sources" with a check that the sum of the values equals `total` from the collection.

### Try it yourself: search by a word { #search }

The endpoint `GET /api/news/search?q=…`:

- `q` is required, 2–60 characters (`q: Annotated[str, Query(min_length=2, max_length=60)]`, without `=`);
- it looks for `q` in the headline, ignoring case (`q.lower() in item["title"].lower()`), and returns `list[dict]`;
- the search is a method `NewsStore.search(q, limit)`, not code in the endpoint.

**Acceptance criteria:** `?q=Зеленськ` (the stem of "Zelensky") on the snapshot returns only news with this word in the headline (there are 11 in the snapshot); `?q=а` → `422`; a test in `tests/test_api.py`.

??? question "Think: why should the search be a method `NewsStore.search`, and not code in the endpoint?"
    For the same reason as `find`: in step 3 the storage will become a database, and the search there will be an SQL query. If the search logic lives in the storage, the endpoint does not change. If it is in the endpoint, the endpoint has to be rewritten.

In the prototype `/api/news/trends` searched through `$regex` from a user string. Why this is a bad idea: [step 8](../08_security/index.md).

### Find the error { #find-bug }

Someone added an endpoint "collect one page" with `requests`:

```python title="news_hub/api.py"
import requests

@app.post("/api/scrape/page")
async def scrape_page(url: str, store: StoreDep) -> dict[str, int]:
    html = requests.get(url, timeout=15).text
    return {"saved": store.add_many(parse_rbc_news(html))}
```

Locally with one user everything works. What happens when rbc.ua takes 10 seconds to answer, and a few more requests come to the aggregator? Find two problems.

??? success "Answer"

    1. **`requests.get` in `async def` blocks the event loop.** While the page is loading (up to 15 s), the server answers nobody, not even `/health`. This is `/sync-broken` from the [measurements](async_measurements.md#results): 10 such requests take 10 × the page time. The fix: an asynchronous client with `await` (`aiohttp`, as in `scraper.py`, or `httpx.AsyncClient`), or `def` instead of `async def`, so that FastAPI runs the function in the thread pool.
    2. **`url: str` without a check is SSRF.** Anyone can ask the server to download `http://localhost:…` or an internal address. The fix: a domain check, as in `scrape`, or better the type `HttpUrl` with a validator ([step 2](../02_typing_pydantic/newsitem_in_api.md)).

    Bonus: `url: str` without a model is a **query string** parameter (`POST /api/scrape/page?url=…`), not the body. For a `POST` with data a model in the body is better.

## Summary { #summary }

| Concept | What to remember |
|---|---|
| `FastAPI()` + `@app.get/post/delete` | a route = method + path → a function |
| Parameters | a simple type from the query string; a `BaseModel` subclass from the body; `Depends` from a dependency |
| `Annotated[int, Query(ge=, le=)] = 50`, `Literal` | parameter validation rules; a violation → `422` |
| `422` | `detail[i].loc` is where the error is, `msg` is what is wrong |
| `-> list[dict]` | FastAPI gives out dictionaries as they are; in `/docs` "an object with any fields" |
| `HTTPException(422, ...)` | a manual error: `detail` is a string, without `loc` |
| `Depends`, `Annotated` | an endpoint asks for a resource, FastAPI gives it; in tests `dependency_overrides` |
| `Depends(get_store, scope="lifespan")` | a dependency for the whole running time: code before `yield` at startup, after it at shutdown (instead of `on_event`) |
| `/docs`, `/redoc`, `/openapi.json` | the API description FastAPI builds by itself |
| Postman / newman | saved requests with checks; newman is the same from the console and CI |
| `async def` vs `def` | `async def` runs in the event loop, only with `await`; blocking code goes into `def` (thread pool) or through an async library |
| Measurement | check the client and timeouts before drawing conclusions about the server |

## Self-check { #self-check }

1. Where does FastAPI take the value of the parameter `limit: Annotated[int, Query(ge=1)] = 50` from, and where `request: ScrapeRequest`?
2. What will `GET /api/news?limit=0` return, and where in the response do you look for the cause?
3. Why is the storage in `Depends` if you can create a global variable `store = NewsStore()`?
4. What do the code before and after `yield` in `get_store` do, and why `scope="lifespan"`?
5. How do `/docs` and a Postman collection differ? When do you use which?
6. `async def` + `time.sleep(2)`, 20 simultaneous requests: how long will the last one wait, and why? And with `def`?
7. Why does `POST /api/scrape` accept pages only from rbc.ua? What else is wrong with this check?

??? success "Answers"

    1. `limit` from the query string (`?limit=5`), because it is a simple type; `ScrapeRequest` is a `BaseModel` subclass, so from the JSON body.
    2. `422`, `detail[0].loc == ["query", "limit"]`, `msg` is "Input should be greater than or equal to 1".
    3. A dependency can be replaced in tests (`dependency_overrides`) and the implementation can be swapped (SQLAlchemy in step 3) without changing the endpoints. A global variable ties the code tightly to one implementation and lives between tests.
    4. Before `yield`: once at startup (create the storage, a connection pool); after it: at shutdown (close, clean up).
    5. `/docs`: try a request here and now, read the contract. Postman: keep a set of requests with checks, share it with a team, run it in CI through newman.
    6. ~40 s: `time.sleep` occupies the event loop, requests run one after another (measured: 40.03 s). With `def`, ~2 s: FastAPI runs the functions in the thread pool (measured: 2.03 s).
    7. Otherwise anyone can make the server download an arbitrary address, including an internal one (SSRF). And `endswith("rbc.ua")` also lets through `fakerbc.ua`: step 5 will fix this.

## What is next { #next }

**Growth point.** The service works, but it has two weaknesses.

1. **It trusts the parser.** Whatever comes from the site goes to Taras as it is, and `/docs` does not know which fields a news item has. The next step is [Step 2. Types and Pydantic](../02_typing_pydantic/index.md): the `NewsItem` model becomes the boundary between other people's data and our code, and `/docs` becomes precise.
2. **It forgets.** After a restart the storage is empty. [Step 3. The Database: SQLAlchemy and Alembic](../03_sqlalchemy_alembic/index.md) will close this.

**Official documentation:** [FastAPI: First Steps](https://fastapi.tiangolo.com/tutorial/first-steps/): the first application and `/docs`; [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/): parameters after `?`; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends` and `Annotated` aliases.
