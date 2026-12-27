---
title: "alembic downgrade: Test a Migration Rollback in CI"
description: "Why alembic downgrade fails at the worst moment and how to test it in GitHub Actions: a script with upgrade, downgrade base, upgrade, check on PostgreSQL."
---

# alembic downgrade: Test a Migration Rollback in CI { #lab-07 }

**In short.** A migration rollback is tested in advance: `alembic upgrade head`, then `alembic downgrade base`, `upgrade head` again and `alembic check`. Put these four commands into a script and run it as a separate job on PostgreSQL. Then a forgotten `drop_table` stops a pull request, not the recovery of a server.

| | |
|---|---|
| Starting point | [step 12](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd` and `.github/workflows/news_hub.yml` |
| What it trains | a new GitHub Actions job (services, env, `needs`), a shell script for CI, testing a workflow as data, `alembic downgrade` |
| Difficulty | ★★☆ |
| Estimated time | 2 hours |

## Story { #story }

Friday evening. After a release, errors started on the News Hub server, and Dmytro decides to roll back to the previous
version: `alembic downgrade -1`, the old image, a restart. The rollback fails halfway with an error in `downgrade()`, which in
the whole life of the project has not run a single time. Now the database is in a state that neither the new nor the old
version of the app expects.

The CI of step 12 was green on every commit. It honestly checked `upgrade()` on a clean database and that the models match
the migrations. And nobody checked `downgrade()`.

In this lab you will add a job to CI that runs the migrations there and back, and you will do it with a script that you can also run
on your own machine, long before Friday.

## Goal { #goal }

**Problem.** The `postgres` job of step 12 runs `alembic upgrade head` and `alembic check` on a clean database. This checks
`upgrade()` and that the models match the migrations. And `downgrade()` runs nowhere. Break the `downgrade` of migration 0004
by forgetting `op.drop_table('subscriptions')`, and all the jobs of step 12 stay green. You will see the error when
a rollback is needed on the server, that is, at the worst moment.

**Change.** A script `scripts/migrations_roundtrip.sh`: `upgrade head` → `downgrade base` → `upgrade head` →
`alembic check`. A new job `migrations` on PostgreSQL 16 runs exactly this script. `publish` waits for it too.

**Result.** The same script works locally, both on SQLite (a test) and on PostgreSQL. A broken `downgrade` fails the job,
not the rollback on the server.

**Rule.** Treat code that never runs in CI as unchecked. The CI logic lives in a script of the repository that
can also be run locally; the YAML only calls it.

## Where we start { #start }

This lab changes a file in the root of the repository (`.github/workflows/news_hub.yml`), so work in a branch of the repository itself,
not in a copy of the step:

```bash
git switch -c lab-07-migrations
cd steps/12_ci_cd
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

```text
609 passed, 8 deselected in 42.24s
```

## Requirements { #requirements }

1. `scripts/migrations_roundtrip.sh`: `set -euo pipefail`; goes to the root of the step (`cd "$(dirname "$0")/.."`);
   without `DATABASE_URL` it stops with an explanation. Then exactly four commands in this order:
   `alembic upgrade head`, `alembic downgrade base`, `alembic upgrade head`, `alembic check`.
2. A job `migrations` in `.github/workflows/news_hub.yml`:
    - `services.postgres` — `postgres:16-alpine` with `pg_isready` in the healthcheck, as in the `postgres` job;
    - `env.DATABASE_URL` — `postgresql+asyncpg://…` pointing to this database;
    - `timeout-minutes`;
    - a step `run: bash scripts/migrations_roundtrip.sh`. It has to be `bash …`: on NTFS the execute bit of a file is not
      stored in git by itself, and `./scripts/…` would fail with `Permission denied`;
    - pytest is not needed here, so only `requirements.lock` is installed with `--require-hashes` — the same versions as in
      the image (the step 12 Dockerfile installs the dependencies from it too): on the server it is the image that runs the migrations.
3. `publish.needs` contains `migrations` — next to the existing `tests`, `min-versions`, `postgres`, `types`,
   `supply-chain` and `docker`: the image is not published if the migration rollback is broken.
4. `pyyaml` is listed explicitly in `requirements-dev.txt`: the workflow test imports it. Right now it comes transitively with
   `uvicorn[standard]`, but you should not rely on that. This does not affect `requirements.lock` or the lock check in the `supply-chain`
   job: the lock is generated only from `requirements.txt`, and development dependencies do not go into the image.

## Acceptance criteria { #acceptance }

Two test files. The first reads the workflow as data. The second runs the script on an SQLite file.

```python title="tests/unit/test_ci_migrations_job.py"
"""Lab 7: the "migrations" job in CI. We read the workflow as data — the same way GitHub reads it."""
from pathlib import Path
from typing import Any

import pytest
import yaml

PROJECT = Path(__file__).resolve().parents[2]                   # steps/12_ci_cd
WORKFLOW = PROJECT.parents[1] / ".github" / "workflows" / "news_hub.yml"
SCRIPT = PROJECT / "scripts" / "migrations_roundtrip.sh"
ROUNDTRIP = ["alembic upgrade head", "alembic downgrade base", "alembic upgrade head", "alembic check"]


@pytest.fixture(scope="module")
def jobs() -> dict[str, Any]:
    if not WORKFLOW.exists():
        pytest.skip(f"немає {WORKFLOW}: тест читає workflow з кореня репозиторію")
    workflow: dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return workflow["jobs"]


def test_script_runs_the_round_trip_in_order() -> None:
    assert SCRIPT.exists(), f"немає {SCRIPT.relative_to(PROJECT)}"
    text = SCRIPT.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text                               # the very first error stops the script
    lines = [line.strip() for line in text.splitlines() if line.strip().startswith("alembic ")]
    assert lines == ROUNDTRIP, lines


def test_migrations_job_uses_postgres_and_the_script(jobs: dict[str, Any]) -> None:
    job = jobs.get("migrations")
    assert job is not None, f"немає job migrations; є: {sorted(jobs)}"
    assert "postgres" in job.get("services", {}), "round-trip має йти на PostgreSQL, як прод"
    assert job.get("env", {}).get("DATABASE_URL", "").startswith("postgresql+asyncpg://")
    assert "timeout-minutes" in job
    commands = [step.get("run", "") for step in job["steps"]]
    assert any("scripts/migrations_roundtrip.sh" in command for command in commands), commands


def test_publish_waits_for_migrations(jobs: dict[str, Any]) -> None:
    assert "migrations" in jobs["publish"]["needs"]
```

```python title="tests/integration/test_migrations_roundtrip.py"
"""Lab 7: the same script as in CI, run locally on an SQLite file."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
SCRIPT = PROJECT / "scripts" / "migrations_roundtrip.sh"


@pytest.mark.skipif(shutil.which("bash") is None, reason="немає bash")
def test_round_trip_on_sqlite(tmp_path: Path) -> None:
    assert SCRIPT.exists(), f"немає {SCRIPT.relative_to(PROJECT)}"
    env = os.environ | {
        "DATABASE_URL": f"sqlite+aiosqlite:///{tmp_path / 'roundtrip.db'}",
        "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",   # alembic from the same venv
    }
    result = subprocess.run(["bash", str(SCRIPT)], cwd=PROJECT, env=env, capture_output=True, text=True, timeout=120)
    output = result.stdout + result.stderr
    assert result.returncode == 0, output[-3000:]
    assert "Running downgrade 0001 -> , " in output                  # we really got down to an empty database
    assert "No new upgrade operations detected." in output
```

**Before the change:**

```text
$ pytest -q tests/unit/test_ci_migrations_job.py tests/integration/test_migrations_roundtrip.py
E       AssertionError: немає scripts/migrations_roundtrip.sh
E       AssertionError: немає job migrations; є: ['docker', 'min-versions', 'postgres', 'publish', 'supply-chain', 'tests', 'types']
E       AssertionError: assert 'migrations' in ['tests', 'min-versions', 'postgres', 'types', 'supply-chain', 'docker']
E       AssertionError: немає scripts/migrations_roundtrip.sh
FAILED tests/unit/test_ci_migrations_job.py::test_script_runs_the_round_trip_in_order
FAILED tests/unit/test_ci_migrations_job.py::test_migrations_job_uses_postgres_and_the_script
FAILED tests/unit/test_ci_migrations_job.py::test_publish_waits_for_migrations
FAILED tests/integration/test_migrations_roundtrip.py::test_round_trip_on_sqlite
4 failed in 0.17s
```

**After the change:**

```text
$ pytest -q tests/unit/test_ci_migrations_job.py tests/integration/test_migrations_roundtrip.py
4 passed in 7.97s
$ pytest -q
613 passed, 8 deselected
$ pytest -m unit -q
324 passed, 297 deselected
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

The workflow test is in `tests/unit`, so it is part of `pytest -m unit` of every `tests` job. If the step is copied
apart from the repository, there is no workflow, and the job tests are skipped (`skip`) instead of failing.

**The same script on PostgreSQL 16** (locally, in a container on a free port, like services in CI; the dependencies are as in the job,
`pip install --require-hashes -r requirements.lock` in a clean venv):

```bash
docker run -d --name lab07-pg -e POSTGRES_DB=news_hub_migrations -e POSTGRES_USER=news \
  -e POSTGRES_PASSWORD=news -p 5587:5432 postgres:16-alpine
DATABASE_URL=postgresql+asyncpg://news:news@localhost:5587/news_hub_migrations bash scripts/migrations_roundtrip.sh
docker rm -f lab07-pg
```

The output (only the `Running …` lines; the first and the second `upgrade head` are shortened, they are the same):

```text
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
…
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0010 -> 0009, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0009 -> 0008, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0008 -> 0007, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0007 -> 0006, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0006 -> 0005, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0005 -> 0004, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0004 -> 0003, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running downgrade 0003 -> 0002, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running downgrade 0001 -> , news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
…
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
No new upgrade operations detected.
```

The text after each revision number is the description of the migration, written in Ukrainian.

**What the job catches.** Break `downgrade()` in `migrations/versions/0004_subscriptions_table.py` by replacing
`op.drop_table('subscriptions')` with `pass`. Then the second `upgrade head` will trip over the table that the rollback did not
remove:

```text
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
asyncpg.exceptions.DuplicateTableError: relation "subscriptions" already exists
```

On SQLite `test_round_trip_on_sqlite` fails with
`sqlite3.OperationalError: table subscriptions already exists`. Meanwhile the `postgres` job of step 12 with the same
bug stays green: it does not run `downgrade`.

**The lab is done when:**

- [ ] both test files are in the project unchanged and green, and so are `pytest -q` and `mypy --strict news_hub`;
- [ ] the script passed on PostgreSQL 16 in a container, and the log has `Running downgrade 0001 -> ,`;
- [ ] you broke the `downgrade` of migration 0004, saw a red script and a red test, and then put it back;
- [ ] a new job appeared in the PR, and `publish` waits for it.

What was **not** checked locally: the run on GitHub itself. The test checks that the YAML is correct, but the syntax of the
`${{ … }}` expressions and a real run of the job you will see only in a PR (the **Actions** tab).

## Think before you write code { #think }

??? question "Think: the `postgres` job already runs `alembic upgrade head` on a clean database. Why does it not notice a broken `downgrade`?"
    Because `upgrade head` calls only the `upgrade()` functions. To Python, `downgrade()` is just a function that nobody
    called, and a bug in it shows itself in no way, like a bug in any other code without tests. There is only one way to check
    a rollback: roll back.

??? question "Think: why do you have to run `upgrade head` once more after `downgrade base` instead of stopping?"
    Because a `downgrade()` that "did nothing" is also successful. If you forget `op.drop_table('subscriptions')`, the rollback itself
    goes through without errors, and the table stays. Only the next `upgrade` will see it, when it tries to create it a second time.
    A real run with a broken 0004:

    ```text
    asyncpg.exceptions.DuplicateTableError: relation "subscriptions" already exists
    ```

    And `alembic check` at the end verifies that after such a circle the schema matches the models again.

??? question "Think: why does the `migrations` job install `requirements.lock` and not `requirements-dev.txt`, like the `postgres` job?"
    On the server the **image** runs the migrations, and the step 12 image installs dependencies from `requirements.lock`, with hashes.
    The job has to check the same versions of Alembic, SQLAlchemy and asyncpg that will be on the server. Besides, pytest and mypy
    are not needed here: the script calls only `alembic`.

??? question "Think: the SQLite test is green. Does it mean that the rollback will pass on PostgreSQL too?"
    No. The same circle on SQLite catches the same forgotten table (`sqlite3.OperationalError: table subscriptions already
    exists`), but the dialects differ: SQLite performs table changes through `batch_alter_table`, and the types and constraints in
    PostgreSQL are stricter. The SQLite test is a quick signal on your machine and in every `tests` job. The final
    check is the job on PostgreSQL 16, the same database as on the server.

## Hints { #hints }

??? tip "Why a script and not four `run:` lines in the YAML"
    A script runs the same way on your machine, in a test and in CI. You cannot run a YAML for `ubuntu-latest` locally.
    `scripts/smoke.sh` of step 12 uses the same principle.

??? tip "`downgrade base` or `downgrade -1`?"
    `-1` rolls back only the last revision. `base` goes through the `downgrade()` of **every** migration, and that is the goal of the job.
    After it the database is empty, so the second `upgrade head` checks that the rollback removed everything that `upgrade` created.

??? tip "A separate database for the job"
    Every job gets its own `services` container, so the `postgres` and `migrations` jobs do not get in each other's way, even
    if they run in parallel. The database name (`news_hub_migrations`) is only for clarity in the log.

??? tip "How the test finds the workflow"
    `tests/unit/test_ci_migrations_job.py` → `parents[2]` is `steps/12_ci_cd`, two more levels up is the root of the repository.
    `yaml.safe_load` reads the key `on:` as `True` (YAML 1.1). The test does not touch it, so this does not matter.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    ```bash title="scripts/migrations_roundtrip.sh"
    #!/usr/bin/env bash
    # Migrations there and back on a clean database: upgrade() and downgrade() of every revision really run,
    # and the schema after the repeated upgrade matches the models. This is how the CI job migrations runs it.
    #   DATABASE_URL=postgresql+asyncpg://… ./scripts/migrations_roundtrip.sh
    set -euo pipefail

    cd "$(dirname "$0")/.."
    : "${DATABASE_URL:?задай DATABASE_URL — порожню базу, яку не шкода}"

    alembic upgrade head
    alembic downgrade base
    alembic upgrade head
    alembic check
    ```

    The Ukrainian message after `DATABASE_URL:?` means "set DATABASE_URL: an empty database that you do not mind losing".

    ```yaml title=".github/workflows/news_hub.yml (a new job, after postgres)"
      migrations:
        name: міграції туди й назад · PostgreSQL 16
        runs-on: ubuntu-latest
        timeout-minutes: 10
        services:
          postgres:
            image: postgres:16-alpine
            env:
              POSTGRES_DB: news_hub_migrations
              POSTGRES_USER: news
              POSTGRES_PASSWORD: news         # a throwaway CI database; not a secret
            ports: ["5432:5432"]
            options: >-
              --health-cmd pg_isready
              --health-interval 5s
              --health-timeout 5s
              --health-retries 10
        env:
          DATABASE_URL: postgresql+asyncpg://news:news@localhost:5432/news_hub_migrations
        steps:
          - uses: actions/checkout@v5
          - uses: actions/setup-python@v6
            with:
              python-version: "3.13"
              cache: pip
              cache-dependency-path: ${{ env.PROJECT }}/requirements.lock
          # the same versions as in the image: in production the image itself runs the migrations (pytest is not needed here)
          - run: pip install --require-hashes -r requirements.lock
          - run: bash scripts/migrations_roundtrip.sh
    ```

    ```diff title=".github/workflows/news_hub.yml (publish)"
    -    needs: [tests, min-versions, postgres, types, supply-chain, docker]
    +    needs: [tests, min-versions, postgres, migrations, types, supply-chain, docker]
    ```

    ```text title="requirements-dev.txt (add a line)"
    pyyaml>=6.0            # тест workflow CI читає YAML; прийде й транзитивно з uvicorn[standard], але імпортуємо явно
    ```

    The comment in the line says: the CI workflow test reads YAML; the library would also come transitively with `uvicorn[standard]`, but we import it explicitly.

    `working-directory: steps/12_ci_cd` is already set in `defaults.run` of the workflow, so `bash scripts/…` and
    `pip install … -r requirements.lock` work without `cd`.

## Check it yourself { #self-check }

- [ ] Both tests are green, `pytest -q` gives `613 passed`, `mypy --strict news_hub` is clean.
- [ ] The script passed on PostgreSQL in a container, and the log has `Running downgrade 0001 -> ,`.
- [ ] You broke the `downgrade` of migration 0004 and saw a red script and a red `test_round_trip_on_sqlite`, and then
      put it back.
- [ ] A job «міграції туди й назад · PostgreSQL 16» ("migrations there and back") appeared in the PR on GitHub, and `publish` on a push to `main` waits for it
      (the jobs graph in the **Actions** tab).
- [ ] You can explain why `alembic check` stands **after** the second `upgrade` and not after the first.
- [ ] Think: what happens with the round trip if `downgrade` removes a column with data? Why, for a database with data,
      is a migration rollback a separate decision and not an automatic action?

**Official documentation:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — `on`, `jobs`, `needs`, `permissions`.
