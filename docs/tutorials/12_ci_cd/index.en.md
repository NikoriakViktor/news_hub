---
title: "FastAPI GitHub Actions: Tests, Docker Build and Publish"
description: "How to set up CI/CD for a FastAPI project in GitHub Actions: tests on every PR, PostgreSQL and Redis, an image build and publishing. Step 12."
---

# FastAPI GitHub Actions: Tests, Docker Build and Publish

**In short.** GitHub Actions runs the checks on every change by itself: tests on two Python versions, PostgreSQL and Redis, a Docker image build and a vulnerability scan. The result is visible in the pull request. When the code is merged into `main`, the same file publishes the ready image to a registry.

> **Code of this step:** [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd), the workflow is [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) in the repository root.
>
> **Prerequisites:** [Step 11. Docker Compose and Deployment](../11_compose_deploy/index.md): there is a stack nginx → api → PostgreSQL + Redis, migrations as a separate service, a backup.

!!! tip "Interactive diagram"
    [CI/CD: from a PR to an image in ghcr.io](../../interactive/ci_cd_flow.html){ target=_blank }

## Where we are { #where }

Over eleven steps `news_hub` has got 609 tests (SQLite in memory, fakeredis, local aiohttp servers, the Telegram twin, FakeLLM), `mypy --strict`, the image tests `pytest -m docker` (step 10) and a stack in Compose (step 11). Each of these checks catches its own class of errors.

Now Dmytro's mum, Taras and their friends rely on News Hub every day. A broken digest is not a red test in the terminal but a mum who is scrolling channels at night again. So the checks have to run every time, not when Dmytro remembers them.

But all of them work only when someone **does not forget** to run them. It is easy to forget: you changed one function, "it is a trifle", pushed, and broke something that should not break. And some checks almost nobody runs locally: tests on a real PostgreSQL, on the oldest promised Python 3.11, with the minimum allowed versions of the dependencies.

??? question "Think: there are three people in the team, and each “usually” runs the tests before a push. How many times a month will someone forget?"
    You cannot say exactly, and that is the problem. "Usually" means "not always", and nobody knows when. Even one forgotten check a month is a month during which `main` may be broken without anyone knowing. A machine does not forget: it either ran and showed a result, or it did not run, and that is visible.

## The idea: an assembly line with quality control { #idea }

In a factory a part does not go to the warehouse until it has passed quality control. The inspector does not decide when to check: every part that comes off the line passes the same test rigs, in the same order, and the result is written into the part's passport. Only parts with all the marks go to the warehouse (the registry).

- **The part** is a commit in a pull request.
- **The test rigs** are jobs: tests on different Pythons, the minimum versions, PostgreSQL, types, the image and the stack, dependencies and secrets.
- **The passport** is a check mark or a cross in the PR, with the log of each rig.
- **The warehouse** is the image registry `ghcr.io`, where only what has been checked in `main` gets.

This step builds exactly such a line, with GitHub Actions, and answers four questions in turn: **when** it starts, **what** it checks, **in what order** and **with which permissions**.

## The problem { #problem }

We need a machine that:

- on **every** change builds the project by itself and runs all the checks, and shows the result right in the pull request: a green check mark or a red cross with a log;
- checks in several environments: two Python versions, the minimum versions of the dependencies, a real PostgreSQL and Redis, the built image and the whole stack;
- also checks what is not our code: the exact package versions in the image, known vulnerabilities in them, secrets in the git history;
- does not start when files unrelated to the project changed, and does not spend minutes on outdated runs;
- has only the permissions it needs and does not show secrets in the logs;
- from `main` publishes an artifact ready to install: a Docker image in a registry.

The first is **CI** (continuous integration): every change is integrated together with a check. The last is **CD** (continuous delivery): what passed the checks in `main` automatically becomes an artifact that can be put on a server.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| triggers: a PR into any branch, a push only into `main`, `paths`, `workflow_dispatch`, `concurrency` | `.github/workflows/news_hub.yml` | [GitHub Actions Not Running on Pull Request: Triggers](triggers.md) |
| seven jobs: a Python 3.11 / 3.13 matrix, minimum versions through `uv`, PostgreSQL + Redis and `alembic check`, `mypy --strict`, dependencies and secrets (lock, `pip-audit`, gitleaks), image + smoke | `news_hub.yml`, `requirements.lock`, `.gitleaks.toml`, `Dockerfile`, `scripts/smoke.sh`, `scripts/make_env.py` | [GitHub Actions pytest: Python Matrix, Postgres Service](what_to_check.md) |
| the `needs` graph: what runs in parallel, what waits; `fail-fast`, `timeout-minutes` | `news_hub.yml` | [GitHub Actions needs: Job Order and Parallel Jobs](order_and_parallel.md) |
| `permissions`, generated secrets with `::add-mask::`, publishing the image to `ghcr.io` | `news_hub.yml` (`docker`, `publish`) | [GitHub Actions: Push a Docker Image to ghcr, Secrets](permissions_and_publish.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 11: checks, if not forgotten"]
        direction LR
        D0["developer"] --> M0{"ran pytest,<br>mypy, smoke?"}
        M0 -- "yes" --> P0["push to main"]
        M0 -- "no" --> X0["push to main<br>unchecked"]
        P0 --> S0["server:<br>git pull, up --build"]
        X0 --> S0
    end
    subgraph NEW ["step 12: checks on every PR"]
        direction LR
        D1["developer<br>push to the PR branch"] --> GA["GitHub Actions<br>news_hub.yml"]
        GA --> J["tests ×2, min-versions, postgres,<br>types, supply-chain → docker"]
        J --> PR{"all jobs<br>green?"}
        PR -- "yes" --> MG["merge into main"]
        PR -- "no" --> FX["red cross<br>and log in the PR"]
        MG --> PB["publish:<br>image to ghcr.io"]
    end
    OLD --> NEW

    class D0,P0,S0,D1,GA,MG step
    class M0,PR decision
    class X0,FX error
    class J warning
    class PB success
```

- **The workflow only decides when and where.** Each job runs the same commands that you run locally: `pytest`, `mypy --strict news_hub`, `pytest -m docker`, `./scripts/smoke.sh`. There is no new checking logic in the YAML.
- **The application code did not change.** From step 11 to 12 only two lines of `api.py` changed in `news_hub/`: the version `0.12.0` and the step name in the API description. Two scripts, `requirements.lock`, the workflow and `.gitleaks.toml` were added; the `Dockerfile` installs the dependencies from the lock.
- **CD here means publishing the image**, not deployment. The server is updated, as in step 11, with a deliberate command; [why](permissions_and_publish.md#auto-deploy).

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) | 7 jobs: `tests` (matrix), `min-versions`, `postgres`, `types`, `supply-chain`, `docker`, `publish` | new (in the repository root) |
| [`requirements.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.lock) | exact versions with sha256: 69 entries, 68 packages; `uv pip compile --universal --python-version 3.11 --generate-hashes` | new |
| [`.gitleaks.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/.gitleaks.toml) | the standard gitleaks rules + an allowlist of eight training values (including the sample WebSocket key from RFC 6455), each as an exact line | new (in the repository root) |
| [`scripts/smoke.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/smoke.sh) | 12 checks of the whole stack through nginx: readiness, login, `401` without a token, scraping, `/docs` → 404, security headers, nginx without a version, the WebSocket `/ws/news`, the Mini App `/app`, a database without ports; always `down -v` | new |
| [`scripts/make_env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/make_env.py) | `.env` from `.env.example` with random secrets; the admin password hash; does not touch an existing `.env` | new |
| [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md) | the smoke command, where CI lives, the rule "the lower bound in `requirements.txt` is real", the lock after a change to `requirements.txt`, the gitleaks allowlist | changed |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) | the image tag `news_hub:12`; `Dockerfile`: `pip install --require-hashes -r requirements.lock` | changed |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py) | `version="0.12.0"` and the line `Крок 12: CI/CD.` ("Step 12: CI/CD.") in the API description | changed |
| `news_hub/` (the rest), `tests/`, `migrations/`, `nginx/` | from step 11 | unchanged |

Two more workflows of the repository live next to it: [`steps.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/steps.yml) runs `pytest -q` in every step `steps/01…12` and in `examples/meteo_api` (Python 3.13, without Docker and PostgreSQL), [`docs.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/docs.yml) builds this book and publishes it to GitHub Pages.

The full project structure and instructions for running all previous steps are in the [step `README.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/README.md).

## Reading order { #reading-order }

1. [GitHub Actions Not Running on Pull Request: Triggers](triggers.md): the anatomy of a workflow, triggers, `paths`, `concurrency`.
2. [GitHub Actions pytest: Python Matrix, Postgres Service](what_to_check.md): seven jobs and what each one catches; minimum versions, `alembic check`, lock, `pip-audit`, gitleaks, smoke.
3. [GitHub Actions needs: Job Order and Parallel Jobs](order_and_parallel.md): the `needs` graph, waves, `fail-fast`.
4. [GitHub Actions: Push a Docker Image to ghcr, Secrets](permissions_and_publish.md): `GITHUB_TOKEN`, `::add-mask::`, the image in `ghcr.io`, automatic deployment or not.
5. [Checkpoint](checkpoint.md): verification, practice, self-check.

The theory behind this step is in [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md) and [Part VII. Testing an API](../../07_testing/README.md).

## Running it { #run }

Everything CI does can be run locally with the same commands. From the step folder `steps/12_ci_cd`:

```bash
pip install -r requirements-dev.txt
pytest -m unit -q                 # 321 passed, 296 deselected: the tests job starts like this
pytest -q                         # 609 passed, 8 deselected
mypy --strict news_hub            # Success: no issues found in 43 source files
pytest -m docker -q               # 6 passed, 611 deselected (needs Docker)

ADMIN_PASSWORD=… python scripts/make_env.py   # .env with random secrets (if there is no .env yet)
ADMIN_PASSWORD=… ./scripts/smoke.sh            # the stack through nginx; at the end "smoke: усе гаразд" ("all fine") and down -v
```

The first three commands together, one after another and stopping at the first red one, are [`examples/ci_cd/ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py) from [chapter 1](triggers.md#plain-python).

The `supply-chain` job locally (`uv`; gitleaks from the repository root, through Docker):

```bash
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
git diff --exit-code -- requirements.lock     # nothing: the lock matches requirements.txt
uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off   # No known vulnerabilities found
cd ../.. && docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner --log-opts="--exclude=refs/remotes/origin/gh-pages --all"   # no leaks found
```

The `postgres` job locally, with PostgreSQL 16 and Redis 7 (separate containers or from the `docker-compose.dev.yml` of step 11):

```bash
export TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test
export TEST_REDIS_URL=redis://localhost:6379/15
export DATABASE_URL=$TEST_DATABASE_URL
alembic upgrade head && alembic check     # No new upgrade operations detected.
pytest -q                                 # 609 passed, 8 deselected
```

The `min-versions` job, through [`uv`](https://docs.astral.sh/uv/):

```bash
uv venv --python 3.11 .venv
uv pip install --resolution lowest-direct -r requirements-dev.txt
.venv/bin/pytest -q                       # 609 passed, 8 deselected, 1 warning
```

All these numbers come from a local run on 2026-12-16 on a Linux copy of the step (outputs and details are in the [checkpoint](checkpoint.md#check)). No GitHub Actions runs were started for this page: here there are only local runs of the same commands. One finding of these runs: the full `pytest -q` on Python 3.11 with the newest packages hangs on one test ([Two Python versions](what_to_check.md#matrix)).

## Comparison with step 11 { #diff }

```bash
git diff --no-index --stat steps/11_compose_deploy steps/12_ci_cd
git diff --no-index steps/11_compose_deploy/scripts steps/12_ci_cd/scripts
```

The output lines without cache files (`__pycache__`, `.mypy_cache`), 2026-12-16:

```text
 steps/{11_compose_deploy => 12_ci_cd}/CLAUDE.md                             |   13 +-
 steps/{11_compose_deploy => 12_ci_cd}/Dockerfile                            |   15 +-
 steps/{11_compose_deploy => 12_ci_cd}/README.md                             |   37 +-
 steps/{11_compose_deploy => 12_ci_cd}/docker-compose.yml                    |    4 +-
 steps/{11_compose_deploy => 12_ci_cd}/news_hub/api.py                       |    4 +-
 /dev/null => steps/12_ci_cd/requirements.lock                               | 2463 +++++++++++++++++++++++++++++++++++
 /dev/null => steps/12_ci_cd/scripts/make_env.py                             |   43 +
 /dev/null => steps/12_ci_cd/scripts/smoke.sh                                |   60 +
```

The 2463 lines of the lock are hashes: several sha256 for each of the 69 versions (68 packages, `soupsieve` twice). The main change of the step is outside the folder: `.github/workflows/news_hub.yml` (and `.gitleaks.toml` next to it). The workflow lives in the repository root because GitHub looks for workflows only in `.github/workflows/`; it refers to the step folder through `env.PROJECT: steps/12_ci_cd` and `defaults.run.working-directory`.

## What comes next { #next }

Start with the chapter [GitHub Actions Not Running on Pull Request: Triggers](triggers.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

This is the last step of Zero to Hero: `news_hub` has gone the whole way from an HTML parser to a service that checks every change of its own. Next:

- [News Hub Deep Dive](../../deep_dive/README.md): the same final version `steps/12_ci_cd`, but not "how we got here" but "how it is built now": modules, the request life cycle, the data model, the test map, CI.
- [Practice](../../labs/README.md): labs for every step and a final lab on `steps/12_ci_cd`.

**Official documentation:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax): `on`, `jobs`, `needs`, `permissions`.
