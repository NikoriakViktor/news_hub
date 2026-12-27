---
title: "Docker Compose Production Example: nginx, API, PostgreSQL"
description: "How to run a whole project on a server with Docker Compose: nginx, FastAPI, PostgreSQL, Redis and migrations in one command. Step 11 of the aggregator."
---

# Docker Compose Production Example: nginx, API, PostgreSQL

**In short.** In production Docker Compose starts the whole system from one file: the database, Redis, migrations, the API and nginx. Only nginx is open to the outside; the database and Redis have no ports. The command `docker compose up -d --build --wait` builds the image, keeps the start order and waits until everything is ready.

> **Code of the step:** [`steps/11_compose_deploy`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/11_compose_deploy).
>
> **Prerequisites:** [Step 10. The Docker Image](../10_docker/index.md): there is a `news_hub` image, `/health` and `/health/ready`, a `/data` volume, a non-root user.

!!! tip "Interactive diagram"
    [A request in production: nginx → api → PostgreSQL / Redis, healthcheck and startup order](../../interactive/compose_request_flow.html){ target=_blank }

## Where we are now { #where }

After step 10 News Hub is an image. But to get it working, you had to create a network by hand, start Redis, run the migrations in a separate container, pass a dozen variables through `--env-file` and not mix up the order:

```bash
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run --rm -v news_data:/data news_hub:11 alembic upgrade head
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:11
```

These are four commands for one developer machine, and the database here is SQLite on a volume. Nobody will repeat them by hand on a server after every update, and a mistake in the order (the API before the migrations) shows up only when real users are already on it.

??? question "Think: News Hub finally has to run on a server, so that Olena can open the feed from her phone even when Dmytro's laptop is off. Which of the things you have been doing by hand is sure to go wrong on a server?"
    Almost everything that depends on a human's memory. Forget to run the migrations after an update, and the API will work on the old schema. Start the API before the database is ready, and it will crash. Open the database port "just for a minute", and bots will find it. Write a password into a file that lives in git, and it becomes public. Lose the volume, and you lose the news if the backup was never checked. This step moves all that knowledge out of your head into files that a machine executes.

## Idea: from a home kitchen to a real restaurant { #idea }

So far News Hub has been like a cook working at home: everything is within reach, and the order of actions is in the cook's head. Now it is a restaurant on the street. It needs:

- **an opening routine**: who comes first and when the kitchen is "ready" ([section 1](startup_order.md));
- **a guard at the door** who lets the guests in and honestly writes down who came ([section 2](nginx_real_ip.md));
- **a safe for the keys**: secrets apart from the recipes ([section 3](env_secrets.md));
- **the rule "we open even if the supplier does not pick up the phone"** ([section 4](external_services.md));
- **real premises** with a single front door, and repairs without a long closure ([section 5](deploy.md));
- **copies of the documents** that are checked from time to time ([section 6](backup_restore.md)).

The tool for the first item, and the basis for all the others, is Docker Compose: one file describes the whole system, one command starts it.

## The problem { #problem }

We need **one description of the whole system**: which containers, from which images, in which networks, with which volumes and variables, in what order they start, and how to know that the system is really ready. And this description has to:

- run with one command that either works completely or tells you what exactly is wrong;
- keep no passwords in git;
- put a proxy (nginx) in front of the API and, while doing so, **not lose the client's IP**: the admin login rate limit from step 8 depends on it;
- not crash because of a third-party service (Telegram) that is unavailable at that moment;
- be movable to a server, updatable, and have a backup you can actually restore from.

## What we add { #what }

| What | Where | Section |
|---|---|---|
| the whole system: `postgres`, `redis`, `migrate`, `api`, `nginx`; `depends_on` with conditions, healthchecks, the `polling` and `twin` profiles | `docker-compose.yml` | [docker compose depends_on: Wait for DB and Migrations](startup_order.md) |
| nginx in front of the API, the `backend` and `edge` networks, `FORWARDED_ALLOW_IPS`, `server_tokens off` | `nginx/nginx.conf`, `docker-compose.yml` | [nginx X-Forwarded-For and uvicorn: Get the Real Client IP](nginx_real_ip.md) |
| `.env` outside git, values with `$` in single quotes, a check of the full bcrypt hash; `DOCS_ENABLED=false` on the server | `.env.example`, `.gitignore`, `news_hub/security.py` | [Secrets in `.env`](env_secrets.md) |
| registering the bot with Telegram in the background, with retries | `news_hub/api.py` | [FastAPI Startup Fails on an External Service: How to Fix](external_services.md) |
| the server: firewall, `.env` with permissions 600, HTTPS, updates, replicas; database ports for development only | `docker-compose.dev.yml` | [Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates](deploy.md) |
| database backup and restore | `scripts/backup.sh`, `scripts/restore.sh` | [Postgres Backup in Docker: pg_dump, Restore and a Check](backup_restore.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 10: containers by hand"]
        direction LR
        U0["client"] -- ":8000" --> A0["api<br>docker run"]
        A0 --> R0["redis<br>docker run"]
        A0 --> S0["SQLite<br>volume news_data"]
    end
    subgraph NEW ["step 11: docker compose up -d --wait"]
        direction LR
        U["client, Telegram"] -- ":80" --> N["nginx<br>default 172.28.0.10"]
        N -- "X-Forwarded-For<br>edge network" --> A["api<br>uvicorn"]
        M["migrate<br>runs once"] --> PG["postgres<br>volume pgdata"]
        A --> PG
        A --> RD["redis"]
        B["bot<br>profile polling"] -- "HTTP, API_URL" --> A
        E[".env<br>secrets"] -.-> A
    end
    OLD --> NEW

    class U0,A0,R0,S0 step
    class U,B step
    class N decision
    class A,E,M warning
    class PG,RD success
```

| Service | Image | Exposed | How many | Waits for |
|---|---|---|---|---|
| `nginx` | `nginx:1.27-alpine` | `${HTTP_PORT:-80}:80` | 1 | `api` healthy |
| `api` | `news_hub:11` | — | 1…N | `migrate` finished with code 0, `redis` healthy |
| `migrate` | `news_hub:11` | — | once | `postgres` healthy |
| `bot` | `news_hub:11` | — | 1, only with `--profile polling` | `api` healthy, `redis` healthy |
| `twin` | `news_hub:11` | `127.0.0.1:8081` | only with `--profile twin` | — |
| `postgres`, `redis` | `postgres:16-alpine`, `redis:7-alpine` | — | 1 | — |

- **Only nginx is exposed.** The database, Redis and the API have no `ports` at all in `docker-compose.yml`. The database ports for development are in a separate file, `docker-compose.dev.yml`, on `127.0.0.1` only.
- **Two networks.** `backend` holds api, the database, Redis, the migrations and the bot; `edge` holds nginx and api. nginx cannot reach the database even from the inside.
- **Release is separate from running.** The migrations are the `migrate` service, which runs `alembic upgrade head` once and exits. `api` can be started in several copies without a migration race.
- **One image, several roles.** `migrate`, `api`, `bot` and `twin` run the same `news_hub:11` with a different command; what they share is described once with the YAML anchor `x-app: &app`.

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml) | `x-app`, the services `postgres`, `redis`, `migrate`, `api`, `nginx`, `bot` (profile `polling`), `twin` (profile `twin`); the networks `backend`, `edge`; `DOCS_ENABLED: ${DOCS_ENABLED:-false}` for `api` | rewritten: in step 10 it had only `db` and `redis` for development |
| [`docker-compose.dev.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.dev.yml) | the ports `127.0.0.1:5432` and `127.0.0.1:6379` for `fastapi dev` on your own computer | new |
| [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/nginx/nginx.conf) | `upstream` to `api:8000`, `/nginx-health`, `X-Forwarded-For $remote_addr`, `client_max_body_size 1m`, `proxy_read_timeout 65s`, `server_tokens off`, `location /ws/` for WebSocket (step 9) | new |
| [`.env.example`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/.env.example) | all the variables of the stack (including `LOGIN_FAIL_*`, `DOCS_ENABLED`); the rule about `$` and single quotes | new |
| [`.gitignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/.gitignore) | `.env`, `backups/` | new |
| [`scripts/backup.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/backup.sh), [`scripts/restore.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/restore.sh) | `pg_dump` / `psql` in the `postgres` container, `set -euo pipefail` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/api.py) | `register_bot` with retries, `TELEGRAM_RETRY_DELAYS`; version `0.11.0` | changed |
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/security.py) | `BCRYPT_HASH.fullmatch` instead of "starts with `$2`" | changed |
| [`.dockerignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/.dockerignore) | + `nginx/`, `scripts/`, `backups/`; the exception `!.env.example` is removed | changed |
| [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/unit/test_security.py) | + `test_truncated_hash_fails_at_startup` | changed |
| [`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/integration/test_telegram_webhook.py) | + `test_api_starts_while_telegram_is_down`, `test_wrong_token_does_not_stop_api` | changed |
| `Dockerfile` | only the tag in the comments: `news_hub:11` | no real changes |

## Reading order { #reading-order }

1. [docker compose depends_on: Wait for DB and Migrations](startup_order.md): `depends_on` with conditions, `migrate`, healthchecks, the startup timeline.
2. [nginx X-Forwarded-For and uvicorn: Get the Real Client IP](nginx_real_ip.md): why behind a proxy all clients turn into one, and how to avoid it without letting anyone forge an IP.
3. [Secrets in `.env`](env_secrets.md): `${VAR:?…}`, the `$` in a bcrypt hash, a check at startup.
4. [FastAPI Startup Fails on an External Service: How to Fix](external_services.md): Telegram is unavailable, and the API works.
5. [Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates](deploy.md): the server, firewall, HTTPS, updates and downtime, replicas, where to run it.
6. [Postgres Backup in Docker: pg_dump, Restore and a Check](backup_restore.md): `pg_dump`, `pipefail`, a check by restoring.
7. [Checkpoint](checkpoint.md): tests, checklist, practice, self-check.

The theory for this step is [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md). Why `$` in `.env` behaves differently in different tools: [`$` in `.env`](../../02_typing_and_pydantic/settings.md#dollar).

## Running it { #run }

From the step folder `steps/11_compose_deploy`:

```bash
pip install -r requirements-dev.txt
pytest -q                             # 609 passed, 8 deselected
mypy --strict news_hub                # Success: no issues found in 43 source files

cp .env.example .env                  # fill in: POSTGRES_PASSWORD, the lines from python -m news_hub.security
docker compose up -d --build --wait   # postgres → migrate → api (healthy) → nginx
curl localhost/health/ready           # {"status":"ok","checks":{"database":"ok","redis":"ok"}}
docker compose logs -f api            # log
./scripts/backup.sh                   # backups/news_hub-….sql.gz
docker compose down                   # stop; the data stays in the pgdata volume (down -v deletes it too)
```

Development without the application container: the database and Redis come from Compose, the API runs through `fastapi dev` (automatic restart after a code change):

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres redis
export DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD>@localhost:5432/news_hub
export REDIS_URL=redis://localhost:6379/0
alembic upgrade head && fastapi dev
```

The bot in polling mode: `docker compose --profile polling up -d`. With `TELEGRAM_WEBHOOK_URL` the bot works inside `api`, and no separate service is needed. The Telegram twin from step 9: `docker compose --profile twin up -d` (the setup is in the section [Telegram Is Down at Startup](external_services.md#twin)).

!!! note "How the outputs on the pages of this step were checked"
    All outputs come from runs on 2026-12-16: Docker Compose v2.40 (Docker 29.1), uvicorn 0.58 in the image, on a machine
    where other projects were already running. So the stack was started from a copy of the step with the project name `COMPOSE_PROJECT_NAME=nh11book`
    (the containers are called `nh11book-api-1`, not `news_hub-api-1`), with `HTTP_PORT=8091` (port 80 was taken) and with
    `EDGE_SUBNET=10.28.0.0/24`, `NGINX_IP=10.28.0.10` in `.env`: the default `172.28.0.0/24` overlapped with an existing
    Docker network; you can see the real error in [section 2](nginx_real_ip.md#change). That is why the nginx address in the logs is
    `10.28.0.10`, not `172.28.0.10`. `docker-compose.yml` was not changed for this. Some experiments (a dependency without
    a condition, a broken migration, a different trust in headers) were run with small override files on top of it,
    and the pages say which ones. The steps on a real server were not carried out: see [Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates](deploy.md).

## Comparison with step 10 { #diff }

```bash
git diff --no-index --stat steps/10_docker steps/11_compose_deploy
git diff --no-index steps/10_docker/docker-compose.yml steps/11_compose_deploy/docker-compose.yml
git diff --no-index steps/10_docker/news_hub steps/11_compose_deploy/news_hub
```

Only two files changed in the application code: `api.py` (background registration of the bot, version `0.11.0`) and `security.py` (a full check of the hash):

```text
$ git diff --no-index --stat steps/10_docker/news_hub steps/11_compose_deploy/news_hub   # без __pycache__
 .../news_hub/api.py                                |  49 +++++++++++++++++----
 .../news_hub/security.py                           |  10 +++--
```

The rest of the step is configuration around the same image.

??? question "Think: the code changed in two files, and the step has six pages. So where is the main work of the step?"
    In what surrounds the code: how the system starts, who waits for whom, what is exposed to the outside, where the secrets come from, how to update and restore. None of this is visible in `news_hub/`, yet it decides whether Olena will see the news feed. Code that works perfectly on a laptop can be unavailable on a server because of one missing condition in `depends_on`.

## What is next { #next }

Start with the section [depends_on and Migrations](startup_order.md) and follow the [reading order](#reading-order); the step ends with the [checkpoint](checkpoint.md). And after the step, this is what comes next.

[Step 12. CI/CD on GitHub Actions](../12_ci_cd/index.md): what we checked here by hand (tests, types, building the image, starting it and checking `/health/ready`) will be done by GitHub Actions on every pull request.

**Official documentation:** [Docker Compose](https://docs.docker.com/compose/): several services together; [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/): HTTPS, restarts, several processes.
