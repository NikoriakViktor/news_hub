---
title: "FastAPI Annotated and Depends: Where Parameters Come From"
description: "How FastAPI fills endpoint parameters: path, Query, request body and Depends, followed through one PATCH request from the address to a session and JSON."
---

# FastAPI Annotated and Depends: Where Parameters Come From

**In short.** FastAPI reads the function signature and decides where to take each parameter from. A name that is in `{…}` comes from the path, a simple type from the query string, a Pydantic model from the body, and `Depends` from another function. `Annotated[NewsRow, Depends(...)]` means: the type of the value and who provides it.

> Step 3 · chapter 4 of 6. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py).
> Theory: [FastAPI Path vs Query Parameters, with Examples](../../03_fastapi_core/path_and_query.md), [Request body](../../03_fastapi_core/request_body.md), [Dependencies and `lifespan`](../../03_fastapi_core/dependencies.md).

> **What you will take away from this chapter.** The endpoints of step 3 look short: `async def update_news(body: NewsPatch, row: RowDep)`. But behind this line FastAPI does a lot of work: it reads the address and the body, checks them with Pydantic, opens a database session, looks for a row, and at the end turns the database object into JSON. In this chapter you will walk this path step by step on one request. You will understand what `Depends` is, how to read `Annotated[NewsRow, Depends(get_news_or_404)]` and what `Query(min_length=2, max_length=60)` means.

## The task { #task }

Look at the signatures of three endpoints of the step:

```python title="news_hub/api.py (fragments)"
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
) -> list[NewsRow]:

async def scrape(
    request: ScrapeRequest,
    repo: RepoDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> ScrapeReport:

async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
```

Nobody in the code calls these functions. FastAPI calls them when a request arrives. But where does it take `repo`, `q`, `request`, `row` from? The client sends only text: the address and, maybe, JSON. There is no database session and no `NewsRow` in the request.

??? question "Think: in `scrape` the parameter is called `request`. Is it the HTTP request: headers, address, the client's IP?"
    No. FastAPI **does not look at the name** of a parameter, only at its **type**. `ScrapeRequest` is a Pydantic model, so this is the **request body** (JSON), already validated. The name could be `body`, as in `update_news(body: NewsPatch, …)`: it makes no difference to FastAPI. The real HTTP request object has the type `fastapi.Request`, and it is not used anywhere in this step.

## A dictionary in plain words { #words }

Before going further, let's agree on the words.

| Word | In plain words | Example in the step |
|---|---|---|
| **request** | what the client sends: a method, an address, sometimes a body. For the server it is text | `PATCH /api/news/169` + `{"category": "Економіка"}` |
| **route** | the pair "method + path" that a function is tied to | `@app.patch("/api/news/{news_id}")` |
| **endpoint** | your function under the decorator; FastAPI calls it | `update_news` |
| **path parameter** | a part of the address in curly braces | `{news_id}` → `news_id = 169` |
| **query parameter** | everything after `?` in the address; `Query(...)` adds rules | `?q=гривн&limit=2` |
| **body** | JSON in `POST`/`PATCH`; described by a Pydantic model | `body: NewsPatch` |
| **Pydantic model** | a class with fields and rules: text → check → object; does not fit → `422` | `NewsPatch`, `ScrapeRequest` |
| **`response_model`** | a model that Pydantic passes the **response** through: only the described fields, into JSON | `response_model=NewsOut` |
| **dependency (`Depends`)** | "before calling the endpoint, call this function and give me the result" | `repo: RepoDep` → FastAPI calls `get_repo` |
| **`Annotated`** | a type + a note: the type is for you and the editor, the note is for FastAPI | `Annotated[NewsRow, Depends(get_news_or_404)]` |
| **`yield` in a dependency** | before `yield` is "open", after it is "close"; the endpoint works in the middle | `get_db`: session → `yield` → COMMIT |

## Idea: who fetches what a function needs? { #idea }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../../interactive/fastapi_request_flow.html){ target=_blank }

Let's forget about FastAPI and the database for a while. Plain Python:

```python
def get_message():
    return "Hello World"

def hello():
    message = get_message()      # decides for itself where to take it from
    return message
```

The function `hello()` **itself** calls another function to get the data it needs. Now let's change one thing:

```python
def get_message():
    return "Hello World"

def hello(message):              # just receives an argument
    return message

hello(get_message())             # someone from OUTSIDE gives it the message
```

`hello()` no longer decides where to take the message from. It just receives it as an argument. This is already **Dependency Injection**:

- a **dependency** is what a function needs for its work: here, `message`;
- **injection** means the function does not get the dependency itself, it is passed in **from outside**.

??? question "Think: in the second version somebody has to call `get_message()` and pass the result. Who will do it in FastAPI, if it is not we who call the endpoints?"
    FastAPI itself. That is exactly what `Depends` is for.

## Change 1: `Depends`, what a function needs and how to get it { #by-hand }

### The simplest example { #hello }

```python
from typing import Annotated

from fastapi import FastAPI, Depends

app = FastAPI()

def get_message():
    return "Hello World"

@app.get("/")
def hello(message: Annotated[str, Depends(get_message)]):
    return message
```

We tell FastAPI: "My function needs the argument `message`. To get it, call `get_message`".

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · request"]
        direction LR
        A["GET /"] --> B["FastAPI sees<br>Depends(get_message)"]
    end
    subgraph S2 ["2 · dependency"]
        direction LR
        C["get_message()"] --> D["&quot;Hello World&quot;"]
    end
    subgraph S3 ["3 · endpoint"]
        direction LR
        E["hello(message=&quot;Hello World&quot;)"] --> F["200 &quot;Hello World&quot;"]
    end
    S1 --> S2 --> S3

    class A,B,C step
    class D warning
    class E,F success
```

In essence FastAPI does this for us:

```python
result = get_message()
hello(message=result)
```

That is the whole basic idea of `Depends`. A run through the test client (a `print` was added to the function; `викликано` in the output means "called"):

```text
GET /
  get_message() викликано
  hello(message='Hello World')
  200 Hello World
```

We wrote the function `get_message`. FastAPI writes nothing instead of us: it only **decides when to call it** and passes the result into `hello`. The client knows nothing about `message`: there is no such parameter in `/docs`.

### Why this matters in a real project { #why }

Three endpoints of a news portal, and all of them need a database. The database methods here are made up, so as not to complicate the example with SQLAlchemy.

Without `Depends` every endpoint gets access to the database **itself**:

```python
@app.get("/news")
def get_news():
    db = get_db()
    return db.get_all()

@app.get("/news/{id}")
def get_one_news(id: int):
    db = get_db()
    return db.get(id)

@app.delete("/news/{id}")
def delete_news(id: int):
    db = get_db()
    db.delete(id)
```

With `Depends` the endpoints only **declare** that they need a database:

```python
@app.get("/news")
def get_news(db: Annotated[Database, Depends(get_db)]):
    return db.get_all()

@app.get("/news/{id}")
def get_one_news(id: int, db: Annotated[Database, Depends(get_db)]):
    return db.get(id)

@app.delete("/news/{id}")
def delete_news(id: int, db: Annotated[Database, Depends(get_db)]):
    db.delete(id)
```

Now one function, `get_db`, decides where the database comes from. And in tests you can replace it without touching a single endpoint:

```python
app.dependency_overrides[get_db] = lambda: TestDatabase()
```

FastAPI then does not call the real function at all. Checked on the example with `get_message`: with the replacement `lambda: "Привіт з тесту"` ("Hello from the test") the line `get_message() викликано` did not appear, and the response became `Привіт з тесту`.

### A dependency can have its own dependency { #graph }

```python
def get_db():
    return Database()

def get_repo(db: Annotated[Database, Depends(get_db)]):          # ← get_db
    return NewsRepository(db)

@app.get("/news")
def get_news(repo: Annotated[NewsRepository, Depends(get_repo)]):  # ← get_repo
    return repo.get_all()
```

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    A["get_db()<br>creates a database session"] --> B["get_repo(db)<br>creates the repository"]
    B --> C["get_news(repo)<br>gets a ready repository"]
    C --> D["list of news"]

    class A,B step
    class C warning
    class D success
```

FastAPI **works out by itself** in which order to call the functions to satisfy all the dependencies. It reads the chain from the top (`get_news` wants `repo`, `repo` wants `db`) and calls from the bottom. The output (`Новина` means "News item"):

```text
GET /news
  get_db(): Database()
  get_repo(db): NewsRepository(db)
  get_news(repo)
  200 [{'id': 1, 'title': 'Новина 1'}, {'id': 2, 'title': 'Новина 2'}]
```

Such a chain is called a **dependency graph**.

### From the architecture point of view { #ioc }

| Without Dependency Injection | With Dependency Injection |
|---|---|
| I create the object I need myself | I am handed a ready object |
| I know how to create it | I know how to use it |
| I manage the dependencies | An external mechanism manages the dependencies |
| Hard to replace in tests | Easy to replace in tests |

This is the principle of **Inversion of Control** (IoC). Before, the function itself controlled how its dependencies were obtained. Now FastAPI controls that.

What to remember:

- **Dependency**: what a function needs for its work.
- **Dependency Injection**: passing the needed object to a function from outside.
- **Depends**: the FastAPI mechanism that obtains and passes dependencies by itself.
- **Dependency Graph**: a chain of linked dependencies.

### The same in step 3 { #news-hub-deps }

In step 3 the chain is the same, only longer and with a database. To change a news item, you need to open a session, make a repository, find the row (or answer `404`), change it and save it. Each of these actions is a separate dependency function:

```python title="news_hub/api.py (fragment)"
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]   # session; COMMIT after yield


def get_repo(session: SessionDep) -> NewsRepository:                      # ← get_db
    return NewsRepository(session)


RepoDep = Annotated[NewsRepository, Depends(get_repo)]


async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:                      # ← get_repo
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
```

And the endpoint is left with the work itself:

```python title="news_hub/api.py (fragment)"
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row
```

This is the order in which FastAPI calls these functions on `PATCH /api/news/169`:

| # | What | Who | Result |
|---|---|---|---|
| 1 | open a session | `get_db()` before `yield` | `session = <AsyncSession>` |
| 2 | make a repository | `get_repo(session)` | `repo = <NewsRepository>` |
| 3 | find the row or `404` | `await get_news_or_404(news_id=169, repo=repo)` | `row = <NewsRow id=169>` |
| 4 | the work itself | `await update_news(body=body, row=row)` | `row.category = "Економіка"` |
| 5 | save or roll back | `get_db()` after `yield` | `COMMIT` |

Read `row: RowDep` like this: "FastAPI, before you call me, call `get_news_or_404` and give me what it returns".

??? question "Think: `get_news_or_404` returns a row or raises `404`. What happens to the endpoint if there is no row?"
    The endpoint **will not be called**. The exception flies out of the dependency, FastAPI turns it into the response `404 {"detail": "новини 999 немає"}` ("there is no news item 999"), and `get_db` sees the exception and does a ROLLBACK. So `update_news`, `get_news` and `delete_news` do not have to check whether the row exists: if they were called, the row is certainly there.

## Change 2: how to read `Annotated[…, Depends(…)]` { #annotated }

Let's take `RowDep` apart:

```python
RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
#  │         │        │          └── a note for FastAPI: what to call before the endpoint
#  │         │        └── the type: for you, the editor and mypy (row.title, row.url…)
#  │         └── Annotated[type, note]: a type with a note
#  └── an ordinary Python variable: a short name, so as not to write all this in three endpoints
```

One line answers two readers:

| Who reads | What it sees |
|---|---|
| Python, the editor, mypy | `NewsRow`: the note is skipped; the hints for `row.title` work |
| FastAPI | `Depends(get_news_or_404)`: what to call before the endpoint |

The three lines below do the same thing:

```python
row: RowDep                                        # as in the step
row: Annotated[NewsRow, Depends(get_news_or_404)]  # the same, written out
row: NewsRow = Depends(get_news_or_404)            # the old form: do not write it like this
```

The old form works too, but there `Depends` stands in the place of the "default value", and you cannot move it into one name. `Annotated` is the form that the FastAPI documentation recommends.

A short name (`RowDep`, `RepoDep`) is made when a dependency is needed in several endpoints. `get_scrapers` is needed only in `scrape`, so there `Annotated` is written in place, without a separate name:

```python
scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
```

??? question "Think: `get_scrapers` only returns the dictionary `{"async": scrape_all_async, "sequential": scrape_sequential}`. Why not import these functions into the endpoint directly?"
    So that tests can **replace** them. `tests/conftest.py` does this:

    ```python
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    ```

    The endpoint does not change, and the tests do not go to the network. `get_db` is replaced with a test database the same way ([chapter 3](session_per_request.md#test-db)).

You can put more than `Depends` into `Annotated`. `news_id: Annotated[int, Path(description="id новини в базі")]` follows the same pattern: the type `int`, the note "from the path, here is the description for `/docs`" (the string means "id of the news item in the database").

## Change 3: the path of one request from text to JSON { #request-path }

Now let's put it all together. We follow `PATCH /api/news/169` with the body `{"category": "Економіка"}` ("Economy"). The outputs below are from SQLite with `echo=True`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · request"]
        direction LR
        C["PATCH /api/news/169"] --> R["FastAPI reads the<br>signature of update_news"]
    end
    subgraph S2 ["2 · dependencies"]
        direction LR
        D1["get_db<br>session, yield"] --> D2["get_repo<br>repository"] --> D3{"get_news_or_404<br>row exists?"}
    end
    subgraph S3 ["3 · Pydantic reads the body"]
        direction LR
        P{"JSON → NewsPatch<br>rules ok?"}
    end
    subgraph S4 ["4 · work and response"]
        direction LR
        EP["update_news(body, row)"] --> OUT["NewsRow → NewsOut<br>→ JSON"] --> CM["UPDATE + COMMIT<br>200"]
    end
    E404["404 + ROLLBACK"]
    E422["422 + ROLLBACK"]
    S1 --> S2
    D3 -->|no| E404
    D3 -->|yes| S3
    P -->|no| E422
    P -->|yes| S4

    class C,R,D1,D2,EP step
    class D3,P decision
    class OUT warning
    class CM success
    class E404,E422 error
```

**1. The client sends text.** For the server `169` in the address is a string, and the body is a JSON string.

**2. The route.** FastAPI finds the function by the method and path and reads its signature: `body: NewsPatch` comes from the body, `row: RowDep` from a dependency.

**3–5. Dependencies.** FastAPI resolves them starting from the deepest: `get_db` opens a session and stops at `yield`, `get_repo` wraps the session in a repository, `get_news_or_404` receives `news_id` (Pydantic turns `"169"` into `int 169`) and does a SELECT:

```text
BEGIN (implicit)
SELECT news.id, news.url, news.title, news.source, news.lang, news.category, news.published_time, news.scraped_at
FROM news
WHERE news.id = ?
```

**6. Pydantic reads the body.** The text `{"category": "Економіка"}` becomes an object:

```text
body = NewsPatch(title=None, category='Економіка')
body.model_dump(exclude_unset=True) → {'category': 'Економіка'}
```

This is the **trust boundary**: only validated data of the right types goes further into the code.

**7. The endpoint.** `update_news(body=body, row=row)` changes `row.category` and returns `row`, a `NewsRow` database object, not JSON.

**8. Pydantic sends out.** `response_model=NewsOut` with `from_attributes=True`: Pydantic reads the **attributes** of `NewsRow`, checks them and makes JSON. Only what is described in `NewsOut` goes into the response.

**9. COMMIT.** `get_db` continues after `yield`. It is here that the changed attribute becomes SQL:

```text
UPDATE news SET category=? WHERE news.id = ?
COMMIT
```

**10. The response** (the title means "The National Bank left the key rate unchanged"):

```text
200 {"title": "НБУ залишив облікову ставку без змін", "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html",
     "source": "rbc.ua", "lang": "uk", "category": "Економіка", "published_time": "14:00:00",
     "id": 169, "scraped_at": "2026-12-15T20:06:00"}
```

??? question "Think: the body is `{"title": "Коротко"}` (“Briefly”). Which status will it be, and will we see a SELECT in the log?"
    `422`, and there **will be** a SELECT. The dependencies are resolved before the body: `get_news_or_404` manages to find the row, and only then does Pydantic reject the body. The endpoint is not called, there is no UPDATE, `get_db` does a ROLLBACK:

    ```text
    SQL BEGIN (implicit)
    SQL SELECT … FROM news WHERE news.id = ?
    SQL ROLLBACK
    422 {"detail": [{"type": "string_too_short", "loc": ["body", "title"],
                     "msg": "String should have at least 10 characters", "input": "Коротко", "ctx": {"min_length": 10}}]}
    ```

    The first element of `loc` is the source of the error: `"body"`, `"query"` or `"path"`.

## Change 4: `Query`, rules for the query string { #query }

The search has two query string parameters:

```python
q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
```

How FastAPI decides that they come from the query string: they are **not in the path**, and their type is simple (`str`, `int`). `Query(...)` only adds rules and a description.

| Part | What it means |
|---|---|
| `q: str` | what to turn the text from the address into |
| `Annotated[..., Query(...)]` | a type plus rules; FastAPI reads the rules from `Query`, mypy sees just `int` |
| `= 20` after `]` | a default value → the parameter is **optional** |
| no `= ...` (as in `q`) | no default value → the parameter is **required** |
| `min_length`, `max_length` | the length of the string |
| `ge`, `le` | number ≥ (greater or equal) and ≤ (less or equal) |
| `description` | only text in `/docs`, it checks nothing |

Without `Query` a parameter works too: `limit: int = 20`. But then there are no limits, and `?limit=1000000` will make the database give everything.

The responses of `GET /api/news/search` (`гривн` is the stem of the Ukrainian word for "hryvnia"):

| Request | Status | Why |
|---|---|---|
| `?q=гривн&limit=2` | `200` | `q="гривн"` (`str`), `limit=2` (`int`), the rules passed |
| without `q` | `422` | `missing`, `loc: ["query", "q"]` |
| `?q=а` | `422` | `string_too_short`: "String should have at least 2 characters" |
| `?q=гривн&limit=abc` | `422` | `int_parsing`: "abc" is not a number |
| `?q=гривн&limit=0` | `422` | `greater_than_equal`: less than 1 |
| `?q=гривн&limit=500` | `422` | `less_than_equal`: more than 100 |

??? question "Think: `?q=а` gets a `422` response. Did FastAPI open a database session?"
    It did, but there was no SQL. Checked with a log of dependency calls:

    ```text
    get /api/news/search?q=а
      >> get_db: open
      >> get_repo
      >> get_db: close
      << 422
    ```

    FastAPI resolves dependencies together with the parameters. The session was opened, but the endpoint was not called, so not a single query went to the database.

## The trap: "`request` is the request, so I will take a header from it" { #pitfall }

`request: ScrapeRequest` is the JSON body, and there is no `request.headers` in it: `AttributeError`. The name of a parameter means nothing to FastAPI. If you want the real HTTP request, declare a parameter of type `Request`:

```python
from fastapi import Request

async def handler(http_request: Request, body: ScrapeRequest): ...
```

## Summary and rule { #rule }

1. FastAPI calls the endpoint. Before the call it reads the signature and decides for every parameter where to take the value from.
2. There are four sources: the **path** (the name is in `{…}`), the **query string** (a simple type or `Query`), the **body** (a Pydantic model), a **dependency** (`Depends`).
3. `Depends` is the "before and after" code of an endpoint moved into separate functions: open a session, find a row, save. FastAPI calls them by itself, starting from the deepest.
4. Pydantic works twice: **on the way in** (text → validated objects, otherwise `422`) and **on the way out** (`NewsRow` → `NewsOut` → JSON).

!!! tip "Rule"
    An endpoint does only its own work. Hand data checking to Pydantic models and `Query`, and the shared "before and after" steps (session, row lookup, `404`, COMMIT) to dependencies.

## Check yourself { #questions }

1. Where does FastAPI take the value of the parameter `limit: Annotated[int, Query(ge=1, le=100)] = 20` from, and where `request: ScrapeRequest`?
2. In `delete_news(row: RowDep, repo: RepoDep)` the repository is needed twice: directly and inside `RowDep`. How many times is `get_db` called?
3. What will the client get on `GET /api/news/abc`, and will `get_news_or_404` be called?
4. Why is `get_scrapers` a dependency if it just returns a dictionary?

??? success "Answers"

    1. `limit` comes from the query string after `?` (not in the path, type `int`); `request` comes from the JSON body (the type is a Pydantic model).
    2. Once: within one request FastAPI caches a dependency. Both get the same session, so finding and deleting are one transaction.
    3. `422`, `int_parsing`, `loc: ["path", "news_id"]`. `get_news_or_404` will not be called: its parameter `news_id` did not pass the check.
    4. So that tests can replace it through `app.dependency_overrides` with a fake scraper and not go to the network.

## Reference { #reference }

| Endpoint | Path | Query string | Body | Dependencies |
|---|---|---|---|---|
| `GET /api/news` | — | `skip`, `limit`, `category`, `source`, `lang` | — | `RepoDep` |
| `GET /api/news/search` | — | `q`, `limit` | — | `RepoDep` |
| `POST /api/scrape` | — | — | `ScrapeRequest` | `RepoDep`, `get_scrapers` |
| `POST /api/news` | — | — | `NewsCreate` | `RepoDep` |
| `GET /api/news/{news_id}` | `news_id` (in `get_news_or_404`) | — | — | `RowDep` |
| `PATCH /api/news/{news_id}` | `news_id` | — | `NewsPatch` | `RowDep` |
| `DELETE /api/news/{news_id}` | `news_id` | — | — | `RowDep`, `RepoDep` |

| Dependency | Depends on | Gives |
|---|---|---|
| `get_db` (`SessionDep`) | — | a session; after `yield`, COMMIT or ROLLBACK |
| `get_repo` (`RepoDep`) | `SessionDep` | a `NewsRepository` with this session |
| `get_news_or_404` (`RowDep`) | `news_id` from the path, `RepoDep` | `NewsRow` or `404` |
| `get_scrapers` | — | `{"async": …, "sequential": …}` |

**Next:** [FastAPI CRUD with SQLAlchemy: PATCH, 201, 404 and 409](crud.md). Now that it is clear what an endpoint receives, we can add the remaining actions on a single news item and answer with the right codes.

**Official documentation:** [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/): parts of the address and their types; [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/): parameters after `?`; [Request Body](https://fastapi.tiangolo.com/tutorial/body/): the request body as a Pydantic model.
