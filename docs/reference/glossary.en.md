---
title: "Backend Terms Explained: a FastAPI and API Glossary"
description: "Backend development terms in plain words: ASGI, bcrypt, cache-aside, JWT, middleware, ORM, SSRF, webhook and others, with a link to a chapter with code."
---

# Backend Terms Explained: a FastAPI and API Glossary

**In short.** Here are short explanations of the terms you meet when building an API in Python: a one-sentence definition and a link to the place with an example. Look for the word you need with `Ctrl+F`.

The book's terms: a short definition and where it is covered. First the Latin-script terms, alphabetically, then the other terms (in the order of the Ukrainian original). Django terms
are in the [glossary of the Django book](https://nikoriak.dev/notes_chat_app/en/GLOSSARY/).

## A–Z { #latin }

| Term | What it is | Where |
|---|---|---|
| **Alembic** | schema migrations for SQLAlchemy: `revision --autogenerate`, `upgrade head`, `check` | [step 3](../tutorials/03_sqlalchemy_alembic/alembic.md) |
| **`Annotated`** | `Annotated[T, metadata]`: the type first, then `Query(...)`, `Depends(...)`, `Field(...)` | [Type annotations](../02_typing_and_pydantic/type_hints.md#annotated) |
| **API Gateway** | a single entry point in front of several services: TLS, routing, limits | [Architecture](architecture.md#microservices) |
| **APIRouter** | a group of routes with a shared prefix, tags and dependencies | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#router) |
| **ASGI** | the interface between an async server (uvicorn) and an application (FastAPI): HTTP, WebSocket, lifespan | [Architecture](architecture.md#asgi-wsgi) |
| **`BackgroundTasks`** | functions that FastAPI runs in the same process after the response is sent | [step 4](../tutorials/04_middleware_redis/background_jobs.md) |
| **bcrypt** | a slow password hash with a salt and a number of rounds (`$2b$12$…`) | [step 8](../tutorials/08_security/admin_jwt.md) |
| **BFF** | Backend for Frontend: a service that gathers data from several services for one client | [Architecture](architecture.md#microservices) |
| **cache-aside** | the cache first; if it is missing, the database, and the result is put into the cache | [step 4](../tutorials/04_middleware_redis/cache.md) |
| **CI/CD** | automatic checking of every change (CI) and publishing of the result (CD) | [step 12](../tutorials/12_ci_cd/index.md) |
| **circuit breaker** | after N failures in a row it stops calling the provider for a time `T` and answers `503` at once | [step 7](../tutorials/07_llm_api/circuit_breaker.md) |
| **CORS** | browser rules about which sites may read API responses; the server allows it with `Access-Control-*` headers | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md) |
| **`Depends`** | a dependency declaration: FastAPI calls the function and passes the result into the endpoint | [Dependencies](../03_fastapi_core/dependencies.md) |
| **DI** | Dependency Injection: code receives resources from outside instead of creating them, so they are easy to replace in tests | [Dependencies](../03_fastapi_core/dependencies.md) |
| **`dependency_overrides`** | a dictionary "dependency → replacement" for tests | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#depends) |
| **event loop** | one thread switches between coroutines while they wait for I/O | [Architecture](architecture.md#endpoint-types) |
| **`exclude_unset`** | `model_dump(exclude_unset=True)`: only the fields the client sent; the basis of `PATCH` | [Pydantic 2 Models](../02_typing_and_pydantic/pydantic_models.md#exclude-unset) |
| **fakeredis** | a Redis in process memory for tests; `REDIS_URL=fakeredis://` | [step 4](../tutorials/04_middleware_redis/index.md) |
| **`FakeLLM`** | an LLM client without a network, with predictable answers; `LLM_PROVIDER=fake` | [step 7](../tutorials/07_llm_api/llm_client.md) |
| **`flush`** | send the SQL to the database now (get the `id`, constraint errors), `COMMIT` later | [step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md#flush) |
| **`from_attributes`** | Pydantic builds a model from the attributes of an object (a SQLAlchemy row) | [`ConfigDict`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| **healthcheck** | a command Docker uses to check a container; in News Hub, `/health` (image) and `/health/ready` (Compose) | [step 10](../tutorials/10_docker/health_shutdown.md) |
| **HMAC** | a message signature with a shared secret: `sha256=<hex>` over the time and body | [step 8](../tutorials/08_security/webhooks.md) |
| **IDOR** | access to someone else's object by substituting its `id`; the defense is to search only among your own, someone else's → `404` | [Collections](../01_http_and_rest/collections.md#security) |
| **idempotency** | repeating a request gives the same state as one request: `GET`, `PUT`, `DELETE` yes, `POST` no | [HTTP Methods](../01_http_and_rest/http_methods.md) |
| **`Idempotency-Key`** | a header by which the server recognizes a repeat of the same `POST` | [HTTP Methods](../01_http_and_rest/http_methods.md) |
| **JSON Schema** | a description of JSON structure; Pydantic generates it for OpenAPI and for the LLM response | [step 7](../tutorials/07_llm_api/json_schema.md) |
| **JWT** | a signed token `header.data.signature`; News Hub checks `exp`, `sub`, `role` | [step 8](../tutorials/08_security/admin_jwt.md) |
| **lax / strict** | Pydantic modes: whether to convert `"5"` into `5` or not | [lax and strict](../02_typing_and_pydantic/strict_mode.md) |
| **`lifespan`** | the application's startup and shutdown code: before `yield` and after | [Dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan) |
| **liveness / readiness** | "the process is alive" (`/health`) and "ready to serve: database and Redis are reachable" (`/health/ready`) | [step 10](../tutorials/10_docker/health_shutdown.md) |
| **LLM** | a large language model; in News Hub, Gemini or Anthropic behind the `LLMClient` interface | [step 7](../tutorials/07_llm_api/index.md) |
| **mass assignment** | a client sets fields it should not (`is_admin`), because the body is copied into the model as a whole | [`ConfigDict`](../02_typing_and_pydantic/config_dict.md#mass-assignment) |
| **middleware** | code around every request: sees the request before the endpoint and the response after | [step 4](../tutorials/04_middleware_redis/middleware.md) |
| **`MissingGreenlet`** | a SQLAlchemy async error: a lazy relationship is loaded outside `await` | [`ConfigDict`](../02_typing_and_pydantic/config_dict.md#from-attributes) |
| **mock / fake** | a mock replaces a call and checks how it was called; a fake is a working simplified implementation | [step 5](../tutorials/05_api_testing/fake_server.md) |
| **OpenAPI** | a machine-readable description of an API (`/openapi.json`), from which `/docs` and clients are built | [OpenAPI](../03_fastapi_core/openapi.md) |
| **PID 1** | the first process of a container; it is the one that receives `SIGTERM` from `docker stop` | [step 10](../tutorials/10_docker/health_shutdown.md) |
| **polling / webhook (Telegram)** | the bot asks `getUpdates` itself / Telegram sends an update to an HTTPS address | [step 9](../tutorials/09_telegram_bot/polling_webhook.md) |
| **preflight** | an `OPTIONS` request with which the browser asks CORS permission before a "non-simple" request | [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#preflight) |
| **prompt injection** | text from data (the news) that tries to control the model as an instruction | [step 7](../tutorials/07_llm_api/prompt_injection.md) |
| **`Protocol`** | a structural interface for mypy: "has methods X" without a common base class | [Type annotations](../02_typing_and_pydantic/type_hints.md#protocol) |
| **Pydantic** | a library for validating and serializing data by type annotations | [Part III](../02_typing_and_pydantic/README.md) |
| **rate limit** | a limit on the number of requests per time window; exceeding it gives `429` + `Retry-After` | [step 4](../tutorials/04_middleware_redis/rate_limit.md) |
| **replay** | sending an intercepted signed request again; the defense is a time in the signature and a log of signatures | [step 8](../tutorials/08_security/webhooks.md) |
| **Repository** | a class where all queries to one table live; an endpoint calls its methods | [step 3](../tutorials/03_sqlalchemy_alembic/repository.md) |
| **`response_model`** | a model FastAPI passes the response through: extra fields are dropped | [Response and Errors](../03_fastapi_core/responses_and_errors.md#response-model) |
| **REST** | an API style: resources at addresses, standard methods and codes, no state between requests | [REST API Principles Explained with Examples](../01_http_and_rest/rest_principles.md) |
| **`scope="function"`** | the code after a dependency's `yield` runs before the response is sent | [Dependencies](../03_fastapi_core/dependencies_lifecycle.md#yield-timing) |
| **`SecretStr`** | a string that prints as `**********`; the value is `get_secret_value()` | [Settings](../02_typing_and_pydantic/settings.md#secret) |
| **smoke test** | a short run of the main path on the real stack: "does it work at all" | [step 12](../tutorials/12_ci_cd/what_to_check.md) |
| **SSE** | Server-Sent Events: a stream of events from the server in one HTTP response | [API styles](../01_http_and_rest/api_styles.md#sse) |
| **SSRF** | at a client's request the server calls a place it should not: `localhost`, the internal network, cloud metadata | [step 8](../tutorials/08_security/ssrf.md) |
| **Starlette** | the ASGI toolkit FastAPI is built on | [What Is FastAPI Used For? Explained in Simple Words](../03_fastapi_core/what_is_fastapi.md) |
| **`TestClient`** | an HTTPX client that calls the application without a network; with `with` it runs `lifespan` | [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md#testing) |
| **threadpool** | the pool of threads (40) where FastAPI runs `def` endpoints and synchronous dependencies | [Architecture](architecture.md#endpoint-types) |
| **TTL** | the lifetime of a key in Redis; after it the key disappears by itself | [step 4](../tutorials/04_middleware_redis/cache.md) |
| **`TypedDict`** | a dictionary with known keys and types, for mypy and Pydantic | [step 2](../tutorials/02_typing_pydantic/type_hints_typeddict.md) |
| **Unit of Work** | all changes of one operation go in one transaction: `COMMIT` together or `ROLLBACK` together | [Architecture](architecture.md#uow) |
| **uvicorn** | the ASGI server that runs News Hub | [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md#run) |
| **WSGI** | the synchronous interface between server and application (Django without async, Flask) | [Architecture](architecture.md#asgi-wsgi) |
| **WebSocket** | a two-way connection over HTTP for messages in both directions | [API styles](../01_http_and_rest/api_styles.md#websocket) |
| **`X-Forwarded-For`** | a proxy header with the client's IP; trust only your own nginx (`FORWARDED_ALLOW_IPS`) | [step 11](../tutorials/11_compose_deploy/nginx_real_ip.md) |

## Other terms { #cyrillic }

| Term | What it is | Where |
|---|---|---|
| **validator** | a Pydantic function that checks or normalizes a field or a model | [Validators](../02_typing_and_pydantic/validators.md) |
| **cache version** | a number in the cache key; a write increases it, and the old keys are no longer read | [step 4](../tutorials/04_middleware_redis/cache.md) |
| **Telegram stand-in** | a local server with the Telegram API (`tests/telegram_twin.py`) for tests and development without a network | [step 9](../tutorials/09_telegram_bot/index.md) |
| **news snapshot** | saved news in `data/rbc_news_snapshot.json`; `{"source": "snapshot"}` collects from it without a network | [step 1](../tutorials/01_fastapi_basics/scrape_endpoint.md) |
| **coroutine** | an `async def` function that can pause at `await` and give the thread to others | [Architecture](architecture.md#endpoint-types) |
| **trust boundary** | the place where outside data enters the code; it is checked here | [step 2](../tutorials/02_typing_pydantic/trust_boundary.md) |
| **migration** | a versioned script that changes the database schema | [step 3](../tutorials/03_sqlalchemy_alembic/alembic.md) |
| **minimum versions** | a test run with the lowest allowed dependency versions (`--resolution lowest-direct`) | [step 5](../tutorials/05_api_testing/min_versions.md) |
| **image / container** | a build of files and settings / a process started from it | [step 10](../tutorials/10_docker/index.md) |
| **pagination** | returning a collection in parts: `skip`/`limit` or a cursor | [Collections](../01_http_and_rest/collections.md#pagination) |
| **patch where it is looked up** | `mock.patch("news_hub.scraper.parse_rbc_news")`: by the module that imported it, not the one that defined it | [step 5](../tutorials/05_api_testing/mock_network.md) |
| **Compose profile** | a service that starts only with `--profile <name>` (`polling`, `twin`) | [step 11](../tutorials/11_compose_deploy/index.md) |
| **connection pool** | a set of open database connections that requests take and give back | [Architecture](architecture.md#pool) |
| **session per request** | one SQLAlchemy session and one transaction per HTTP request (`get_db`) | [step 3](../tutorials/03_sqlalchemy_alembic/session_per_request.md) |
| **volume** | Docker storage that outlives the container (`pgdata`, `news_data`) | [step 10](../tutorials/10_docker/user_data_env.md) |
| **fixed window** | rate limit: a counter per key with the window's TTL (`INCR` + `EXPIRE NX`) | [step 4](../tutorials/04_middleware_redis/rate_limit.md) |
| **image layer** | the result of one `Dockerfile` instruction; unchanged layers come from the cache | [step 10](../tutorials/10_docker/layers_cache.md) |

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/): the official order of topics.
