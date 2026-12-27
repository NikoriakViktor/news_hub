---
title: "FastAPI Errors List: Message, Cause and How to Fix"
description: "A list of FastAPI errors with solutions: Could not import module, 422, 500, the database and Alembic, Redis, tests, CORS, Telegram, Docker, Compose and CI."
---

# FastAPI Errors List: Message, Cause and How to Fix

**In short.** Copy the error text and find it on this page with `Ctrl+F`: the cause and the action are next to it. The most common cases: the server was started from the wrong folder (`Could not import module`), the port is busy (`address already in use`) and the data did not pass the check (`422`, look at the `loc` field).

Message → cause → what to do → where it is covered. Collected from the "common errors" sections of the book's steps and parts.
Search by the error text (`Ctrl+F`) or by the response code. What each code means in News Hub:
[Response Codes](http_status_codes.md). Many News Hub messages are in Ukrainian; they are given here exactly as shown, with a translation in brackets.

## Startup { #startup }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `Could not find a default file to run` (`fastapi dev`) or `Could not import module "news_hub.api"` (`uvicorn`) | the server was not started from the step's folder | `cd steps/NN_<topic>`, then `fastapi dev` | [step 1](../tutorials/01_fastapi_basics/checkpoint.md#mistakes) |
| `ModuleNotFoundError: No module named 'news_hub'` | a script outside the step folder: Python looks for packages next to the script | run from the step folder or `PYTHONPATH=. python path/to/script.py` | [step 2](../tutorials/02_typing_pydantic/checkpoint.md#mistakes), [step 6](../tutorials/06_ai_dev_tools/checkpoint.md#mistakes) |
| `python api.py` starts nothing | `app` is only an object, the server is uvicorn | `uvicorn module:app` | [What Is FastAPI](../03_fastapi_core/what_is_fastapi.md#mistakes) |
| `[Errno 98] address already in use` (Windows: `[WinError 10048]`) | port 8000 is taken | `uvicorn … --port 8010` | [step 1](../tutorials/01_fastapi_basics/checkpoint.md#mistakes) |
| `ValueError: невідомий LLM_PROVIDER: 'gemeni'` ("unknown LLM_PROVIDER"), `Application startup failed` | a typo in the provider name | `gemini`, `anthropic` or `fake` | [step 7](../tutorials/07_llm_api/checkpoint.md#mistakes) |
| `RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш …` ("... a bcrypt hash ...") | the variable holds the password and not the hash; or the hash is in double quotes and the shell ate `$2b`, `$12` | `python -m news_hub.security`; the hash in single quotes | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |
| `RuntimeError: JWT_SECRET має бути не коротшим за 32 символи` ("JWT_SECRET must be at least 32 characters") | a short secret or only the hash is set | the secret from `python -m news_hub.security` | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |
| `RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://` ("Telegram sends webhooks only to https://") | a webhook on `http://` without `TELEGRAM_API_URL` | `https://` on the server; `http://` only with the stand-in | [step 9](../tutorials/09_telegram_bot/checkpoint.md#mistakes) |
| `RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів …` ("32–256 characters ...") | the secret is missing, short or has a space | `python -c 'import secrets; print(secrets.token_urlsafe(48))'` | [step 9](../tutorials/09_telegram_bot/checkpoint.md#mistakes) |
| `ZoneInfoNotFoundError: 'No time zone found with key Europe/Kyiv'` | Windows has no time zone database and `tzdata` is not installed | `pip install -r requirements.txt` (it has `tzdata`) | [step 6](../tutorials/06_ai_dev_tools/checkpoint.md#mistakes) |
| `PydanticImportError` on `from pydantic import BaseSettings` | in Pydantic 2 settings are a separate package | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` | [Settings](../02_typing_and_pydantic/settings.md#mistakes) |
| `extra_forbidden` when `Settings()` starts | `.env` has other keys (`DOCKER_PORT`) and `extra` is `forbid` by default | `extra="ignore"` or a filter by prefix | [Settings](../02_typing_and_pydantic/settings.md#extra) |
| `PydanticUserError: Please use typing_extensions.TypedDict …` | `TypedDict` from `typing` on Python < 3.12 | `from typing_extensions import TypedDict` | [step 2](../tutorials/02_typing_pydantic/checkpoint.md#mistakes) |
| `AssertionError: A path prefix must not end with '/'` | `APIRouter(prefix="/v1/")` | `prefix="/v1"` | [API Versioning](../01_http_and_rest/versioning.md#mistakes) |

## `422` and data validation { #validation }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `422` for a "correct" request | the parameter is in the wrong place: a model goes in the JSON body, a simple type in the query string | look at `loc`: `["query", …]` or `["body", …]` | [step 1](../tutorials/01_fastapi_basics/checkpoint.md#mistakes) |
| `422 Field required` for <code>x: str &#124; None</code> | without `= None` the field is required (it can only be `null`) | <code>x: str &#124; None = None</code> | [Type annotations](../02_typing_and_pydantic/type_hints.md#mistakes) |
| `422` on `/items/stats` | `/items/{id}` is declared earlier, `"stats"` is not an `int` | specific paths first | [Route order](../03_fastapi_core/path_and_query.md#route-order) |
| `422` with `loc: ["header", …]` | a required `Header()` without a default | `= None` if the header is optional | [An HTTP Request and Response](../01_http_and_rest/http_anatomy.md#reference) |
| `422` with `loc: ["body", 0]`, `json_invalid` | the body is not JSON (an extra comma, single quotes, `curl -d` without `Content-Type`) | check the body; `-H 'Content-Type: application/json'` | [Architecture](architecture.md#di) |
| `extra_forbidden`, `Extra inputs are not permitted` | the body has a field that the model with `extra="forbid"` does not have | remove the field or change `extra` | [`ConfigDict`](../02_typing_and_pydantic/config_dict.md#extra) |
| `422` on `PATCH` with `{"title": null}` in News Hub | `NewsPatch` forbids an explicit `null` | if you do not change a field, do not send it | [Pydantic 2 Models](../02_typing_and_pydantic/pydantic_models.md#mistakes) |
| correct requests → `422` after `strict=True` | strict does not convert JSON strings to `date`, `UUID`, `Decimal` | strict in specific places: `StrictInt`, `StrictBool` | [lax and strict](../02_typing_and_pydantic/strict_mode.md#mistakes) |
| the body became a query parameter | the model is declared inside a function with `from __future__ import annotations` | declare models at module level | [Type annotations](../02_typing_and_pydantic/type_hints.md#mistakes) |

## `500` and responses { #responses }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `ResponseValidationError` with `'loc': ('response', 'id')`, `'input': None` | the object was returned before `flush()`: there was no `INSERT` yet | `await session.flush()` after `add` | [step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#flush) |
| `ResponseValidationError` on `AwareDatetime` | SQLite returns a naive `datetime` | `datetime` in the response model or tests on PostgreSQL | [Dates](../02_typing_and_pydantic/special_types.md#aware-response) |
| `ResponseValidationError` / `get_attribute_error` with `MissingGreenlet` | a lazy SQLAlchemy relationship is read outside `await` (Pydantic accesses the attribute) | `selectinload(...)` in the query; `lazy="raise"` so that the error is explicit | [`from_attributes`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| `DetachedInstanceError` in the response | the object left the session and the attribute is not loaded | load it before the session closes | [`from_attributes`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| `500` instead of `422` after `model_validate` in a route | a `ValidationError` in your code is a server error | `try` → `HTTPException(422, ...)` or a model in the signature | [`ValidationError`](../02_typing_and_pydantic/validation_error.md#inside-route) |
| `500` in your own `422` handler | `exc.errors()` with `ctx` (`ValueError`) cannot be serialized into JSON | `include_context=False` or `jsonable_encoder` | [`ValidationError`](../02_typing_and_pydantic/validation_error.md#mistakes) |
| `TypeError: Object of type HttpUrl is not JSON serializable` | `json.dumps(item.model_dump())` | `model_dump(mode="json")` or `model_dump_json()` | [step 2](../tutorials/02_typing_pydantic/checkpoint.md#mistakes) |
| `201` although `COMMIT` failed | `Depends(get_db)` without `scope="function"`: `COMMIT` after the response | `Depends(get_db, scope="function")` | [A session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope) |
| `TypeError: Depends() got an unexpected keyword argument 'scope'` | FastAPI older than 0.121 | raise the lower bound in `requirements.txt` | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| `TypeError: FastAPI.__init__() got an unexpected keyword argument 'max_body_size'` | FastAPI older than 0.164 | `fastapi>=0.166` in `requirements.txt` | [step 12](../tutorials/12_ci_cd/what_to_check.md#min-versions-broken) |
| `DependencyScopeError: Lifespan dependency "…" requires "request" to be a dependency with scope="lifespan"` | a dependency with `scope="lifespan"` takes `Request` or an ordinary dependency | make a per-request resource an ordinary dependency that takes the lifespan resource | [Dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps) |
| `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` | Starlette 1.x and `httpx2` is not installed | add `httpx2` to `requirements` | [What's New in the Versions](whats_new.md#clients) |
| `200` with `{"error": "…"}` | the error was returned as a dictionary | `raise HTTPException(404, …)` | [Status Codes](../01_http_and_rest/status_codes.md#mistakes) |
| `500`, but a duplicate is the client's fault | an unhandled `IntegrityError` | `except IntegrityError` → `409` | [Status Codes](../01_http_and_rest/status_codes.md#mistakes) |

## Database and migrations { #database }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `sqlite3.OperationalError: no such table: news` | migrations are not applied (`lifespan` does not create tables) | `alembic upgrade head` with the same `DATABASE_URL` | [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#mistakes) |
| `no such column: news.summary` | the database is at an old revision | `alembic upgrade head` | [step 7](../tutorials/07_llm_api/checkpoint.md#mistakes) |
| `FAILED: No 'script_location' key found in configuration.` | `alembic` was not run from the step folder | `cd steps/NN_<topic>` | [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#mistakes) |
| `ConnectionRefusedError: … ('127.0.0.1', 5432)` | PostgreSQL is not running or uses another port | `docker compose up -d db`; check `DATABASE_URL` | [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#mistakes) |
| migrations ran, but the server "does not see" the news | `DATABASE_URL` is set in only one terminal | set it in both; without it the file `news_hub.db` in the current folder is used | [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#mistakes) |
| `OperationalError unknown function: now()` on SQLite | an autogenerated migration with `server_default=sa.text('now()')` | `sa.func.now()` | [Migrations](../tutorials/03_sqlalchemy_alembic/alembic.md#autogenerate) |
| `FAILED: New upgrade operations detected` in CI | `tables.py` changed without a migration | `alembic revision --autogenerate -m "…"`, read the migration | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| a Cyrillic search on SQLite finds nothing | the built-in SQLite `lower()` does not know Cyrillic | an engine through `make_engine` (it registers `_unicode_lower`) | [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#mistakes) |
| `500 no such table` with `sqlite:///:memory:` and `def` endpoints | each thread of the pool gets its own empty database | `poolclass=StaticPool` or a file | [HTTP Methods](../01_http_and_rest/http_methods.md#mistakes) |
| `InterfaceError: cannot rollback; the transaction is already committed` | a Unit of Work with asyncpg calls `rollback()` after `commit()` | roll back only an uncommitted transaction | [Architecture](architecture.md#uow) |

## Redis, cache, limits { #redis }

| Message | Cause | What to do | Where |
|---|---|---|---|
| everything is `200`, but `X-Cache` is always `MISS`; the log has `WARNING … Redis недоступний … Error 111 connecting to localhost:6379` (`Redis недоступний` means "Redis is unavailable") | Redis is not running: without Redis the cache and the limit are skipped, the database serves the requests | `docker compose up -d redis` or `REDIS_URL=fakeredis://` | [step 4](../tutorials/04_middleware_redis/checkpoint.md#mistakes) |
| `429` in Swagger after experiments | 5 scrapes in 60 s from your address | wait for `Retry-After` or `redis-cli DEL rate:scrape:127.0.0.1` | [step 4](../tutorials/04_middleware_redis/checkpoint.md#mistakes) |
| `429 забагато запитів: 5 за 300 с` ("too many requests: 5 per 300 s") for the right password | the login limit counts all attempts | wait; for development use a larger `LOGIN_RATE_LIMIT` | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |
| `429 забагато невдалих входів під цим іменем; спробуй через N с` ("too many failed logins under this name; try again in N s") for the right password | `LOGIN_FAIL_LIMIT` (20) failed logins under this name per `LOGIN_FAIL_WINDOW` (900 s), from all addresses together; someone is guessing the password or you made mistakes yourself | wait for `Retry-After`; if it is an attack, it is what closed the login; reset: `redis-cli DEL login:fail:<first 32 characters of the sha256 of the lowercase name>` | [The login limit by name](../08_security/secrets_and_headers.md#news-hub-fixes) |
| the API shows old data after a direct change in the database | the cache does not know about writes that bypass the API | wait for the TTL (60 s) or `redis-cli INCR news:version` | [step 4](../tutorials/04_middleware_redis/checkpoint.md#mistakes) |
| in tests a job is `done` at once, on a server it is `queued` | `TestClient` waits for background tasks, a server does not | poll the status on a server | [step 4](../tutorials/04_middleware_redis/checkpoint.md#mistakes) |
| all clients share one limit `rate:login:<nginx address>` | uvicorn does not trust `X-Forwarded-For` from nginx | `FORWARDED_ALLOW_IPS` = the nginx `ipv4_address` | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |

## Tests { #tests }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `DependencyScopeError: Lifespan dependency ... was not initialized` | `TestClient(app)` without `with`: the application did not start, the lifespan dependency was not created | `with TestClient(app) as client:` | [step 1](../tutorials/01_fastapi_basics/checkpoint.md#mistakes) |
| `AttributeError: 'State' object has no attribute ...` | the same for a resource in `app.state`: `lifespan` did not run | `with TestClient(app) as client:` | [step 4](../tutorials/04_middleware_redis/cache.md#client) |
| `'State' object has no attribute 'redis'` in an async test | `ASGITransport` does not run `lifespan` | `async with app.router.lifespan_context(app):` | [step 5](../tutorials/05_api_testing/checkpoint.md#mistakes) |
| `async def functions are not natively supported` | no `@pytest.mark.asyncio` or `pytest-asyncio` | the marker; `pip install -r requirements.txt` | [step 5](../tutorials/05_api_testing/checkpoint.md#mistakes) |
| `Expected 'parse_rbc_news' to be called once. Called 0 times.` | the patch is where the function is defined, not where it is looked up | `mock.patch("news_hub.scraper.parse_rbc_news")` | [step 5](../tutorials/05_api_testing/mock_network.md) |
| `PytestUnknownMarkWarning: Unknown pytest.mark.unit` | the marker is not declared | `markers = …` in `pytest.ini` | [step 5](../tutorials/05_api_testing/checkpoint.md#mistakes) |
| `pytest -m unitt` → everything `deselected` | a typo: `-m` is not checked | `pytest --markers` | [step 5](../tutorials/05_api_testing/checkpoint.md#mistakes) |
| coverage is too low on the session lines | coverage does not see the greenlet of async SQLAlchemy | `concurrency = thread,greenlet` in `.coveragerc` | [step 5](../tutorials/05_api_testing/coverage.md) |
| a replacement from one test affects others | `dependency_overrides` is not cleared | `.clear()` in a fixture after `yield` | [Dependencies](../03_fastapi_core/dependencies.md#mistakes) |
| `RuntimeError: Router is already attached to <Dispatcher …>` | the aiogram router is a module variable and there are two dispatchers | a new router for every dispatcher: `build_router()` | [step 9](../tutorials/09_telegram_bot/checkpoint.md#mistakes) |
| `test_runs_as_non_root_and_cannot_change_code`: `assert 0 != 0` | the image was built from `/mnt/c` in WSL: the files are `rwxrwxrwx` | build from a clone on a Linux filesystem | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |

## LLM { #llm }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `503 LLM не налаштовано: задай GEMINI_API_KEY …` ("LLM is not configured: set ...") | no key (for Anthropic, also `ANTHROPIC_MODEL`) | a key or `LLM_PROVIDER=fake` | [step 7](../tutorials/07_llm_api/checkpoint.md#mistakes) |
| `502 … gemini відхилив запит (400): API key not valid` ("gemini rejected the request") | an invalid key (Gemini answers `400`) | check the key; after 5 failures the breaker turns analysis off for 300 s | [step 7](../tutorials/07_llm_api/checkpoint.md#mistakes) |
| `503 … спробуй через 300 с` ("try again in 300 s") after the key is fixed | the breaker is still open (`cb:llm:open` in Redis) | wait for `Retry-After` or delete the key locally | [Circuit breaker](../tutorials/07_llm_api/circuit_breaker.md) |
| you changed the prompt and the answers are old | the cache is by a hash of the text with `PROMPT_VERSION` | increase `PROMPT_VERSION` | [step 7](../tutorials/07_llm_api/db_cache_cost.md) |

## Security and webhooks { #security }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `503 адмін-доступ не налаштовано` ("admin access is not configured") | the variables are set in another terminal or after startup | `export …` in the same shell and restart | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |
| `401 токен прострочений` ("the token has expired") | a token lives `JWT_EXPIRE_MINUTES` (30) minutes | log in again | [step 8](../tutorials/08_security/checkpoint.md#mistakes) |
| `400 заборонена адреса: … loopback` / `порт 8080` ("forbidden address" / "port 8080") | `safe_fetch` goes only to the public internet on 80/443 | in tests, your own `FetchPolicy` through `dependency_overrides` | [SSRF](../tutorials/08_security/ssrf.md) |
| webhook → `401 підпис не збігається` ("the signature does not match") | some bytes were signed, others were sent | sign exactly the body you send | [FastAPI Webhook Example: HMAC Signature, Replay Protection](../tutorials/08_security/webhooks.md) |
| webhook → `401 запит старший за 300 с` ("the request is older than 300 s") | the sender's clock is off by more than 5 min | NTP; sign right before sending | [FastAPI Webhook Example: HMAC Signature, Replay Protection](../tutorials/08_security/webhooks.md) |
| webhook → `401 X-Webhook-Delivery: 8–64 символи A-Z a-z 0-9 _ -` ("8–64 characters") | the delivery id header is missing, or the id is too short or has other characters | `X-Webhook-Delivery: <uuid4().hex>`, the same id in the signature `"<t>.<id>." + body` | [Webhooks in News Hub](../08_security/webhooks_and_signatures.md#news-hub) |
| webhook → `200` instead of `202`, no new scraping started | the same `X-Webhook-Delivery` as an already accepted delivery: this is a repeat, the response is the existing job | a new event gets a new id; a retry after a timeout keeps the same id (as intended) | [A repeated delivery](../08_security/webhooks_and_signatures.md#news-hub-replay) |
| webhook → `409 ця доставка ще обробляється` ("this delivery is still being processed") | two deliveries with one id at once: the first has not created the job yet | retry in a second: you will get `200` with the same job | [A repeated delivery](../08_security/webhooks_and_signatures.md#news-hub-replay) |

## CORS { #cors }

| Browser message | Cause | What to do | Where |
|---|---|---|---|
| `No 'Access-Control-Allow-Origin' header is present` | the origin did not match (an extra `/` at the end, another port or scheme) | the exact origin: `https://ui.example.com` | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#mistakes) |
| "CORS error" for a failed request | a `500` always comes without CORS headers | look at the server log | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#errors) |
| `429`/`401` without CORS headers | middleware was added after `CORSMiddleware` (which is then not outermost) | add `CORSMiddleware` last | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#mistakes) |
| `X-Request-ID` is not visible in `fetch` | a script sees only the standard headers | `expose_headers=["X-Request-ID"]` | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#mistakes) |

## Telegram { #telegram }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `Задай BOT_TOKEN …` ("Set BOT_TOKEN ..."), code 1 | `python -m news_hub.bot` without a token | a token or the stand-in with `TELEGRAM_API_URL` | [step 9](../tutorials/09_telegram_bot/checkpoint.md#mistakes) |
| `TelegramBadRequest: … can't parse entities` | someone else's text in HTML without escaping | `esc` / `link` | [HTML replies](../tutorials/09_telegram_bot/html_replies.md) |
| `409 Conflict: can't use getUpdates method while webhook is active` | the webhook is on and polling was started | one token, one mode | [Polling and webhook](../tutorials/09_telegram_bot/polling_webhook.md) |
| `POST /api/telegram/webhook` → `503` | no `BOT_TOKEN` or `TELEGRAM_WEBHOOK_URL` / secret | this is expected in polling mode | [step 9](../tutorials/09_telegram_bot/checkpoint.md#mistakes) |
| `RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: …` ("BOT_ADMIN_IDS is set but admin access is not") at startup | bot admins are part of the API admin settings, and `JWT_SECRET` and `ADMIN_PASSWORD_HASH` are not set | set both or remove `BOT_ADMIN_IDS` | [Two entry points, one rule](../08_security/authorization.md#news-hub-two-entries) |
| `RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, …` ("numeric Telegram ids separated by commas") | the list has a `@username`, a group `chat_id` with letters or another character | numeric user ids: `1001,2002` | [FastAPI Environment Variables: a Full List for a Project](env_vars.md#security) |
| the bot: `Забагато зборів: 5 за 60 с; спробуй через T с.` ("Too many scrapes: 5 per 60 s; try again in T s.") | `/scrape` has the same limit as `POST /api/scrape*` (`RATE_LIMIT_REQUESTS` per `RATE_LIMIT_WINDOW`), with a separate counter for each admin | wait; for development use a larger `RATE_LIMIT_REQUESTS` | [Two entry points, one rule](../08_security/authorization.md#news-hub-two-entries) |

## Docker { #docker }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `unable to open database file` on `alembic upgrade head` in a container | the database is in `/app`, and the user `app` cannot write there | `DATABASE_URL` on `/data` and `-v news_data:/data` | [step 10](../tutorials/10_docker/checkpoint.md#mistakes) |
| `"redis":"ConnectionError"`, `connecting to localhost:6379` | `localhost` in a container is the container itself | `REDIS_URL=redis://redis:6379/0` in a shared network | [step 10](../tutorials/10_docker/checkpoint.md#mistakes) |
| `Connection refused` on `localhost:8000` from your computer | no `-p 8000:8000` or uvicorn listens on `127.0.0.1` | `-p 8000:8000`, `--host 0.0.0.0` | [step 10](../tutorials/10_docker/checkpoint.md#mistakes) |
| `Exited (3)`, `RuntimeError: ADMIN_PASSWORD_HASH …` with `--env-file` | in `--env-file` the value is taken together with the quotes | `python -m news_hub.security --env-file` | [step 10](../tutorials/10_docker/checkpoint.md#mistakes) |
| `docker stop` takes 10 s, `exit 137` | the shell form of `CMD`: `/bin/sh` receives `SIGTERM` | the exec form `CMD ["uvicorn", …]` | [step 10](../tutorials/10_docker/health_shutdown.md) |
| `.env` or `.venv` in the image | they are not in `.dockerignore` | add them; replace any keys that got into the image | [step 10](../tutorials/10_docker/image_contents.md) |
| every build installs all dependencies | `COPY . .` before `pip install` | first `COPY requirements.txt .` + `pip install` | [Layers and cache](../tutorials/10_docker/layers_cache.md) |

## Compose and deployment { #compose }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `failed to create network …_edge: … Pool overlaps with other one on this address space` | another Docker network already occupies `172.28.0.0/…` (the default `EDGE_SUBNET`) | find it: `docker network inspect $(docker network ls -q) --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}}{{end}}'`; set in `.env` (or the shell environment) a free subnet and an nginx address in it: `EDGE_SUBNET=10.231.9.0/24`, `NGINX_IP=10.231.9.10`; do not edit `docker-compose.yml`: `NGINX_IP` feeds both `ipv4_address` and `FORWARDED_ALLOW_IPS` | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `required variable POSTGRES_PASSWORD is missing a value` | there is no `.env` or the password is empty | `cp .env.example .env` and fill it in | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `The "pVoAkKpIgbdK5I" variable is not set. Defaulting to a blank string.` | a value with `$` in `.env` without quotes | single quotes: `ADMIN_PASSWORD_HASH='$2b$12$…'` | [Secrets in `.env`](../tutorials/11_compose_deploy/env_secrets.md) |
| `container …-api-1 is unhealthy` | `docker compose logs api`: often a truncated hash | `python -m news_hub.security`, the lines as printed | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `service "migrate" didn't complete successfully: exit 255` | the migration failed | `docker compose logs migrate` | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `Bind for 0.0.0.0:80 failed: port is already allocated` | port 80 is taken | `HTTP_PORT=8080` in `.env` | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `/docs` and `/openapi.json` → `404` on a server, but they work locally | Compose sets `DOCS_ENABLED: ${DOCS_ENABLED:-false}` | this is intended; temporarily `DOCS_ENABLED=true` in `.env` and `docker compose up -d api` | [Headers and `/docs`](../08_security/secrets_and_headers.md#news-hub-fixes) |
| nginx answers `502` for the first seconds | `depends_on` without `condition: service_healthy` | `condition: service_healthy` | [depends_on and Migrations](../tutorials/11_compose_deploy/startup_order.md) |
| `"database":"ConnectionRefusedError"` while `(healthy)` | `localhost` in `DATABASE_URL` inside a container | `@postgres:5432` | [step 11](../tutorials/11_compose_deploy/checkpoint.md#mistakes) |
| `./scripts/backup.sh`: `service "postgres" is not running` | the stack was started with `-p <name>` | `COMPOSE_PROJECT_NAME=<name> ./scripts/backup.sh` | [Backup](../tutorials/11_compose_deploy/backup_restore.md) |

## CI { #ci }

| Message | Cause | What to do | Where |
|---|---|---|---|
| `./scripts/smoke.sh: Permission denied` (code 126) | a file from NTFS (`core.filemode=false`): the git index has no executable bit | `git update-index --chmod=+x steps/12_ci_cd/scripts/smoke.sh` | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| `ADMIN_PASSWORD: задай ADMIN_PASSWORD …` ("set ADMIN_PASSWORD ...") | smoke without the variable | `ADMIN_PASSWORD=… ./scripts/smoke.sh` | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| `.env уже є — не чіпаю` (".env already exists, not touching it"), code 1 | `make_env.py` does not overwrite `.env` | delete the old `.env` or use its password | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| `JSONDecodeError: Expecting value` after `✓ nginx відповідає` ("nginx answers") | a wrong password: `/api/admin/token` → `401`, `curl -sf` gave an empty body | the right password or a new `.env` | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| a PR without the `news_hub — CI/CD` check | only files outside `paths` changed | that is expected for `docs/` | [GitHub Actions Not Running on Pull Request: Triggers](../tutorials/12_ci_cd/triggers.md) |
| a required check "waits" forever | a workflow with `paths` did not start, and the check is required | make required only the checks that run on every PR | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| `✗ база й Redis без портів назовні` ("database and Redis without ports exposed") | `ports` were added for `postgres`/`redis` in `docker-compose.yml` | ports only in `docker-compose.dev.yml` | [step 12](../tutorials/12_ci_cd/checkpoint.md#mistakes) |
| job "dependencies and secrets" (`залежності й секрети`): `git diff --exit-code -- requirements.lock` fails, the diff has new packages | `requirements.txt` changed but `requirements.lock` was not regenerated | in `steps/12_ci_cd`: `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` and commit both files | [Supply chain in News Hub](../08_security/owasp_api_top10.md#owasp-top10-2025) |
| the same job: `pip-audit` found a vulnerability | a version in the lock has a known CVE (the PyPA database) | raise the lower bound in `requirements.txt` (or `uv pip compile … --upgrade-package <package>`), regenerate the lock | [Supply chain in News Hub](../08_security/owasp_api_top10.md#owasp-top10-2025) |
| the same job: gitleaks found a secret | some commit in the history has something like a key or token | a real secret: **replace** it (deleting it from history does not undo the leak); a training value: put the exact string into the `.gitleaks.toml` allowlist | [Secrets in git](../08_security/secrets_and_headers.md#debugging) |
| the step 12 image: `ModuleNotFoundError` for a just added package | the Dockerfile installs `requirements.lock` (`--require-hashes`), not `requirements.txt` | regenerate the lock (the row above) | [Supply chain in News Hub](../08_security/owasp_api_top10.md#owasp-top10-2025) |

## Frequently asked questions { #faq }

| Question | Short answer | Where in the book |
|---|---|---|
| Why two models for one news item (`NewsItem` and `NewsRow`)? | one checks the data on the way in, the other is a table row; they change for different reasons | [step 3](../tutorials/03_sqlalchemy_alembic/index.md) |
| Why does `/api/news/search` return `422` and not a result? | the route with the `/{news_id}` parameter is declared earlier; specific paths go first | [step 1](../tutorials/01_fastapi_basics/checkpoint.md), [step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md) |
| `async def` or `def`? | `async def` only with `await` on non-blocking calls; blocking code goes into `def` | [Part IV](../04_async/README.md) |
| Why can't you pass a database session to a background task? | the task lives longer than the request: the session is already closed, and nobody will COMMIT | [step 4](../tutorials/04_middleware_redis/index.md) |
| Why is the cache invalidated in middleware and not in the endpoint? | `get_db` does the COMMIT after the endpoint; invalidation before COMMIT gives old data under a new version | [step 4](../tutorials/04_middleware_redis/index.md) |
| The tests are green on fakeredis and SQLite: is that enough? | for logic, yes; for races, `ON CONFLICT` and query plans, run them on real servers | [step 5](../tutorials/05_api_testing/index.md), [step 12](../tutorials/12_ci_cd/what_to_check.md) |
| Why `FakeLLM` if there is a key? | tests without the network, without spending money and with a predictable answer | [step 7](../tutorials/07_llm_api/index.md) |
| A JWT can be "decoded": is that a hole? | a JWT is signed, not encrypted: anyone can read it, only the owner of the secret can forge it | [Part VIII](../08_security/README.md) |
| Why doesn't the bot call the API over HTTP? | the bot and the API are two interfaces over the same repositories; an extra network call is one more point of failure | [step 9](../tutorials/09_telegram_bot/index.md) |
| Why is there no `pytest` in the image? | a production container needs only the runtime dependencies (`requirements.txt`) | [step 10](../tutorials/10_docker/index.md) |
| Why `alembic check` in CI if the migrations already exist? | it catches a model changed without a migration (and the other way round) | [step 12](../tutorials/12_ci_cd/what_to_check.md#alembic-check) |
| I created an index, but the query did not get faster | the index must match the expression that the code really sends; look at `EXPLAIN` | [the final lab](../labs/final_search_index.md#measure) |

**Official documentation:** [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/): `HTTPException` and your own handlers; [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/): `fastapi dev` and `fastapi run`.
