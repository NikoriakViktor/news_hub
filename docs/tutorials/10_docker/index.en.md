---
title: "Dockerize a Python App: a FastAPI Project Step by Step"
description: "How to dockerize a finished FastAPI application: what goes into the image, layer order, a non-root user, data and shutdown. Step 10 of the aggregator."
---

# Dockerize a Python App: a FastAPI Project Step by Step

**In short.** A Docker image contains the application together with Python and its libraries, so it runs the same on any server. The API, the migrations and the Telegram bot all run from one image; only the command changes. Secrets and data are not put into the image: they are passed at start.

> **Code of this step:** [`steps/10_docker`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/10_docker).
>
> **Prerequisites:** [Step 9. Telegram Bot](../09_telegram_bot/index.md): there is an API with a database, Redis, LLM analysis, an admin with JWT, a Telegram bot and a collector on a schedule.

## Where we are { #where }

After step 9 News Hub can do everything we planned: it collects news by itself on a schedule, stores it in the database, caches it in Redis, analyzes it with a model, lets only an admin with a token write, and answers in Telegram.

The filter works: Dmytro's mum already gets a digest instead of the night channels, and Taras asks to add his friends to the bot. Now the filter has to work every day, not only when Dmytro's laptop is on.

But it runs "on my computer". Remember what you had to do in [step 9](../09_telegram_bot/polling_webhook.md#polling-run) to see the bot live: the right Python, a `.venv`, `pip install -r requirements.txt`, `export JWT_SECRET=… ADMIN_PASSWORD_HASH=… REDIS_URL=…`, `alembic upgrade head`, and then three terminals with three processes. On a server, on a colleague's machine or in CI you have to repeat all of this, and somewhere there will surely be a different version of Python or of a library.

??? question "Think: a colleague says “it does not work for me”. Which five things will you ask them to check before you look for a bug in the code?"
    The Python version (`python --version`), whether the `.venv` is activated, whether the same library versions are installed (`pip freeze`), whether all environment variables are set, and whether the migrations are applied (`alembic current`). None of these things is News Hub code, but each of them can break it.

    Docker removes the first three questions completely: Python and the libraries are inside the image, the same for everyone. Environment variables and migrations remain, but they become explicit run commands.

## The problem { #problem }

We need **one recipe** that gives the same application with the same libraries on any machine with Docker. This recipe is the `Dockerfile`, and the result is an **image**. And the image must:

- contain no secrets: everyone has a `.env` locally, and it must not get into the image;
- contain nothing extra: no local `.venv`, tests, pytest or mypy;
- rebuild quickly after a change in one `.py`;
- not run as root, and keep the data outside the container, so that it survives a new version of the image;
- say whether it is alive and whether it is ready to accept requests;
- stop properly: close the connections instead of being killed after 10 seconds.

We will start with the `Dockerfile` of a starter backend template, build it over News Hub unchanged and see what comes out. Then we will fix it step by step.

## The idea: a shipping container { #idea }

Before the 1950s cargo travelled in any form: sacks, barrels, boxes of different sizes. In every port dockers reloaded it by hand, and every time something got lost or broken. Then someone came up with the **standard steel container**: whatever is inside, it looks the same from outside. The crane, the ship and the truck do not know what is inside; they know how to work with a container.

Docker does the same with programs:

| Port | Docker |
|---|---|
| the description of how to load the container | `Dockerfile` |
| the packed container in the warehouse | **image**: Python, libraries, code |
| the container on the ship, on its way | **container**: a process started from the image |
| the waybill with the address, handed over at dispatch | environment variables (`-e`, `--env-file`): `REDIS_URL`, secrets |
| the warehouse at the destination port | **volume**: the data lives separately from the container |

The main point: what is inside is decided **once**, at build time. Where it goes and with which settings is decided at start time.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| `.dockerignore`; runtime dependencies separate from development ones | `.dockerignore`, `requirements.txt`, `requirements-dev.txt` | [.dockerignore for Python: Example and a Smaller Image](image_contents.md) |
| the order of instructions: dependencies in their own layer, code last | `Dockerfile` | [Docker Layer Caching: Stop Reinstalling pip Packages](layers_cache.md) |
| the user `app` with UID 10001, SQLite on the `/data` volume, `ENV` for Python; `--env-file` without quotes | `Dockerfile`, `news_hub/security.py` | [Docker Non-Root User for Python: Volumes and env-file](user_data_env.md) |
| `/health` and `/health/ready`, `HEALTHCHECK`, `CMD` in exec form, one process | `news_hub/api.py`, `Dockerfile` | [Docker Healthcheck without curl and Graceful Shutdown](health_shutdown.md) |
| image tests: contents, user, healthcheck, `docker stop`, migrations on the volume | `tests/docker/test_image.py`, `pytest.ini` | [Checkpoint](checkpoint.md#check) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 9: on your computer"]
        direction LR
        V0["Python, .venv<br>pip install"] --> E0["export JWT_SECRET …<br>alembic upgrade head"] --> U0["uvicorn<br>news_hub.api:app"]
        U0 --> D0["news_hub.db<br>in the project folder"]
    end
    subgraph NEW ["step 10: an image and containers"]
        direction LR
        DF["Dockerfile<br>+ .dockerignore"] -- "docker build" --> IMG["image news_hub:10<br>Python + dependencies + code"]
        IMG -- "docker run" --> API["container api<br>uvicorn, user app"]
        IMG -- "docker run --rm" --> MIG["migration container<br>alembic upgrade head"]
        ENVF[".env<br>--env-file, not in the image"] --> API
        API --> VOL[("volume news_data<br>/data/news_hub.db")]
        MIG --> VOL
        API -- "network news" --> RED["container redis"]
    end
    OLD --> NEW

    class V0,E0,U0,D0 step
    class DF,ENVF warning
    class IMG decision
    class API,MIG step
    class VOL,RED success
```

- **The image does not change.** Python, the libraries and the code are built once and are the same everywhere: on a laptop, in CI (step 12), on a server (step 11).
- **Settings and secrets come at start time.** The same image gets a different `REDIS_URL`, `DATABASE_URL`, `JWT_SECRET` through `-e` and `--env-file`.
- **Data lives on a volume.** The container can be removed at any moment; the database in the `news_data` volume stays.
- **One image, several roles.** The API (the default `CMD`), migrations (`alembic upgrade head`), the bot in polling mode (`python -m news_hub.bot`, [worked example](checkpoint.md#worked-example)).

The application code hardly changed: we added `/health/ready`, the `--env-file` option of `python -m news_hub.security` and the `--host` option of the Telegram twin.

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile) | `python:3.12-slim`, dependencies in their own layer, the user `app` (UID 10001), `DATABASE_URL` on `/data`, `HEALTHCHECK` without curl, `CMD` in exec form | new |
| [`.dockerignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/.dockerignore) | what does not get into the build context: `.env`, `.venv`, caches, `*.db`, tests, development files | new |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements.txt) | runtime dependencies only: they go into the image | changed: without pytest, mypy, fakeredis |
| [`requirements-dev.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements-dev.txt) | `-r requirements.txt` + `fastapi[standard]` (for `fastapi dev`), fakeredis, httpx2, pytest, pytest-asyncio, pytest-cov, mypy | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/api.py) | `GET /health/ready`: `SELECT 1` in the database and `PING` in Redis, otherwise `503` | changed |
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/security.py) | `env_lines(password, quoted)`, `python -m news_hub.security --env-file`: lines without quotes | changed |
| [`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/docker/test_image.py) | 6 image tests (only `pytest -m docker`) | new |
| [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/integration/test_health.py) | 3 tests of `/health/ready`: everything available, database unavailable, Redis unavailable | new |
| [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/unit/test_security.py) | + `test_env_lines_give_a_working_hash` (with quotes and without) | changed |
| [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/pytest.ini) | the `docker` marker; `addopts = -m "not llm and not docker"` | changed |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/conftest.py) | a marker from the folder name: + `docker` | changed |
| [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/telegram_twin.py) | the `--host` option (0.0.0.0, so that a bot in a container can reach the twin) | changed |
| the rest of `news_hub/`, `migrations/`, `docker-compose.yml` | from step 9 | unchanged |

??? note "Project structure after step 10"

    The comments in the tree are in Ukrainian; the table above says in English what the new and changed files do.

    ```text
    news_hub/
    ├── news_hub/
    │   ├── parser.py     ← стартовий parse_rbc_news + типи: HTML → list[RawNews]
    │   ├── rss.py        ← крок 6: parse_pravda_rss — RSS «Української правди» → list[RawNews] (написав Claude Code)
    │   ├── models.py     ← NewsItem (Pydantic), validate_news, is_allowed_host
    │   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[RawNews]
    │   ├── scraper.py    ← крок 2: сторінки rbc.ua через aiohttp — разом (gather) або по черзі
    │   ├── db.py         ← крок 3: engine, сесії, get_db (сесія й транзакція на запит)
    │   ├── tables.py     ← крок 3: NewsRow; крок 9: підписки, налаштування чатів, теми, аналітика
    │   ├── repository.py ← крок 3: NewsRepository — увесь SQL; крок 9: insert_new, SubscriptionRepository …
    │   ├── cache.py      ← крок 4: клієнт Redis, NewsCache (cache-aside з версією)
    │   ├── middleware.py ← крок 4: X-Request-ID / X-Process-Time, rate limit → 429; крок 9: X-Bot-User
    │   ├── jobs.py       ← крок 4: фоновий збір, статус задачі в Redis; крок 7: пакетний аналіз LLM
    │   ├── llm.py        ← крок 7: LLMClient — GeminiClient, AnthropicClient, FakeLLM; CircuitBreaker у Redis
    │   ├── analysis.py   ← крок 7: NewsAnalysis (Pydantic), промпт, analyze_news, кеш за хешем тексту
    │   ├── security.py   ← крок 8: bcrypt, JWT, require_admin; крок 9: ролі bot/user, TokenSigner; крок 10: --env-file
    │   ├── safe_fetch.py ← крок 8: завантаження чужого URL без SSRF
    │   ├── webhooks.py   ← крок 8: підпис HMAC (час + тіло), вікно 5 хв, захист від повтору
    │   ├── bot/          ← крок 9: бот — клієнт API: factory.py, client.py, handlers.py, parsing.py,
    │   │                   views.py, keyboards.py, middlewares.py, formatting.py, settings.py; __main__ — polling
    │   ├── notify.py     ← крок 9: нові новини → підписникам (403, 429), ранковий дайджест
    │   ├── collector.py  ← крок 9: збирач за розкладом (SCRAPE_INTERVAL_MINUTES), run_schedule
    │   ├── events.py, topics.py, search.py, websearch.py, assist.py, analytics.py, live.py, … ← крок 9
    │   ├── webapp/       ← крок 9: Mini App
    │   └── api.py        ← FastAPI; крок 9: POST /api/telegram/webhook, /api/subscriptions …;
    │                       крок 10: GET /health/ready
    ├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
    ├── migrations/       ← Alembic: 0001 news … 0004 subscriptions … 0010 analytics_days
    ├── alembic.ini
    ├── Dockerfile        ← крок 10: залежності окремим шаром, користувач app, SQLite на томі /data,
    │                       HEALTHCHECK без curl, CMD у exec-формі
    ├── .dockerignore     ← крок 10: що не потрапляє в образ — .env, .venv, tests, *.db, кеші
    ├── requirements.txt  ← крок 10: лише залежності роботи (вони йдуть в образ)
    ├── requirements-dev.txt ← крок 10: + pytest, mypy, fakeredis — для розробки й тестів
    ├── docker-compose.yml ← PostgreSQL 16 (крок 3) і Redis 7 (крок 4) для розробки
    ├── pytest.ini        ← крок 5: маркери unit / integration; крок 10: docker (лише pytest -m docker)
    └── tests/
        ├── unit/, integration/   ← кроки 5–9; крок 10: integration/test_health.py
        ├── docker/       ← крок 10: test_image.py — збірка образу, що в ньому немає, користувач, healthcheck, docker stop
        ├── telegram_twin.py ← крок 9: двійник Telegram Bot API; крок 10: --host
        └── live/         ← крок 7: справжні виклики моделі — лише pytest -m llm
    ```

## Reading order { #reading-order }

1. [.dockerignore for Python: Example and a Smaller Image](image_contents.md): the old Dockerfile over News Hub, `.dockerignore`, two dependency files.
2. [Docker Layer Caching: Stop Reinstalling pip Packages](layers_cache.md): why a rebuild takes a second instead of half a minute.
3. [Docker Non-Root User for Python: Volumes and env-file](user_data_env.md): not root, a volume, `localhost` inside a container, `--env-file`.
4. [Docker Healthcheck without curl and Graceful Shutdown](health_shutdown.md): liveness and readiness, `HEALTHCHECK`, `SIGTERM`, one process.
5. [Checkpoint](checkpoint.md): image tests, the bot in a container, practice, self-check.

The theory behind this step is in [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

## Running it { #run }

From the step folder `steps/10_docker`:

```bash
pip install -r requirements-dev.txt   # the application + pytest, mypy, fakeredis
pytest -q                             # 606 passed, 8 deselected (6 docker + 2 llm)
mypy --strict news_hub                # Success: no issues found in 43 source files
pytest -m docker                      # 6 passed; needs Docker, a minute or two
```

The image and the containers:

```bash
docker build -t news_hub:10 .
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run --rm -v news_data:/data news_hub:10 alembic upgrade head        # the database schema on the volume
python -m news_hub.security --env-file      # asks for a password → two lines without quotes, put them into .env
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
curl localhost:8000/health/ready        # {"status":"ok","checks":{"database":"ok","redis":"ok"}}
docker stop api                         # SIGTERM → uvicorn exits by itself, in 1–2 s
```

- Without `DATABASE_URL` the database is SQLite on the `/data` volume; for PostgreSQL use `-e DATABASE_URL=postgresql+asyncpg://…`.
- If port 8000 is busy, use `-p 8010:8000`: on the left the port of your computer, on the right the port of the container.
- The collector on a schedule: `-e SCRAPE_INTERVAL_MINUTES=15` ([step 9](../09_telegram_bot/scheduled_collector.md)).
- Several uvicorn processes: `-e WEB_CONCURRENCY=2`; usually more containers are better (step 11).
- To clean up: `docker rm -f api redis`, `docker network rm news`, `docker volume rm news_data` (together with the database).

Everything that existed before step 10 also works without Docker: `fastapi dev`, the bot `python -m news_hub.bot`, the Telegram twin `python -m tests.telegram_twin`, as in [step 9](../09_telegram_bot/index.md).

## Comparison with step 9 { #diff }

```bash
git diff --no-index --stat steps/09_telegram_bot steps/10_docker
git diff --no-index steps/09_telegram_bot/news_hub steps/10_docker/news_hub
git diff --no-index steps/09_telegram_bot/requirements.txt steps/10_docker/requirements.txt
```

Without caches (`__pycache__`, `.mypy_cache`): 17 files, `+416 −37`. The new files are `Dockerfile`, `.dockerignore`, `requirements-dev.txt`, `tests/docker/test_image.py` (113 lines), `tests/integration/test_health.py` (52 lines). In the application code only `api.py` (`/health/ready`) and `security.py` (`--env-file`) changed. There are now 606 tests instead of 600: the new ones include 3 for `/health/ready` and 2 for `env_lines`; another 6 image tests are run separately.

## What comes next { #next }

Start with the chapter [.dockerignore for Python: Example and a Smaller Image](image_contents.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 11. Docker Compose and Deployment](../11_compose_deploy/index.md): four `docker run` commands in the right order, a network and a volume are already a system. Step 11 will describe it in one `docker-compose.yml`: PostgreSQL instead of SQLite, migrations before the API, nginx in front, the bot next to them, and will move it to a server.

**Official documentation:** [FastAPI in Containers](https://fastapi.tiangolo.com/deployment/docker/): the image and the start command; [Docker: Building best practices](https://docs.docker.com/build/building/best-practices/): layers and image size.
