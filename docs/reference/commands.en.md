---
title: "FastAPI Commands: fastapi dev, pytest, Alembic, Docker"
description: "Commands for a FastAPI project in one place: installation, fastapi dev and uvicorn, pytest, mypy, Alembic migrations, Docker, Compose and checks as in CI."
---

# FastAPI Commands: fastapi dev, pytest, Alembic, Docker

**In short.** `fastapi dev` starts the API for development, `fastapi dev --port 8010` does it on another port. `pytest -q` runs the tests, `alembic upgrade head` applies migrations, `docker compose up -d --wait` starts the whole stack. Run all commands from the folder of a step, otherwise Python does not find the application.

Commands from the steps' READMEs, `pytest.ini`, `Dockerfile`, `docker-compose*.yml`, `scripts/` and
`.github/workflows/news_hub.yml`. All of them are run **from the step's folder** (`cd steps/NN_<topic>`): that is where `pytest.ini`
(`pythonpath = .`), `alembic.ini` and the `news_hub` package are. "Step" is the step from which the command works.

## Installation { #install }

| Command | What it does | Step |
|---|---|---|
| `python -m venv .venv && source .venv/bin/activate` | a virtual environment (Windows: `.venv\Scripts\activate`) | 1 |
| `pip install -r requirements.txt` | the step's dependencies | 1–9 |
| `pip install -r requirements-dev.txt` | the application + pytest, mypy, fakeredis (`requirements.txt` holds only what goes into the image) | 10–15 |
| `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` | exact versions of all 68 packages of the image with sha256; run after every change to `requirements.txt` | 12 |
| `pip install --require-hashes -r requirements.lock` | what the Dockerfile of step 12 does: a package without a hash or with a different hash is an error | 12 |
| `pip install -r requirements-docs.txt` | MkDocs for the book (repository root) | — |

A local environment from scratch: [Install FastAPI in a Virtual Environment and Run a Project](../00_getting_started/local_setup.md).

## Running { #run }

| Command | What it does | Step |
|---|---|---|
| `fastapi dev` | the API at `http://127.0.0.1:8000`, `/docs`; restarts when the code changes | 1 |
| `fastapi dev --port 8010` | another port, if 8000 is taken | 1 |
| `docker compose up -d db` | PostgreSQL for development (the `db` service) | 3–10 |
| `docker compose up -d db redis` | PostgreSQL and Redis | 4–10 |
| `export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub` | the API and Alembic use PostgreSQL (Windows: `set …`) | 3 |
| `export REDIS_URL=redis://localhost:6379/0` | Redis; without it use `REDIS_URL=fakeredis://` | 4 |
| `export GEMINI_API_KEY=…` | the key for analysis; for development without a network, `LLM_PROVIDER=fake` | 7 |
| `python -m news_hub.bot` | the bot in polling mode (removes the webhook) | 9 |
| `python -m tests.telegram_twin --port 8081` | the Telegram stand-in on `127.0.0.1:8081`; use `TELEGRAM_API_URL=http://127.0.0.1:8081` with it | 9 |
| `curl -X POST localhost:8081/_twin/say -d '{"text": "/news", "chat_id": 1001}'` | a "user" writes to the bot | 9 |
| `curl localhost:8081/_twin/sent?chat_id=1001` | what the bot replied | 9 |
| `curl localhost:8000/health/ready` | `{"status":"ok","checks":{"database":"ok","redis":"ok"}}` | 10 |

Checking the data of step 2 without a server:

```bash
python -c "from news_hub.snapshot import load_snapshot; from news_hub.models import validate_news; print([len(x) for x in validate_news(load_snapshot())])"
```

## Secrets { #secrets }

| Command | What it gives | Step |
|---|---|---|
| `python -m news_hub.security` | asks for a password → the lines `ADMIN_PASSWORD_HASH='$2b$12$…'` and `JWT_SECRET='…'` (in single quotes) | 8 |
| `python -m news_hub.security --env-file` | the same lines without quotes, for `docker run --env-file` | 10 |
| `python -c 'import secrets; print(secrets.token_urlsafe(48))'` | a random secret: `WEBHOOK_SECRET`, `TELEGRAM_WEBHOOK_SECRET` | 8, 9 |
| `export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'` | in the shell, single quotes only | 8 |

Logging in and a request with a token:

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/admin/token -H 'Content-Type: application/json' \
  -d '{"username": "admin", "password": "…"}' | python -c 'import sys, json; print(json.load(sys.stdin)["access_token"])')
curl -X POST localhost:8000/api/scrape -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"source": "snapshot"}'
```

## Tests { #tests }

| Command | What it runs | Step |
|---|---|---|
| `pytest` | everything except `llm` (from step 7) and `docker` (from step 10), per `addopts` in `pytest.ini`; SQLite in memory, fakeredis, local HTTP servers, the Telegram stand-in, `FakeLLM` | 1 |
| `pytest -q` | the same, short output | 1 |
| `pytest -m unit` | only the fast ones: no database, Redis or network | 5 |
| `pytest -m integration` | the API together with the database and Redis | 5 |
| `pytest -m llm` | real LLM calls (needs a key, spends quota); skipped without a key | 7 |
| `pytest -m docker` | image tests: builds and runs a container (needs Docker) | 10 |
| `pytest --cov=news_hub` | coverage; settings in `.coveragerc` (`concurrency = thread,greenlet`) | 5 |
| `pytest --markers` | the list of markers (pytest does not check a typo in `-m`) | 5 |
| `pytest tests/unit/test_models.py -q` | one file | 2 |
| `pytest -k breaker` | tests with `breaker` in the name | 1 |
| `TEST_DATABASE_URL=postgresql+asyncpg://… pytest` | integration tests on PostgreSQL | 3 |
| `TEST_REDIS_URL=redis://localhost:6379/15 pytest` | on a real Redis (races that fakeredis will not show) | 4 |

The markers are declared in `pytest.ini`: `unit`, `integration`, `llm`, `docker`. The test layers:
[step 5](../tutorials/05_api_testing/test_layers.md).

## Types { #mypy }

| Command | Step |
|---|---|
| `mypy --strict news_hub` | 1 (in CI, the `mypy --strict` job of step 12) |

## Alembic { #alembic }

| Command | What it does | Step |
|---|---|---|
| `alembic upgrade head` | apply all migrations (with the same `DATABASE_URL` as the server) | 3 |
| `alembic revision --autogenerate -m "опис"` | a new migration from the difference between `tables.py` and the database; **read it** before committing (`опис` means "description") | 3 |
| `alembic downgrade -1` | roll back one migration | 3 |
| `alembic current`, `alembic history` | the current revision, the list | 3 |
| `alembic check` | are there model changes without a migration (CI, the `postgres` job) | 12 |

`migrations/env.py` takes the database address from `news_hub.db.DATABASE_URL`, not from `alembic.ini`.
In detail: [Alembic Migration Tutorial: upgrade, downgrade, PostgreSQL](../tutorials/03_sqlalchemy_alembic/alembic.md).

## Docker { #docker }

| Command | What it does | Step |
|---|---|---|
| `docker build -t news_hub:12 .` | the image | 10 |
| `docker network create news` | a network for the API and Redis containers | 10 |
| `docker run -d --name redis --network news redis:7-alpine` | Redis in the same network | 10 |
| `docker run --rm -v news_data:/data news_hub:12 alembic upgrade head` | the database schema on the volume | 10 |
| `docker run -d --name api --network news -p 8000:8000 -v news_data:/data -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:12` | the API in a container; `.env` holds the lines from `python -m news_hub.security --env-file` | 10 |
| `docker stop api` | `SIGTERM` → uvicorn exits by itself in 1–2 s | 10 |
| `docker logs -f api` | the log | 10 |

In detail: [step 10](../tutorials/10_docker/index.md).

## Compose { #compose }

| Command | What it does | Step |
|---|---|---|
| `cp .env.example .env` | and fill it in: `POSTGRES_PASSWORD`, the lines from `python -m news_hub.security` | 11 |
| `docker compose up -d --build --wait` | `postgres` → `migrate` → `api` (healthy) → `nginx`; also the update after `git pull` | 11 |
| `curl localhost/health/ready` | readiness through nginx | 11 |
| `docker compose ps` | the state and healthchecks of the services | 11 |
| `docker compose logs -f api` | the API log; `logs migrate` shows why a migration failed | 11 |
| `docker compose down` | stop; the data stays in the `pgdata` volume (`down -v` deletes it too) | 11 |
| `docker compose --profile polling up -d` | the bot in polling mode as well | 11 |
| `docker compose --profile twin up -d` | the Telegram stand-in (`BOT_TOKEN=123456:TEST-TOKEN`, `TELEGRAM_API_URL=http://twin:8081`) | 11 |
| `docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres redis` | only the database and Redis on `127.0.0.1`, for `uvicorn --reload` | 11 |
| `docker compose exec nginx nginx -s reload` | nginx resolves the `api` addresses again (after `--scale`) | 11 |

In detail: [step 11](../tutorials/11_compose_deploy/index.md).

## Scripts { #scripts }

| Command | What it does | Step |
|---|---|---|
| `./scripts/backup.sh [folder]` | `pg_dump` from the container → `backups/news_hub-YYYYMMDD-HHMMSS.sql.gz` | 11 |
| `./scripts/restore.sh backups/news_hub-….sql.gz` | **replaces** the database data with the backup, clears the Redis cache (`FLUSHDB`) | 11 |
| `ADMIN_PASSWORD=… python scripts/make_env.py` | `.env` with a random `POSTGRES_PASSWORD`, `JWT_SECRET` and a password hash; does not overwrite an existing one | 12 |
| `ADMIN_PASSWORD=… ./scripts/smoke.sh` | brings up the stack, checks through nginx: readiness, login, scraping, a database with no ports exposed, `/docs` → `404`, `X-Content-Type-Options: nosniff`, `Server: nginx` without a version; then `down -v` | 12 |
| `git update-index --chmod=+x steps/12_ci_cd/scripts/smoke.sh` | the executable bit in git for files from NTFS (`core.filemode=false`) | 12 |

## Like CI { #ci }

The same things `.github/workflows/news_hub.yml` does, run locally (from `steps/12_ci_cd`):

```bash
pip install -r requirements-dev.txt
pytest -m unit -q && pytest -q                      # job tests (Python 3.11 and 3.13)
mypy --strict news_hub                               # job mypy
alembic upgrade head && alembic check               # job postgres (with DATABASE_URL pointing to PostgreSQL)
pytest -m docker -q                                  # job image
ADMIN_PASSWORD=… python scripts/make_env.py && ADMIN_PASSWORD=… ./scripts/smoke.sh
# job supply-chain ("dependencies and secrets"):
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
git diff --exit-code -- requirements.lock          # the lock matches requirements.txt
uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip
docker run --rm -v "$(git rev-parse --show-toplevel):/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 \
  git /repo --config /repo/.gitleaks.toml --redact --no-banner
```

Minimum versions: `uv venv --python 3.11 .venv && uv pip install --resolution lowest-direct -r requirements-dev.txt
&& .venv/bin/pytest -q`. In detail: [step 12](../tutorials/12_ci_cd/what_to_check.md).

## The book { #docs }

| Command | What it does |
|---|---|
| `mkdocs serve` | the book at `http://127.0.0.1:8000` with auto-reload |
| `mkdocs build --strict` | build; a warning is an error |

**Official documentation:** [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/): `fastapi dev` and `fastapi run`; [Alembic: Tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html): the first migration; [Docker Compose](https://docs.docker.com/compose/): several services together.
