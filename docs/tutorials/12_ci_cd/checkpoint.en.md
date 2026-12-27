---
title: "GitHub Actions Exercises: Badge, Coverage and a Bug Hunt"
description: "GitHub Actions practice: running all checks locally, a checklist, common errors, a status badge in the README, a coverage artifact and a bug hunt."
---

# GitHub Actions Exercises: Badge, Coverage and a Bug Hunt

**In short.** To practise GitHub Actions, first run all the checks on your computer with the same commands as in CI. Then add a status badge to the `README`, save the coverage report as an artifact and find the mistake in someone else's workflow.

> **Why this page.** You will go through every job of the workflow locally, with the same commands, and see the results, including one real finding. Then a checklist, typical mistakes, practice and a self-check for the whole step.

## Check that the step works { #check }

Everything CI does, locally with the same commands. All outputs below come from a run on 2026-12-16 on a Linux copy of the step. From the folder `steps/12_ci_cd`, like the `tests` and `types` jobs (Python 3.12):

```text
$ pytest -m unit -q -p no:cacheprovider
321 passed, 296 deselected in 4.43s
$ pytest -q -p no:cacheprovider
609 passed, 8 deselected in 42.24s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

The `tests` matrix on both Python versions (separate venvs through `uv`, the newest package versions); `повний прогін зависає на` means "the full run hangs on":

```text
Python 3.11.17:  321 passed, 296 deselected · повний прогін зависає на test_wrong_token_does_not_stop_api
Python 3.13.17:  321 passed, 296 deselected · 609 passed, 8 deselected in 40.14s
```

??? question "Think: on 3.13 everything is green, on 3.11 it hangs. Is this a problem of the code or of CI?"
    Of the code (more exactly, of the combination of the code, Python 3.11 and the newest aiogram / aiohttp / pytest-asyncio). CI did here what a matrix exists for: it showed that the promise "Python 3.11+" is not fully kept now. On 3.11 with the minimum versions (the `min-versions` job) the same test passes. Details are in [Two Python versions](what_to_check.md#matrix). In CI this job would turn red because of `timeout-minutes: 15`.

The `min-versions` job (Python 3.11, `uv pip install --resolution lowest-direct`):

```text
$ .venv/bin/pytest -q
609 passed, 8 deselected, 1 warning in 48.24s
```

The `postgres` job (PostgreSQL 16 and Redis 7 in containers, the variables `TEST_DATABASE_URL`, `TEST_REDIS_URL`, `DATABASE_URL`):

```text
$ alembic upgrade head && alembic check
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
...
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
...
No new upgrade operations detected.
$ pytest -q
609 passed, 8 deselected in 89.49s (0:01:29)
```

The `supply-chain` job (the lock from the step folder, gitleaks from the repository root):

```text
$ uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
$ git diff --exit-code -- requirements.lock && echo "lock відповідає requirements.txt"
lock відповідає requirements.txt
$ uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
No known vulnerabilities found
$ docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner \
    --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
INF 93 commits scanned.                       ← час на початку рядків прибрано
INF scanned ~20743357 bytes (20.74 MB) in 3.3s
INF no leaks found
```

Here `lock відповідає requirements.txt` means "the lock matches requirements.txt", and the note in the output says that the time at the start of the lines is removed.

The `docker` job (needs Docker):

```text
$ pytest -m docker -q
6 passed, 611 deselected in 29.14s
$ ADMIN_PASSWORD=… HTTP_PORT=18082 python scripts/make_env.py
створено …/s12/.env
$ ADMIN_PASSWORD=… ./scripts/smoke.sh
...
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
```

The lines with `✓` are in Ukrainian, in order: readiness through nginx, nginx answers, admin login, a write without a token, scraping from the snapshot, news in PostgreSQL, `/docs` closed on the server, security headers through nginx, nginx without a version, the WebSocket `/ws/news` through nginx, the Mini App `/app`, database and Redis without ports open to the outside. `smoke: усе гаразд` means "all fine".

`pytest -m docker` and smoke are run from a copy on a Linux file system (from `/mnt/c` in WSL the file permissions are wrong, see [typical mistakes](#mistakes)); smoke with `COMPOSE_PROJECT_NAME=nh12book` and `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10`, because the default subnet overlapped with another network of the machine. After smoke there is no container and no volume of `nh12book`. The `publish` job cannot be reproduced locally: it pushes to `ghcr.io` with the token of the run. No GitHub Actions runs were started for this page.

??? question "Think: all the commands above are green, except one hang. Can you say that “CI is green”?"
    No, and this is the use of a local check: CI on this commit would be red (`pytest · Python 3.11` on timeout). A green CI means all jobs, not most of them. The finding has to be either fixed in the code or the promise has to be honestly changed (for example, "Python 3.12+" and a `3.12`/`3.13` matrix), not 3.11 silently removed from the matrix.

## Checklist { #checklist }

- [ ] You can explain why there is no `branches` in `pull_request` but there is in `push`.
- [ ] You know which of the three workflows start on a PR that changes only `docs/`, and on a PR that changes `steps/12_ci_cd/news_hub/api.py`.
- [ ] `pytest -q` → 609 passed, `mypy --strict news_hub` → `Success` (43 files), `pytest -m docker -q` → 6 passed.
- [ ] Minimum versions through `uv` → 609 passed; you know which test fails with the bound `PyJWT>=2.4` and why the bound `fastapi>=0.163` in `requirements.txt` breaks nothing.
- [ ] `alembic check` on a clean database → `No new upgrade operations detected.`
- [ ] `./scripts/smoke.sh` ends with `smoke: усе гаразд` (12 checks, including `/docs` → 404, `nosniff`, `Server: nginx` without a version, the WebSocket `101`), and after it `docker ps -a` shows no stack containers.
- [ ] `uv pip compile …` does not change `requirements.lock`; `pip-audit` on the lock → `No known vulnerabilities found`; gitleaks over the whole history → `no leaks found`.
- [ ] You can explain why there are both `requirements.txt` with `>=` and `requirements.lock` with exact versions, and why the lock is `--universal --python-version 3.11`.
- [ ] You can draw the three waves of jobs and say what happens to `docker` and `publish` if `pytest · Python 3.11` fails.
- [ ] You know which permissions the token has in `tests` and in `publish`, and why `contents: read` is repeated in `publish`.

## Typical mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| a PR without any `news_hub — CI/CD` check | the PR changes only files outside `paths`, or (with the old trigger) targets a branch other than `main` | this is right for `docs/`; for code check `paths` and that `pull_request` has no `branches` |
| a required check is "pending" forever, the PR cannot be merged | a workflow with `paths` did not start, and the check is marked required | make required only checks that run on every PR, or remove `paths` |
| `./scripts/smoke.sh: Permission denied` (code 126) | the file is on NTFS with `core.filemode=false`, the git index has no execute bit | `git update-index --chmod=+x steps/12_ci_cd/scripts/smoke.sh` |
| `ADMIN_PASSWORD: задай ADMIN_PASSWORD — той самий, з яким створено .env` ("set `ADMIN_PASSWORD`, the same one `.env` was created with") | smoke was started without the variable | `ADMIN_PASSWORD=… ./scripts/smoke.sh` with the same password as for `make_env.py` |
| `.env уже є — не чіпаю` ("`.env` already exists"), code 1 | `make_env.py` does not overwrite an existing `.env` | delete the old `.env` (if it is only for smoke) or take the password it was created with |
| after `✓ nginx відповідає`: `json.decoder.JSONDecodeError: Expecting value` | the password in `ADMIN_PASSWORD` is not the one `.env` was created with: `/api/admin/token` answered `401` with an empty body for `curl -sf` | the api log shows `POST /api/admin/token → 401`; set the right password or regenerate `.env` |
| `failed to create network …_edge: … Pool overlaps with other one on this address space` | another Docker network on the machine already takes `172.28.0.0/…` (in `docker-compose.yml` the default is `subnet: ${EDGE_SUBNET:-172.28.0.0/24}`) | `docker network ls`, `docker network inspect`; remove the other network or set `EDGE_SUBNET` and `NGINX_IP` from a free subnet in `.env` (or the shell environment), e.g. `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10 ./scripts/smoke.sh` |
| `test_runs_as_non_root_and_cannot_change_code`: `assert 0 != 0` | the image is built from a copy where all files are `rwxrwxrwx` (for example, from `/mnt/c` in WSL): anyone can change the code in the image | build from a git clone on a Linux file system; in CI the file permissions are normal |
| `FAILED tests/unit/test_security.py::test_clock_skew_is_tolerated_but_limited`: `DID NOT RAISE … ImmatureSignatureError`, only in `min-versions` | the lower bound of `PyJWT` is below 2.6: the old version accepts a token "from the future" | raise the bound in `requirements.txt` to the version where the behavior the code relies on appeared |
| the job `pytest · Python 3.11` runs 15 minutes and fails on timeout; 3.13 is green | the full run on 3.11 with the newest packages hangs on `test_wrong_token_does_not_stop_api` ([details](what_to_check.md#matrix)) | reproduce locally: `timeout 30 pytest tests/integration/test_telegram_webhook.py::test_wrong_token_does_not_stop_api`; look for what does not finish on 3.11 when leaving `lifespan` |
| `FAILED: New upgrade operations detected: [('add_column', …)]` in the `postgres` job while the tests are green | `tables.py` was changed without a migration | `alembic revision --autogenerate -m "…"`, reread the migration |
| `✗ база й Redis без портів назовні: … отримали 127.0.0.1:…->5432/tcp` ("database and Redis without outside ports: … got …") | `ports` was added for `postgres` / `redis` in `docker-compose.yml` | database ports only in `docker-compose.dev.yml` (step 11), not in the main file |
| `✗ /docs на сервері закрито (DOCS_ENABLED=false): очікували 404, отримали 200` ("expected 404, got 200") | `.env` has `DOCS_ENABLED=true`, or `DOCS_ENABLED: ${DOCS_ENABLED:-false}` was removed from `docker-compose.yml` | we do not publish the documentation on a server; use a separate `.env` for a local stack |
| the `supply-chain` job: `git diff --exit-code` shows changes in `requirements.lock` | `requirements.txt` was changed, but the lock was not regenerated | `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` and commit both |
| `ERROR: Hashes are required in --require-hashes mode, but they are missing from some requirements` in the image build | a line was added to the lock by hand, without a hash | only generate the lock, do not edit it |
| `pip-audit`: `Found N known vulnerabilities in M packages` | a vulnerability has been published for a version in the lock | `uv pip compile … --upgrade-package <пакет>` (package), tests, a new lock |
| gitleaks: `leaks found: N` | a line in a commit looks like a secret | a real secret: **replace** it (rotation) and only then remove it from the history; a training value: add the exact line to the allowlist in `.gitleaks.toml` |

## Practice { #practice }

### Worked example: a status badge in the README { #worked-example }

The task: make the CI status visible not only in a PR but also on the main page of the repository.

1. **Where the status comes from.** GitHub serves an SVG badge for each workflow; the address is made of the workflow file name: `…/actions/workflows/<файл>.yml/badge.svg` (`<файл>` is the file name).
2. **Which branch.** By default the badge shows the status of the last run on the default branch (`main`); `?branch=…` shows another branch.
3. **Where a click leads.** The badge is a link to the workflow page, where all runs are visible.

```markdown
[![news_hub — CI/CD](https://github.com/NikoriakViktor/news_hub/actions/workflows/news_hub.yml/badge.svg)](https://github.com/NikoriakViktor/news_hub/actions/workflows/news_hub.yml)
```

The badge makes sense only after the first finished run on `main`: while there are no runs, there is nothing to show. And it shows the status of the **last** run: if a push into `main` changed only `docs/`, the workflow did not start and the badge shows the previous result.

### Change the example { #modify }

1. In a copy of `news_hub.yml` put back the trigger of the Django book: `pull_request: branches: [main]`. What happens to a PR opened on top of another PR (base is the branch `feature-a`)?
2. In `requirements.txt` lower the bound to `PyJWT>=2.4`. Which job turns red and with which error? What do the other jobs show? And with `fastapi>=0.163`?
3. In `docker-compose.yml` add the line `ports: ["127.0.0.1:55452:5432"]` to `postgres` and run `./scripts/smoke.sh`.

??? success "What the run shows"

    1. The workflow does not start at all (the script from [chapter 1](triggers.md#result): `pull_request  feature-a  …  ні`, "no"). The PR has neither a check mark nor a cross, and it can be merged without a check.
    2. `pytest · мінімальні версії (Python 3.11)` ("minimum versions"): `uv` installs `pyjwt==2.4.0`, and `1 failed, 608 passed`: `test_clock_skew_is_tolerated_but_limited`: `DID NOT RAISE <class 'jwt.exceptions.ImmatureSignatureError'>`. The other jobs are green: they install the newest PyJWT. With `fastapi>=0.163`, `609 passed`: `requirements-dev.txt` requires `fastapi[standard]>=0.166`, and `uv` installs 0.166 anyway ([details](what_to_check.md#min-versions-broken)).
    3. Eleven checks are green, the twelfth is `✗ база й Redis без портів назовні: очікували , отримали 127.0.0.1:55452->5432/tcp`; then `docker compose ps -a` and the logs, then `down -v`. The exit code is 1: the `docker` job is red, `publish` does not start.

### Try it yourself: coverage as an artifact { #coverage-artifact }

Add coverage to the `tests` job: `pytest --cov=news_hub --cov-report=xml`, and save `coverage.xml` with the action `actions/upload-artifact@v4`.

**Acceptance criteria:**

- the full test set runs **once** (not `pytest` and then `pytest --cov` separately);
- the artifact comes from only one matrix variant (`if: matrix.python == '3.13'`);
- the artifact `coverage-xml` appears in the Summary tab of the run;
- the step's `.coveragerc` is picked up: the report has branches (`branch = true`), and the async SQLAlchemy lines are visible (`concurrency = thread,greenlet`);
- `actions/upload-artifact` needs no extra `permissions`: `contents: read` is enough.

### Find the bug { #find-bug }

A workflow for `news_hub`. It is green on a PR.

```yaml
on:
  push:
  pull_request:
    branches: [main]

jobs:
  test:
    runs-on: ubuntu-latest
    env:
      GEMINI_API_KEY: AIzaSyD-demo-key-not-real-0000000000000
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with: {python-version: "3.13"}
      - run: pip install -r steps/12_ci_cd/requirements.txt
      - run: cd steps/12_ci_cd && pytest || true
```

Find four problems.

??? success "Answer"

    1. **`pytest || true`**: `|| true` makes the step's exit code zero whatever the result ([checked](what_to_check.md#or-true)). The tests can fail as much as they like, CI is green. A green CI that checks nothing is worse than a missing one: people trust it.
    2. **`requirements.txt` instead of `requirements-dev.txt`**: pytest, fakeredis, pytest-asyncio are not installed; `pytest` fails with `command not found`, and `|| true` hides that too.
    3. **A key in the workflow file**: it stays in git forever, and everyone who sees the repository sees it. A real key belongs in Secrets (`${{ secrets.GEMINI_API_KEY }}`); the tests do not need it at all (FakeLLM, step 7).
    4. **The triggers**: `push` without branches starts the workflow on every push to any branch (together with `pull_request`, twice per commit), and `pull_request: branches: [main]` skips PRs into other branches. And there are no `paths`: a change in the book also starts the tests.

    Bonus: no `permissions` (the token has the repository's default permissions), no `timeout-minutes` and no `cache: pip`.

??? question "Think: in “Find the bug” the key `AIzaSyD-demo-key-not-real-…` is obviously fake. Will gitleaks in the `supply-chain` job let it through?"
    It will: this line is not in the allowlist of `.gitleaks.toml`, and a separate check of a file with only this line with the standard rules (`gitleaks dir`) gave `no leaks found`. So the scanner does not consider it a key, and that is already a reason to think: a green gitleaks does not prove that there are no secrets, it proves only that there are no lines similar to the forms it knows. You cannot rely on the scanner as the only protection: secrets go into Secrets, and there are none in files, not even "as an example".

## Summary { #summary }

| Concept | What to remember |
|---|---|
| workflow, job, step | a file in `.github/workflows/`; a job is a separate clean VM; a step is `uses` or `run`, green with exit code `0` |
| triggers | `pull_request` without `branches` + `paths` (with the workflow itself in `paths`); `push` only for `main`; `workflow_dispatch` is a manual start |
| `concurrency` | a new run in the same group cancels the old one |
| tests | no hand-written list, pytest finds them itself; one full run; no <code>&#124;&#124; true</code> |
| environments | a matrix of Python versions; minimum versions (`uv --resolution lowest-direct`); PostgreSQL and Redis in `services` with a healthcheck |
| database schema | `alembic upgrade head` + `alembic check`: a model without a migration will not pass |
| system | image tests + 12 smoke checks of the stack through nginx: what code tests do not see (including `/docs` closed, security headers, nginx without a version, WebSocket) |
| dependencies and secrets | `requirements.txt` has ranges, `requirements.lock` has exact versions with sha256 for the image (`--require-hashes`); CI: the lock matches, `pip-audit`, gitleaks over the whole history; `publish` waits for this too |
| order | jobs in parallel; `needs` only where you really have to wait; `fail-fast: false`; `timeout-minutes` |
| permissions | `permissions: contents: read`; `packages: write` only for `publish`; the job level replaces the workflow level |
| secrets | in Secrets, not in the file; those generated during a run get `::add-mask::`, between steps `$GITHUB_ENV` |
| CD | the image `ghcr.io/<власник>/<репозиторій>/news_hub` (owner/repository) with the tags `sha-…` and `latest` from `main`; deployment is a separate, deliberate step |

## Self-check { #self-check }

1. Why is a missing CI run more dangerous than a red one?
2. A PR is opened into the branch of another PR. Will `news_hub.yml` start? And the workflow of the Django book with `pull_request: branches: [main, master]`?
3. What does the job with minimum versions check that the ordinary one does not?
4. Why are the tests green and `alembic check` red if you add a column to `tables.py` without a migration?
5. Why is `needs: tests` in the image job, if jobs can run in parallel?
6. Where does `publish` get the right to write to ghcr.io, and why does the whole workflow not have it?
7. What does `echo "::add-mask::$password"` do, and why is `>> "$GITHUB_ENV"` after it?
8. Does `publish` publish the same image that passed smoke?
9. Why is there `requirements.lock` if there is `requirements.txt`? Why not just pin exact versions in `requirements.txt`?
10. Why does gitleaks need the whole history (`fetch-depth: 0`) if the secret is already removed from the file?

??? success "Answers"

    1. A red one is visible and will be fixed. A missing one looks like "everything is fine": the PR is merged without any check.
    2. `news_hub.yml` yes, there is no `branches` in `pull_request`. The one of the Django book no: `branches` is the base of the PR, and the base here is neither `main` nor `master`.
    3. That the lower bounds in `requirements.txt` are true. The ordinary job installs the newest versions; with the bound `PyJWT>=2.4` only `min-versions` fails: `test_clock_skew_is_tolerated_but_limited`: `DID NOT RAISE … ImmatureSignatureError`.
    4. The test databases are created from the models (`Base.metadata.create_all`), so the column is there. `alembic check` compares the models with the schema after the migrations and sees an `add_column` that the migrations do not make. In production it is Alembic that makes the schema.
    5. So as not to spend the longest job on the image and smoke if the code has already failed the tests, and so that the PR has one red cause rather than an avalanche of consequences (`docker` becomes `skipped`).
    6. From the `GITHUB_TOKEN` of this run with `permissions: packages: write` only in the `publish` job, which runs only on a push to `main`. The other jobs run code from the PR, so reading is enough for them. The token can write only to packages of its own repository, which is why the image name contains `${{ github.repository }}`.
    7. From then on in the job log this value is replaced with `***`, even if some command prints it. `$GITHUB_ENV` passes the variable to the next steps of the job: each `run:` is a separate shell, and `smoke.sh` needs `ADMIN_PASSWORD`.
    8. No: from the same commit but built again on another machine. The packages are the same, since the image installs `requirements.lock` with `--require-hashes`, but the base `python:3.12-slim` is a tag that over time points to new builds, so byte for byte it is a different image.
    9. `requirements.txt` promises a range with which `news_hub` works, and CI checks both its edges: `min-versions` the lower one, `tests` the newest versions. The lock is one point from this range that goes into the image: all 68 packages (including dependencies of dependencies) with exact versions and sha256, the same for `docker` and `publish`, and `pip-audit` checks exactly them. Exact versions in `requirements.txt` would remove the check of the range. `--universal --python-version 3.11` because the project promises Python 3.11+, and for some packages the versions differ inside 3.11: `soupsieve` 2.10 up to 3.11.5 and 4.1.4 from 3.11.5, `async-timeout` only up to 3.11.3.
    10. A secret removed from a file stays in an old commit, and everyone who clones the repository sees it. Checking only the last commit would not see it. A real secret that was found must be replaced (rotation), because "already removed" does not mean "nobody saw it".

## What comes next { #next }

**Growth point.** The system checks and publishes itself. One complaint of Olena is left: she presses `Підсумок дня` ("Summary of the day") and looks at an empty screen for a few seconds.

- [Step 13. Streams: Do Not Wait for the End](../13_streams/index.md): an answer that starts at once.

- [News Hub Deep Dive](../../deep_dive/README.md): how the final version is built now: architecture, a map of modules, the request life cycle, the data model and migrations, the test map, CI.
- [Practice](../../labs/README.md): labs for every step and a final lab: a `pg_trgm` search index and a new migration on `steps/12_ci_cd`. A new migration is exactly what `alembic check` will test in CI.
- [The FastAPI book: theory](../../01_http_and_rest/README.md): the next one in the menu: ten parts that the step pages referred to. The overview of each part says which steps rely on it, so you can also read it selectively, where a step had "why exactly this way?".

The previous step is [Step 11. Docker Compose and Deployment](../11_compose_deploy/index.md).

**Official documentation:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax): `on`, `jobs`, `needs`, `permissions`.
