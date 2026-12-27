---
title: "FastAPI Environment Variables: a Full List for a Project"
description: "All environment variables of a finished FastAPI project: database, Redis, LLM, JWT, Telegram and Compose, defaults, when they are read and .env files."
---

# FastAPI Environment Variables: a Full List for a Project

**In short.** `DATABASE_URL` sets the database, `REDIS_URL` Redis, `LLM_PROVIDER` and a key the language model, and `JWT_SECRET` with a password hash the admin login. Some variables are read at import and others at startup, so restart the application after changing `.env`. Below is the full table with default values.

All the variables of the final version (`steps/12_ci_cd`): who reads them, what happens without them and from which step they exist. The list
was collected from the code, not from the `README`:

```bash
cd steps/12_ci_cd
grep -rn "os.getenv\|os.environ\|env.get(" --include=*.py news_hub scripts migrations tests
grep -n '\${\?[A-Z_]\+' docker-compose.yml Dockerfile scripts/*.sh .env.example
```

"Step" is the first step whose code has the variable (`grep -rlw NAME steps/*/`). "When it is read": **import** means
the values are taken once at `import news_hub...` (in tests the variable has to be set before the import); **startup** means in
`lifespan`, at every start of the application.

## Database and Redis { #db-redis }

| Variable | Default | Who reads it | When | Step |
|---|---|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///news_hub.db` (a file in the current folder) | `news_hub/db.py`; `migrations/env.py` takes it from the same place | import | 3 |
| `REDIS_URL` | `redis://localhost:6379/0`; `fakeredis://` is a Redis in the process memory | `news_hub/cache.py` | import | 4 |

Values in different environments:

| Where | `DATABASE_URL` | `REDIS_URL` |
|---|---|---|
| locally | `postgresql+asyncpg://news:news@localhost:5432/news_hub` (steps 3–10) or SQLite by default | `redis://localhost:6379/0` |
| the image (`Dockerfile`, step 10) | `ENV DATABASE_URL=sqlite+aiosqlite:////data/news_hub.db`, on the `/data` volume | must be passed in |
| Compose (step 11) | `postgresql+asyncpg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@postgres:5432/${POSTGRES_DB}` | `redis://redis:6379/0` |
| CI, the `postgres` job | `postgresql+asyncpg://news:news@localhost:5432/news_hub_test` | — (the tests take `TEST_REDIS_URL`) |

Inside a container `localhost` is the container itself: service addresses are by name (`postgres`, `redis`).

## LLM { #llm }

| Variable | Default | Who reads it | When | Without it | Step |
|---|---|---|---|---|---|
| `LLM_PROVIDER` | `gemini` | `make_llm()` in `news_hub/llm.py` | startup | — | 7 |
| `GEMINI_API_KEY` | — | `make_llm()` | startup | analysis → `503 LLM не налаштовано` ("LLM is not configured") | 7 |
| `GEMINI_MODELS` | `gemini-2.5-flash,gemini-2.5-flash-lite,gemini-2.0-flash,gemini-2.0-flash-lite` (`MODEL_POOL`) | `make_llm()` | startup | the default pool | 7 |
| `ANTHROPIC_API_KEY` | — | `make_llm()`, only with `LLM_PROVIDER=anthropic` | startup | `503` | 7 |
| `ANTHROPIC_MODEL` | — | `make_llm()`, together with the key | startup | `503` | 7 |
| `LLM_TIMEOUT` | `30` (seconds per request) | `news_hub/llm.py` | import | — | 7 |
| `LLM_MAX_TOKENS` | `2048` | `news_hub/llm.py` | import | — | 7 |

`LLM_PROVIDER`: `gemini`, `anthropic` or `fake` (`FakeLLM`, no network, for development); any other value gives
`ValueError` and `Application startup failed`. Details: [step 7](../tutorials/07_llm_api/llm_client.md).

## Request limits { #rate-limit }

| Variable | Default | What it limits | Step |
|---|---|---|---|
| `RATE_LIMIT_REQUESTS` | `5` | `POST /api/scrape*` per window | 4 |
| `RATE_LIMIT_WINDOW` | `60` (s) | the window for scraping and analysis | 4 |
| `ANALYZE_RATE_LIMIT` | `10` | `POST …/analyze`, `POST /api/analyze/*` per `RATE_LIMIT_WINDOW` | 7 |
| `LOGIN_RATE_LIMIT` | `5` | `POST /api/admin/token` per window (successful attempts count too) | 8 |
| `LOGIN_RATE_WINDOW` | `300` (s) | the login window | 8 |
| `LOGIN_FAIL_LIMIT` | `20` | **failed** logins under one name from all addresses together; past the limit `POST /api/admin/token` → `429` "забагато невдалих входів під цим іменем; спробуй через N с" ("too many failed logins under this name; try again in N s"), even for the right password; a successful login resets the counter | 8 |
| `LOGIN_FAIL_WINDOW` | `900` (s) | the window of the per-name counter (Redis key `login:fail:<хеш імені>`, where `<хеш імені>` is a hash of the name) | 8 |

The first five are read by `news_hub/middleware.py` at import (the `LIMITS` table; the bot's `/scrape` takes the same
scraping limit from there, with the counter `rate:scrape:tg<id>`), `LOGIN_FAIL_*` by `news_hub/security.py` (`LoginGuard`). Exceeding a limit gives
`429` with `Retry-After` ([Rate limit](../tutorials/04_middleware_redis/rate_limit.md),
[the login limit by name](../08_security/secrets_and_headers.md#news-hub-fixes)).

## Admin and webhook { #security }

| Variable | Default | Who reads it | Without it / wrong value | Step |
|---|---|---|---|---|
| `JWT_SECRET` | — | `load_admin_settings()` in `news_hub/security.py`, startup | empty together with `ADMIN_PASSWORD_HASH`: writing → `503`; shorter than 32 characters: `RuntimeError` at startup | 8 |
| `ADMIN_PASSWORD_HASH` | — | `load_admin_settings()`, startup | not a bcrypt hash (`$2b$12$` + 53 characters): `RuntimeError` | 8 |
| `ADMIN_USERNAME` | `admin` | `load_admin_settings()`, startup | — | 8 |
| `JWT_EXPIRE_MINUTES` | `30` | `load_admin_settings()`, startup | — | 8 |
| `BOT_ADMIN_IDS` | empty | `load_admin_settings()` → `AdminSettings.telegram_ids`; the bot takes it through `telegram_admin_ids()` | comma-separated Telegram user ids that may use `/scrape`; without `JWT_SECRET` and `ADMIN_PASSWORD_HASH`: `RuntimeError` "BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)" ("BOT_ADMIN_IDS is set but admin access is not: set JWT_SECRET and ADMIN_PASSWORD_HASH (one admin for the API and the bot)"); not a number: `RuntimeError` "BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002" ("BOT_ADMIN_IDS are numeric Telegram ids separated by commas, for example 1001,2002") | 9 |
| `WEBHOOK_SECRET` | — | `load_webhook_secret()` in `news_hub/webhooks.py`, startup | empty: `POST /api/webhooks/scrape` → `503`; shorter than 32: `RuntimeError` | 8 |
| `DOCS_ENABLED` | `true`; in Compose (steps 11–12) `${DOCS_ENABLED:-false}` | `docs_enabled()` in `news_hub/api.py`, at import | `0`, `false`, `no`, `off` (case and spaces do not matter): `/docs`, `/redoc` and `/openapi.json` → `404` | 8 |

The values are produced by `python -m news_hub.security` (with `--env-file`, without quotes, for `docker run --env-file`). The hash contains `$`:
in the shell and in `.env` for Compose use **single** quotes ([Secrets in `.env`](../tutorials/11_compose_deploy/env_secrets.md)).

## Telegram { #telegram }

| Variable | Default | Who reads it | Without it / wrong value | Step |
|---|---|---|---|---|
| `BOT_TOKEN` | — | `load_bot_settings()` in `news_hub/bot/settings.py`: the API `lifespan` and `python -m news_hub.bot` | there is no bot, the API works; `python -m news_hub.bot` exits with code 1 | 9 |
| `TELEGRAM_WEBHOOK_URL` | — | `load_bot_settings()` | empty: polling mode (`python -m news_hub.bot`); not `https://` without `TELEGRAM_API_URL`: `RuntimeError` | 9 |
| `TELEGRAM_WEBHOOK_SECRET` | — | `load_bot_settings()` | required with `TELEGRAM_WEBHOOK_URL`: 32–256 characters `A-Z a-z 0-9 _ -`, otherwise `RuntimeError` | 9 |
| `TELEGRAM_API_URL` | — (the real `api.telegram.org`) | `load_bot_settings()` → `create_bot` | — ; for the stand-in: `http://127.0.0.1:8081`, in Compose `http://twin:8081` | 9 |

In detail: [Polling and webhook](../tutorials/09_telegram_bot/polling_webhook.md). `BOT_ADMIN_IDS` is not here but in the [admin variables](#security): there is one admin for the API and the bot.

## Compose, uvicorn, scripts { #infra }

| Variable | Default | Who reads it | Step |
|---|---|---|---|
| `POSTGRES_DB` | `news_hub` | `docker-compose.yml`: the `postgres` service and `DATABASE_URL` for `api`, `migrate`, `bot`; `scripts/backup.sh`, `restore.sh` (inside the container) | 3 (fixed in `docker-compose.yml`), 11 (from `.env`) |
| `POSTGRES_USER` | `news` | the same | 3, 11 |
| `POSTGRES_PASSWORD` | required: `${POSTGRES_PASSWORD:?задай POSTGRES_PASSWORD у .env}` (the message means "set POSTGRES_PASSWORD in .env") | the same | 3, 11 |
| `HTTP_PORT` | `80` | `docker-compose.yml` (the nginx port), `scripts/smoke.sh`, `scripts/make_env.py` | 11 |
| `FORWARDED_ALLOW_IPS` | in uvicorn `127.0.0.1,::1`; in Compose `${NGINX_IP:-172.28.0.10}` (the nginx address) | uvicorn: whom to trust in `X-Forwarded-For` | 11 |
| `EDGE_SUBNET` | `172.28.0.0/24` | `docker-compose.yml`: `ipam.config.subnet` of the `edge` network; set it if Docker writes `Pool overlaps with other one on this address space` | 11 |
| `NGINX_IP` | `172.28.0.10` | `docker-compose.yml`: the `ipv4_address` of nginx and `FORWARDED_ALLOW_IPS` for `api`; an address from `EDGE_SUBNET`, changed together with it | 11 |
| `WEB_CONCURRENCY` | not set → 1 process | uvicorn: the number of workers if there is no `--workers` | 10 |
| `ADMIN_PASSWORD` | random in `make_env.py`; required in `smoke.sh` | `scripts/make_env.py` (the hash into `.env`), `scripts/smoke.sh` (login) | 12 |
| `COMPOSE_PROJECT_NAME` | the name from `name: news_hub` | Docker Compose; the scripts need it if the stack was started with `-p <name>` | 11 |

The database password becomes part of a URL: no `@ : / ? #` characters (`.env.example`).

## Image { #image }

The `Dockerfile` sets these itself (step 10): `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`,
`PIP_DISABLE_PIP_VERSION_CHECK=1`, `PIP_ROOT_USER_ACTION=ignore`, `DATABASE_URL=sqlite+aiosqlite:////data/news_hub.db`.
Explanations: [User, data and environment variables](../tutorials/10_docker/user_data_env.md).

## Tests { #tests }

| Variable | Default | Who reads it | Step |
|---|---|---|---|
| `TEST_DATABASE_URL` | `sqlite+aiosqlite://` (in memory) | `tests/integration/conftest.py` | 3 |
| `TEST_REDIS_URL` | `fakeredis://` | `tests/integration/conftest.py` → `REDIS_URL` before `news_hub` is imported | 4 |

`tests/integration/conftest.py` itself sets the test `JWT_SECRET`, `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`
(bcrypt with 4 rounds) and `WEBHOOK_SECRET`, not from `.env`. In CI (the `postgres` job):
`TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test`, `TEST_REDIS_URL=redis://localhost:6379/15`.
`tests/live/test_llm_live.py` (`pytest -m llm`) reads `LLM_PROVIDER` and the provider's key.

## `.env` { #dotenv }

[`steps/12_ci_cd/.env.example`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.env.example)
lists what is set on the server: `POSTGRES_*`, `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`, `JWT_SECRET`,
`LOGIN_FAIL_LIMIT`, `LOGIN_FAIL_WINDOW`, `WEBHOOK_SECRET`, `LLM_PROVIDER`, `GEMINI_API_KEY`, `BOT_*`, `TELEGRAM_*`,
`HTTP_PORT`, `DOCS_ENABLED=false`. Compose reads `.env` twice:
for `${…}` in `docker-compose.yml` and as the `env_file` for `api`, `migrate`, `bot`. Create it with random secrets using
`python scripts/make_env.py` ([FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#scripts)). The application itself does not read `.env`: locally you set the variables
with `export`.

**Official documentation:** [Settings and Environment Variables](https://fastapi.tiangolo.com/advanced/settings/): settings through Pydantic; [Pydantic: Settings](https://pydantic.dev/docs/validation/latest/concepts/pydantic_settings/): environment variables.
