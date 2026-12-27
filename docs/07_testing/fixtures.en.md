---
title: "pytest Fixtures Explained: scope, yield and conftest.py"
description: "pytest fixtures explained with examples: data by parameter name, cleanup after yield, scope, conftest.py, tmp_path and monkeypatch."
---

# pytest Fixtures Explained: scope, yield and conftest.py

**In short.** A fixture is a function with `@pytest.fixture` that prepares data for a test. A test gets its result by naming it as a parameter. The code after `yield` cleans up even after a failure. By default a fixture is new for every test, and shared ones live in `conftest.py`.

> **What you will take away from this chapter.** First you will prepare data for checks by hand: a global variable "for everyone", an environment variable, a temporary folder with `try/finally`. You will see how checks, each correct on its own, break one another. Then pytest fixtures will do the same job: a fresh object for every test by the name of a parameter, cleanup after `yield` that runs even after a failure, scope (how long a resource lives), `conftest.py` (where shared fixtures live), and the built-in `tmp_path`, `monkeypatch`, `capsys`.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py), [`tests/test_fixtures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_fixtures.py), [`demos/plain_setup.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_setup.py), [`demos/test_first_fixture.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_first_fixture.py), [`demos/test_fixture_errors.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_fixture_errors.py), [`demos/test_scope_leak.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_scope_leak.py). Times and object addresses depend on the machine.
>
> **How to read.** The chapter has "Think" questions. Answer on your own first, even if it is a guess, and only then open the hint.

## Story: "Green Alone, Red Together" { #story }

Dmytro writes tests for the News Hub digest mailing. The `send_digest(subscribers, titles, mailer)` function sends a letter to every subscriber through `mailer`, an object with a `send` method. Tests do not need real mail, so Dmytro puts in a `FakeMailer`: it sends nothing and just adds letters to the `outbox` list ([test doubles in detail are in the next chapter](test_doubles.md)).

So as not to write `FakeMailer()` in every test, he creates it once at the top of the file. The test for Olena is green. The test for Taras, run alone, is green too. But together they are red: Taras "received" Olena's letter as well.

A week later Dmytro adds a test that sets the environment variable `SMTP_HOST=mail.test`. The new test is green, but the test "by default mail goes to `127.0.0.1`", which always passed before, now fails, and only when it runs after the new one.

??? question "Think: both tests are correct on their own. What do they share that makes them break each other?"
    Shared **state**, which one test changes and another reads: the `FakeMailer` object with its list of letters in one case, the environment variables of the process in the other. The first test leaves "litter" behind, and the second expects a clean place.

    The cure is two rules: **every test gets fresh data** and **every test cleans up after itself**, even when it failed. First we will see how to follow these rules by hand, and then how pytest follows them.

## First, Plain Python { #plain-python }

Without pytest, setup is ordinary code: a global variable "prepared once for everyone", a change of `os.environ` and a temporary folder that you must not forget to delete. Here are four checks and a small "runner" that catches `AssertionError` and prints what failed:

```python title="demos/plain_setup.py (fragment)"
SHARED = FakeMailer()                     # "let us prepare it once for everyone": a global variable of the module


def check_olena() -> None:
    SHARED.send("olena@example.com")
    assert SHARED.outbox == ["olena@example.com"], SHARED.outbox


def check_taras() -> None:
    SHARED.send("taras@example.com")
    assert SHARED.outbox == ["taras@example.com"], SHARED.outbox


def check_smtp_host() -> None:
    os.environ["SMTP_HOST"] = "mail.test"          # we changed the environment… and forgot to restore it
    assert os.environ["SMTP_HOST"] == "mail.test"


def check_default_host() -> None:
    assert os.getenv("SMTP_HOST", "127.0.0.1") == "127.0.0.1", os.getenv("SMTP_HOST")


def check_file_with_cleanup() -> None:
    folder = Path(tempfile.mkdtemp())              # setup
    try:
        (folder / "digest.txt").write_text("Перша\n", encoding="utf-8")
        assert (folder / "digest.txt").read_text(encoding="utf-8") == "Перша\n"
    finally:
        shutil.rmtree(folder)                      # cleanup: every check has its own try/finally
    print(f"    папка після прибирання існує: {folder.exists()}")
```

The `FakeMailer` in this script is simplified: `send(to)` just appends the address to `outbox`. After `assert` there is a message (`, SHARED.outbox`), so that an ordinary `assert` at least shows the value we did not expect.

??? question "Think: in which running order will `check_taras` fail? And `check_default_host`?"
    `check_taras` fails if `check_olena` ran before it: Olena's letter is already in the shared `SHARED.outbox`. `check_default_host` fails if `check_smtp_host` ran before it: the `SMTP_HOST` variable stayed in the process. The run (the script prints in Ukrainian: "order", "FAILED, we see", "the folder exists after cleanup"):

    ```text
    $ python demos/plain_setup.py
    1. порядок: olena, taras
      check_olena: ok
      check_taras: ВПАЛА, бачимо ['olena@example.com', 'taras@example.com']
    2. лише taras (новий старт — новий SHARED)
      check_taras: ok
    3. порядок: default_host, smtp_host, default_host
      check_default_host: ok
      check_smtp_host: ok
      check_default_host: ВПАЛА, бачимо mail.test
    4. файл з try/finally
        папка після прибирання існує: False
      check_file_with_cleanup: ok
    ```

    The same check `check_default_host` is green first, and two lines later it is red. The code of the check did not change; what ran before it did.

??? question "Think: how would you fix these checks without libraries? And what hurts in that fix?"
    Create a `FakeMailer()` inside every check, and wrap every change of the environment in `try/finally`, as with the folder: remember the old value, change it, and restore it in `finally`. It works, but:

    1. **Setup and cleanup are repeated** in every check. Ten checks with a folder mean ten identical `try/finally` blocks.
    2. **Cleanup is easy to forget.** `check_smtp_host` is written "normally", and it was exactly the forgotten cleanup that broke somebody else's check.
    3. **Expensive setup cannot be shared.** Creating a database with tables for every check is slow, and one shared database is shared state again. You need a way to say "this is once per file, and this is for every check".
    4. **You cannot see what a check needs.** To learn what `check_taras` depends on, you have to read its body and look for global names.

## The Problem { #problem }

API tests need a database with tables, a client, a fake mail service; file tests need a temporary folder; settings tests need environment variables. If every test prepares this itself, the file has forty identical beginnings, and people forget the cleanup (closing a connection, deleting a file, restoring a variable), so the next test sees somebody else's litter. Or the other way round: the setup is moved into a global variable of the module, and the tests start to depend on the order they run in. This is exactly what we saw: two correct checks that are red together.

The main symptom of this illness is that **a test is green alone and red together with others**. It is hard to catch: running it alone does not reproduce the mistake, and the full run shows it not where it happened.

## How pytest Solves It { #solution }

A pytest **fixture** is a function that prepares a resource for a test and cleans up after it. The test gets its result by the **name of a parameter**. Every pain of the simple script has its answer:

| Pain of the simple script | What a fixture does |
|---|---|
| a global variable: one object for everyone | by default a fixture is called **again for every test** |
| `try/finally` in every check | the cleanup is written **once**, after `yield` in the fixture; pytest runs it even after a test fails |
| expensive setup cannot be shared | **scope**: `session` is once per run, `module` once per file, `function` for every test |
| you cannot see what a check needs | everything a test needs is in its **parameters** |
| shared setup is copied between files | fixtures from **`conftest.py`** are visible to all tests in the folder, without an import |
| a change of `os.environ` must be restored by hand | the built-in **`monkeypatch`** fixture restores everything itself |
| a temporary folder must be deleted | the built-in **`tmp_path`** fixture gives a new folder to every test |

This page is about how fixtures are created, how long they live, where they are kept and which built-in fixtures pytest has.

## The First Fixture: Data by the Name of a Parameter { #basics }

Let us rewrite `check_olena` and `check_taras` as tests with a fixture. A fixture is an ordinary function with the `@pytest.fixture` decorator. The `print` is here only to see when pytest calls it:

```python title="demos/test_first_fixture.py (fragment)"
@pytest.fixture
def mailer() -> FakeMailer:
    print("\n  [mailer] новий FakeMailer")
    return FakeMailer()


def test_olena(mailer: FakeMailer) -> None:
    send_digest(["olena@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["olena@example.com"]


def test_taras(mailer: FakeMailer) -> None:
    send_digest(["taras@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["taras@example.com"]
```

These are now the real `FakeMailer` from [`tests/fakes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/fakes.py) and `send_digest` from [`newsapp/digest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/digest.py); `sent_to()` returns the list of addresses from `outbox`.

??? question "Think: how many times will `новий FakeMailer` (new FakeMailer) be printed? And will `test_taras` fail, like `check_taras` in the script?"
    Twice, once per test, and `test_taras` is green. The first two lines of the report (`-s` switches off the capture of `print`):

    ```text
    $ pytest -q -s demos/test_first_fixture.py

      [mailer] новий FakeMailer
    .
      [mailer] новий FakeMailer
    .
    ```

    Every dot is a test that passed, and before each one there is its own `FakeMailer`. Taras's test does not see Olena's letter, because it gets a different object.

What happened here:

- The test does not call `mailer()`: pytest sees the parameter `mailer`, finds the fixture with that name, calls it and passes the result.
- Every test gets **its own** result (scope `function` by default): tests do not affect each other.
- pytest does not use the type hint (`mailer: FakeMailer`), only the name. The hint is for people and mypy.

### A Fixture Asks for a Fixture { #basics-chain }

In the `examples/testing` example the `mailer` fixture lives in `tests/conftest.py`: without the `print`, but just as simple:

```python title="tests/conftest.py (fragment)"
@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()
```

```python title="tests/test_api.py (fragment)"
def test_digest_goes_through_fake_mailer(client: TestClient, mailer: FakeMailer) -> None:
    client.post("/articles", json=BUDGET)
    report = client.post("/digest", json={"subscribers": ["olena@example.com"]}).json()
    assert report == {"sent": ["olena@example.com"], "failed": []}
    assert mailer.outbox[0][2] == "• Уряд ухвалив бюджет"
```

A fixture asks for other fixtures in the same way as a test. `client` asks for `db` and `mailer`, and `db` asks for `engine`. You get a chain: test → `client` → (`db` → `engine`) and `mailer`.

??? question "Think: a test asks for both `client` and `mailer`, and `client` also asks for `mailer`. How many `FakeMailer` objects are created for this test?"
    One. **Within one test every fixture is created once**, and everyone who asks for it gets the same object. That is why the test sees in its `mailer.outbox` the letter that the application sent through `client`. If there were two objects, the test would check an empty "mailbox" that nobody wrote to.

If there is no such fixture, you get an error even before the test starts, with a list of the available ones:

```text
E       fixture 'mailr' not found
>       available fixtures: _asyncio_loop_factory, …, capsys, …, client, cov, db, doctest_namespace, engine, event_loop_policy, …, mailer, make_article, monkeypatch, …, tmp_path, tmp_path_factory, …, worker_id
>       use 'pytest --fixtures [testpath]' for help on them.
```

The list has the fixtures of the example (`client`, `db`, `mailer`), the built-in ones, and those added by plugins (`cov` from pytest-cov, `worker_id` from pytest-xdist).

## `yield`: Cleanup After a Test { #yield }

Now `check_smtp_host`, the check that changed the environment and forgot to restore it. In a fixture, the setup and the cleanup stand side by side, separated by `yield`:

```python title="demos/test_first_fixture.py (fragment)"
@pytest.fixture
def smtp_host() -> Iterator[str]:
    old = os.environ.get("SMTP_HOST")
    os.environ["SMTP_HOST"] = "mail.test"                  # setup: before yield
    print("\n  [smtp_host] SMTP_HOST=mail.test")
    yield "mail.test"                                      # the test runs here
    if old is None:                                        # cleanup: after yield
        os.environ.pop("SMTP_HOST", None)
    else:
        os.environ["SMTP_HOST"] = old
    print(f"  [smtp_host] повернули SMTP_HOST={os.environ.get('SMTP_HOST')}")


def test_host_is_set(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == smtp_host


def test_fails_but_cleanup_runs(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == "інший"
```

How it works: a fixture with `yield` is a generator. pytest calls it and reaches `yield`, which is the setup; the test gets the value after `yield`. When the test is over, pytest "resumes" the generator, and the code after `yield` runs: the cleanup.

??? question "Think: the second test is red on purpose. Will `SMTP_HOST` be restored if the test failed on `assert`?"
    Yes. The rest of the same run (the output says "restored" in Ukrainian, `повернули`):

    ```text
      [smtp_host] SMTP_HOST=mail.test
    .  [smtp_host] повернули SMTP_HOST=None

      [smtp_host] SMTP_HOST=mail.test
    F  [smtp_host] повернули SMTP_HOST=None
    ...
    >       assert os.environ["SMTP_HOST"] == "інший"
    E       AssertionError: assert 'mail.test' == 'інший'
    ...
    1 failed, 3 passed in 0.35s
    ```

    After `F` (the test failed) "restored" is still printed. The code after `yield` runs **even if the test failed**: pytest resumes the fixture generator in any case. This is the same `try/finally` from the script, but written once, for all the tests that ask for `smtp_host`.

The built-in `monkeypatch` fixture ([below](#monkeypatch)) does exactly this, remembers and restores environment variables, so you will not have to write your own `smtp_host`. Here it only shows the mechanism.

This is how the `client` fixture of the example uses `yield`:

```python title="tests/conftest.py (fragment)"
@pytest.fixture
def client(db: Session, mailer: FakeMailer) -> Iterator[TestClient]:
    """The API on top of a test session and a fake mailer; lifespan runs (with), overrides are removed."""
    ...
    app.dependency_overrides[get_db] = test_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

The cleanup goes in **reverse** order: first `client` (leave the `with`, remove the overrides), then `db` (roll back the transaction), then `engine`, if its scope has ended. Just like nested `with` blocks: what was opened last is closed first. What `dependency_overrides` and `with TestClient` are is in [Testing FastAPI](testing_fastapi.md#overrides).

An alternative to `yield` is `request.addfinalizer(function)`: handy when there are several cleanups and they are registered as the setup goes along.

### When the Fixture Itself Fails { #fixture-errors }

The cleanup after `yield` protects from a failure of the **test**. And what if the fixture itself fails?

```python title="demos/test_fixture_errors.py (fragment)"
@pytest.fixture
def broken_setup() -> Iterator[str]:
    raise ConnectionError("SMTP-сервер не відповідає")     # before yield: the test will not even start
    yield "ніколи"


@pytest.fixture
def broken_teardown() -> Iterator[str]:
    yield "ресурс"
    raise RuntimeError("не вдалося закрити з'єднання")     # after yield: the test has already passed
```

??? question "Think: a test that asks for `broken_teardown` is correct by itself. How will pytest mark it: `.`, `F` or some third thing?"
    A third thing: `E`, an error, not a failure:

    ```text
    $ pytest -q demos/test_fixture_errors.py
    EE.E                                                                     [100%]
    ______________________ ERROR at setup of test_setup_fails ______________________
    >       raise ConnectionError("SMTP-сервер не відповідає")     # до yield: тест навіть не запуститься
    E       ConnectionError: SMTP-сервер не відповідає
    ___________________ ERROR at teardown of test_teardown_fails ___________________
    >       raise RuntimeError("не вдалося закрити з'єднання")     # після yield: тест уже пройшов
    E       RuntimeError: не вдалося закрити з'єднання
    1 passed, 3 errors in 0.55s
    ```

    `test_teardown_fails` got both a `.` (the test itself passed) and an `E` (`ERROR at teardown`). And `test_setup_fails` did not run at all: `ERROR at setup`. The first `E` in the progress line is one more fixture error, about which [below](#scope).

`F` means "the test checked and found a mistake in the code", `E` means "the test could not even start or finish: the setup broke". You have to look for the cause in different places: for `E`, in the fixture.

If a fixture failed **before** `yield`, its own cleanup will not run, because the generator never reached `yield`. So a resource created in a fixture before the point of failure has to be cleaned up with `try/finally` or a context manager (like `with TestClient(app)` in `client`).

## How It Works Inside { #mental-model }

pytest looks at the parameters of a test, finds fixtures with those names, builds a graph from them (a fixture can ask for fixtures too) and runs it from the widest scope to the narrowest. The code before `yield` is the setup, the code after it is the cleanup in reverse order. Here is a real run of two tests that ask for `per_test`, which asks for `expensive` (scope `module`), and a test with `tmp_path`:

```python title="tests/test_fixtures.py (fragment)"
@pytest.fixture(scope="module")
def expensive() -> Iterator[str]:
    """Expensive setup (a connection, a server): once per module."""
    EVENTS.clear()                           # the same process may collect the module again (mutmut, IDE)
    EVENTS.append("module: setup")
    yield "ресурс"
    EVENTS.append("module: teardown")


@pytest.fixture
def per_test(expensive: str) -> Iterator[str]:
    """A fixture may ask for another fixture, just like a test."""
    EVENTS.append("function: setup")
    yield f"дані поверх «{expensive}»"
    EVENTS.append("function: teardown")      # runs even if the test failed
```

??? question "Think: `test_first` and `test_second` both ask for `per_test`. How many times will the setup of `expensive` run, and how many times that of `per_test`?"
    `expensive` once for the whole file (scope `module`), `per_test` twice, once per test. pytest shows it itself with the `--setup-show` option: the output is below.

```text
$ pytest --setup-show -q tests/test_fixtures.py -k "first or second or tmp_path"
SETUP    S event_loop_policy
    SETUP    M expensive
        SETUP    F per_test (fixtures used: expensive)
        tests/test_fixtures.py::test_first (fixtures used: event_loop_policy, expensive, per_test) .
        TEARDOWN F per_test
        SETUP    F per_test (fixtures used: expensive)
        tests/test_fixtures.py::test_second (fixtures used: event_loop_policy, expensive, per_test) .
        TEARDOWN F per_test
SETUP    S tmp_path_factory
        SETUP    F tmp_path (fixtures used: tmp_path_factory)
        tests/test_fixtures.py::test_write_digest_to_tmp_path (fixtures used: event_loop_policy, request, tmp_path, tmp_path_factory) .
        TEARDOWN F tmp_path
    TEARDOWN M expensive
TEARDOWN S tmp_path_factory
TEARDOWN S event_loop_policy
3 passed, 5 deselected in 0.22s
```

The same run step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. test_first"]
        direction LR
        A1["SETUP M expensive"] --> A2["SETUP F per_test"] --> A3["test"] --> A4["TEARDOWN F per_test"]
    end
    subgraph S2 ["2. test_second"]
        direction LR
        B1["expensive: the same one"] --> B2["SETUP F per_test"] --> B3["test"] --> B4["TEARDOWN F per_test"]
    end
    subgraph S3 ["3. test_write_digest_to_tmp_path"]
        direction LR
        C1["SETUP F tmp_path<br>a new folder"] --> C2["test"] --> C3["TEARDOWN F tmp_path"]
    end
    subgraph S4 ["4. end of the module"]
        direction LR
        D1["TEARDOWN M expensive"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,D1 warning
    class A2,A4,B2,B4,C1,C3 step
    class A3,B3,C2 success
    class B1 decision
```

- `S`, `M`, `F` are the scopes `session`, `module`, `function`. The indent shows the nesting: `function` fixtures live inside `module`, and those live inside `session`.
- `SETUP M expensive` happens once, `TEARDOWN M expensive` only after the last test of the file.
- `event_loop_policy` is a fixture of the `pytest-asyncio` plugin, which it adds to every test.
- `--setup-show` is the first tool when it is unclear who creates a resource, when and how many times.

The order of searching for a fixture by name: first the test file, then `conftest.py` files from the folder of the test up to the root, then plugins and the built-in fixtures of pytest. The first one found wins ([overriding is below](#conftest)).

## Scope: How Long a Fixture Lives { #scope }

In the script there was a choice between two extremes: a global object for everyone or a new one in every check. Scope gives options in between:

| Scope | Created | When to take it |
|---|---|---|
| `function` (by default) | for every test | data, mutable objects, a database session |
| `class` | once per `Test*` class | rarely |
| `module` | once per file | an expensive resource only for this file: a Docker image, a server |
| `package` | once per package (a folder with `__init__.py`) | rarely |
| `session` | once for the whole run | an engine and a database schema that takes long to build |

In the example `engine` has scope `session` (the tables are created once), and `db` has `function` (every test runs in its own transaction, which is rolled back afterwards: [Tests with a Database](test_databases.md#transaction-per-test)). This is the typical split: **an expensive unchanging resource gets a wide scope, data gets a narrow one**.

??? question "Think: a fixture with scope `session` asks for a fixture with scope `function`. What comes of it?"
    Nothing: pytest refuses. A `session` fixture lives for the whole run, and a `function` fixture should disappear after the very first test, so the `session` fixture would be holding on to an object that has already been cleaned up.

    ```python title="demos/test_fixture_errors.py (fragment)"
    @pytest.fixture(scope="session")
    def shared_outbox(mailer: FakeMailer) -> list[tuple[str, str, str]]:
        """A session fixture asks for a function fixture: pytest does not allow it."""
        return mailer.outbox
    ```

    ```text
    ____________________ ERROR at setup of test_scope_mismatch _____________________
    ScopeMismatch: You tried to access the function scoped fixture mailer with a session scoped request object. Requesting fixture stack:
    demos/test_fixture_errors.py:17:  def shared_outbox(mailer: tests.fakes.FakeMailer) -> list[tuple[str, str, str]]
    Requested fixture:
    demos/test_fixture_errors.py:12:  def mailer() -> tests.fakes.FakeMailer
    ```

The rule of dependencies: a fixture may ask only for fixtures of **the same or a wider** scope. `function` may ask for `session` (as `db` asks for `engine`), the other way round gives `ScopeMismatch`.

### The Trap: a Mutable Object in a Wide Scope { #scope-leak }

A wide scope brings us back into the very trap the story began with, if the object is mutable:

```python title="demos/test_scope_leak.py"
@pytest.fixture(scope="module")
def mailer() -> FakeMailer:
    return FakeMailer()                               # one outbox for all the tests of the module


def test_first_digest(mailer: FakeMailer) -> None:
    send_digest(["olena@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["olena@example.com"]


def test_second_digest(mailer: FakeMailer) -> None:
    send_digest(["taras@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["taras@example.com"]
```

??? question "Think: this is the same code as in the first fixture, only with `scope="module"`. What will the full run show, and what will running only the second test show?"
    In the full run the second test is red, run alone it is green:

    ```text
    $ pytest -q demos/test_scope_leak.py
    E       AssertionError: assert ['olena@examp...@example.com'] == ['taras@example.com']
    E         
    E         At index 0 diff: 'olena@example.com' != 'taras@example.com'
    E         Left contains one more item: 'taras@example.com'
    1 failed, 1 passed in 0.36s
    $ pytest -q demos/test_scope_leak.py -k second
    1 passed, 1 deselected in 0.26s
    ```

    This is our `SHARED` from the script, only written as a fixture. Scope `module` means "one object per file", so the second test sees the letter from the first.

The second test is red in the full run and green alone: the main symptom of shared state. The same happens with a global variable of a module, an `lru_cache`, `app.state` or `app.dependency_overrides` that were not cleaned. For mutable data use scope `function`.

Global state is tricky also because the same process may collect a module again: IDEs and mutation testing tools do that. The list of events `EVENTS` in [`tests/test_fixtures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_fixtures.py) was not cleared at first, and a repeated run in `mutmut` failed with `assert 2 == 1`. Now the `expensive` fixture starts with `EVENTS.clear()`.

## `conftest.py`: Where Fixtures Live { #conftest }

A fixture in a test file is available only to the tests of that file. The fixtures `client`, `db`, `mailer` are needed in several files: copying them into each one would mean going back to copy-paste. For this there is a special file:

- pytest finds `conftest.py` by itself; you **do not need to import it** (and you must not: `from conftest import …` is a sign of a mistake in the structure).
- Fixtures from `conftest.py` apply to its folder and all nested ones. A fixture with the same name in a nested `conftest.py` or in the test file itself **overrides** the wider one. So `demos/test_first_fixture.py` has its own `mailer` with a `print`, and `tests/conftest.py` has its own, without it.
- Hooks (`pytest_collection_modifyitems`, [markers](pytest_basics.md#markers)) live there too, as do settings that must happen before the application is imported (environment variables).
- Helper classes and functions without fixtures (`FakeMailer`, `make_raw`) are better kept in an ordinary module (`tests/fakes.py`, `tests/factories.py`) and imported explicitly, so it is visible where they come from.

```text
tests/
├── conftest.py              ← engine, db, client, mailer, make_article — для всіх
├── unit/
│   └── conftest.py          ← лише для unit: тут немає бази й клієнта
└── integration/
    └── conftest.py          ← може перекрити client для integration
```

??? question "Think: `tests/conftest.py` has a `client` fixture, and `tests/integration/conftest.py` has another `client`. Which one does a test from `tests/integration/test_crud.py` get? And a test from `tests/unit/`?"
    The test from `integration/` gets the one in `integration/conftest.py`: pytest searches upwards from the folder of the test, and the closest one wins. The test from `unit/` gets the one in `tests/conftest.py`: it has no access to `integration/conftest.py`, which is a neighboring branch, not a path upwards.

### `autouse` { #autouse }

`@pytest.fixture(autouse=True)` runs for every test within its reach, even if the test does not ask for it. It is useful for cleaning up global state (`app.dependency_overrides.clear()`, `get_settings.cache_clear()`). But it is implicit: a reader of the test does not see what happens. So use `autouse` only for cleanup, not for preparing data.

## Factories: Only the Important Fields { #factories }

Tests need news items, but different fields matter to each. One needs a title with the word "бюджет" (budget), another a long source, a third just "any three news items". A fixture that returns a ready news item does not fit here: it would give all tests the same one. A **factory** is a fixture that returns a **function** with sensible default values:

```python title="tests/conftest.py (fragment)"
@pytest.fixture
def make_article(db: Session) -> Callable[..., Article]:
    """A factory: make_article(title="…"), the test shows only the fields that matter for the check."""
    numbers = itertools.count(1)

    def factory(title: str | None = None, source: str = "rbc.ua") -> Article:
        return ArticleRepo(db).add(title or f"Новина номер {next(numbers)}", source)

    return factory
```

```python title="tests/test_fixtures.py (fragment)"
def test_factory_shows_only_what_matters(make_article: Callable[..., Article], db: Session) -> None:
    make_article()
    make_article(title="Уряд ухвалив бюджет")
    make_article()
    assert [a.title for a in ArticleRepo(db).search("бюджет")] == ["Уряд ухвалив бюджет"]
```

- The reader sees only what matters for the check: one title with the word "бюджет" among others.
- Unique values (`Новина номер 1`, `2`…, "News item number 1") come from a counter, not from `random`: a failure can be reproduced.
- The model changes (a new required field), and you fix one factory, not forty tests.
- A factory **fixture** is needed when it needs another fixture (here the session `db`). A factory that only builds a dictionary or an object is an ordinary function in a module: this is how `make_raw` is done in News Hub ([below](#news-hub)).

??? question "Think: why does the factory use `itertools.count` and not `random.randint` for unique titles?"
    News items have a unique `slug`, so the titles must differ. `random` would give different ones too, but **different every time**: a test that failed today on "Новина 4817" (News item 4817) will get "Новина 211" tomorrow and may pass. A counter gives the same sequence on every run, so a failure can be reproduced.

For big models there are factory libraries (factory_boy, polyfactory), but for a few tables a function is enough.

### A Parametrized Fixture { #params }

`@pytest.fixture(params=["sqlite", "postgresql"])` creates a fixture several times, and every test that asks for it runs for each value (`request.param`). This is a way to run the same tests against several implementations. The example chose the `TEST_DATABASE_URL` environment variable instead: the second database is not always needed, and a switch for the whole run is easier to explain to CI.

## Built-In Fixtures { #builtin }

pytest gives some fixtures ready-made, exactly for the pains we saw in the script: a temporary folder, environment variables, output.

| Fixture | Scope | What it gives |
|---|---|---|
| `tmp_path` | function | a new empty folder (`pathlib.Path`) for every test |
| `tmp_path_factory` | session | `mktemp("name")`: a folder for fixtures of a wider scope |
| `monkeypatch` | function | temporary `setattr`, `setenv`, `delenv`, `setitem`, `chdir`, `syspath_prepend` |
| `capsys` / `capfd` | function | the captured `stdout`/`stderr`: `capsys.readouterr().out` |
| `caplog` | function | `logging` records: `caplog.records`, `caplog.text`, `caplog.set_level(...)` |
| `request` | — | information about the test: `request.param`, `request.node`, `request.addfinalizer` |

### `tmp_path` { #tmp-path }

In the script, `check_file_with_cleanup` created a folder itself with `tempfile.mkdtemp()` and deleted it itself in `finally`. With `tmp_path` only the essence of the check remains:

```python title="tests/test_fixtures.py (fragment)"
def test_write_digest_to_tmp_path(tmp_path: Path) -> None:
    path = tmp_path / "out" / "digest.txt"               # a separate folder for every test
    assert digest.write_digest(path, ["Перша", "Друга"]) == 2
    assert path.read_text(encoding="utf-8") == "Перша\nДруга\n"
```

The test does not write into the project files and does not disturb its neighbors.

??? question "Think: pytest does not delete `tmp_path` right after the test. Why?"
    So that after a failure you can look into the files the test left behind. pytest keeps the folders of the last three runs in the system temporary folder (`/tmp/pytest-of-<user>/`) and removes older ones itself. Tests do not suffer: each still gets a **new empty** folder.

### `monkeypatch` { #monkeypatch }

This is the built-in version of our homemade `smtp_host`, and not only for environment variables:

```python title="tests/test_fixtures.py (fragment)"
def test_env_via_monkeypatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "mail.test")
    monkeypatch.delenv("SMTP_PORT", raising=False)
    mailer = SmtpMailer()
    assert (mailer.host, mailer.port) == ("mail.test", 2525)


def test_env_is_restored_after_monkeypatch() -> None:
    assert SmtpMailer().host != "mail.test"             # the previous test left nothing behind
```

The second test is our `check_default_host`, which failed in the script. Here it is green in any order: after the test `monkeypatch` puts everything back as it was: variables, attributes, `sys.path`, the current folder.

??? question "Think: a module does `HOST = os.getenv("SMTP_HOST", "127.0.0.1")` at import level. A test calls `monkeypatch.setenv("SMTP_HOST", "mail.test")`. What value will `HOST` have?"
    `"127.0.0.1"`, the old one. The line `HOST = os.getenv(...)` ran once, when the module was imported, before the test. `setenv` changes the environment but does not run the module code again. That is why `SmtpMailer` in the example reads `SMTP_HOST` in `__init__`, that is, at every creation, and `setenv` works.

Two things `monkeypatch` will **not** do:

- **it will not change a value that has already been read.** If a module read a variable at import time, `setenv` in the test would be too late, and you would have to patch the constant itself (`monkeypatch.setattr(mail, "HOST", ...)`). In the same way `DATABASE_URL` in `newsapp/api.py` is read at import time, so the tests override not the variable but the `get_db` dependency.
- **it will not replace a name in a module that has already done `from x import f`**: this is the [patch where used](test_doubles.md#where-to-patch) rule.

`monkeypatch.setattr(object, "name", value)` and `unittest.mock.patch` solve the same task. `monkeypatch` is simpler and cleans up by itself; `mock.patch` also gives a mock that records calls ([Mock, Stub and Fake](test_doubles.md)).

### `capsys` and `caplog` { #capsys }

```python
def test_capsys_captures_print(capsys: pytest.CaptureFixture[str]) -> None:
    print("надіслано 2 листи")
    assert capsys.readouterr().out == "надіслано 2 листи\n"
```

For logs there is `caplog`: `with caplog.at_level(logging.WARNING): ...`, then `assert "таймаут" in caplog.text` (the word means "timeout"). This is how you check that an error was not only handled but also written to the log, and that a secret did **not** get into the log.

## In News Hub { #news-hub }

- **The chain of client fixtures.** In [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py) `anon` brings up a test database, a `FakeLLM` and a clean Redis, and `client(anon)` only adds the admin token: `anon.headers.update(admin_headers())`. Tests without rights ask for `anon`, admin tests ask for `client`; both are the same application. The shared setup is in the `TestDatabase` class ([step 5, "a shared `TestDatabase`"](../tutorials/05_api_testing/async_client.md#test-database)).
- **Settings before the import.** The same `conftest.py` sets `os.environ["REDIS_URL"]`, `JWT_SECRET`, `ADMIN_PASSWORD_HASH` **at module level, before** `from news_hub...`, because the application reads them at import time. The password hash is `hash_password(ADMIN_PASSWORD, rounds=4)`: 4 bcrypt rounds instead of 12, so that tests do not spend seconds on every login.
- **A factory function and a factory fixture.** `make_raw(**overrides)` in [`tests/factories.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/factories.py) is an ordinary function, it needs no database ([step 5, "a factory of test data"](../tutorials/05_api_testing/html_fixtures.md#factory)); `html("demo_newsline")` in [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/conftest.py) is a fixture that returns a function for reading a saved page ([step 5, "markup in files"](../tutorials/05_api_testing/html_fixtures.md#fixture-files)).
- **`scope="module"` and `tmp_path_factory`.** The Docker image is built once per module: the `image` fixture copies the project into `tmp_path_factory.mktemp("context")`, builds the image and after `yield` removes it (`docker rmi`): [`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/docker/test_image.py).
- **`monkeypatch.setenv`**: the Telegram webhook tests set `BOT_TOKEN`, `TELEGRAM_API_URL`, `TELEGRAM_WEBHOOK_URL` before starting lifespan ([`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_telegram_webhook.py)); **`monkeypatch.setattr`**: the real `get_db` with a substituted session factory ([step 5, "The real `get_db`"](../tutorials/05_api_testing/coverage.md#real-get-db)).
- **Async fixtures** (`@pytest_asyncio.fixture`: `aclient`, `twin`, `telegram`) and `asyncio_default_fixture_loop_scope = function` in `pytest.ini`: every async fixture gets the event loop of its own test ([step 5, "markers are declared in `pytest.ini`"](../tutorials/05_api_testing/test_layers.md#pytest-ini)).
- **The `client` fixture in step 1** sets the override **before** `with TestClient(app)` and removes it after `yield` ([step 1, "overriding in tests"](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)): every `with` is a new start of the application and a new empty storage from the lifespan dependency `get_store`.

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a mutable object in `scope="module"`/`"session"` | tests depend on order; green alone, red together | data in `function`; a wide scope only for what does not change |
| cleanup not through `yield`/`finally` | after a test fails the resource stays | code after `yield` or `request.addfinalizer` |
| `from conftest import client` | a double import, fixtures are duplicated | a fixture by the name of a parameter; helpers in a separate module |
| a `session` fixture asks for a `function` fixture | `ScopeMismatch` | align the scope or move the shared part into a wider fixture |
| `monkeypatch.setenv` for a value read at import time | the override has no effect | read at call time, or override the constant or the dependency |
| `app.dependency_overrides` without `clear()` | the override lives on in the following tests | `yield` + `clear()` in a fixture |
| `random` in a factory | a failure cannot be reproduced | a counter or a fixed seed |
| `autouse` for preparing data | a test "magically" has data that you cannot see | an explicit fixture in the parameters |

## Debugging { #debugging }

- **Who creates a resource and how many times**: `pytest --setup-show`. You see the scope of every fixture (`S`/`M`/`F`) and the order of cleanup.
- **Which fixtures are available here**: `pytest --fixtures tests/test_api.py` (with `-v` also the file where each one is defined); `pytest --fixtures-per-test` shows what each test received.
- **A test fails only together with others.** Run a pair: `pytest tests/test_a.py::test_x tests/test_b.py::test_y`. Look for shared state: a wide scope, global variables, `app.state`, caches, overrides that were not removed.
- **An error in a fixture** is reported as `ERROR at setup of test_…` (not `FAILED`), and a cleanup error as `ERROR at teardown of test_…`, even if the test itself passed ([above](#fixture-errors)).
- **You cannot see a `print` from a fixture**: `pytest -s`, as in the [first example](#basics).

## Check Yourself { #questions }

1. Why is `check_default_host` in the simple script sometimes green and sometimes red, although its code did not change?
2. How does pytest decide which fixture to pass to a test?
3. A test asks for both `client` and `mailer`, and `client` also asks for `mailer`. How many `FakeMailer` objects are created?
4. What runs if a test failed: the code before `yield`, after `yield`, both?
5. How does `E` in the report differ from `F`?
6. Why is `test_second_digest` red in the full run and green alone?
7. Why does `engine` in the example have scope `session`, and `db` has `function`?
8. When should a factory be a fixture, and when an ordinary function?
9. Why will `monkeypatch.setenv` not help if a module reads the variable at import time?
10. How can you see the order in which fixtures are created and cleaned up?

??? success "Answers"

    1. It reads shared state, the environment variables of the process. If `check_smtp_host` ran before it, changed `SMTP_HOST` and did not restore it, the check sees `mail.test`.
    2. By the name of the parameter of the test function; it searches in the test file, then in `conftest.py` files from the folder of the test upwards, then in plugins and built-ins.
    3. One: within a test every fixture is created once, and the test gets the same object as `client`.
    4. The part before `yield` runs before the test; the part after `yield` runs after it, even if the test failed. The cleanup does not run only when the fixture itself failed before `yield`.
    5. `F` means the test ran and the check found a mistake. `E` means the setup or the cleanup (a fixture) broke, and the test did not start or did not finish cleanly.
    6. The `mailer` fixture has scope `module`: the second test sees the letter from the first. Run alone there is no first test, and no letter either.
    7. Creating tables is expensive and they do not change; data is mutable, so every test works in its own transaction, which is rolled back.
    8. A fixture when the factory needs another fixture (a database session); otherwise a function in a module is enough.
    9. The value has already been read and stored in a constant of the module; changing the environment variable will not update it.
    10. `pytest --setup-show`.

## What's Next { #next }

[Python Mock patch Explained: Mock vs Stub vs Fake](test_doubles.md): what to do with mail, the network and time, which should not be in a test.

**Sources:** pytest: [About fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html), [How to use fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) (the sections "Fixture scopes", "Teardown/Cleanup", "Factories as fixtures", "Parametrizing fixtures", "Overriding fixtures on various levels"), [How to use temporary directories and files](https://docs.pytest.org/en/stable/how-to/tmp_path.html), [How to monkeypatch/mock modules and environments](https://docs.pytest.org/en/stable/how-to/monkeypatch.html), [How to capture stdout/stderr output](https://docs.pytest.org/en/stable/how-to/capture-stdout-stderr.html), [How to manage logging](https://docs.pytest.org/en/stable/how-to/logging.html); [pytest-asyncio](https://pytest-asyncio.readthedocs.io/); the Django book: [test data and fixtures](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/test_data_and_fixtures_full/).
