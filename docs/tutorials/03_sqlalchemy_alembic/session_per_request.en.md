---
title: "FastAPI get_db Dependency: SQLAlchemy Session per Request"
description: "How to write the get_db dependency in FastAPI: a session with yield, commit before the response, rollback on errors, flush vs commit, function scope."
---

# FastAPI get_db Dependency: SQLAlchemy Session per Request

**In short.** `get_db` is a dependency with `yield`: before it opens a session, after it does a `commit`, or a `rollback` if there was an error. One session and one transaction per request. Since FastAPI 0.118 add `scope="function"`, otherwise the `commit` happens after the response, and the client gets success for data that was not saved.

> Step 3 · chapter 3 of 6. Code: [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py).
> Theory: [Dependencies: when the code after `yield` runs](../../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

> **What you will take away from this chapter.** You will understand what a transaction is and why one HTTP request means one session and one transaction. You will see how a dependency with `yield` opens a session, does COMMIT or ROLLBACK and closes it. You will tell `add`, `flush` and `commit` apart. And you will learn about a trap in recent versions of FastAPI: without `scope="function"` the client can get "201 Created" for data that is not in the database.

## The task { #task }

Every HTTP request changes something in the database: a collection adds news, `PATCH` changes the category, `DELETE` removes. We want three things from these changes:

- all the changes of one request must go through **together or not at all**, with no half of it saved;
- an error in the endpoint must cancel everything it managed to change;
- the client must get `200`/`201` only when the data is **really saved**.

The first two requirements sound obvious. The third one does not. At the end of the chapter you will see a run where the client got `201 Created` although saving had failed. And you will see that the other 31 tests did not notice.

## Idea: the receipt comes after the money is booked { #idea }

Imagine a bank transfer: take 100 hryvnias from one account and put them into another.

??? question "Think: what has to happen if the money was taken but could not be put into the other account?"
    The withdrawal has to be **cancelled**. Otherwise the money disappears. Both actions have to succeed together or not happen at all.

    This is exactly what a database gives through a **transaction**. Changes inside a transaction are not visible to others and are not final until `COMMIT` ("fix everything in place") is said. `ROLLBACK` ("roll back") cancels all of them together.

??? question "Think: when should a cashier hand out the receipt 'transfer completed': before the bank has fixed the transfer or after?"
    After. A receipt before that is a promise the bank may not keep. If the fixing fails, the customer walks away with a receipt for money that nobody transferred.

    In our API the receipt is the `200`/`201` response. So **COMMIT has to happen before the response**. This is the third requirement from the task.

Now let's put it into the language of code. We need a place that:

1. opens a session (a desk with a transaction) at the start of the request;
2. gives it to the endpoint;
3. does COMMIT when the endpoint has finished, or ROLLBACK if it failed;
4. closes the session and returns the connection to the pool;
5. and does all of this **before** the client gets the response.

## Change 1: `get_db`, a session and a transaction per request { #get-db }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../../interactive/db_session_flow.html){ target=_blank }

In FastAPI such a place is a dependency with `yield`:

```python title="news_hub/db.py"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: one session (and one transaction) per HTTP request.

    The endpoint finished without an exception → COMMIT; an exception → ROLLBACK; the session is closed in any case.
    """
    async with SessionFactory() as session:
        try:
            yield session                # the endpoint runs here
            await session.commit()       # endpoint without an exception → COMMIT
        except Exception:
            await session.rollback()     # exception → ROLLBACK
            raise
```

Line by line:

1. `async with SessionFactory() as session`: open a session. Leaving the `async with` block closes it whatever the outcome and returns the connection to the pool.
2. `yield session`: give the session to the endpoint. On this line `get_db` **stops** and waits until the endpoint has done its work.
3. `await session.commit()`: we get here only if the endpoint finished without an exception.
4. `except Exception` → `rollback()` → `raise`: if the endpoint raised an exception, cancel the changes and pass the exception on so that FastAPI answers with an error.

`get_db` is a **generator**, not an ordinary function: it has `yield` in it. That is why the annotation is `AsyncIterator[AsyncSession]` and not `AsyncSession`. FastAPI runs the code before `yield`, passes the session to the endpoint, and when the endpoint has finished, continues the generator from the place after `yield`.

Step by step, what happens to a request:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. before yield"]
        direction LR
        a0["SessionFactory()"] --> a1["session opened<br>connection from the pool"]
    end
    subgraph S1 ["2. yield session"]
        direction LR
        b0["get_repo(session)"] --> b1["endpoint:<br>repo.find / add / setattr"]
    end
    subgraph S2 ["3. endpoint finished"]
        direction LR
        c0{"exception?"} -- no --> c1["commit()<br>changes are final"]
        c0 -- yes --> c2["rollback()<br>changes cancelled"]
    end
    subgraph S3 ["4. leaving async with"]
        direction LR
        d0["session closed"] --> d1["connection<br>returned to the pool"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,b0,b1,d0 step
    class a1,d1 success
    class c0 decision
    class c1 success
    class c2 error
```

??? question "Think: the `DELETE /api/news/{news_id}` endpoint receives both `RepoDep` and `RowDep`. Both dependencies in the end ask for a session through `get_db`. How many sessions are opened for one request?"
    **One.** FastAPI calls `get_db` **once** per request and gives both the same session: the result of a dependency is cached within a request. So "find the row" and "delete the row" are one transaction.

    With two sessions, the row would be looked up in one transaction and deleted in another. These are two different "desks", and you cannot simply delete an object from one through the other.

Now let's follow `PATCH /api/news/7` with the body `{"category": "Економіка"}` ("Economy") in time:

```mermaid
sequenceDiagram
    participant C as Client
    participant F as FastAPI
    participant G as get_db
    participant R as NewsRepository
    participant DB as PostgreSQL

    C->>F: PATCH /api/news/7 {"category": "Економіка"}
    F->>G: open a session
    F->>R: get(7)
    R->>DB: SELECT … WHERE id = 7
    DB-->>R: row
    F->>F: row.category = "Економіка"
    F->>G: endpoint finished without an exception
    G->>DB: UPDATE news SET category=…, then COMMIT
    DB-->>G: OK
    G-->>F: session closed
    F-->>C: 200 {"id": 7, "category": "Економіка", …}
```

??? question "Think: the `update_news` endpoint only assigns `row.category = ...` and calls neither `UPDATE` nor `commit()`. Where does the `UPDATE` in the database come from?"
    The session **tracks** all the objects it has loaded. It remembers what they were like and sees that an attribute has changed. During `commit()` in `get_db` the session itself sends an `UPDATE` for the changed objects.

    So the endpoint works with a news item as with an ordinary Python object, and the session writes the SQL.

## Change 2: `flush`, the SQL now and the COMMIT later { #flush }

Between "change an object" and "commit the transaction" there is one more step, `flush`. `SessionFactory` is created with `autoflush=False`, and `BaseRepository.add` calls `flush()` explicitly:

```python title="news_hub/repository.py (fragment)"
async def add(self, obj: ModelT) -> ModelT:
    self._session.add(obj)
    await self._session.flush()      # INSERT now, to get the id and constraint errors; COMMIT is in get_db
    return obj
```

To see what every step does, let's run three operations on an in-memory SQLite (from the step folder). We create a news item, add it to the session, do a `flush`, and then try to add one more with the same `url`:

```python
row = NewsRow(url="https://www.rbc.ua/ukr/news/a.html", title="Заголовок першої новини",
              source="rbc.ua", lang="uk", category="Новини")
session.add(row)
print("після add:  ", row.id, row.scraped_at)
await session.flush()
print("після flush:", row.id, row.scraped_at)
session.add(NewsRow(url="https://www.rbc.ua/ukr/news/a.html", title="Той самий url удруге",
                    source="rbc.ua", lang="uk", category="Новини"))
try:
    await session.flush()
except IntegrityError as error:
    print("друга flush:", type(error).__name__, str(error.orig))
```

??? question "Think: what will `id` and `scraped_at` be right after `add`? And after `flush`? And on which line will the database notice the duplicate `url`?"
    In the output `після add` means "after add", `друга flush` means "second flush".

    ```text
    після add:   None None
    після flush: 1 2026-12-09 22:16:00
    друга flush: IntegrityError UNIQUE constraint failed: news.url
    ```

    After `add` the object just sits in the session: there has been no SQL yet, so `id` and `scraped_at` are empty. The database gives them. After `flush` the `INSERT` went to the database, and it returned the `id` and the collection time. The database noticed the duplicate on the second `flush`, at the moment the `INSERT` reached it.

So the three operations do different things:

| Operation | What it does |
|---|---|
| `session.add(obj)` | only remembers the object in the session; there is no SQL yet |
| `await session.flush()` | sends the `INSERT` to the database **inside the open transaction**: the database gives `id`, `scraped_at` and checks `UNIQUE` |
| `await session.commit()` | makes the transaction final |

`flush` is not COMMIT. After `flush` the changes can still be rolled back: if an exception happens later in the endpoint, `get_db` does a ROLLBACK, and the row disappears.

??? question "Think: why `flush` in `add` if the COMMIT will happen in `get_db` anyway?"
    Two reasons:

    1. **The `UNIQUE` error is visible in the endpoint.** `create_news` catches `IntegrityError` and returns `409` ([chapter 5](crud.md#create)). Without `flush` the endpoint would not see it: the `INSERT` would go to the database only during the COMMIT in `get_db`, when the `try/except` in the endpoint is already behind.
    2. **The response needs `id` and `scraped_at`.** The database gives them, that is, only after the `INSERT`.

The second reason was checked directly: we removed `flush()` from `add` in a copy of the step. `POST /api/news` became `500` on the very first news item:

```text
fastapi.exceptions.ResponseValidationError: 2 validation errors:
  {'type': 'int_type', 'loc': ('response', 'id'), 'msg': 'Input should be a valid integer', 'input': None}
  {'type': 'datetime_type', 'loc': ('response', 'scraped_at'), 'msg': 'Input should be a valid datetime', 'input': None}
```

```text
5 failed, 27 passed
```

5 CRUD tests failed: all those that create a news item through `POST /api/news`. It is the same `None` that we saw above "after add": the `NewsOut` response requires `id: int` and got `None`.

`autoflush=False` means that the session does not do a `flush` by itself before every query to the database. We decide explicitly where the SQL must go to the database: in `add` and `delete` of the repository.

## Change 3: `scope="function"`, COMMIT before the response { #scope }

Now let's get back to the receipt. When exactly does FastAPI run the code after `yield`: before sending the response or after?

!!! danger "Since FastAPI 0.118 the code after `yield` by default runs after the response"
    Before FastAPI 0.118 the code after `yield` ran **before** the response. Since 0.118 by default it runs **after** it: the client gets `200`/`201` before the COMMIT. If the COMMIT fails (a lost connection, a constraint that is checked at COMMIT), the client has already heard "saved", and there is no data.

    `Depends(get_db, scope="function")` (available since FastAPI 0.121; in `requirements.txt` the bound is higher, `fastapi>=0.166`, because steps 8+ use `max_body_size`) finishes the dependency **before** the response is sent.

In other words, by default the cashier hands out the receipt and then goes to fix the transfer. `scope="function"` says: "fix it first, then hand out the receipt". In the code of the step it is one line:

```python title="news_hub/api.py (fragment)"
# scope="function": the COMMIT in get_db runs BEFORE the response is sent. Without it (FastAPI ≥ 0.118)
# the code after yield runs after the response: the client would get 200 even if the COMMIT failed.
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]
```

`SessionDep` is the type that all the repositories ask for. So the rule holds for every endpoint that works with the database.

How do you check that the COMMIT really happens before the response? In normal work the COMMIT succeeds, and you see no difference. You have to break the COMMIT on purpose. A test fixes this rule in place: it replaces `get_db` with a version that raises an exception instead of the COMMIT:

```python title="tests/test_crud.py (fragment)"
def test_failed_commit_is_500_not_200(client: TestClient) -> None:
    """The COMMIT in get_db must happen BEFORE the response: if it fails, the client sees an error, not "201 Created"."""
    working_db = app.dependency_overrides[get_db]

    async def broken_commit_db() -> AsyncIterator[AsyncSession]:
        async for session in working_db():
            yield session
            raise RuntimeError("COMMIT не вдався")    # like losing the database connection during COMMIT

    app.dependency_overrides[get_db] = broken_commit_db
    quiet = TestClient(app, raise_server_exceptions=False)
    assert quiet.post("/api/news", json=NEW).status_code == 500
    app.dependency_overrides[get_db] = working_db
```

- `working_db` is the real (test) dependency that we will put back later.
- `broken_commit_db` gives the same session, and after `yield` raises an exception, as if the COMMIT had failed.
- `raise_server_exceptions=False`: `TestClient` does not pass the server exception into the test but returns the response the client would get.
- `assert ... == 500`: the client must see an error, not success.

## Result: what happens without `scope="function"` { #result }

??? question "Think: remove `scope="function"` and run this test. Which response code will the client get?"
    In a copy of the step we replaced `Depends(get_db, scope="function")` with `Depends(get_db)` and ran the tests (FastAPI 0.166.0):

    ```text
    >       assert quiet.post("/api/news", json=NEW).status_code == 500
    E       AssertionError: assert 201 == 500
    E        +  where 201 = <Response [201 Created]>.status_code

    FAILED tests/test_crud.py::test_failed_commit_is_500_not_200 - AssertionError...
    1 failed, 31 passed
    ```

The client got `201 Created` although "the COMMIT failed". The other 31 tests passed: in normal work the COMMIT succeeds, and you see no difference. That is exactly why such a bug needs to be pinned down by a separate test.

### The test database: the same dependency, another database { #test-db }

In the tests we do not want to touch the real database. `tests/conftest.py` replaces `get_db` the same way the scraper was replaced in step 2:

```python title="tests/conftest.py (fragment)"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite://")


@pytest.fixture
def client() -> Iterator[TestClient]:
    # in-memory SQLite lives while the connection is open → StaticPool: one connection for the whole test
    extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
    engine = make_engine(TEST_DATABASE_URL, **extra)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def create_tables() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    async def test_db() -> AsyncIterator[AsyncSession]:       # the same contract as get_db
        ...

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:
        c.portal.call(create_tables)            # in the application's event loop, where the engine will work
        yield c
        c.portal.call(engine.dispose)
    app.dependency_overrides.clear()
```

??? question "Think: the database `sqlite+aiosqlite://` lives in memory. What happens to it if the pool closes the connection between two requests of a test?"
    It disappears with all its tables: an in-memory SQLite exists while its connection is open. The next request would get a new connection and an empty database without the `news` table. So for SQLite the fixture takes `StaticPool`, a pool with one connection for the whole test.

What the fixture does, point by point:

- **A separate engine and empty tables for every test**: the tests do not see each other's data.
- **Tables from `Base.metadata.create_all`**, without Alembic: fast, and the schema is the same as in `tables.py`.
- **`StaticPool`**: an in-memory SQLite exists while its connection is open. A pool with one connection keeps the database alive for the whole test.
- **`c.portal.call(...)`**: an async engine is tied to an event loop. `TestClient` runs the application in its own loop, so we create the tables there too.
- **The override key is `get_db`**, although the endpoints ask for `SessionDep` with `scope="function"`: `dependency_overrides` looks for the dependency function itself.

## The trap: "the tests are green, and the client sees success without data" { #pitfall }

You updated FastAPI to a recent version. All tests but one are green. A colleague suggests deleting the "strange" test `test_failed_commit_is_500_not_200` because "it checks an impossible situation".

??? question "Think: what will you lose together with this test?"
    The only protection against the COMMIT moving to after the response. The other tests check only the cases where the COMMIT succeeds, and there you see no difference (`1 failed, 31 passed` above). Without the test, the next change of `SessionDep` will quietly bring back `201` for unsaved data.

    **Rule:** pin down behavior that shows only during a failure with a separate test that imitates this failure.

## Summary and rule { #rule }

1. A transaction is a group of changes that goes through completely or not at all. One HTTP request is one session and one transaction.
2. `get_db` is a dependency with `yield`: before `yield` it opens a session, after it does COMMIT or ROLLBACK, at the end it closes. All the dependencies of a request get the same session.
3. `add` only remembers the object, `flush` sends the SQL into the open transaction, `commit` makes it final.
4. Since FastAPI 0.118 the code after `yield` by default runs after the response. `scope="function"` puts the COMMIT back where it belongs, before the response.

!!! tip "Rule"
    One session, one transaction, one request. Open and close it in a dependency with `yield`, do the COMMIT before the response (`scope="function"`), and call `flush()` where the endpoint needs the `id` or the database constraint errors right now.

## Check yourself { #questions }

1. An endpoint added a news item through `repo.create` and then raised `HTTPException(400)`. Will the news item stay in the database?
2. You removed `flush()` from `add`. What will the client get on the very first `POST /api/news`, and will the news item be saved?
3. An endpoint receives `RepoDep` and `RowDep`. How many times is `get_db` called?
4. Why does the test fixture override `get_db` and not `SessionDep`?

??? success "Answers"

    1. No. `flush` sent the `INSERT` into the open transaction, but the exception from the endpoint lands in `except` in `get_db`, which does a ROLLBACK.
    2. `500`: the response has `id: None`, and `NewsOut` does not let it through (`ResponseValidationError` above). The news item will not be saved: the exception happens before the COMMIT, and `get_db` does a ROLLBACK. We checked in a copy of the step without `flush`: after such a `POST`, `GET /api/news/count` returned `{'count': 0}`. It does not even get as far as `409` on a duplicate.
    3. Once: the result of a dependency is cached within a request.
    4. `dependency_overrides` looks for the dependency function itself; `SessionDep` is only an annotation that refers to `get_db`.

## Reference { #reference }

| Operation | What it does | When the SQL goes to the database |
|---|---|---|
| `session.add(obj)` | remembers the object in the session | not yet |
| `await session.flush()` | `INSERT`/`UPDATE`/`DELETE` inside the open transaction; the database gives `id`, `scraped_at`, checks `UNIQUE` | now, but it can still be rolled back |
| `await session.commit()` | the transaction is final | now, for good |
| `await session.rollback()` | cancel all the changes of the transaction | — |

| Setting | Value in the step | What it gives |
|---|---|---|
| `expire_on_commit=False` | `SessionFactory` | after `commit()` the object's fields are available without a new `SELECT` |
| `autoflush=False` | `SessionFactory` | `flush` happens only where it was called explicitly (`add`, `delete`) |
| `Depends(get_db, scope="function")` | `SessionDep` | the code after `yield` (COMMIT) runs before the response; available since FastAPI 0.121 |
| `StaticPool` | `tests/conftest.py`, SQLite only | one connection per test, the in-memory database does not disappear |

**Next:** [Annotated and Depends](endpoint_inputs.md). The session and the transaction are in place. Before writing CRUD, let's look at how FastAPI prepares the arguments of an endpoint: the path, `Query`, the body and the chain of dependencies down to the database.

**Official documentation:** [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/): open and close a resource, `scope`; [SQLAlchemy: Asynchronous I/O](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html): `AsyncSession`; [SQLAlchemy: Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html): `commit`, `rollback`, `flush`.
