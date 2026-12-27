---
title: "pytest Database Testing: SQLite, PostgreSQL and Rollback"
description: "How to test code that uses a database in pytest: a transaction rolled back after each test, SAVEPOINT, SQLite vs PostgreSQL, and parallel tests."
---

# pytest Database Testing: SQLite, PostgreSQL and Rollback

**In short.** Open a transaction before a test and roll it back after: this way every test sees a clean database. Test on the same database as on the server, because SQLite silently lets through errors that PostgreSQL rejects. For parallel runs give every process its own database.

> **What you will take away from this chapter.** First you will isolate database checks by hand, in plain `sqlite3`: a shared table, a `ROLLBACK` after each check, code that calls `COMMIT` on its own, and `SAVEPOINT`, which saves the day. You will also see what SQLite silently lets through. Then the same ideas become a pytest fixture with SQLAlchemy: a transaction per test that is rolled back even when the application commits. You will compare SQLite and PostgreSQL on the same queries, run the same test suite on both databases, and split a database between parallel `pytest -n` processes.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py), [`tests/test_db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_db.py), [`newsapp/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/storage.py), [`demos/plain_db_isolation.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_db_isolation.py), [`demos/sqlite_vs_postgres.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/sqlite_vs_postgres.py). The output comes from PostgreSQL 16 in Docker (`postgres:16-alpine`; the command is in the [example's README](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/README.md)); timings and object addresses depend on the machine. The program output is in Ukrainian, so the text around it explains what you see.
>
> **How to read.** The chapter has "Think" questions. Answer each one yourself first, even by guessing, and only then open the hint.

## Story: "it worked on SQLite" { #story }

Dmytro runs the tests of the news repository on SQLite in memory: no server is needed, and everything passes in a second. Twice in a month this let him down.

The first time, the test "duplicate title → error" started to fail when it ran after the test "create a news item". On its own it was green. It turned out that the news item from the previous test stayed in the database, and the second test saw an "extra" row.

The second time all tests were green, yet in production on PostgreSQL the parser of a new source crashed: "value too long for type character varying(20)". The source name was 23 characters long. SQLite in the tests had happily saved it.

??? question "Think: these are two different problems. Name each one in one sentence."
    1. **Isolation.** The tests share one database, and the data of one test is visible to the next: the result depends on the order.
    2. **Fidelity.** The test database is not the same DBMS as in production: SQLite lets through what PostgreSQL rejects, so a green test says nothing about production.

    There is also a third one that Dmytro has not met yet: when the tests run in parallel (`pytest -n 2`), two processes will start creating the same tables in one database.

## First, plain Python { #plain-python }

Let us study isolation on the simplest database there is: the `sqlite3` module from the standard library, without SQLAlchemy or pytest. A news table with a unique `slug`, and a "check" that inserts one news item:

```python title="demos/plain_db_isolation.py (fragment)"
db = sqlite3.connect(":memory:", isolation_level=None)   # we manage transactions ourselves: BEGIN / COMMIT / ROLLBACK
db.execute("CREATE TABLE articles (slug TEXT UNIQUE, source VARCHAR(5))")


def count() -> int:
    return db.execute("SELECT count(*) FROM articles").fetchone()[0]


def check_add(name: str) -> None:
    """A "test": the table is empty at the start, after the insert it has one row."""
    print(f"   {name}: на старті рядків {count()}", end="")
    try:
        db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
        print(", вставили, рядків", count())
    except sqlite3.IntegrityError as error:
        print(f", IntegrityError: {error}")


print("1. дві перевірки на спільній базі")
check_add("перша")
check_add("друга")
```

`isolation_level=None` turns off the "smart" behavior of the `sqlite3` module, which decides by itself when to start a transaction. Now we write `BEGIN`, `COMMIT` and `ROLLBACK` explicitly, so you can see every step.

??? question "Think: what will the second check see?"
    ```text
    $ python demos/plain_db_isolation.py
    1. дві перевірки на спільній базі
       перша: на старті рядків 0, вставили, рядків 1
       друга: на старті рядків 1, IntegrityError: UNIQUE constraint failed: articles.slug
    ```

    The output says: two checks on a shared database; the first one starts with 0 rows and inserts one; the second one starts with 1 row and fails. The second check sees the row of the first and fails on `UNIQUE`. This is the first problem from the story: the data of one test is visible to the next.

The most obvious solution is to roll back everything a check did, after each check. A transaction is a "draft": everything between `BEGIN` and `ROLLBACK` disappears as if it never happened.

```python title="demos/plain_db_isolation.py (fragment)"
print("2. кожна — у своїй транзакції з ROLLBACK")
for name in ("перша", "друга"):
    db.execute("BEGIN")
    check_add(name)
    db.execute("ROLLBACK")
```

```text
2. кожна — у своїй транзакції з ROLLBACK
   перша: на старті рядків 0, вставили, рядків 1
   друга: на старті рядків 0, вставили, рядків 1
```

Both checks now start with an empty table. A rollback is fast: the tables are not recreated, and rows are not deleted one by one.

??? question "Think: what if the code we test calls `COMMIT` itself, like the `get_db` dependency after a successful request? What will our `ROLLBACK` undo then?"
    Nothing. `COMMIT` closed the transaction, nobody opened a new one, and there is nothing to roll back:

    ```python title="demos/plain_db_isolation.py (fragment)"
    def code_that_commits() -> None:
        """Application code, like get_db: an insert and COMMIT."""
        db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
        db.execute("COMMIT")
    ```

    ```text
    3. код усередині сам робить COMMIT
       ROLLBACK після тесту: cannot rollback - no transaction is active
       рядків після «відкату»: 1
    ```

    The row stayed in the database (1 row after the "rollback"). The code we are testing turned our "draft" into a "final copy".

A **savepoint** rescues us: `SAVEPOINT` is a "nested draft" inside a transaction. `RELEASE SAVEPOINT` closes only that draft, while the outer transaction stays open. You can roll it back together with everything that was "committed" inside:

```python title="demos/plain_db_isolation.py (fragment)"
print("4. SAVEPOINT: COMMIT коду закриває лише точку збереження")
db.execute("BEGIN")                            # the outer transaction: the "fixture" will roll it back
db.execute("SAVEPOINT test")                   # the application code works inside the savepoint
db.execute("INSERT INTO articles VALUES ('уряд-ухвалив-бюджет', 'rbc.ua')")
db.execute("RELEASE SAVEPOINT test")           # this is what the code's "COMMIT" does
print(f"   після RELEASE рядків: {count()}")
db.execute("ROLLBACK")
print(f"   після ROLLBACK зовнішньої: {count()}")
```

```text
4. SAVEPOINT: COMMIT коду закриває лише точку збереження
   після RELEASE рядків: 1
   після ROLLBACK зовнішньої: 0
```

For the code, everything looks like a real `COMMIT`: after it the row is visible (1 row after `RELEASE`). For the "fixture" the outer transaction is still open, and after the test nothing is left of the row (0 rows after the outer `ROLLBACK`). This is the whole idea of a **transaction per test**. Further on we will see it in a SQLAlchemy fixture.

??? question "Think: the `source` column is declared as `VARCHAR(5)`. What will SQLite do with the string `'rbc.ua.com'` (10 characters)? And what will `lower('УРЯД')` return?"
    ```text
    5. що SQLite пропускає
       VARCHAR(5) ← rbc.ua.com
       lower('УРЯД') = УРЯД
    ```

    It saves all 10 characters: SQLite does not check the length of `VARCHAR(n)`. And `lower()` did not change the Cyrillic text (`УРЯД` means "government"): the built-in SQLite function knows only Latin letters. This is the second problem from the story: SQLite is a different DBMS, and it does not see some of the errors.

## The problem { #problem }

The repository and the endpoints write to the database, and you cannot check them without one: a session mock only checks that the code called `session.add`, not that `UNIQUE` worked, that the search found Cyrillic text, or that `ROLLBACK` left the already saved data alone. But a real database in tests raises three new questions:

- **which database?** SQLite in memory needs no server and is created in milliseconds, but it is a different DBMS from the PostgreSQL in production;
- **how to isolate tests?** A news item written by one test must not be visible to the next, or the result depends on the order;
- **how not to get in each other's way in parallel?** Two pytest processes on one database create the same tables and the same rows.

## How pytest and SQLAlchemy solve it { #solution }

Everything we did by hand moves into fixtures and settings:

| Manual step in the script | What the example does |
|---|---|
| `CREATE TABLE` once | the `engine` fixture with scope `session`: `create_all` once per run |
| `BEGIN` before a check, `ROLLBACK` after | the `db` fixture: `connection.begin()` before `yield`, `transaction.rollback()` after |
| `SAVEPOINT` to survive the code's `COMMIT` | `Session(..., join_transaction_mode="create_savepoint")` |
| `isolation_level=None` for `sqlite3` | a `connect` event in [`newsapp/storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/storage.py) |
| `lower()` for Cyrillic | the same event replaces `lower()` in SQLite |
| PostgreSQL is another database | the `TEST_DATABASE_URL` variable: the same tests on a real PostgreSQL |
| parallel processes | a separate PostgreSQL schema for every `pytest-xdist` worker |

## How it works inside { #mental-model }

The fastest way to isolate is a **transaction per test**: tables are created once per run, each test works inside an outer transaction, and after the test it is rolled back. The code under test may call `commit`: it closes only the savepoint (`SAVEPOINT`), not the outer transaction. This is point 4 of the script, only now the fixtures do the steps:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. engine, scope session"]
        direction LR
        A1["create_all<br>once per run"]
    end
    subgraph S2 ["2. the db fixture: test start"]
        direction LR
        B1["connect()"] --> B2["BEGIN<br>outer transaction"] --> B3["Session(create_savepoint)<br>SAVEPOINT"]
    end
    subgraph S3 ["3. the test"]
        direction LR
        C1["INSERT уряд-ухвалив-бюджет"] --> C2["session.commit()<br>RELEASE SAVEPOINT"] --> C3["count = 1"]
    end
    subgraph S4 ["4. the db fixture: test end"]
        direction LR
        D1["ROLLBACK<br>of the outer transaction"] --> D2["the table is empty"]
    end
    subgraph S5 ["5. the next test"]
        direction LR
        E1["count = 0<br>at the start"]
    end
    S1 --> S2 --> S3 --> S4 --> S5

    class A1,B1,B2,C1,C3 step
    class B3,C2 warning
    class D1 decision
    class D2,E1 success
```

A transaction per test is not the only way to isolate. A comparison:

| Isolation strategy | Speed | What the test sees | When |
|---|---|---|---|
| a new database per test (SQLite in memory, a new engine) | fast only for SQLite | everything is real, including `COMMIT` | SQLite; code that opens connections itself |
| `create_all` / `drop_all` per test | slow on PostgreSQL | everything is real | few tests |
| `TRUNCATE` after the test | medium | everything is real | code with several connections (background tasks) |
| a transaction per test + `ROLLBACK` | the fastest | only what goes through **this** connection | most repository and API tests |

## SQLite in memory versus PostgreSQL { #sqlite-vs-postgres }

The script `demos/sqlite_vs_postgres.py` runs the same queries on two databases, both with default settings: insert a string that is too long, a string into a numeric column, a row that references a "parent" that does not exist, and compare `LIKE` and `lower()`.

??? question "Think: SQLite let all of this through (`rbc.ua.com` into `VARCHAR(5)`, `abc` into `INTEGER`, the orphan row). Which of these will PostgreSQL reject?"
    All of them:

    ```text
    $ python demos/sqlite_vs_postgres.py postgresql+psycopg://test:test@localhost:5432/test
    --- sqlite
       VARCHAR(5) ← 'rbc.ua.com'        rbc.ua.com
       INTEGER ← 'abc'                  abc
       REFERENCES без батька            вставлено
       'FastAPI' LIKE 'fastapi'         1
       lower('УРЯД') без налаштувань    УРЯД
    --- postgresql
       VARCHAR(5) ← 'rbc.ua.com'        DataError: value too long for type character varying(5)
       INTEGER ← 'abc'                  DataError: invalid input syntax for type integer: "abc"
       REFERENCES без батька            IntegrityError: insert or update on table "c" violates foreign key constraint "c_p_id_fkey"
       'FastAPI' LIKE 'fastapi'         False
       lower('УРЯД') без налаштувань    уряд
    ```

    In this output, "без батька" means "without a parent", "вставлено" means "inserted", and "без налаштувань" means "with no settings". PostgreSQL rejected with an error the three inserts that SQLite had silently saved. `LIKE` and `lower()` behave the other way round: SQLite ignores the case of Latin letters in `LIKE` but does not know Cyrillic in `lower()`; PostgreSQL is case-sensitive in `LIKE`, but its `lower()` is Unicode.

| What | SQLite | PostgreSQL | What it means for tests |
|---|---|---|---|
| `VARCHAR(n)` length | not checked | `DataError` | a string that was too long "was saved" in the test and failed in production |
| column types | "affinity": a string goes into `INTEGER` | strict | a type error is visible only on PostgreSQL |
| foreign keys | off until `PRAGMA foreign_keys=ON` | always | orphan rows go unnoticed in tests |
| `LIKE` | case-insensitive, but only for Latin letters | case-sensitive; `ILIKE` is not | search behaves differently |
| `lower()`, `upper()` | ASCII only | Unicode | case-insensitive search does not work with Cyrillic |
| concurrent writes | one write transaction for the whole database | row locks | races and `deadlock` are invisible on SQLite |
| specific types | no `JSONB`, arrays (`ARRAY`), full-text search | available | code that uses them will not run on SQLite |

SQLite remains a good database for **most** tests: seconds instead of minutes, no server, no CI setup. But it does not check the SQL of a particular DBMS. So a sensible split is: the usual run uses SQLite; the same test suite runs on a real PostgreSQL at least once for every change (in CI), selected by an environment variable:

```python title="tests/conftest.py (fragment)"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite://")
```

```text
$ pytest -q
68 passed, 1 skipped, 1 deselected in 1.81s
$ TEST_DATABASE_URL=postgresql+psycopg://test:test@localhost:5432/test pytest -q
69 passed, 1 deselected in 1.85s
```

A test that makes sense only on PostgreSQL is marked with a marker and skipped on SQLite with a reason ([pytest Basics, markers](pytest_basics.md#markers)):

```python title="tests/test_db.py (fragment)"
@pytest.mark.postgres
def test_too_long_source_is_rejected_by_database(db: Session, make_article: Callable[..., Article]) -> None:
    """VARCHAR(20): PostgreSQL rejects 21 characters. SQLite silently saves them, so this test is for PostgreSQL only."""
    with pytest.raises(DataError, match="too long"):
        make_article(source="x" * 21)
```

```text
$ pytest -q -rs tests/test_db.py
......s                                                                  [100%]
SKIPPED [1] tests/test_db.py:53: потрібен PostgreSQL: задай TEST_DATABASE_URL
6 passed, 1 skipped in 0.29s
```

The skip reason says "PostgreSQL is needed: set TEST_DATABASE_URL". The API checks the length anyway (Pydantic, `max_length=20` → `422`). The database test proves something else: even if a string gets in around the API (from a parser, as in the story), the database will not save it.

### Bringing SQLite closer to production { #sqlite-tuning }

Some of the differences can be removed with connection settings, using the SQLAlchemy `connect` event. These are the same two steps as in the plain script: `isolation_level = None` and your own `lower()`:

```python title="newsapp/storage.py (fragment)"
def _sqlite_connect(dbapi_connection: Any, _record: Any) -> None:
    # 1. sqlite3 opens and closes transactions on its own and breaks SAVEPOINT: turn it off, SQLAlchemy sends BEGIN
    #    (the recipe from the SQLAlchemy docs, "Serializable isolation / Savepoints / Transactional DDL")
    dbapi_connection.isolation_level = None
    # 2. the built-in lower() in SQLite knows only Latin letters: lower('УРЯД') == 'УРЯД'
    dbapi_connection.create_function("lower", 1, lambda s: s.lower() if isinstance(s, str) else s,
                                     deterministic=True)
```

```python title="newsapp/storage.py (fragment)"
engine = create_engine(url, **options)
event.listen(engine, "connect", _sqlite_connect)
event.listen(engine, "begin", lambda conn: conn.exec_driver_sql("BEGIN"))
```

The `connect` event fires for every new database connection, and `begin` fires at the start of every SQLAlchemy transaction. Foreign keys are turned on the same way: `dbapi_connection.execute("PRAGMA foreign_keys=ON")`. The first step is not cosmetic: without it, a transaction per test does not work ([below](#pysqlite-savepoint)).

`ArticleRepo.search` uses `icontains`, which SQLAlchemy turns into `lower(title) LIKE lower(:q)`. The Cyrillic search test passes on both databases only thanks to the replaced `lower()`:

```python title="tests/test_db.py (fragment)"
def test_search_is_case_insensitive_for_cyrillic(db: Session, make_article: Callable[..., Article]) -> None:
    make_article(title="Уряд ухвалив бюджет")
    assert [a.title for a in ArticleRepo(db).search("УРЯД")] == ["Уряд ухвалив бюджет"]
```

## A transaction per test { #transaction-per-test }

Now the fixtures that do steps 2 and 4 of the script:

```python title="tests/conftest.py (fragment)"
@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """One database for the whole run: tables are created once, data is rolled back after each test."""
    engine = make_engine(TEST_DATABASE_URL)
    ...
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    ...


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    """A transaction per test: everything the test and the application wrote (even with COMMIT) is rolled back."""
    with engine.connect() as connection:
        transaction = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
        yield session
        session.close()
        transaction.rollback()
```

- `connection.begin()` is the outer transaction that the fixture controls. In the script it was `BEGIN`.
- `Session(bind=connection, join_transaction_mode="create_savepoint")`: the session joins the already open transaction and uses `SAVEPOINT` for its own `commit`/`rollback`. In the script it was `SAVEPOINT test` and `RELEASE`.
- `expire_on_commit=False`: after `commit`, objects are not reloaded from the database, just like in the application's `sessionmaker`.
- `transaction.rollback()` after `yield` is our final `ROLLBACK`. It runs even when the test fails ([Fixtures, `yield`](fixtures.md#yield)).
- The `client` fixture passes the same `db` into the application through `dependency_overrides[get_db]` ([Testing FastAPI](testing_fastapi.md#overrides)): the API writes into the same transaction, and nothing of it is left after the test either.

??? question "Think: without `join_transaction_mode="create_savepoint"`, an endpoint calls `db.rollback()` after an `IntegrityError`. What disappears?"
    The whole outer transaction, together with the data the test prepared at the start. Without this mode the session considers the outer transaction its own, and its `rollback()` undoes everything. The scenario "the first news item exists, a duplicate → `409`, the first item is still there" would become impossible: after the `409` the first one would be gone too. With `create_savepoint`, `rollback()` undoes only the savepoint, that is, only the failed insert.

```python title="tests/test_db.py (fragment)"
@pytest.mark.parametrize("run", [1, 2])
def test_commit_in_test_is_still_rolled_back(db: Session, run: int) -> None:
    """Both runs see an empty table: COMMIT closed only the SAVEPOINT, the fixture rolls back the outer transaction."""
    assert count(db) == 0
    ArticleRepo(db).add("Уряд ухвалив бюджет", "rbc.ua")
    db.commit()
    assert count(db) == 1


def test_rollback_after_error_keeps_committed_data(db: Session, make_article: Callable[..., Article]) -> None:
    """Like the POST /articles endpoint: the first item is committed, a duplicate → IntegrityError → rollback."""
    make_article(title="Уряд ухвалив бюджет")
    db.commit()
    with pytest.raises(IntegrityError):
        make_article(title="Уряд ухвалив бюджет")
    db.rollback()
    assert count(db) == 1
```

The first test runs twice: the second run proves that the `COMMIT` of the first did not outlive its test. The second test is the `POST /articles` endpoint scenario (`201`, `409`, the first item still there) at the repository level.

### The SQLite trap: `SAVEPOINT` without the recipe { #pysqlite-savepoint }

??? question "Think: remove the `_sqlite_connect` recipe (and `isolation_level = None`) from `make_engine`. What will happen to the test `test_commit_in_test_is_still_rolled_back[2]`?"
    It will see the row of the first run. By default the `sqlite3` module decides by itself when to start and finish transactions, and nested `SAVEPOINT`s break on this: `COMMIT` in the test commits the outer transaction, as in point 3 of the plain script.

The same fixture and tests without the `_sqlite_connect` recipe:

```text
$ pytest -q tests/test_db.py
E       assert 1 == 0
E        +  where 1 = count(<sqlalchemy.orm.session.Session object at 0x708195dd9a90>)
E       sqlalchemy.exc.IntegrityError: (sqlite3.IntegrityError) UNIQUE constraint failed: articles.slug
E       [parameters: ('уряд-ухвалив-бюджет', 'Уряд ухвалив бюджет', 'rbc.ua')]
FAILED tests/test_db.py::test_commit_in_test_is_still_rolled_back[2] - assert...
FAILED tests/test_db.py::test_duplicate_slug_violates_unique - sqlalchemy.exc...
FAILED tests/test_db.py::test_rollback_after_error_keeps_committed_data - sql...
FAILED tests/test_db.py::test_search_is_case_insensitive_for_cyrillic - sqlal...
4 failed, 2 passed, 1 skipped in 0.46s
```

The first run `[1]` is green, the second sees the row of the first: the "rollback" undid nothing, and from then on every test runs into other tests' news. In the full suite 7 tests fail this way, among them `test_duplicate_is_409_and_first_survives` from the API: the application writes into the same "impossible to roll back" transaction. A separate script shows the same without pytest:

```text
$ python demos/sqlite_vs_postgres.py
...
--- транзакція на тест у SQLite
   create_engine за замовчуванням   рядків після відкату: 1
   make_engine (рецепт SAVEPOINT)   рядків після відкату: 0
```

It shows a transaction per test in SQLite: with the default `create_engine` 1 row is left after the rollback, and with `make_engine` (the `SAVEPOINT` recipe) 0 rows. PostgreSQL does not need the recipe: the psycopg driver manages transactions the way SQLAlchemy expects.

### The limits of a transaction per test { #limits }

A rollback removes only what went through **this** connection. Outside of it:

- **code that opens its own sessions**: a background task with the application's `sessionmaker`, a second thread, a Celery worker. Its writes are either invisible to the test (another transaction) or outlive the test. Pass such code a test session factory through a dependency, or use a separate database or `TRUNCATE` for these tests.
- **the semantics of `COMMIT`**: that the data was really saved and is visible from another connection. A test without an override of `get_db` checks this ([Testing FastAPI](testing_fastapi.md#real-dependencies)).
- **DDL** in a DBMS without transactional DDL (MySQL): `CREATE TABLE` in a test commits everything. PostgreSQL and SQLite roll back DDL.
- **an async engine** works the same way (`AsyncSession(bind=connection, join_transaction_mode="create_savepoint")`), but the engine, the connection and the test must live in one event loop, and the scope of async fixtures has to take this into account.

## The schema: `create_all` versus migrations { #migrations }

The tests build tables from the models (`Base.metadata.create_all`), while production uses Alembic migrations.

??? question "Think: a developer added a required field `author` to the model and forgot to write a migration. Are the tests green?"
    Yes: the tests build the schema from the models with `create_all`, and the field is there. But `alembic upgrade head` in production will create the table without it, and the very first write will fail.

If the model and the migrations diverge, the tests do not see it. So the migrations are checked separately: `alembic upgrade head` on an empty database and `alembic check`, that is, "is there any difference between the models and the migrations" ([step 12, "`alembic check`"](../tutorials/12_ci_cd/what_to_check.md#alembic-check)).

## Factories and database constraints { #factories }

The `make_article` factory prepares test data ([Fixtures, factories](fixtures.md#factories)): a test shows only the fields that matter for the check. A separate class of tests covers **the constraints of the database itself**, because mocks do not see them and SQLite does not always see them:

```python title="tests/test_db.py (fragment)"
def test_duplicate_slug_violates_unique(db: Session, make_article: Callable[..., Article]) -> None:
    make_article(title="Уряд ухвалив бюджет")
    with pytest.raises(IntegrityError):
        make_article(title="Уряд ухвалив бюджет!")        # the slug is the same: уряд-ухвалив-бюджет


def test_search_treats_percent_literally(db: Session, make_article: Callable[..., Article]) -> None:
    make_article(title="Інфляція 5% за рік")
    make_article(title="Інфляція сповільнилась")
    assert [a.title for a in ArticleRepo(db).search("5%")] == ["Інфляція 5% за рік"]
    assert ArticleRepo(db).search("%") == [ArticleRepo(db).get("інфляція-5-за-рік")]
```

??? question "Think: in SQL, `%` in a `LIKE` pattern means "anything". What would a search for `%` return without `autoescape=True`?"
    All news items: the pattern `%%%` matches any title. A user searching for "5%" would get titles with no percent sign at all. The second test checks `autoescape=True`: a `%` from a user is an ordinary character, not "anything".

## Parallel tests: `pytest-xdist` { #parallel }

```text
$ pytest -q -n 2
68 passed, 1 skipped in 2.69s
```

`-n 2` starts two worker processes (`gw0`, `gw1`) and hands tests out to them. Each process has its own interpreter: its own `app`, its own `app.dependency_overrides`, its own SQLite in memory, so nothing needs to change for SQLite. (The xdist summary does not count `deselected`: the `slow` test did not run here either.)

??? question "Think: what if both workers use the same PostgreSQL? The `engine` fixture of each runs `create_all` at the start and `drop_all` at the end."
    They will get in each other's way: both create the same tables in one schema, and the one that finishes first drops the tables from under the other. Here is the same run with a shared schema:

    ```text
    $ TEST_DATABASE_URL=postgresql+psycopg://… pytest -q -n 2      # schema = "test_shared"
    E           psycopg.errors.UniqueViolation: duplicate key value violates unique constraint "pg_namespace_nspname_index"
    E           DETAIL:  Key (nspname)=(test_shared) already exists.
    E           [SQL: CREATE SCHEMA "test_shared"]
    61 passed, 8 errors in 1.67s
    ```

The result differs from run to run: in other runs the collision was not on `CREATE SCHEMA` but on `CREATE TABLE test_shared.articles` (`Key (typname, typnamespace)=(articles, …) already exists`). The errors happen during setup (`ERROR at setup`), so the random tests that happened to ask for the database first turn red. The solution is a separate schema (or a separate database) per worker. xdist puts the worker name into the `PYTEST_XDIST_WORKER` environment variable (and into the `worker_id` fixture):

```python title="tests/conftest.py (fragment)"
WORKER = os.getenv("PYTEST_XDIST_WORKER", "main")       # pytest -n 2 → gw0, gw1: each has its own schema
...
    schema = f"test_{WORKER}"
    postgres = engine.dialect.name == "postgresql"
    if postgres:                                            # parallel workers: each in its own schema
        with engine.begin() as conn:
            conn.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
            conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = engine.execution_options(schema_translate_map={None: schema})
```

```text
$ TEST_DATABASE_URL=postgresql+psycopg://test:test@localhost:5432/test pytest -q -n 2
69 passed in 3.03s
```

`schema_translate_map={None: schema}` puts the schema into every table that has none, both in `CREATE TABLE` and in queries. After the run the fixture drops its schema.

Parallel runs are also a check that the tests are independent: xdist does not hand tests to workers file by file, so a test that relies on the state left by the previous test in the same file starts to fail here. `--dist loadfile` keeps a file in one worker, but that treats the symptom, not the cause.

## In News Hub { #news-hub }

- **A new database per test instead of a rollback.** News Hub works with async SQLAlchemy, and the `TestDatabase` class creates a new engine for every test on `sqlite+aiosqlite://` with `StaticPool` (one connection, otherwise the in-memory database disappears between requests) and runs `drop_all` + `create_all` ([step 5, the shared `TestDatabase`](../tutorials/05_api_testing/async_client.md#test-database)). For SQLite in memory this is almost free, and background tasks that open their own sessions through `get_session_factory` also write to the test database.
- **`TEST_DATABASE_URL` and `TEST_REDIS_URL`**: the same tests on PostgreSQL 16 and Redis 7; in CI this is a separate job with `services` ([step 12, "PostgreSQL and Redis in `services`"](../tutorials/12_ci_cd/what_to_check.md#postgres)). The `news_hub_test` database is created in advance, and the test clears Redis database 15 itself.
- **`lower()` for Cyrillic.** `make_engine` in [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/db.py) registers for SQLite the same Unicode `lower()` as the example; the test `test_search_is_case_insensitive_and_literal` searches for `"ЗЕЛЕНСЬК"` and `"%%"` ([`tests/integration/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_crud.py)).
- **The real `get_db` without an override**: `tests/integration/test_db.py` calls the dependency generator by hand (`anext`, `athrow`), the way FastAPI does it, and checks `COMMIT` and `ROLLBACK` ([step 5, the real `get_db`](../tutorials/05_api_testing/coverage.md#real-get-db)).
- **The PostgreSQL branch without a server.** `test_postgres_engine_gets_pool_settings` creates an engine for `postgresql+asyncpg://…` and checks the pool settings: an engine does not open a connection until asked.
- **Migrations** are checked by CI: `alembic upgrade head` and `alembic check` on PostgreSQL ([step 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check)).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| all tests on one database without a rollback | one test's data is visible to the next; `UNIQUE` fails depending on order | a transaction per test or a new database per test |
| only SQLite, never PostgreSQL | length, types, FK, case, races are unchecked | the same suite on PostgreSQL, at least in CI |
| `sqlite://` without `StaticPool` | every connection is a new empty database: `no such table` | `poolclass=StaticPool` for an in-memory database |
| a transaction per test on pysqlite without the recipe | the "rollback" undoes nothing, tests see other tests' data | `isolation_level = None` + `BEGIN` in the `begin` event |
| `Session(bind=connection)` without `create_savepoint` | `rollback()` in the code also undoes the setup data | `join_transaction_mode="create_savepoint"` |
| a background task with its own session in a test with rollback | writes outside the transaction: invisible or outlive the test | a test session factory through a dependency |
| `create_all` in tests and nothing about migrations | the model and the migrations drift apart unnoticed | `alembic upgrade head` + `alembic check` in CI |
| a shared schema for `pytest -n` | `UniqueViolation` on `CREATE`, random failures | a schema or database per worker (`PYTEST_XDIST_WORKER`) |
| `TEST_DATABASE_URL` points to the working database | `drop_all` deletes the tables | a separate database for tests; a name with `_test` |

## Debugging { #debugging }

- **Which SQL is executed:** `create_engine(url, echo=True)` or `logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)` shows `BEGIN`, `SAVEPOINT`, `RELEASE`, `ROLLBACK`. If there is no `ROLLBACK` after a test, the data will outlive it.
- **A test sees other data:** run it alone (`-k`). If it is green alone, look for whoever commits outside the fixture's transaction.
- **`no such table`:** an in-memory database without `StaticPool`, or an engine from another `lifespan` that has already been closed.
- **Hanging on PostgreSQL:** an unfinished transaction of another test holds a lock (`SELECT * FROM pg_stat_activity WHERE state = 'idle in transaction'`).
- **Different results on SQLite and PostgreSQL:** run `demos/sqlite_vs_postgres.py` and compare with the table of differences above.

## Security { #security }

- **The test database is separate.** The fixture runs `drop_all` and `DROP SCHEMA … CASCADE`; a production database address in `TEST_DATABASE_URL` means lost data. It is safer when the fixture checks the database name (for example, the `_test` ending) and refuses to work with any other.
- **Test credentials are not real ones** (`test:test`), and the test database server is not open to the network.
- **Production dumps in tests** contain personal data. Build test data with factories instead of copying it from the users' database.

## Check yourself { #questions }

1. Why did the `ROLLBACK` after the check in the plain script not undo the row when the code inside had called `COMMIT`? What fixed it?
2. Name three things that SQLite lets through and PostgreSQL does not.
3. What does `join_transaction_mode="create_savepoint"` do, and what happens without it?
4. Why, without the `isolation_level = None` recipe, does the second run of `test_commit_in_test_is_still_rolled_back` see the row of the first?
5. What can a test with a transaction per test **not** check?
6. Why does `pytest -n 2` work unchanged on SQLite in memory but not on PostgreSQL?
7. Why check migrations separately if the tests are green?
8. Why does News Hub create a new database for every test instead of rolling back a transaction?

??? success "Answers"

    1. `COMMIT` closed the transaction, so `ROLLBACK` had nothing to undo. A savepoint fixed it: the code closes only the `SAVEPOINT` (`RELEASE`), and the "fixture" rolls back the outer transaction.
    2. The length of `VARCHAR`, the column type (a string in `INTEGER`), foreign keys; also the case of Cyrillic letters in `lower()` and `LIKE`.
    3. The session uses `SAVEPOINT` for its own `commit`/`rollback` inside the fixture's outer transaction. Without it, a `rollback()` in the code undoes the whole outer transaction together with the setup data.
    4. `sqlite3` manages transactions itself and breaks `SAVEPOINT`: the `COMMIT` in the test committed the outer transaction, and the fixture has nothing left to roll back.
    5. That the data was really saved and is visible from another connection, and the behavior of code that opens its own sessions (background tasks, other processes).
    6. Each worker is a separate process with its own in-memory database; PostgreSQL is shared, and the workers create the same tables in one schema.
    7. The tests build the schema from the models, while production uses migrations; the tests do not see a mismatch.
    8. With an async engine and SQLite in memory a new database costs milliseconds, and background tasks open their own sessions: their writes land in the test database with no transaction tricks at all.

## What's next { #next }

[pytest Coverage: Why 100% Is Not Enough, mutmut, Hypothesis](quality.md): how to find out that the tests really check something.

**Sources:** SQLAlchemy: [Joining a Session into an External Transaction (such as for test suites)](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites), [SQLite: Serializable isolation / Savepoints / Transactional DDL](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html#serializable-isolation-savepoints-transactional-ddl), [Translation of Schema Names](https://docs.sqlalchemy.org/en/20/core/connections.html#translation-of-schema-names); Python: [`sqlite3`, Transaction control](https://docs.python.org/3/library/sqlite3.html#sqlite3-controlling-transactions); SQLite: [Datatypes In SQLite](https://www.sqlite.org/datatype3.html), [Foreign Key Support](https://www.sqlite.org/foreignkeys.html), [`LIKE`](https://www.sqlite.org/lang_expr.html#like), [`SAVEPOINT`](https://www.sqlite.org/lang_savepoint.html); [pytest-xdist](https://pytest-xdist.readthedocs.io/) (the section "Identifying the worker process during a test"); PostgreSQL: [Character Types](https://www.postgresql.org/docs/current/datatype-character.html).
