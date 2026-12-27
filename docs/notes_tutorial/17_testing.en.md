---
title: "FastAPI Testing with pytest: Unit, Integration and CI"
description: "FastAPI testing with pytest on a real project: unit and integration tests, dependency_overrides, coverage and its limits, a real Redis and a CI pipeline."
---

# FastAPI Testing with pytest: Unit, Integration and CI { #testing }

**In short.** FastAPI tests are written with pytest: `TestClient` sends requests to the application without a running server, and `app.dependency_overrides` replaces dependencies, such as the user's login or Redis. Check the status code and the data, and run fast tests separately from integration ones.

> Route ["Zero to Hero: Notes"](index.md) · chapter 17 of 24 · [← 16. Permissions: Only Your Own Data](16_owner.md) · [18. Claude Code in the Project →](18_ai_agent.md)
> Code: [`test_01_layers`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_01_layers) — layers of tests, [`test_02_overrides`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_02_overrides) — overriding dependencies and `parametrize`, [`test_03_coverage`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_03_coverage) — coverage, [`test_04_ci`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_04_ci) — a real Redis and CI; the main files: [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/tests/conftest.py), [`.coveragerc`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/.coveragerc), [`ci/tests.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/ci/tests.yml).
> Theory: [pytest basics](../07_testing/pytest_basics.md), [fixtures](../07_testing/fixtures.md), [testing FastAPI](../07_testing/testing_fastapi.md), [quality: coverage and mutations](../07_testing/quality.md#coverage), [CI](../10_docker_and_ci/ci_cd.md).

> **What you will take away from this chapter.** You will sort the notes tests into **fast** ones (a function without a server) and **integration** ones (the app over HTTP) and run them separately. You will learn to override dependencies: "log in" as Taras without a token, switch off the limits, slip in your own Redis, and you will see the trap everybody stumbles over. You will measure coverage, find a real flaw with a test, and then see for yourself that 100% coverage does **not** mean "no bugs". Finally the same tests will run against a real Redis and in CI. The application code will not change in the whole chapter, except for one line that a test found.

## Where we are { #where }

After [chapter 16](16_owner.md) the notes are a small service: users, tokens, an owner, a cache in Redis, two limits. There are tests, but they are one file, `test_main.py`, of 150 lines where everything is mixed together: the password hash, migrations, 429, CORS. To check one function you have to wait while migrations run for every test.

## Story: "but it worked for me" { #story }

Dmytro added search by tags to the notes. He ran `pytest -q`: green, 18 seconds. He sent it to Taras. Taras logged in and saw Olena's notes.

"But the tests are green!" says Dmytro.

"And which test checks that I see only my own?" asks Taras.

There was such a test. But Dmytro, so as not to wait 18 seconds, ran only "his own" file. It happens every day: slow tests do not get run, and unclear tests do not get read. Taras suggests sorting the tests the way tools are sorted in a workshop: the quick ones at hand, the heavy ones on a separate shelf, and everyone knows where things are.

??? question "Think: which of these can be checked without a server and a database — the password hash, `422` for an empty `title`, “Taras does not see note 1”, the cache key?"
    The password hash, the cache key and the rule "`title` is not empty" are ordinary functions and classes: `hash_password`, `NoteCache.key`, the `NoteCreate` model. They are checked directly, in milliseconds. But "Taras does not see note 1" is the token, the dependencies, SQL with `owner_id` and the cache all together. Such a thing is checked only over HTTP, on the real application.

## Idea: a car inspection { #idea }

At a car inspection the **parts** are checked on a test bench first: brake pads, headlights, tyre pressure. It is fast, and if a pad is worn out, you see at once which one. Then comes a **test drive**: everything together, on a real road. It takes longer, but it catches what you cannot see on the bench: the pads are new, but the brakes pull to one side.

- **The bench** is `tests/unit/`: one function or class, without HTTP, a database or Redis.
- **The test drive** is `tests/integration/`: `TestClient`, migrations, the whole chain of dependencies.
- **A dummy instead of a driver** is `dependency_overrides`: test the brakes without looking for a driver with a licence.
- **The inspector's checklist** is coverage: what was looked at and what was skipped. The checklist says "wheels inspected", but it does not say whether they were inspected **carefully**.
- **The conveyor** is CI: an inspection for every car, not only for those the mechanic found time for.

## Step 1. Layers: unit and integration { #layers }

### Two folders and a hook that puts on markers { #markers }

```text
tests/
├── conftest.py               маркер за папкою; фікстури db_path, client, olena, taras
├── unit/                     12 тестів: security, кеш і rate limit, моделі й журнал
└── integration/              19 тестів: вхід, нотатки, ліміти й middleware, міграції
```

In this tree, `маркер за папкою` means "a marker by folder", `фікстури` means "fixtures", and `12 тестів` / `19 тестів` are "12 tests" (security, cache and rate limit, models and log) and "19 tests" (login, notes, limits and middleware, migrations).

A marker (`@pytest.mark.unit`) is a label on a test by which `pytest -m unit` chooses what to run. Writing the label in every file takes long, and it is easy to forget. So the label is put on by a **hook**: a function with a special name that pytest calls itself when it has collected all the tests:

```python title="test_01_layers/tests/conftest.py (fragment)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """A pytest hook: called when all tests have been found. We add a marker by the folder name."""
    for item in items:
        layer = Path(item.fspath).parent.name                 # "unit" or "integration"
        if layer in ("unit", "integration"):
            item.add_marker(layer)
```

The markers are declared in `pytest.ini`, so that pytest does not warn about an unknown label (the descriptions say "one function or class, without HTTP, a database or Redis" and "the whole application over HTTP (TestClient)"):

```ini title="test_01_layers/pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    unit: одна функція чи клас — без HTTP, бази й Redis
    integration: застосунок цілком через HTTP (TestClient)
```

Running:

```text
$ pytest -m unit -q
............                                                             [100%]
12 passed, 19 deselected in 1.29s
$ pytest -m integration -q
19 passed, 12 deselected in 9.62s
```

One second against ten. The fast tests can be run after every file save, the integration ones before a commit.

### Unit: a function without a server { #unit }

```python title="test_01_layers/tests/unit/test_cache_and_limits.py (fragment)"
@pytest.fixture
def redis() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)


def test_cache_key_has_owner_and_ignores_param_order(redis) -> None:
    olena, taras = NoteCache(redis, 1), NoteCache(redis, 2)
    assert olena.key(limit=10, search="") == olena.key(search="", limit=10)
    assert olena.key(limit=10) != taras.key(limit=10)
    assert olena.key(limit=10).startswith("notes:1:list:v0:")
```

No HTTP at all: we made a `NoteCache` and asked for a key. If the test fails, the culprit is visible from the name: the cache key, not "something in `GET /notes`". In the same way `test_security.py` checks that the hash is salted and an expired token gives `None`, and `test_schemas_and_log.py` checks that `NoteUpdate(title=None)` is an error and that the password in the log is `***`.

### Integration: the fixtures `db_path`, `client`, `olena`, `taras` { #fixtures }

A fixture is a function whose result pytest passes into a test **by the parameter name** ([fixtures](../07_testing/fixtures.md)). Fixtures ask for one another, and that makes a chain:

```python title="test_01_layers/tests/conftest.py (fragment)"
@pytest.fixture
def db_path(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    command.upgrade(Config("alembic.ini"), "head")            # migrations/env.py reads DATABASE_URL
    return path


@pytest.fixture
def client(db_path) -> Iterator[TestClient]:
    from notes_app.main import app

    with TestClient(app) as c:                                # with → lifespan: engine and Redis for this test
        yield c


@pytest.fixture
def olena(client) -> dict[str, str]:
    return login(client, "olena")                             # POST /token with a form → {"Authorization": "Bearer …"}
```

Every test gets **its own** database file (`tmp_path`), applied migrations and a fresh Redis in memory. The tests do not get in each other's way, and you can run them in any order.

```python title="test_01_layers/tests/integration/test_notes.py (fragment)"
def test_each_user_sees_only_own_notes(client, olena, taras) -> None:
    assert [n["id"] for n in client.get("/notes", headers=olena).json()] == [1, 2, 3]
    assert [n["title"] for n in client.get("/notes", headers=taras).json()] == ["Купити корм коту"]
```

The test reads like a story: "Olena sees 1, 2, 3, Taras only his cat food". This is exactly the test Dmytro was missing.

`без README` means "without README":

```text
$ git diff --no-index --stat auth_04_login_limit test_01_layers          (без README)
 {auth_04_login_limit => test_01_layers}/notes_app/main.py       |  21 ++--
 {auth_04_login_limit => test_01_layers}/pytest.ini              |   6 ++
 {auth_04_login_limit => test_01_layers}/tests/conftest.py       |  54 ++++++++--
 /dev/null => test_01_layers/tests/integration/test_auth.py      |  40 ++++++++
 .../tests/integration/test_limits_and_middleware.py             |  34 +++++++
 .../null => test_01_layers/tests/integration/test_migrations.py |  33 ++++++
 /dev/null => test_01_layers/tests/integration/test_notes.py     |  36 +++++++
 auth_04_login_limit/tests/test_main.py => /dev/null             | 150 ----------------------------
 /dev/null => test_01_layers/tests/unit/test_cache_and_limits.py |  41 ++++++++
 /dev/null => test_01_layers/tests/unit/test_schemas_and_log.py  |  31 ++++++
 /dev/null => test_01_layers/tests/unit/test_security.py         |  32 ++++++
```

In `notes_app/` only the description in `main.py` changed.

## Step 2. A dummy instead of a driver: `dependency_overrides` { #overrides }

??? question "Think: a test with “20 notes in a row” is impossible at step 1. Why? And why does every test “from Taras” first do `POST /token`?"
    The sixth change within a minute gets `429`: the limit from [chapter 14](14_rate_limit.md) works in tests too. And `POST /token` is there because `get_current_user` reads a token. But these tests check notes, not login. Login is already checked separately, so here you would like to tell FastAPI: "assume this is Taras".

In FastAPI a dependency can be **overridden** for the duration of a test ([official tutorial](https://fastapi.tiangolo.com/advanced/testing-dependencies/)). `app.dependency_overrides` is a dictionary "real function → replacement". The key is the function itself (`get_current_user`), not the `CurrentUser` annotation:

```python title="test_02_overrides/tests/conftest.py (fragment)"
@pytest.fixture
def app():
    from notes_app.main import app

    yield app
    app.dependency_overrides.clear()          # after the test, clean up, or the override will "leak" into the next ones


@pytest.fixture
def as_user(app):
    """as_user(2, "taras"): the next requests come from Taras, without a token and without POST /token."""
    def switch(user_id: int, username: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: User(id=user_id, username=username)

    return switch


@pytest.fixture
def no_limits(app) -> None:
    app.dependency_overrides[limit_writes] = lambda: None
    app.dependency_overrides[limit_login] = lambda: None


@pytest.fixture
def redis(app) -> fakeredis.FakeRedis:
    """A Redis the test sees itself: you can look at keys and TTL after a request."""
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    return fake
```

One more fixture is a **factory**, `make_note("Хліб", done=True)` (`Хліб` is "Bread"): it creates a note through the API and returns it. A test writes only what matters to it.

```python title="test_02_overrides/tests/integration/test_overrides.py (fragment)"
@pytest.fixture(autouse=True)
def olena_logged_in(as_user, no_limits) -> None:
    as_user(1, "olena")                      # every test in this file is from Olena, without POST /token


def test_switch_user_mid_test(client, as_user) -> None:
    as_user(2, "taras")
    assert [n["title"] for n in client.get("/notes").json()] == ["Купити корм коту"]
    assert client.get("/notes/1").status_code == 404


def test_twenty_notes_without_429(client, make_note) -> None:
    ids = [make_note(f"№{i}")["id"] for i in range(20)]
    assert len(ids) == 20
```

Only "who you are" is replaced. The storage, the SQL with `owner_id` and the cache are real, so `404` for Taras is an honest result.

### The trap: an override after startup { #lifespan-trap }

`get_redis` has `scope="lifespan"`: FastAPI calls it **once**, when the application starts, that is, when `TestClient` is opened in the `client` fixture. pytest creates fixtures in the order of the test's parameters. Look at these two variants:

```python title="test_02_overrides/tests/integration/test_overrides.py (fragment)"
# redis goes BEFORE client: get_redis has scope="lifespan", it is called once, when TestClient starts.
# An override set after startup changes nothing any more (swap them and the test fails).
def test_cache_keys_visible(frozen_clock, redis, client) -> None:
    client.get("/notes?limit=5")
    keys = sorted(redis.keys("notes:*"))
    assert keys == ["notes:1:list:v0:done=None&limit=5&search=&skip=0"]
    assert 0 < redis.ttl(keys[0]) <= 60
```

`frozen_clock` is a fixture from `conftest.py` that stops the clock (`time.time`) for the duration of the test. fakeredis counts TTL from the machine's clock. If the clock jumps between writing the key and checking it (this happens in WSL and virtual machines), the TTL "grows" to `211`, and the test fails through no fault of the code. It does not change the order of `redis` and `client`.

Let us swap `redis, client` for `client, redis` in a temporary copy. Running it:

```text
$ pytest -q tests/integration/test_overrides.py
...F..                                                                   [100%]
___________________________ test_cache_keys_visible ____________________________
    def test_cache_keys_visible(frozen_clock, client, redis) -> None:
        client.get("/notes?limit=5")
        keys = sorted(redis.keys("notes:*"))
>       assert keys == ["notes:1:list:v0:done=None&limit=5&search=&skip=0"]
E       AssertionError: assert [] == ['notes:1:lis...arch=&skip=0']
FAILED tests/integration/test_overrides.py::test_cache_keys_visible - Asserti...
1 failed, 5 passed in 1.66s
```

The keys are `[]`: the application had already started with its own Redis, and the cache went there, not into ours. Overriding a dependency with `scope="lifespan"` works only before the application starts ([in detail](../07_testing/testing_fastapi.md#lifespan-deps)). For per-request dependencies (`get_current_user`) the order does not matter: they are called again for every request.

### `parametrize`: a table of cases { #parametrize }

Five different invalid bodies for `POST /notes` are not five functions but one function and a table ([`parametrize`](../07_testing/pytest_basics.md#parametrize)); `можливо` means "maybe":

```python title="test_02_overrides/tests/integration/test_validation.py (fragment)"
@pytest.mark.parametrize(
    ("body", "error_type", "field"),
    [
        ({}, "missing", "title"),
        ({"title": ""}, "string_too_short", "title"),
        ({"title": "x" * 201}, "string_too_long", "title"),
        ({"title": "Хліб", "done": "можливо"}, "bool_parsing", "done"),
        ("Хліб", "model_attributes_type", None),
    ],
    ids=["no-title", "empty", "too-long", "done-not-bool", "not-object"],
)
def test_create_422(client, body, error_type, field) -> None:
    response = client.post("/notes", json=body)
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["type"] == error_type
    if field:
        assert error["loc"] == ["body", field]
```

Every row is a separate test in the report. Running `pytest -v`:

```text
tests/integration/test_validation.py::test_create_422[no-title] PASSED
tests/integration/test_validation.py::test_create_422[empty] PASSED
tests/integration/test_validation.py::test_create_422[too-long] PASSED
tests/integration/test_validation.py::test_create_422[done-not-bool] PASSED
tests/integration/test_validation.py::test_create_422[not-object] PASSED
tests/integration/test_validation.py::test_list_filters[-titles0] PASSED
tests/integration/test_validation.py::test_list_filters[?search=\u043c\u043e\u043b\u043e\u043a\u043e-titles1] PASSED
tests/integration/test_validation.py::test_list_filters[?done=true-titles2] PASSED
tests/integration/test_validation.py::test_list_filters[?done=false&limit=1&skip=1-titles3] PASSED
tests/integration/test_validation.py::test_note_1_per_user[1-olena-200] PASSED
tests/integration/test_validation.py::test_note_1_per_user[2-taras-404] PASSED
```

You can see what `ids=` is for: without them pytest escapes Cyrillic in the name (`\u043c…`) and numbers the rows (`titles0`). Short Latin `ids` read better.

## Step 3. The inspector's checklist: coverage { #coverage }

??? question "Think: 48 tests are green. How do you find out which part of the code they ran at all?"
    You have to record, while the tests run, which lines were executed. `coverage.py` does this; the `pytest-cov` plugin turns it on with the `--cov` flag. A line that no test executed has been checked by nobody: anything may be there.

A run at step 2, with branches (`--cov-branch`):

```text
$ pytest --cov=notes_app --cov-branch --cov-report=term-missing -q
Name                            Stmts   Miss Branch BrPart  Cover   Missing
---------------------------------------------------------------------------
notes_app/cache.py                 67      3      4      1    94%   39-41
notes_app/request_log.py           65      1     10      2    96%   40->48, 97
notes_app/routers/users.py         15      1      2      1    88%   24
notes_app/tables.py                19      2      0      0    89%   42, 54
---------------------------------------------------------------------------
TOTAL                             454      7     36      4    98%
```

(Files with 100% are not shown here.) How to read the `Missing` column:

- `24` in `users.py` is the line `raise HTTPException(status_code=409, …)`. No test checked registration with a taken name.
- `39-41` in `cache.py` is the branch "`REDIS_URL` is set": the tests always went through fakeredis.
- `97` in `request_log.py`: service pages (`/openapi.json`) are not logged. Nobody checked that either.
- `40->48` is a **branch**: from line 40 (`if not logger.handlers:`) execution never jumped straight to 48, that is, the condition was never false. Without `--cov-branch` you do not see it: all the lines were executed, but one of the two paths was not.
- `42, 54` are the `__repr__` of the tables: a string for debugging, it does not change the behavior of the API.

The settings are in `.coveragerc`, so that you do not write the flags every time:

```ini title="test_03_coverage/.coveragerc"
[run]
source = notes_app
# count not only lines but also if branches: "was there a case when the condition was false?"
branch = True

[report]
show_missing = True
skip_covered = True
# less than this and pytest ends with an error (a red cross in CI)
fail_under = 100
# __repr__ is a string for debugging, it does not change the behavior of the API
exclude_also =
    def __repr__
# runs once on import; the other branch only when the module is imported again
partial_branches =
    if not logger.handlers:
```

`exclude_also` and `partial_branches` are **honest** exceptions: each comes with an explanation of why it does not need testing. An exception without an explanation is a way of cheating the checklist.

### We add tests from the report and find a flaw { #found-bug }

```python title="test_03_coverage/tests/integration/test_gaps.py (fragment)"
def test_username_taken_409(client) -> None:                       # routers/users.py: the "name is taken" branch
    r = client.post("/users", json={"username": "olena", "password": "інший-пароль"})
    assert r.status_code == 409
    assert r.json() == {"detail": "Ім'я olena вже зайняте"}


def test_docs_pages_not_logged(client) -> None:                     # request_log.py: we skip service pages
    # The log writes through its own logger (propagate=False), so caplog does not see it: we add our own handler
    printed = io.StringIO()
    handler = logging.StreamHandler(printed)
    logger.addHandler(handler)
    try:
        client.get("/openapi.json")
        client.get("/health")
    finally:
        logger.removeHandler(handler)
    printed = printed.getvalue()
    assert "GET /openapi.json" not in printed
    assert "──► GET /health" in printed
```

The second test was only supposed to cover line 97. But it failed, and not on `/openapi.json` but on `/health`: the log was silent altogether. The run (with the `env.py` from step 2):

```text
$ pytest -q tests/integration/test_gaps.py
E       AssertionError: assert '──► GET /health' in ''
1 failed, 1 passed in 0.49s
```

The cause is in `migrations/env.py`. The `db_path` fixture runs migrations from code, in the same process. `env.py` sets up logging from `alembic.ini` through `logging.config.fileConfig`, and that by default **disables all loggers already created**, `notes.requests` among them. When migrations are run by a command in the terminal you do not notice it, because that is a separate process. But when they run from code (tests, migrations at server startup), the request log silently disappears. The fix is one argument:

```python title="test_03_coverage/migrations/env.py (fragment)"
    # disable_existing_loggers=False: otherwise a migration run from code (tests, conftest) disables
    # the loggers already created, and the request log notes.requests goes silent. Found by test_docs_pages_not_logged.
    fileConfig(config.config_file_name, disable_existing_loggers=False)
```

The coverage report pointed at a line without a test, and the test showed that this part of the code did not work the way we thought. That is what coverage is for.

The branch "`REDIS_URL` is set" is checked by a unit test with `monkeypatch`: it replaces `Redis.from_url` for the duration of the test, and what gets checked is **our** code (it read the variable and passed on the address), not the redis library:

```python title="test_03_coverage/tests/unit/test_redis_url.py (fragment)"
def test_get_redis_uses_url(monkeypatch) -> None:
    calls = []
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)

    def fake_from_url(url: str, **options):
        calls.append((url, options))
        return fake

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setattr(cache.Redis, "from_url", fake_from_url)

    dependency = cache.get_redis()                  # a generator: before yield is startup, after it is shutdown
    assert next(dependency) is fake
    assert calls == [("redis://localhost:6379/15", {"decode_responses": True})]
    dependency.close()                              # finally: client.close()
```

```text
$ pytest --cov -q
Name    Stmts   Miss Branch BrPart  Cover   Missing
---------------------------------------------------
TOTAL     450      0     36      0   100%

16 files skipped due to complete coverage.
Required test coverage of 100.0% reached. Total coverage: 100.00%
51 passed in 21.38s
```

### 100% is not yet "no bugs" { #coverage-lies }

??? question "Think: coverage is 100%. We remove `owner_id` from the cache key — the same flaw as in chapter 16. What will coverage show?"
    The same 100%. Coverage counts which lines **were executed**, not whether they work correctly. The line `return f"notes:list:v{version}:" + …` is executed just like the correct one.

Let us check on a temporary copy of `test_03_coverage`: in `cache.py` we replace `f"notes:{self.owner_id}:list` with `f"notes:list`. Running it:

```text
$ pytest --cov -q
TOTAL     450      0     36      0   100%
Required test coverage of 100.0% reached. Total coverage: 100.00%
FAILED tests/integration/test_notes.py::test_each_user_sees_only_own_notes - ...
FAILED tests/integration/test_overrides.py::test_cache_keys_visible - Asserti...
FAILED tests/unit/test_cache_and_limits.py::test_cache_key_has_owner_and_ignores_param_order
FAILED tests/unit/test_cache_and_limits.py::test_invalidate_only_own_version
4 failed, 47 passed in 15.79s
```

Coverage noticed nothing, but **four `assert`s** did. Here is what the first of them sees:

```text
E       AssertionError: assert ['Купити моло...звонити мамі'] == ['Купити корм коту']
E         At index 0 diff: 'Купити молоко' != 'Купити корм коту'
```

Taras got Olena's list from the cache. Coverage shows where the tests **did not reach**. Whether they **check anything** where they did reach is decided only by `assert`. What we did by hand ("break the code: does a test fail?") is automated by [mutation testing](../07_testing/quality.md#mutation).

## Step 4. A real Redis and a pipeline { #ci }

??? question "Think: fakeredis is an imitation. What may it not do the way a real Redis does?"
    Anything that depends on a real server: the exact lifetime of keys, new commands and flags (for example, `EXPIRE … NX`), behavior under load. An imitation is only as faithful as its authors have managed to repeat Redis. So it is worth running the same tests on a real server at least now and then.

### The same tests on a real Redis { #real-redis }

The application can already take `REDIS_URL`. But there is one real Redis for all the tests: the limit counter from an earlier test would give `429` to the next one. So before every test the database is cleared (`FLUSHDB`), and only database `/15`, so as not to wipe development data by accident. The assert message says "for tests use only Redis database /15: FLUSHDB erases everything":

```python title="test_04_ci/tests/conftest.py (fragment)"
@pytest.fixture(autouse=True)
def clean_real_redis() -> None:
    url = os.environ.get("REDIS_URL")
    if url:
        assert url.rstrip("/").split("/")[-1] == "15", "для тестів — лише база Redis /15: FLUSHDB стирає все"
        from redis import Redis

        with Redis.from_url(url) as client:
            client.flushdb()
```

Two tests make sense only on a real server: they are marked with `skipif` and are skipped without `REDIS_URL` (the reason says "`REDIS_URL` is needed: a real Redis"):

```python title="test_04_ci/tests/integration/test_real_redis.py (fragment)"
pytestmark = pytest.mark.skipif(not os.environ.get("REDIS_URL"), reason="потрібен REDIS_URL — справжній Redis")


def test_window_really_expires(real) -> None:
    limiter = RateLimiter(real, limit=1, window=1)
    assert limiter.hit("1.2.3.4", "write")[0] is True
    assert limiter.hit("1.2.3.4", "write")[0] is False
    time.sleep(1.1)                                                 # Redis deleted the key itself after EXPIRE
    assert limiter.hit("1.2.3.4", "write")[0] is True
```

The runs: without Redis, with Redis 7 in Docker, and with the wrong database:

```text
$ pytest -q -rs
SKIPPED [1] tests/integration/test_real_redis.py:23: потрібен REDIS_URL — справжній Redis
SKIPPED [1] tests/integration/test_real_redis.py:29: потрібен REDIS_URL — справжній Redis
52 passed, 2 skipped in 19.38s

$ docker compose up -d redis
$ REDIS_URL=redis://localhost:6390/15 pytest --cov -q
16 files skipped due to complete coverage.
Required test coverage of 100.0% reached. Total coverage: 100.00%
54 passed in 22.59s

$ REDIS_URL=redis://localhost:6390/0 pytest -q
E           AssertionError: для тестів — лише база Redis /15: FLUSHDB стирає все
```

### Coverage depends on the environment { #coverage-env }

Before the last test of step 4 appeared, a run with `REDIS_URL` gave different coverage. Here is a run without that test:

```text
$ REDIS_URL=redis://localhost:6390/15 pytest --cov -q
notes_app/cache.py      67      2      4      1    96%   43-44
TOTAL                  450      2     36      1    99%
FAIL Required test coverage of 100.0% not reached. Total coverage: 99.38%
53 passed in 14.60s
```

With `REDIS_URL`, no test goes down the branch "there is no address, so take fakeredis" (`cache.py`, 43–44). Locally it is 100%, in CI 99.38%. A branch chosen by an environment variable has to be checked explicitly:

```python title="test_04_ci/tests/unit/test_redis_url.py (fragment)"
def test_get_redis_without_url_is_fakeredis(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    dependency = cache.get_redis()
    assert isinstance(next(dependency), fakeredis.FakeRedis)
    dependency.close()
```

### CI: tests on every push { #pipeline }

Tests that are run "when you remember" do not protect you. CI (continuous integration) runs them on a GitHub server for every `push` and pull request ([the chapter on CI](../10_docker_and_ci/ci_cd.md)):

```yaml title="test_04_ci/ci/tests.yml (fragment)"
jobs:
  unit:                                   # fast ones: without Redis, an error shows within a minute
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements.txt
      - run: pytest -m unit -q

  integration:                            # the whole application + a real Redis in a service container
    needs: unit                           # only if the fast ones passed
    runs-on: ubuntu-latest
    services:
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
        options: --health-cmd "redis-cli ping" --health-interval 2s --health-retries 10
    env:
      REDIS_URL: redis://localhost:6379/15
    steps:
      # ... checkout, setup-python, pip install, as above
      - run: pytest --cov -q              # all tests + coverage; fail_under = 100 from .coveragerc
```

Everything from this chapter comes together here: the markers split the pipeline into a fast and a slow stage, `services` brings up a real Redis, `REDIS_URL` with `/15` passes the `clean_real_redis` check, and `fail_under` will not let coverage drop. To make the file work, put it into `.github/workflows/tests.yml` of your repository.

## Django: the same, differently { #django }

| What | FastAPI + pytest (this chapter) | Django |
|---|---|---|
| running | `pytest`, `pytest -m unit` | `python manage.py test`, `--tag` / `--exclude-tag` |
| test database | the `db_path` fixture: its own SQLite file + `alembic upgrade head` | `TestCase` creates a test database from migrations itself, each test runs in a transaction that is rolled back |
| shared data | fixtures, `autouse` | `setUp`, `setUpTestData` |
| client | `TestClient(app)` | `Client`, in DRF `APIClient` |
| "log in" without a password | `dependency_overrides[get_current_user]` | `client.force_login(user)`, `APIClient.force_authenticate(user)` |
| switch off a limit or change settings | `dependency_overrides[limit_writes] = lambda: None` | `@override_settings(REST_FRAMEWORK=…)` |
| replace an attribute | `monkeypatch.setattr` | `unittest.mock.patch` |
| table of cases | `@pytest.mark.parametrize` | `self.subTest(...)` in a loop (or pytest-django) |
| coverage | `pytest --cov` | `coverage run manage.py test` → `coverage report` |

The main difference is the same as everywhere in this book. Django gives you a ready-made test database and `force_login`, because it knows its own `User` model and its own ORM. FastAPI knows neither, but it has one general thing: overriding **any** dependency. "Log in", "switch off the limit" and "slip in Redis" are done in one and the same way.

The Django book: [testing Django](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/django_testing_full/), [mocks and patches](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/mocking_and_patching_full/), [REST API tests](https://nikoriak.dev/notes_chat_app/en/tutorials/10_rest_api/testing/).

## Compared between the steps { #diff }

`без README` means "without README".

```text
$ git diff --no-index --stat test_01_layers test_02_overrides          (без README)
 {test_01_layers => test_02_overrides}/notes_app/main.py         | 14 +++----
 {test_01_layers => test_02_overrides}/tests/conftest.py         | 62 +++++++++++++++++++++++++++++
 .../tests/integration/test_overrides.py                         | 44 ++++++++++++++++++++
 .../tests/integration/test_validation.py                        | 46 +++++++++++++++++++++

$ git diff --no-index --stat test_02_overrides test_03_coverage        (без README)
 /dev/null => test_03_coverage/.coveragerc                    | 20 ++++++++++++++++++++
 {test_02_overrides => test_03_coverage}/migrations/env.py    |  4 +++-
 {test_02_overrides => test_03_coverage}/notes_app/main.py    | 20 +++++++++++---------
 {test_02_overrides => test_03_coverage}/requirements.txt     |  1 +
 /dev/null => test_03_coverage/tests/integration/test_gaps.py | 26 ++++++++++++++++++++++++++
 /dev/null => test_03_coverage/tests/unit/test_redis_url.py   | 25 +++++++++++++++++++++++++

$ git diff --no-index --stat test_03_coverage test_04_ci               (без README)
 /dev/null => test_04_ci/ci/tests.yml                          | 35 +++++++++++++++++++++++++++++++
 /dev/null => test_04_ci/docker-compose.yml                    |  8 +++++++
 {test_03_coverage => test_04_ci}/notes_app/main.py            | 22 +++++++++----------
 {test_03_coverage => test_04_ci}/tests/conftest.py            | 15 +++++++++++++
 /dev/null => test_04_ci/tests/integration/test_real_redis.py  | 34 ++++++++++++++++++++++++++++++
 {test_03_coverage => test_04_ci}/tests/unit/test_redis_url.py |  9 ++++++++
```

Over four steps, only the description in `main.py` changed in `notes_app/`. The only change of behavior is `migrations/env.py`, and a test found it.

## Try it { #try }

1. In `test_02_overrides` remove `app.dependency_overrides.clear()` from the `app` fixture and run `pytest -q`. Which tests fail and why exactly those? And if you run only `tests/integration/test_validation.py`?
2. Add the row `({"title": "Хліб", "extra": 1}, ...)` to `test_create_422`. What will the server answer, `422` or `201`? Why?
3. Run `pytest --cov --cov-report=html` and open `htmlcov/index.html`: how is a partially covered branch marked?
4. Break `RateLimiter` so that it does not set `EXPIRE`. Which test fails on fakeredis, and which only on a real Redis?
5. Install `pytest-randomly` and run the tests several times in random order. Are they really independent?

## Check yourself { #questions }

??? question "Why is the `unit` marker put on by a hook in `conftest.py` and not by a decorator in every file?"
    The label depends only on the folder, so one rule in one place replaces dozens of decorators. A new file in `tests/unit/` gets the label by itself, and you cannot forget it.

??? question "Why does the override of `get_redis` have to be set before `client`, while `get_current_user` can be set at any time?"
    `get_redis` has `scope="lifespan"`: it is called once, when `TestClient` starts. An override after startup changes nothing any more. `get_current_user` is called on every request, so it takes the override that is in force at the moment of the request.

??? question "What does `as_user` replace, and what stays real? Why is `404` for Taras then an honest result?"
    Only the answer to the question "who you are" is replaced. The storage with `WHERE owner_id = ?`, the cache and the router are real, so the `404` comes from the same logic as in production.

??? question "Coverage is 100%, and Taras sees Olena's notes. How is that possible?"
    Coverage counts lines executed, not lines checked. A line with a wrong key is executed just like a correct one. Only tests with an `assert` on behavior catch the flaw, such as "Taras sees only his cat food".

??? question "Why did coverage drop to 99.38% with `REDIS_URL`, and why is it good that CI noticed it?"
    Under `REDIS_URL` no test goes down the fakeredis branch, and it stays unchecked. Without `fail_under` in CI we would not have learned that in this environment a part of the code is checked by nobody.

??? question "Why does `clean_real_redis` require database `/15`?"
    `FLUSHDB` erases the whole Redis database. A separate database for tests and a check in the code will not let one careless `REDIS_URL` wipe development data.

## What's next { #next }

**Growth point.** The notes now not only can do everything but also **prove** it with tests on every push. And when every change can be checked with one command, part of the work can be handed to a helper you do not trust blindly: an AI agent, [chapter 18](18_ai_agent.md).

Documentation: [FastAPI: testing](https://fastapi.tiangolo.com/tutorial/testing/), [FastAPI: testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/), [pytest](https://docs.pytest.org/en/stable/), [pytest: fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html), [pytest: parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html), [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/), [coverage.py: branches](https://coverage.readthedocs.io/en/latest/branch.html), [coverage.py: excluding code](https://coverage.readthedocs.io/en/latest/excluding.html).
