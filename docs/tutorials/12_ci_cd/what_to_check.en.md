---
title: "GitHub Actions pytest: Python Matrix, Postgres Service"
description: "Which checks to add to GitHub Actions for Python: pytest on several versions, a PostgreSQL service, minimum versions, alembic check, pip-audit, gitleaks."
---

# GitHub Actions pytest: Python Matrix, Postgres Service

**In short.** Start with `pytest` on the oldest and newest Python versions with a `matrix`. Then add a real database in `services`, `alembic check` for forgotten migrations, `pip-audit` for vulnerable libraries and gitleaks for secrets. Break every check on purpose once to see it red.

> Step 12 · chapter 2 of 4. Code: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) (the jobs `tests`, `min-versions`, `postgres`, `types`, `supply-chain`, `docker`), [`scripts/smoke.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/smoke.sh), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.txt), [`requirements.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.lock), [`.gitleaks.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/.gitleaks.toml).
> Theory: [Part VII. Testing an API](../../07_testing/README.md), [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

> **What you will take away from this chapter.** You will turn every promise of the project ("Python 3.11+", "`fastapi>=0.166`", "works on PostgreSQL", "there are no vulnerabilities in the image") into a separate job that checks it. For each job you will see two things: that it is green on correct code and that it is **red** when the promise is broken. Because a check that nobody has ever seen red may be checking nothing.

## The task { #task }

Locally `pytest -q` passes: 609 tests on SQLite in memory and fakeredis, on the Python and package versions that you have. But `news_hub` promises more:

- the step's `CLAUDE.md`: "Python 3.11+";
- `requirements.txt`: `fastapi>=0.166`, `pydantic>=2.14`, `sqlalchemy[asyncio]>=2.1.10`, `PyJWT>=2.6`…: "works with these versions and newer";
- in production there is PostgreSQL and a real Redis, the database schema comes from Alembic migrations, not from `create_all`;
- the image holds exactly the packages that were checked, without known vulnerabilities; git has no real secret, not even in old commits;
- the user sees not functions but a built image behind nginx.

??? question "Think: “everything works for me”. How many of the five promises above does your local `pytest -q` check?"
    Honestly, none of them completely. It checks the code on **one** Python (yours), with the **newest** packages (which you installed), on **SQLite** and **fakeredis**, without an image and without nginx. It does not know what is in the git history and does not ask a vulnerability database. Each of these promises needs a separate check in a separate environment.

Every promise has to be checked by a separate job.

## The idea: a technical inspection, not "it starts" { #idea }

A car that starts in your garage has not yet passed inspection. An inspection checks what you cannot see from the driver's seat: the brakes on a wet road, the headlights in the dark, the exhaust on a test rig, the body number in the register. Each item is a separate rig, and each rig must have shown "failed" at least once, otherwise nobody knows whether it measures anything at all.

In CI:

- **matrix** is the same car on different roads (Python 3.11 and 3.13);
- **`min-versions`** is running on the cheapest fuel that the manual allows (the minimum versions from `requirements.txt`);
- **`postgres`** is a real road instead of a simulator (PostgreSQL and Redis instead of SQLite and fakeredis);
- **`types`** is checking the drawings (`mypy --strict`);
- **`docker` + smoke** is a test drive of the whole car (the image and the stack through nginx);
- **`supply-chain`** is comparing the parts with the register of recalls (lock, vulnerabilities, secrets in the history).

## Tests without a list { #test-list }

The workflow of the Django book ([chapter 1](triggers.md#start)) lists the test modules by hand: `manage.py test notes_app.tests.test_models notes_app.tests.test_services …`. A new test file does not get into CI until someone remembers to add it to the list, and CI will silently not run it. And the `coverage run manage.py test …` right after it is a **second** full run of the same tests: twice as long, no new knowledge.

??? question "Think: you added the file `tests/unit/test_digest.py` with five tests, and the workflow lists the modules by hand. What will CI show?"
    A green check mark and not a single run of your tests. The list in the workflow does not know about the new file. You see "everything passed" and believe the new tests did too. The worst case is when such a test should have failed.

In `news_hub.yml` pytest finds the tests itself (`testpaths = tests` in `pytest.ini`), there is no list (the comments say "fast ones first: they fail in seconds" and "all of them: SQLite in memory + fakeredis + the Telegram twin + FakeLLM"):

```yaml title="news_hub.yml → job tests"
      - run: pip install -r requirements-dev.txt
      - run: pytest -m unit -q        # fast ones first: they fail in seconds
      - run: pytest -q                # all: SQLite in memory + fakeredis + the Telegram twin + FakeLLM
```

Here the unit tests really run twice, but on purpose: 321 fast tests (7–13 s in a local run) fail before the integration tests even start, and the first cause is visible in the log at once. You saw how this looks in [`ci_by_hand.py --break`](triggers.md#plain-python): `3 failed` in 9 seconds, and the full one-minute run never even began. When you need coverage, do it with one run (`pytest --cov=news_hub`), not a separate repeat.

## The map of jobs { #jobs }

| Job (name in the PR) | What it does | What it catches |
|---|---|---|
| `pytest · Python 3.11` / `pytest · Python 3.13` (matrix) | `pytest -m unit`, then `pytest` | code that works only on new (or only on old) Python, and packages that are installed in different versions for different Pythons |
| `pytest · мінімальні версії (Python 3.11)` ("minimum versions") | `uv pip install --resolution lowest-direct`, `pytest` | untrue lower bounds in `requirements.txt` |
| `pytest і Alembic · PostgreSQL 16 + Redis 7` | `alembic upgrade head`, `alembic check`, `pytest` | differences between SQLite and PostgreSQL, fakeredis and Redis; a changed model without a migration |
| `mypy --strict` | `mypy --strict news_hub` | type errors |
| `залежності й секрети` (`supply-chain`, "dependencies and secrets") | the lock matches `requirements.txt`; `pip-audit` on the lock; gitleaks over the whole git history | an outdated lock, a package with a known vulnerability, a secret in a commit ([below](#supply-chain)) |
| `образ і smoke-тест Compose` ("image and Compose smoke test") | `pytest -m docker`, `make_env.py`, `smoke.sh` | the built system does not work: the image (step 10) and the stack through nginx (step 11) |
| `публікація образу в ghcr.io` ("publishing the image to ghcr.io") | only a push to `main` | — (this is CD, [chapter 4](permissions_and_publish.md#publish)) |

## Two Python versions { #matrix }

```yaml title="news_hub.yml → job tests"
    strategy:
      fail-fast: false               # 3.11 failed: still find out about 3.13
      matrix:
        python: ["3.11", "3.13"]
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: ${{ matrix.python }}
          cache: pip
          cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt
```

One job, two runs: `3.11` is the oldest version the project promises, `3.13` the newest. The image runs on a third one, `python:3.12-slim` (`Dockerfile`), and a separate `docker` job checks it.

??? question "Think: why `fail-fast: false`? If 3.11 failed, the PR will not be merged anyway."
    To know **where exactly** the problem is. With `fail-fast: true` (the default) a failure of 3.11 would cancel 3.13, and you would not know whether it is broken on both versions (a bug in the code) or only on the old one (an incompatibility with Python 3.11). These are different fixes.

A matrix checks not only the syntax of the language. The same `pip install -r requirements-dev.txt` on different Pythons may install **different** packages: a package that requires a newer Python is silently replaced by its older branch on an old one. A local run on 2026-12-16 (a Linux copy of the step, `uv`):

| | Python 3.11.17 | Python 3.13.17 |
|---|---|---|
| `fastapi`, `pydantic`, `sqlalchemy` | 0.168.1, 2.14.4, 2.1.10 | 0.168.1, 2.14.4, 2.1.10 |
| `uvicorn`, `aiogram` | 0.58.0, 3.34.0 | 0.58.0, 3.34.0 |
| `pytest -m unit -q` | 321 passed, 296 deselected in 6.49s | 321 passed, 296 deselected in 6.29s |
| `pytest -q` | **hangs** (see below) | 609 passed, 8 deselected in 40.14s |

Now the versions coincide. Earlier the matrix started from 3.10, and there they diverged: SQLAlchemy 2.1 (`Requires-Python: >=3.11`) silently became the 2.0 branch on 3.10. Then FastAPI (from 0.162.6) and uvicorn (from 0.55) stopped supporting Python 3.10, and the Pydantic ecosystem began to require newer versions. Keeping 3.10 would mean never getting `max_body_size` (FastAPI 0.164) and the security fixes of SQLAlchemy 2.1.10. So the oldest Python is now 3.11, and the lower bounds in `requirements.txt` are raised to these versions.

!!! warning "What the matrix found right now: Python 3.11 and the newest packages"
    The full run on Python 3.11.17 with the newest packages (aiogram 3.34.0, aiohttp 3.14.5, pytest 9.2.0,
    pytest-asyncio 1.5.0) **did not finish** in the local check: it stops at one test and waits forever (`код` in the output means "exit code").

    ```text
    $ timeout 30 pytest -q tests/integration/test_telegram_webhook.py::test_wrong_token_does_not_stop_api; echo "код: $?"
    Terminated
    код: 124
    $ pytest -q tests/integration/test_telegram_webhook.py --deselect …::test_wrong_token_does_not_stop_api
    9 passed, 1 deselected in 1.66s
    ```

    On Python 3.13 with the same versions this test passes, and on 3.11 with the **minimum** versions (the `min-versions` job, below)
    it does too. So the hang appears only in the combination "old Python + new packages", which is exactly what a matrix is for.
    In CI the job `pytest · Python 3.11` would wait until `timeout-minutes: 15` and turn red on timeout
    ([chapter 3](order_and_parallel.md#waves)). The code of the step was not changed for this page; the cause still has to be found
    (the test leaves the bot's `lifespan` with a wrong token, and on 3.11 something in the shutdown does not return control).

## Minimum versions { #min-versions }

`requirements.txt` promises `fastapi>=0.166`: "works with 0.166 and newer". But CI, like you, installs the **newest** versions, so nobody ever checks the lower bound. It is true on the day it was written down, and then the code starts using a newer API, and the bound quietly lies.

??? question "Think: who suffers from an untrue lower bound if neither you nor CI ever installs it?"
    Someone who already has an older version: another project in the same environment, a distribution with packages from a repository, a colleague with a year-old virtual environment. `pip install` sees that `PyJWT 2.4` satisfies `>=2.4`, updates nothing, and the code breaks for them, not for you.

[`uv`](https://docs.astral.sh/uv/) can install exactly the lowest allowed versions (the comments in the file say: "lowest-direct: every dependency from requirements.txt is the lowest allowed version; this checks that the lower bounds are true, not only that it works with the newest ones"):

```yaml title="news_hub.yml → job min-versions"
  min-versions:
    name: pytest · мінімальні версії (Python 3.11)
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v5
      - uses: astral-sh/setup-uv@v6
      # lowest-direct: every dependency from requirements.txt is the lowest allowed version (>=…).
      # This checks that the lower bounds in requirements.txt are true, not only "works with the newest ones now".
      - run: uv venv --python 3.11 .venv
      - run: uv pip install --resolution lowest-direct -r requirements-dev.txt
      - run: .venv/bin/pytest -q
```

`lowest-direct` means the lowest versions of the **direct** dependencies (those in `requirements*.txt`); their own dependencies are the newest compatible ones. Python is also the oldest, 3.11.

### The result: the bounds are true { #min-versions-result }

The same commands locally (2026-12-16):

```text
$ uv venv --python 3.11 .venv
$ uv pip install --resolution lowest-direct -r requirements-dev.txt
 + aiogram==3.32.0
 + aiohttp==3.10.10
 + alembic==1.13.0
 + anthropic==2.19.0
 + bcrypt==4.0.0
 + fakeredis==2.26.0
 + fastapi==0.166.0
 + google-genai==1.39.0
 + httpx==0.28.1
 + mypy==1.10.0
 + pydantic==2.14.0
 + pyjwt==2.6.0
 + pytest==8.2.0
 + redis==5.0.1
 + sqlalchemy==2.1.10
 + starlette==1.10.0
 + uvicorn==0.30.0
$ .venv/bin/pytest -q
609 passed, 8 deselected, 1 warning in 48.24s
```

(Only the lines of direct dependencies are shown; `pytest` is 8.2.0 and not 8.0, because `pytest-asyncio` 0.24 requires that. The bound `aiogram>=3.32` also comes from such a run: `aiogram` up to and including 3.31 requires `pydantic<2.14`, and with `pydantic>=2.14` `uv` installs 3.32 anyway, so a bound of 3.15 would promise what never happens. The one warning is ``PydanticDeprecatedSince212`` in `google/genai/types.py` of version 1.39: an old library uses an API deprecated in Pydantic 2.12; it does not fail the tests.)

### The result: a bound lies { #min-versions-broken }

Does the job catch a real problem? In the comment next to `PyJWT` in `requirements.txt` there are two versions: 2.4, "algorithm substitution fixed", and 2.6, "rejects a token from the future". In a copy of the step lower the bound to `PyJWT>=2.4`; it looks safe, the critical fix is there (the comment in the output says "in a new .venv"):

```text
$ uv pip install --resolution lowest-direct -r requirements-dev.txt     # у новому .venv
 + fastapi==0.166.0
 + pyjwt==2.4.0
$ .venv/bin/pytest -q
…
FAILED tests/unit/test_security.py::test_clock_skew_is_tolerated_but_limited
1 failed, 608 passed, 8 deselected, 1 warning in 51.59s
```

In the output below, the Ukrainian docstring says: "The clock of whoever signed is a little ahead (another container, WSL): we accept the token; far ahead: we do not."

```text
    def test_clock_skew_is_tolerated_but_limited() -> None:
        """Годинник того, хто підписав, трохи попереду (інший контейнер, WSL) — токен приймаємо; далеко попереду — ні."""
        soon = create_access_token(SETTINGS, "admin", now=datetime.now(timezone.utc) + timedelta(seconds=3))
        assert decode_token(SETTINGS, soon)["sub"] == "admin"
        future = create_access_token(SETTINGS, "admin", now=datetime.now(timezone.utc) + timedelta(minutes=5))
>       with pytest.raises(jwt.ImmatureSignatureError):
E       Failed: DID NOT RAISE <class 'jwt.exceptions.ImmatureSignatureError'>
```

PyJWT 2.4 accepts a token issued "5 minutes from now" (the `iat` field is in the future): the `iat` check was added later. The ordinary jobs with `>=2.4` would stay green: they install the newest PyJWT. Only `min-versions` would turn red. Hence the rule in the step's `CLAUDE.md` (in Ukrainian): "The lower bound in `requirements.txt` is real: CI installs exactly it. Raised the dependency's API, raise the bound."

??? question "Think: and what if you lower the FastAPI bound to `fastapi>=0.163` (`max_body_size` appeared in 0.164)? What will `min-versions` show?"
    A check: `uv` still installed `fastapi==0.166.0`, and `609 passed, 8 deselected`. The reason is `requirements-dev.txt`: it has `fastapi[standard]>=0.166` (for the `fastapi dev` command), and the lowest version that satisfies **both** bounds is 0.166. The job installs `requirements-dev.txt`, so it no longer checks the FastAPI bound in `requirements.txt` separately: the dev file "covers" it.

    For the image this is harmless: it installs `requirements.lock` (below), and FastAPI is newer there. But the conclusion is general: `lowest-direct` checks the lowest version that **can really be installed from all the files together**. If the same dependency is written in two files with different bounds, nobody checks the truth of the lower one.

## PostgreSQL and Redis in `services` { #postgres }

By default the tests run on SQLite in memory and fakeredis: fast, without servers. But production is PostgreSQL and Redis, and the difference is real: database types and constraints, transactions, and fakeredis does not give control back to the event loop, so there are never concurrent requests on it and it will not show a race in the rate limit (`tests/integration/test_async_api.py`). So one job starts real servers (the comment says "a throwaway CI database that lives for minutes; not a secret"):

```yaml title="news_hub.yml → job postgres"
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: news_hub_test
          POSTGRES_USER: news
          POSTGRES_PASSWORD: news         # a throwaway CI database that lives for minutes; not a secret
        ports: ["5432:5432"]
        options: >-
          --health-cmd pg_isready
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping"
          --health-interval 5s
          --health-timeout 3s
          --health-retries 10
    env:
      TEST_DATABASE_URL: postgresql+asyncpg://news:news@localhost:5432/news_hub_test
      TEST_REDIS_URL: redis://localhost:6379/15
      DATABASE_URL: postgresql+asyncpg://news:news@localhost:5432/news_hub_test
```

- `options: --health-cmd …`: GitHub waits until the container becomes `healthy`, and only then starts the job steps. Without this the first test could knock at a database that is still starting. It is the same rule as `condition: service_healthy` in Compose ([step 11](../11_compose_deploy/startup_order.md#change)).
- `TEST_DATABASE_URL` and `TEST_REDIS_URL` are read by `tests/integration/conftest.py` (step 5): without them it is SQLite and fakeredis. Redis database 15 is cleared before every test.
- `DATABASE_URL` is for Alembic: `migrations/env.py` takes the address from `news_hub.db.DATABASE_URL` (step 3).

??? question "Think: the password `news` is written in the workflow as plain text. Why is this fine here but not in the `.env` of step 11?"
    This database lives for a few minutes on a throwaway CI machine, has no ports to the internet and no data worth stealing, and is destroyed together with the machine. The password protects nothing here; it is needed only because the PostgreSQL image does not start without it. The password of the production database protects real data, so it lives only in the `.env` on the server.

### `alembic check`: a model without a migration { #alembic-check }

The step name in the file below means "migrations on a clean database and a check that the models match the migrations":

```yaml
      - name: міграції на чистій базі й перевірка, що моделі збігаються з міграціями
        run: |
          alembic upgrade head
          alembic check
      - run: pytest -q
```

`alembic upgrade head` on a clean database checks that all migrations 0001–0010 pass one after another. `alembic check` compares the schema after the migrations with the models in `tables.py`: if the model has something the migrations do not create, it is an error.

Locally with PostgreSQL 16 and Redis 7 in containers (the lines `Context impl`, `setting up autogenerate plugin` and `Detected sequence …` are removed):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
$ alembic check
No new upgrade operations detected.
$ pytest -q
609 passed, 8 deselected in 89.49s (0:01:29)
```

And now "we forgot the migration": in a copy of the step we add a column to `NewsRow` and write no migration.

```python title="news_hub/tables.py (change in the copy)"
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author: Mapped[str | None] = mapped_column(String(100))      # a new column, there is no migration
```

??? question "Think: the column is in no migration. How many of the 609 tests will fail?"
    None; the output is below. The test databases are created not by migrations but from the models, so the column appears in them by itself.

The comments in this output say "SQLite in memory, as by default" and "a clean PostgreSQL 16":

```text
$ pytest -q                                   # SQLite у пам'яті, як за замовчуванням
609 passed, 8 deselected in 42.65s
$ alembic upgrade head && alembic check       # чиста PostgreSQL 16
INFO  [alembic.autogenerate.compare.tables] Detected added column 'news.author'
ERROR [alembic.util.messaging] New upgrade operations detected: [('add_column', None, 'news', Column('author', String(length=100), table=<news>))]
FAILED: New upgrade operations detected: [('add_column', None, 'news', Column('author', String(length=100), table=<news>))]
$ echo $?
255
```

All 609 tests are green: the test databases are created from the models (`Base.metadata.create_all`), so the column is there. In production, though, `migrate` (step 11) makes the schema, and the database will not understand the very first insert with `author`. Only `alembic check` sees this error. The fix is `alembic revision --autogenerate -m "…"` and reading the migration with your own eyes (the step's `CLAUDE.md`).

## `mypy --strict` { #types }

```yaml title="news_hub.yml → job types"
      - run: pip install -r requirements-dev.txt
      - run: mypy --strict news_hub
```

```text
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

A separate job, not a step in `tests`: a type error and a failed test are different causes, and the PR shows them as separate lines. Besides, mypy is the slowest of the local checks: in [`ci_by_hand.py`](triggers.md#plain-python) with `--no-incremental` it took 188 s against 68 s for all the tests. As a separate job it runs in parallel with the tests, not after them ([chapter 3](order_and_parallel.md#waves)).

## The image and a smoke test of the stack { #smoke }

Tests check the code. But the user sees the built system: the image, Compose, nginx, migrations, a real PostgreSQL. The `docker` job checks exactly it (the names mean "image and Compose smoke test", "image tests (step 10)", "`.env` for smoke: random secrets, the admin password is masked in the log", "smoke: the whole stack through nginx (step 11)"):

```yaml title="news_hub.yml → job docker"
  docker:
    name: образ і smoke-тест Compose
    needs: tests                     # build the image only when the code passed the tests
    ...
      - run: pip install -r requirements-dev.txt
      - name: тести образу (крок 10)
        run: pytest -m docker -q
      - name: .env для smoke — випадкові секрети, пароль адміна замасковано в журналі
        run: |
          password="$(openssl rand -hex 16)"
          echo "::add-mask::$password"
          echo "ADMIN_PASSWORD=$password" >> "$GITHUB_ENV"
          ADMIN_PASSWORD="$password" HTTP_PORT=8080 python scripts/make_env.py
      - name: smoke — увесь стек через nginx (крок 11)
        run: ./scripts/smoke.sh
```

1. **`pytest -m docker`** is the 6 image tests of step 10: there are no `.env`, `tests`, caches or dev dependencies in it; the user is `10001`, the code belongs to root, the `/data` volume to the user; HEALTHCHECK becomes `healthy`; `docker stop` finishes in time; `alembic upgrade head` works on a volume. Locally: `6 passed, 611 deselected in 36.75s`.
2. **`scripts/make_env.py`** makes `.env` from `.env.example`: random `POSTGRES_PASSWORD` and `JWT_SECRET`, the bcrypt hash of the admin password, `HTTP_PORT`. The values are in single quotes (the hash contains `$`, step 11). It does not overwrite an existing `.env`. How the password is handled here is in [chapter 4](permissions_and_publish.md#secrets).
3. **`scripts/smoke.sh`** starts the stack and walks the user's path **through nginx**.

The idea of a smoke test is very simple: it is the same [`ci_by_hand.py`](triggers.md#plain-python), only instead of pytest commands there are `curl` requests to a live stack, and instead of "code 0", "the answer is the one we expected". All the logic is a five-line function `check` (the check names are in Ukrainian and are translated in the table below):

```bash title="scripts/smoke.sh (shortened)"
set -euo pipefail
cleanup() { …; docker compose down -v --remove-orphans; }   # always: both on success and on error
trap cleanup EXIT                  # on an error, first ps -a and the logs: they are visible in CI

check() {                          # check "name" expected actual
    if [[ "$2" != "$3" ]]; then
        echo "✗ $1: очікували $2, отримали $3" >&2
        exit 1
    fi
    echo "✓ $1"
}

docker compose up -d --build --wait --wait-timeout 180

check "готовність через nginx" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/health/ready")"
check "nginx відповідає" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/nginx-health")"
token="$(curl -sf -X POST "$base/api/admin/token" … | python3 -c '…["access_token"]')"
check "вхід адміна" true "…"
check "запис без токена" 401 "…"
check "збір зі знімка" 168 "$saved"
check "новини в PostgreSQL" '{"count":168}' "$(curl -sf "$base/api/news/count")"

check "/docs на сервері закрито (DOCS_ENABLED=false)" 404 "$(curl -s -o /dev/null -w '%{http_code}' "$base/docs")"
check "заголовки безпеки через nginx" nosniff \
    "$(curl -s -D - -o /dev/null "$base/api/news/count" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-content-type-options" {print $2}')"
check "nginx без версії" "nginx" \
    "$(curl -sI "$base/nginx-health" | tr -d '\r' | awk -F': ' 'tolower($1)=="server" {print $2}')"

# Step 9: the live feed WebSocket through nginx: a 101 handshake (without Upgrade in nginx it would be 400)
check "WebSocket /ws/news через nginx" 101 "$(curl -s -o /dev/null -w '%{http_code}' --http1.1 --max-time 3 \
    -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
    -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$base/ws/news" || true)"
check "Mini App /app" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/app")"

check "база й Redis без портів назовні" "" "$(docker compose ps postgres redis --format '{{.Ports}}' | grep -- '->' || true)"
echo "smoke: усе гаразд"
```

| Check | What it proves |
|---|---|
| `/health/ready` through nginx → 200 | nginx proxies to api, api sees the database and Redis (step 10) |
| `/nginx-health` → 200 | nginx itself is alive |
| admin login | the hash from `.env` reached api intact: the `$` in quotes was not damaged (step 11) |
| a write without a token → 401 | write protection works behind nginx the same way as in the tests (step 8) |
| scraping from the snapshot → 168, `count` → 168 | the path request → api → PostgreSQL, the schema from the migrations of the `migrate` service |
| `/docs` → 404 | Compose really passed `DOCS_ENABLED=false` (step 11): there is no API map on the server. The test `test_docs_enabled` checks only the function, not `docker-compose.yml` |
| `X-Content-Type-Options: nosniff` through nginx | the application's security headers ([step 8](../08_security/admin_jwt.md#security-headers)) reach the client: nginx does not lose or overwrite them |
| `Server: nginx` without a version | `server_tokens off` in `nginx.conf` works (step 11) |
| the WebSocket `/ws/news` → 101 | nginx passes `Upgrade` and `Connection` (a separate `location /ws/`): the live feed of step 9 also works behind a proxy |
| `/app` → 200 | the Telegram Mini App (step 9) is served through nginx |
| database and Redis without ports | `docker-compose.yml` did not open them to the outside (step 11) |

??? question "Think: `Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==` is written right in the script. Is it a secret?"
    No. It is a sample key from the WebSocket standard itself (RFC 6455): the client sends any 16 random bytes in base64, and the server proves in the answer that it understood the protocol. This string gives no protection. But a secret scanner sees "a long base64 in a header" and has the right to suspect an API key, so the string is written into the allowlist of `.gitleaks.toml` ([below](#supply-chain-result)).

A local run (a Linux copy of the step, `COMPOSE_PROJECT_NAME=nh12book`, `HTTP_PORT=18082`, `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10`, so as not to touch other stacks and networks of the machine; in CI the project is called `news_hub`, from `name:` in `docker-compose.yml`):

```text
$ time ADMIN_PASSWORD=… ./scripts/smoke.sh
 ...                                          ← docker compose up: postgres, redis — Healthy; migrate — Exited; api, nginx — Healthy
✓ готовність через nginx
✓ nginx відповідає
✓ вхід адміна
✓ запис без токена
✓ збір зі знімка
✓ новини в PostgreSQL
✓ /docs на сервері закрито (DOCS_ENABLED=false)
✓ заголовки безпеки через nginx
✓ nginx без версії
✓ WebSocket /ws/news через nginx
✓ Mini App /app
✓ база й Redis без портів назовні
smoke: усе гаразд

real	0m42.969s
```

The security headers are checked on an ordinary `GET`: `curl -s -D - -o /dev/null` prints the headers and throws away the body. The first version of the check used `curl -sI`, that is, `HEAD`, and `/api/news/count` answers `405 Method Not Allowed` to `HEAD`. The check passed because the headers are there on an error too, but it looked at a different response from the one a client gets. For `/nginx-health` `curl -sI` stayed: nginx itself answers there, and it accepts `HEAD`.

After it `docker ps -a` shows no `nh12book-*` containers, and there are no volumes either: `trap cleanup EXIT` removed them with `down -v`.

### The result: smoke catches what tests do not see { #smoke-catches }

In a copy of the step we open the database port "for convenient debugging":

```yaml title="docker-compose.yml (change in the copy)"
  postgres:
    ...
    ports: ["127.0.0.1:55452:5432"]
    networks: [backend]
```

??? question "Think: the port is open only on `127.0.0.1`, not to the whole world. Should smoke fail because of it?"
    It should, and this is a deliberate decision. For a working machine `127.0.0.1` is fine (that is how it is done in `docker-compose.dev.yml`). But `docker-compose.yml` is the file for the server, and the rule of step 11 for it is simple: the database and Redis have no `ports` at all. The check does not weigh "how dangerous" it is: it catches any deviation from the rule before it becomes a habit.

The line `--- smoke впав (код 1): стан і журнали ---` in the output means "smoke failed (code 1): state and logs":

```text
✓ готовність через nginx
✓ nginx відповідає
✓ вхід адміна
✓ запис без токена
✓ збір зі знімка
✓ новини в PostgreSQL
✓ /docs на сервері закрито (DOCS_ENABLED=false)
✓ заголовки безпеки через nginx
✓ nginx без версії
✓ WebSocket /ws/news через nginx
✓ Mini App /app
✗ база й Redis без портів назовні: очікували , отримали 127.0.0.1:55452->5432/tcp
--- smoke впав (код 1): стан і журнали ---
NAME                  IMAGE                COMMAND                  SERVICE    CREATED          STATUS                      PORTS
nh12book-api-1        news_hub:12          "uvicorn news_hub.ap…"   api        30 seconds ago   Up 21 seconds (healthy)     8000/tcp
nh12book-migrate-1    news_hub:12          "alembic upgrade head"   migrate    31 seconds ago   Exited (0) 22 seconds ago
nh12book-nginx-1      nginx:1.27-alpine    "/docker-entrypoint.…"   nginx      30 seconds ago   Up 16 seconds (healthy)     0.0.0.0:18082->80/tcp, [::]:18082->80/tcp
nh12book-postgres-1   postgres:16-alpine   "docker-entrypoint.s…"   postgres   31 seconds ago   Up 30 seconds (healthy)     127.0.0.1:55452->5432/tcp
nh12book-redis-1      redis:7-alpine       "docker-entrypoint.s…"   redis      31 seconds ago   Up 30 seconds (healthy)     6379/tcp
```

The exit code is 1. None of the 609 tests sees this: they do not read `docker-compose.yml`. And on an error `cleanup` first prints `docker compose ps -a` and the logs: in CI this is the first thing you read in a red job.

## Dependencies and secrets: the `supply-chain` job { #supply-chain }

**The task.** All the jobs above check **our** code. But the image also holds 68 packages of others, and `requirements.txt` with `>=` does not say exactly which versions got in: today some, after a new release on PyPI others, and the image built in `publish` may differ from the one checked in `docker`. We learn about a vulnerability in a package that is in the image only by chance. And a secret that was once committed and "removed" by the next commit stays in the git history, and in every clone.

**The idea.** The recipe says "top-grade flour": that is `requirements.txt`. In the warehouse there is a specific sack with a batch number: that is the lock. It is the sack that gets checked: is this the batch in the waybill (the hash), has it been recalled (a vulnerability database). And the warehouse journal is checked from the first page, because a torn-out page stays in the copies of the journal (the git history).

### Lock: exact versions and hashes { #lock }

**The change.** Next to `requirements.txt` there is `requirements.lock`, generated by `uv`:

```bash
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
```

```text title="requirements.lock (fragment)"
# This file was autogenerated by uv via the following command:
#    uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
aiofiles==25.1.0 \
    --hash=sha256:… \
    --hash=sha256:…
    # via aiogram
…
soupsieve==2.10 ; python_full_version < '3.11.5' \
…
soupsieve==4.1.4 ; python_full_version >= '3.11.5' \
…
```

It has 69 entries for 68 packages: the direct dependencies **and** the dependencies of dependencies, each with an exact version and the sha256 of every allowed file (a wheel for each platform, an sdist). There are other markers too: `async-timeout==5.0.1 ; python_full_version < '3.11.3'` (on newer 3.11 it is already built in), a package only for `emscripten` (Python in a browser). And the image now installs the lock:

```dockerfile title="Dockerfile (fragment)"
#    Step 12: not requirements.txt (">=" ranges: one version today, another tomorrow) but requirements.lock:
#    exact versions of all packages with the dependencies of dependencies and the sha256 of every file. --require-hashes:
#    a package substituted on PyPI or on the way will not install. To update: uv pip compile (the command is in the file).
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
```

- **`--require-hashes`**: pip installs a file only if its sha256 is in the lock. A package substituted on a mirror, on PyPI (you cannot upload the same version again, but you can add a new file to it) or on the way will not install: the hash will not match.
- **`--universal --python-version 3.11`** makes a lock for **all** platforms and Python versions the project promises, starting from 3.11, not only for the machine where it was generated. Where the versions have to differ, `uv` writes both with a marker: `soupsieve` above has two entries (4.x requires Python ≥ 3.11.5, for early 3.11 it stays at 2.10), the same reason why SQLAlchemy 2.0 / 2.1 once diverged in the [matrix](#matrix). The image on `python:3.12-slim` takes the line with `>= '3.11.5'`. A lock generated on Python 3.13 without `--universal` would simply not install on Python 3.11.0–3.11.4.
- **`requirements.txt` stays with `>=`.** These are different promises: `requirements.txt` says "with which versions `news_hub` works" (a range; `min-versions` checks the lower bounds, `tests` with the newest the upper ones), `requirements.lock` says "what exactly is in the image" (one point in that range). If `requirements.txt` pinned exact versions, `min-versions` and `tests` would check the same thing, and we would learn about an incompatibility with a new release of a dependency only when we updated the lock.
- **The lock is updated deliberately.** `uv pip compile` takes versions from the existing lock and changes it only when `requirements.txt` requires it. To update everything to the newest use `--upgrade`; one package, `--upgrade-package <назва>` (name). The tests in CI install `requirements-dev.txt` (ranges), so they check both the newest versions and the lowest; the lock is what from this range goes into the image.

??? question "Think: the lock fixes versions, while `tests` installs the newest from the range. Does it not turn out that the tests check something other than what is in the image?"
    Partly yes, which is why the image is checked separately by the `docker` job: `pytest -m docker` and smoke work with exactly the image built from the lock. And `tests` and `min-versions` check the edges of the range. Together they give three points: the lowest versions, the newest ones and those in the image.

### The result { #supply-chain-result }

The job consists of three checks (the step names mean "requirements.lock matches requirements.txt", "known vulnerabilities in the image dependencies (pip-audit, the PyPA database)", "secrets in the git history (gitleaks; training values are in .gitleaks.toml)"):

```yaml title="news_hub.yml → job supply-chain"
  supply-chain:
    name: залежності й секрети
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0             # the whole history: a secret removed by the next commit stays in git
      - uses: astral-sh/setup-uv@v6
      - name: requirements.lock відповідає requirements.txt
        # uv takes versions from the existing lock: the file changes only when requirements.txt changed
        run: |
          uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
          git diff --exit-code -- requirements.lock
      - name: відомі вразливості в залежностях образу (pip-audit, база PyPA)
        run: uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
      - name: секрети в історії git (gitleaks; навчальні значення — .gitleaks.toml)
        working-directory: .
        run: >-
          docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo:ro"
          ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner
          --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
```

**1. The lock matches `requirements.txt`.** Someone added a dependency to `requirements.txt` and did not regenerate the lock: the image would be built without it. CI generates the lock again and compares it with the committed one. Locally (2026-12-16) the generated lock matched the committed one byte for byte. In a copy of the step, in a clean git: without changes `git diff --exit-code` is silent and returns 0; add `orjson>=3.10` to `requirements.txt` and generate:

```text
$ uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock -q
$ git diff --exit-code --stat -- requirements.lock
 requirements.lock | 61 +++++++++++++++++++++++++++++++++++++++++++++++++++++++
 1 file changed, 61 insertions(+)
$ echo $?
1
```

Raising a bound that the lock already satisfies (`PyJWT>=2.10` when the lock has a newer one) does not change the lock, and the job is green: both files still tell the truth.

**2. `pip-audit`** compares every version from the lock with the PyPA vulnerability database (Python Packaging Advisory Database). It is the lock that is checked, that is, what is in the image, not what happens to be on the CI machine. `--disable-pip` and `--require-hashes`: pip-audit does not install packages to learn the dependencies, since they are all already in the lock. The version of pip-audit is exact (`==2.10.1`), like everything in CI: a new release of the tool must not change the result without our commit.

```text
$ uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
No known vulnerabilities found
```

When the database is updated and a vulnerability is found in our version, the job turns red **without any code change**, on the next PR. This is how it should be: the fix is `uv pip compile --upgrade-package <пакет>` (package) and a new lock.

??? question "Think: the job turned red although nobody changed anything. Is this a CI bug?"
    No, it is CI doing its work. The code is the same, but the world changed: a version that was considered safe yesterday is known to be vulnerable today. A CI that stayed green would still mean "the image is safe", and that is no longer true.

**3. gitleaks** looks for secrets (API keys, tokens, private keys) with more than a hundred standard rules. `fetch-depth: 0` is the whole history, not only the last commit: a secret "removed" by the next commit stays in git, and everyone who clones the repository sees it. The gitleaks image has an exact version; the repository is mounted read-only (`:ro`), `--redact` hides a found value from the log, because everyone sees the Actions logs of a public repository. From the repository root: `--log-opts` takes all branches except `gh-pages`: it holds only the built book, generated from `main` every time, and the history of that branch is hundreds of megabytes of full copies of the site, so a scan with it does not fit into `timeout-minutes`. The note in the output says that the time at the start of the lines is removed:

```text
$ docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner \
    --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
INF 93 commits scanned.                       ← час на початку рядків прибрано
INF scanned ~20743357 bytes (20.74 MB) in 3.3s
INF no leaks found
```

Without the allowlist, with only the standard rules, it is `WRN leaks found: 15` (the number grows with every new example in the book). All of them are training values that the book shows on purpose: a forged token `alg: none` in `test_admin_api.py` of each of the five steps 8–12, examples of JWTs and secrets on the pages about security and secrets and in the settings example (`settings_demo.py`), the sample WebSocket key from RFC 6455 in `smoke.sh`, and the same lines once more in the built book site in the `gh-pages` branch (`index.html`, `search_index.json`). In `.gitleaks.toml` there are 8 exact lines for them. They are in `.gitleaks.toml` in the repository root (the description means "training values of the book, not secrets"):

```toml title=".gitleaks.toml (fragment)"
[extend]
useDefault = true

[[allowlists]]
description = "навчальні значення книги, не секрети"
regexes = [
  # a JWT with alg: none: the tests check that such a token is rejected (test_admin_api.py, steps 8–12)
  '''eyJhbGciOiJub25lIn0\.eyJzdWIiOiJhZG1pbiIsInJvbGUiOiJhZG1pbiJ9\.''',
  …
]
```

Each value is **an exact line**, not an exception for a whole `tests/` or `docs/` folder: the scanner will still find a real secret put there. That is also why `.gitleaks.toml` is in the `paths` of the workflow triggers: a change of the allowlist is a reason to check everything too.

!!! warning "A new training value means a new allowlist line or a red CI"
    A page of the book that shows the full `JWT_SECRET` of the check stack or another "key-like" string will turn the
    `supply-chain` job red on the next PR. That is why the pages of step 11 show such values shortened (`'…'`).

**`publish` waits for `supply-chain` too.** `needs: [tests, min-versions, postgres, types, supply-chain, docker]`: an image with a package with a known vulnerability, or of a commit with a secret, will not get into the registry ([chapter 3](order_and_parallel.md#needs)).

## A green CI that checks nothing { #or-true }

The most dangerous mistake in a workflow is a step that cannot fail:

```yaml
      - run: pytest || true
```

The command below prints "code after `|| true`":

```text
$ bash -c 'set -e; false || true; echo "після || true код: $?"'
після || true код: 0
```

`|| true` makes the exit code zero whatever the result. The tests can fail as much as they like, CI is green. A green CI that checks nothing is worse than a missing one: people trust it. Just as dangerous are `continue-on-error: true` on a step with tests and `pytest -x … ; echo done` in one `run:` without `set -e`.

??? question "Think: `smoke.sh` also has `|| true`, in the WebSocket and ports checks. Why is it fine there?"
    Because there `|| true` stands **inside** `$(…)`, which only **collects a value** for comparison, and `check` decides "green or red". `curl` on a WebSocket may end with a code ≠ 0 (the connection stays open after `101`, and `--max-time 3` cuts it off), and `grep` without matches ends with code 1; without `|| true`, `set -e` would stop the script before `check` compared the value. The rule: `|| true` is allowed where an explicit check of the result follows, and not on a step that is itself the check.

## The rule { #rule }

!!! tip "Rule"
    Every promise of the project gets its own job: Python versions in a matrix, lower bounds with `uv --resolution lowest-direct`, the production database with `services` with a healthcheck and `alembic check`, types with `mypy --strict`, the built system with image tests and smoke through nginx; what goes into the image with a lock with hashes, `pip-audit` and gitleaks over the whole history. Tests without a hand-written list, one run, without `|| true`. Every check has been seen red at least once. Everything a job does can be run locally with the same commands.

## Summary { #summary }

- pytest finds the tests; the fast `-m unit` ones first, the full run second.
- The 3.11 / 3.13 matrix checks "old Python + new packages"; it is what showed the hang of one test on 3.11.
- `min-versions` (`lowest-direct`) catches untrue lower bounds: `PyJWT>=2.4` → `1 failed`.
- `postgres`: a real PostgreSQL and Redis; `alembic check` catches a model without a migration, which none of the 609 tests sees.
- `docker`: 6 image tests and 12 smoke checks through nginx; smoke catches an open database port.
- `supply-chain`: a lock with hashes, `pip-audit`, gitleaks over the whole history with a targeted allowlist.
- `|| true` on a check step makes CI green forever.

## Check yourself { #self-check }

1. Why is a list of test modules in a workflow a bad idea?
2. What does `min-versions` check, and why do ordinary jobs not see it?
3. Why does `alembic check` find the "forgotten migration" and the 609 tests do not?
4. How does `requirements.lock` differ from `requirements.txt`, and which of them does the image install?
5. Where is `|| true` acceptable, and where is it dangerous?

??? success "Answers"
    1. A new test file does not get into CI until it is added by hand, and the green check mark does not show it.
    2. That the lower bounds in `requirements.txt` are true: it installs the lowest allowed versions. Ordinary jobs install the newest ones, and the old version never appears in them.
    3. The test databases are created from the models (`create_all`), so the column is there. `alembic check` compares the models with the schema that the **migrations** give, as in production.
    4. `requirements.txt` has ranges (what the project works with), the lock has exact versions and hashes of all 68 packages (what exactly is in the image). The image installs the lock with `--require-hashes`.
    5. It is acceptable inside the collection of a value that is then explicitly checked (`check` in `smoke.sh`). It is dangerous on a step that is itself the check (`pytest || true`).

**Next:** [GitHub Actions needs: Job Order and Parallel Jobs](order_and_parallel.md).

**Official documentation:** [GitHub Actions: Service containers](https://docs.github.com/en/actions/tutorials/use-containerized-services/use-docker-service-containers): PostgreSQL and Redis in CI; [mypy](https://mypy.readthedocs.io/en/stable/): type checking.
