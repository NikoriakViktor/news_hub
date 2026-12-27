---
title: "Repository Pattern in Python: SQLAlchemy Example"
description: "The Repository pattern in Python with SQLAlchemy and FastAPI: all SQL in one class, a fake for tests, contract tests, and when you do not need it."
---

# Repository Pattern in Python: SQLAlchemy Example

**In short.** A repository is a class that hides work with the database behind clear methods, for example `repo.latest(10)`. The endpoint knows nothing about SQL, and tests can use a fake instead of a database. For a simple `GET` by id without rules a repository is unnecessary: `session.get(Item, id)` is enough.

## Plain Python first { #plain-python }

A repository is not a library but a way to lay out code. You can see it already with `sqlite3`:

```python title="plain_repo.py"
import sqlite3

conn = sqlite3.connect(":memory:")
conn.execute("CREATE TABLE news (id INTEGER PRIMARY KEY, title TEXT, lang TEXT)")
conn.executemany("INSERT INTO news (title, lang) VALUES (?, ?)", [("Курс гривні", "uk"), ("Погода", "ru"), ("Спорт", "uk")])


# 1. SQL right in the "endpoints": the same filter twice, and each one needs a database
def latest_endpoint(lang: str) -> list[str]:
    return [r[0] for r in conn.execute("SELECT title FROM news WHERE lang = ? ORDER BY id DESC LIMIT 10", (lang,))]


def count_endpoint(lang: str) -> int:
    return conn.execute("SELECT count(*) FROM news WHERE lang = ?", (lang,)).fetchone()[0]


# 2. Repository: all SQL in one class, the endpoint knows only the methods
class NewsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def latest(self, lang: str, n: int = 10) -> list[str]:
        return [r[0] for r in self.conn.execute(
            "SELECT title FROM news WHERE lang = ? ORDER BY id DESC LIMIT ?", (lang, n))]


class FakeNewsRepository:                       # for tests: no database
    def __init__(self, titles: list[str]) -> None:
        self.titles = titles

    def latest(self, lang: str, n: int = 10) -> list[str]:
        return self.titles[:n]


def latest_endpoint_v2(repo: NewsRepository | FakeNewsRepository, lang: str) -> list[str]:
    return repo.latest(lang)


print("1.", latest_endpoint("uk"), count_endpoint("uk"))
print("2. база:", latest_endpoint_v2(NewsRepository(conn), "uk"))
print("   фейк:", latest_endpoint_v2(FakeNewsRepository(["Тестова новина"]), "uk"))
```

In the output, `база` means "database" and `фейк` means "fake"; `Курс гривні` is "Hryvnia exchange rate", `Спорт` is "Sport", `Тестова новина` is "Test news item".

```text
1. ['Спорт', 'Курс гривні'] 2
2. база: ['Спорт', 'Курс гривні']
   фейк: ['Тестова новина']
```

In the first variant the condition `lang = ?` lives in two "endpoints", and each can be checked only with a real database. In the second all the SQL is in one class, and the endpoint knows only the `latest` method. That is why the test could give it a fake without a database, and the endpoint code did not change.

## How the Repository pattern solves it { #solution }

The same two steps, only with SQLAlchemy: the repository gets a session and has methods in the language of the subject area (`latest`, `add_many`, `count`). The endpoint gets it through `Depends`, and a test substitutes a fake through `dependency_overrides`. How not to overdo it, and how to make sure the fake does not lie, comes later on this page.

## The problem { #problem }

SQL right inside endpoints spreads all over the code: a change to a column means a dozen files, the same filter is written three times in different ways, and the test of every endpoint needs a database. A repository gathers data access in one place and gives methods in the language of the subject area: `repo.latest(10)` instead of `select(...).order_by(...).limit(...)`. But it is easy to take the pattern to absurd lengths: an abstract interface with one implementation, a repository that repeats the session's methods word for word, an in-memory fake that behaves differently from the database, and then green tests with a broken production. This page is about when you need a repository, when it is unnecessary and how to test so that the fake does not lie.

The example is [`examples/databases/news_app/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/news_app/repositories.py) (repository, Unit of Work, service, FastAPI) and [`tests/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/databases/tests/test_contract.py). The tests were run on in-memory SQLite and on PostgreSQL 16.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    EP["endpoint<br>HTTP: statuses, models"] --> SVC["service<br>application rules"]
    SVC --> P{"NewsRepository<br>Protocol"}
    P --> SQL["SqlNewsRepository<br>AsyncSession, SQL"]
    P --> MEM["InMemoryNewsRepository<br>dict, tests"]
    SQL --> DB[("PostgreSQL<br>SQLite")]
    CT["contract tests"] -.->|"the same checks"| SQL
    CT -.->|"the same checks"| MEM

    class EP,SVC step
    class P decision
    class SQL,DB success
    class MEM,CT warning
```

| Layer | Knows | Does not know |
|---|---|---|
| endpoint | HTTP: path, status, `response_model`, `HTTPException` | SQL, the session |
| service | application rules: moderation, "all or nothing" | HTTP, SQL |
| repository | tables, queries, conversion of ORM rows | HTTP, application rules |
| database | constraints: `UNIQUE`, `NOT NULL`, `CHECK` | everything else |

**Data rules** (uniqueness of `url`) go in the database schema: no client can get around them. **Application rules** (moderation of titles) go in the service. **SQL** goes in the repository.

## A contract and two implementations { #contract }

```python title="news_app/repositories.py (fragment)"
@dataclass(frozen=True)
class News:
    """What the rest of the program sees: not an ORM row, but a plain object with no session and no lazy relationships."""
    id: int
    url: str
    title: str
    views: int = 0


class DuplicateUrl(Exception):
    """A news item with this url already exists. Both implementations raise exactly this, not IntegrityError."""


class NewsRepository(Protocol):
    async def add(self, url: str, title: str) -> News: ...
    async def get(self, news_id: int) -> News | None: ...
    async def latest(self, limit: int) -> list[News]: ...
    async def add_view(self, news_id: int) -> None: ...


class SqlNewsRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(self, url: str, title: str) -> News:
        row = NewsRow(url=url, title=title)
        try:
            async with self._session.begin_nested():     # SAVEPOINT: a duplicate does not break the whole transaction
                self._session.add(row)
        except IntegrityError as exc:
            raise DuplicateUrl(url) from exc
        return _to_news(row)
```

- **`Protocol`, not `abc.ABC`.** The implementations don't have to inherit from a base class: mypy checks that `SqlNewsRepository` and `InMemoryNewsRepository` have the same methods with the same signatures (structural typing). `ABC` works too; the difference is that `Protocol` does not force a fake in the tests to import a base class from production code.
- **Errors of the subject area, not of the database.** `SqlNewsRepository` translates `IntegrityError` into `DuplicateUrl`; the fake raises the same `DuplicateUrl`. The service and the endpoint import nothing from `sqlalchemy`. The `SAVEPOINT` is needed so that the session does not break after a duplicate ([`PendingRollbackError`](transactions_and_uow.md#broken-session)).
- **Returns `News`, not `NewsRow`.** An ORM object is tied to the session: after the session is closed or after `commit()`, reading attributes can raise `DetachedInstanceError` or `MissingGreenlet`. A frozen `dataclass` can be passed to `response_model`, to a background task, to a cache. The price is the `_to_news` conversion function. For simple CRUD, returning ORM rows is fine too (News Hub does that).
- **No `commit()`.** The repository does not decide when the transaction ends: the Unit of Work or the request dependency does ([SQLAlchemy Transactions: Rollback and Unit of Work](transactions_and_uow.md#uow)).

The endpoint works only with the service, and the service with the contract:

```python title="news_app/api.py (fragment)"
def get_uow() -> UnitOfWork:
    return SqlUnitOfWork(SessionFactory)

UowDep = Annotated[UnitOfWork, Depends(get_uow)]

@app.post("/news", status_code=201)
async def create_news(body: NewsIn, uow: UowDep) -> News:
    try:
        return await publish(uow, body.url, body.title)
    except DuplicateUrl:
        raise HTTPException(409, "news with this url already exists") from None
    except Rejected:
        raise HTTPException(422, "title rejected by moderation") from None
```

## Contract tests: the fake must not lie { #contract-tests }

An in-memory fake makes service tests instant and independent of the database. But it is a **second implementation**, and it can behave differently: not raise `DuplicateUrl`, sort the other way round, not roll back changes. Then the test checks the fake, not the program. The protection is the same tests for both implementations through a parametrized fixture:

```python title="tests/conftest.py (fragment)"
@pytest.fixture(params=["memory", "sql"])
async def repo(request, session_factory) -> AsyncIterator[NewsRepository]:
    if request.param == "memory":
        yield InMemoryNewsRepository()
        return
    async with session_factory() as session:
        yield SqlNewsRepository(session)
```

The test data strings are Ukrainian: `Перша новина` is "First news item", `Та сама адреса` is "The same address", `Друга новина` is "Second news item".

```python title="tests/test_contract.py (fragment)"
async def test_duplicate_url_raises_and_repo_still_works(repo: NewsRepository) -> None:
    await repo.add("https://example.com/1", "Перша новина")
    with pytest.raises(DuplicateUrl):
        await repo.add("https://example.com/1", "Та сама адреса")
    await repo.add("https://example.com/2", "Друга новина")         # the transaction is not broken
    assert [n.url for n in await repo.latest(10)] == ["https://example.com/2", "https://example.com/1"]
```

```text
$ pytest -v
tests/test_contract.py::test_add_then_get[memory] PASSED
tests/test_contract.py::test_add_then_get[sql] PASSED
tests/test_contract.py::test_get_missing_is_none[memory] PASSED
tests/test_contract.py::test_get_missing_is_none[sql] PASSED
tests/test_contract.py::test_duplicate_url_raises_and_repo_still_works[memory] PASSED
tests/test_contract.py::test_duplicate_url_raises_and_repo_still_works[sql] PASSED
tests/test_contract.py::test_latest_is_newest_first_and_limited[memory] PASSED
tests/test_contract.py::test_latest_is_newest_first_and_limited[sql] PASSED
tests/test_contract.py::test_add_view[memory] PASSED
tests/test_contract.py::test_add_view[sql] PASSED
tests/test_services.py::test_publish_saves_news[fake] PASSED
tests/test_services.py::test_publish_saves_news[sql] PASSED
tests/test_services.py::test_rejected_news_rolls_back_everything[fake] PASSED
tests/test_services.py::test_rejected_news_rolls_back_everything[sql] PASSED
tests/test_services.py::test_duplicate_url[fake] PASSED
tests/test_services.py::test_duplicate_url[sql] PASSED
...
19 passed
```

With `TEST_DATABASE_URL=postgresql+asyncpg://…` the same 19 tests passed on PostgreSQL 16.

### What the contract tests found { #found }

The first run gave `2 failed, 17 passed`, both errors only in `[sql]`, while the fake passed:

```text
FAILED tests/test_contract.py::test_add_view[sql] - TypeError: Boolean value ...
FAILED tests/test_services.py::test_rejected_news_rolls_back_everything[sql]
```

1. **`add_view`** was at first `row.views = NewsRow.views + 1`, a SQL expression in an attribute. Until `flush`, `row.views` holds an expression, not a number, and `_to_news` with `row.views or 0` gave `TypeError: Boolean value of this clause is not defined`. The fix is `update(NewsRow).where(...).values(views=NewsRow.views + 1)` ([why](sqlalchemy_async.md#expression-attribute)).
2. **Rollback on SQLite.** A news item rejected by moderation stayed in the database: `begin_nested()` without an outer transaction on the `sqlite3` driver does a `COMMIT` on `RELEASE`. On PostgreSQL the test passed even without the fix. The analysis and the recipe: [SAVEPOINT on SQLite](transactions_and_uow.md#savepoint).

A test with only the fake would have found neither of them. A test with only the database would have found both, but would not have told you that the fake used in service tests is correct.

### Three levels of tests { #test-levels }

| What we test | With what | What it catches |
|---|---|---|
| the repository | a **real database** (in-memory SQLite, in CI PostgreSQL), contract tests together with the fake | SQL, constraints, differences between databases, a fake that drifted apart |
| the service | a `FakeUnitOfWork` with fake repositories | application rules, "all or nothing", a forgotten `commit()` |
| the endpoint | `TestClient` + `app.dependency_overrides[get_uow] = lambda: fake` | statuses (`201`, `409`, `422`), response models |

```python title="tests/test_api.py (fragment)"
@pytest.fixture
def client() -> Iterator[TestClient]:
    fake = FakeUnitOfWork()
    app.dependency_overrides[get_uow] = lambda: fake
    yield TestClient(app)                 # without `with`: the lifespan (create_all in the real database) does not run
    app.dependency_overrides.clear()


def test_duplicate_is_409(client: TestClient) -> None:
    body = {"url": "https://example.com/1", "title": "Гривня зміцнилася"}
    assert client.post("/news", json=body).status_code == 201
    assert client.post("/news", json=body).status_code == 409
```

A fake for endpoint tests will work only if it has passed the same contract tests as the SQL implementation.

## When you need a repository, and when it is unnecessary { #when }

| Sign | A repository | Without it |
|---|---|---|
| the same query in several endpoints, tasks, a bot | ✓ one place | copies that drift apart |
| complex queries (`ON CONFLICT`, `GROUP BY`, dialects) | ✓ hide behind a method | SQL in every endpoint |
| a service with rules that is tested without a database | ✓ + a fake and contract tests | — |
| `GET /items/{id}`, `POST /items` without rules | a wrapper method over `session.get` adds nothing | `session.get(Item, id)` in the endpoint is honest and clear |
| "someday we will move to MongoDB" | not a reason: a different data model means different methods | — |
| a `BaseRepository` with `get/add/update/delete/list` for all tables | gives CRUD, but not the language of the subject area | — |

- **`AsyncSession` already is a repository and a Unit of Work** for ORM objects: `get`, `add`, `delete`, identity map, `commit`. A wrapper that only renames these methods is an extra layer.
- **The value of a repository is in the methods the session does not have**: `latest`, `add_many` with `ON CONFLICT`, `find_unanalyzed`, `stats`. They say **what** is needed and hide **how**.
- **An abstract interface is needed when there is a second implementation.** For tests that is often a fake; but if the repository tests run on in-memory SQLite in milliseconds anyway, you may not need a fake at all (that is the case in News Hub).

## In News Hub { #news-hub }

!!! tip "Interactive diagram"
    [A database session per request: SELECT, INSERT, COMMIT / ROLLBACK, migration](../interactive/db_session_flow.html){ target=_blank }

`BaseRepository[ModelT]` gives the common `get`, `add`, `delete`, `count`; `NewsRepository`, `SourceRepository`, `SubscriptionRepository` add methods of the subject area ([`steps/12_ci_cd/news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/repository.py)). How it appeared in place of the `NewsStore` from step 2 and changed the endpoints by three words is in [FastAPI Repository Pattern Example with SQLAlchemy Upsert](../tutorials/03_sqlalchemy_alembic/repository.md).

| From this page | In News Hub |
|---|---|
| the contract | implicit: the same method names in `NewsStore` (step 2) and `NewsRepository` (step 3); there is no `Protocol` |
| what it returns | ORM rows (`NewsRow`); `NewsOut` with `from_attributes` turns them into JSON |
| errors | `IntegrityError` reaches the endpoint, which returns `409` (the comment on `create` says that if such a url already exists, an IntegrityError is raised, and the endpoint catches it and answers 409) |
| `commit()` | never in the repository: `get_db`, a background task or the bot's middleware |
| tests | a **real database**: `tests/integration/conftest.py`, in-memory SQLite or PostgreSQL from `TEST_DATABASE_URL` (in CI), tables from `Base.metadata.create_all`; there are no repository fakes, the fakes are for the LLM, Redis and news sites ([step 5](../tutorials/05_api_testing/fake_server.md)) |
| the endpoint gets | `RepoDep` → `get_repo(session)` → `SessionDep` → `get_db` |

This is a deliberate choice for a project of this size: the application rules are simple, and a test on in-memory SQLite costs milliseconds. A fake repository with contract tests would be justified when services with complex rules appear, which have to be checked with hundreds of cases.

## Common mistakes { #mistakes }

| Mistake | Result | The right way |
|---|---|---|
| `commit()` in a repository method | an operation of two methods becomes two transactions | `commit()` at the boundary of the operation (UoW, dependency) |
| the repository returns an ORM object that is read after the session is closed | `DetachedInstanceError`, `MissingGreenlet` | a DTO (`dataclass`, Pydantic), or read inside the session |
| a fake without the same tests as the SQL implementation | tests are green, production is not | a parametrized fixture `["memory", "sql"]` |
| the fake does not raise the uniqueness error | the service "saves" duplicates in tests | `DuplicateUrl` in both implementations |
| `IntegrityError` from `sqlalchemy` in the service or the endpoint | the layers depend on the ORM | the repository translates it into an exception of the subject area |
| the repository creates its own session | two repositories mean two transactions | the UoW / dependency gives the session |
| `BaseRepository.update(**kwargs)` with fields from the request body | mass assignment: the client changes `is_admin` | explicit fields from the request model ([`ConfigDict`](../02_typing_and_pydantic/config_dict.md#mass-assignment)) |
| "a repository for everything", including `session.get` | a layer without value | wrap only queries with a meaning |
| application logic in the repository (moderation, permissions) | SQL and rules are mixed; the rules can't be checked without a database | the rules go in the service |

## Debugging { #debugging }

- **A test fails only in `[sql]`**: look for a difference between the database and Python: order without `ORDER BY`, `NULL`, constraints, transactions. Only in `[memory]`: the fake is incomplete.
- **`pytest -k sql`** / **`-k memory`**: run one implementation; `TEST_DATABASE_URL=postgresql+asyncpg://… pytest`: the same tests on PostgreSQL.
- **The repository's SQL**: `echo=True` in the fixture's engine, or `print(stmt.compile(dialect=postgresql.dialect()))` in the method ([step 3](../tutorials/03_sqlalchemy_alembic/repository.md#sql)).
- **mypy `--strict`** checks that an implementation matches the `Protocol`. A class without the needed methods:

    ```text
    _proto_check.py:5: error: Argument 1 to "use" has incompatible type "Broken"; expected "NewsRepository"  [arg-type]
    ```

    And a trap that mypy found in the example itself: at first `UnitOfWork` declared the attributes `news: NewsRepository`, and `SqlUnitOfWork` assigned `self.news = SqlNewsRepository(...)`:

    ```text
    news_app/api.py:36: error: Incompatible return value type (got "SqlUnitOfWork", expected "UnitOfWork")  [return-value]
    news_app/api.py:36: note: Following member(s) of "SqlUnitOfWork" have conflicts:
    news_app/api.py:36: note:     audit: expected "AuditLog", got "SqlAuditLog"
    news_app/api.py:36: note:     news: expected "NewsRepository", got "SqlNewsRepository"
    ```

    A mutable protocol attribute is invariant: you could write any `NewsRepository` into it, but in `SqlUnitOfWork` only a `SqlNewsRepository`. The fix is a read-only protocol member: `@property def news(self) -> NewsRepository: ...`. After it, `mypy --strict news_app models.py` gives `Success: no issues found in 7 source files`.

## Security { #security }

- **SQL only in the repository means fewer places for injection.** You check query parametrization and allow lists for sorting (`?sort=`) in one file, not in every endpoint ([SQL Queries for an API: Security](sql_for_api.md#security)).
- **Methods with explicit parameters, not `**kwargs`.** `repo.update(news_id, **body)` passes any field from the request into the table. `repo.set_category(news_id, category)` passes only what is allowed.
- **A DTO as a filter.** A `News` without `password_hash` or internal fields cannot get into a response by accident.
- **The owner filter belongs in the repository.** A method `get_for_user(news_id, user_id)` with `WHERE owner_id = :user_id` is more reliable than a check `item.owner_id == user.id` in every endpoint (OWASP API1:2023, "Broken Object Level Authorization").

## Questions { #questions }

1. What does each layer know and not know: endpoint, service, repository, database?
2. Why does `SqlNewsRepository.add` translate `IntegrityError` into `DuplicateUrl`, and why is there a `SAVEPOINT`?
3. Why should a repository return a `dataclass` and not a `NewsRow`? When is an ORM row fine too?
4. What are contract tests, and why is a fake repository dangerous without them?
5. Which two errors did the contract tests of the example find, and why would tests with only the fake not have found them?
6. When is a repository unnecessary?
7. How is the repository tested in News Hub, and why is there no fake?

??? success "Answers"

    1. The endpoint: HTTP (statuses, models); the service: application rules; the repository: SQL and tables; the database: data constraints. No layer knows the details of its neighbour, apart from the contract.
    2. So that the service and the endpoint don't depend on SQLAlchemy, and the fake raises the same exception. `SAVEPOINT` rolls back only the failed insert, and the session stays usable; otherwise the next query would give `PendingRollbackError`.
    3. An ORM object is tied to the session; after it is closed, reading attributes fails. A `dataclass` can be passed anywhere. Returning an ORM row is fine when it does not leave the request's session, as in News Hub, where `response_model` builds the JSON before the session is closed.
    4. The same tests, parametrized with both implementations. Without them the fake can behave differently (not raise the duplicate error, not roll back), and the service tests check the fake, not the program.
    5. `row.views = NewsRow.views + 1` (an expression instead of a number until `flush`) and a `SAVEPOINT` on SQLite that does a `COMMIT`. Both are in the behaviour of SQLAlchemy and the driver, which the fake does not have.
    6. When it only renames session methods (`get`, `add`) for simple CRUD without rules and without repeated queries.
    7. On a real database: in-memory SQLite locally, PostgreSQL in CI (`TEST_DATABASE_URL`). The rules are simple and a test on SQLite is fast, so a second implementation would not pay off.

## What's next { #next }

[SQLAlchemy Connection Pool: pool_size and max_overflow](connection_pool.md): where the session gets a connection from, what happens when there are not enough of them, and how many connections N workers open.

**Deeper.** In the book "Architecture and Patterns in Python": [Repository](https://nikoriak.dev/python-architecture-patterns/en/architecture/repository/), [Unit of Work](https://nikoriak.dev/python-architecture-patterns/en/architecture/unit_of_work/) and [the service layer](https://nikoriak.dev/python-architecture-patterns/en/architecture/service_layer/), without ties to FastAPI.

**Sources:** Martin Fowler: [Repository](https://martinfowler.com/eaaCatalog/repository.html), [Unit of Work](https://martinfowler.com/eaaCatalog/unitOfWork.html); Python: [typing.Protocol](https://docs.python.org/3/library/typing.html#typing.Protocol); FastAPI: [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/); SQLAlchemy: [Session Basics](https://docs.sqlalchemy.org/en/20/orm/session_basics.html); [OWASP API Security Top 10 2023 — API1 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/).
