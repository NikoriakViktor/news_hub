---
title: "FastAPI Production Checklist: async, Pools and Workers"
description: "FastAPI in production in brief: ASGI and WSGI, async def or def, blocking code, the connection pool, Repository, Unit of Work, microservices, a checklist."
---

# FastAPI Production Checklist: async, Pools and Workers

**In short.** Before deploying FastAPI check that there is no blocking code in `async def`, that the database pool multiplied by the number of workers does not exceed the database limit, and that secrets are in environment variables. The full checklist is at the end of the page; before it every topic is explained in brief.

A short account of how a FastAPI service behaves under load and how to build it from layers. The full parts are
[Part IV. Async](../04_async/README.md), [Part V. Databases](../05_databases/README.md),
[Part X. Docker and CI](../10_docker_and_ci/README.md). The measurements below were made on FastAPI 0.162, uvicorn 0.54,
PostgreSQL 16 (asyncpg 0.32).

## What FastAPI is { #fastapi }

| Component | Role |
|---|---|
| **Starlette** | the ASGI toolkit: routing, middleware, WebSocket, `TestClient` |
| **Pydantic** | validation of input data, serialization of the response, JSON Schema for `/docs` |
| **uvicorn** | the ASGI server: accepts connections and calls the application |

The type annotations in the signature are both the validation (`422` before your code is entered) and the documentation (`/docs`, `/redoc`,
`/openapi.json`). In detail: [What Is FastAPI Used For? Explained in Simple Words](../03_fastapi_core/what_is_fastapi.md).

## ASGI and WSGI { #asgi-wsgi }

| | WSGI (Django without async, Flask; Gunicorn) | ASGI (FastAPI; uvicorn) |
|---|---|---|
| unit of work | a worker (process or thread) for one request at a time | a coroutine in the event loop |
| how many requests at once | workers × threads | thousands, while they are **waiting** for I/O |
| the cost of one waiting request | a thread with its own stack (on Linux 8 MB of virtual memory is reserved) | a coroutine object, kilobytes |
| WebSocket, SSE | need a separate ASGI server | built in |
| CPU-heavy work | parallel in processes | blocks the event loop → move it to a process (`ProcessPoolExecutor`) |

A comparison on the same API: [FastAPI, Flask and Django](../03_fastapi_core/fastapi_flask_django.md#async), in
the Django book: [WSGI vs ASGI](https://nikoriak.dev/notes_chat_app/en/02_django_core/wsgi_vs_asgi/).

## Three kinds of endpoints { #endpoint-types }

```python
@app.get("/type1")
async def type1():
    await asyncio.sleep(0.5); return {"type": 1}      # the event loop is free

@app.get("/type2")
async def type2():
    time.sleep(0.5); return {"type": 2}               # the event loop stands still

@app.get("/type3")
def type3():
    time.sleep(0.5); return {"type": 3}               # thread pool
```

Concurrent requests (`httpx.AsyncClient` + `asyncio.gather`) to uvicorn with one process. In the output, `запитів по 0.5 с` means "requests of 0.5 s each":

```text
limiter {'tokens': 40}
/type1 100 запитів по 0.5 с → 0.60 с
/type2 10 запитів по 0.5 с → 5.01 с
/type3 100 запитів по 0.5 с → 1.55 с
```

| Kind | What happens | Result |
|---|---|---|
| `async def` + `await` | 100 coroutines wait at the same time | ≈ the time of one request |
| `async def` + a blocking call | requests go strictly one after another, and the rest of the server (including `/health`) waits too | 10 × 0.5 s = 5 s |
| `def` | the AnyIO pool of 40 threads: 100 requests make three waves | 3 × 0.5 s ≈ 1.5 s |

`def` is safe, but with a limit of 40 at once; `async def` with blocking code, never. Measurements on News Hub:
[step 1](../tutorials/01_fastapi_basics/async_measurements.md).

## Blocking code and replacements { #blocking }

One blocking call in an `async def` stops **all** requests of the process, not only its own.

| Blocks in `async def` | Use instead | In News Hub |
|---|---|---|
| `time.sleep(n)` | `await asyncio.sleep(n)` | pauses between retries of the bot registration |
| `requests.get(url)` | `httpx.AsyncClient` or `aiohttp.ClientSession` | `aiohttp` in `scraper.py`, `safe_fetch.py`, `llm.py`; `httpx` in `llm.py` |
| `psycopg2` | `asyncpg` (through SQLAlchemy async) | `postgresql+asyncpg://…` |
| `redis.Redis` | `redis.asyncio.Redis` | `cache.py` |
| `subprocess.run(cmd)` | `await asyncio.create_subprocess_exec(...)` | — |
| a library without an async version | a `def` endpoint or `await run_in_threadpool(fn, …)` (`starlette.concurrency`) | bcrypt at login: `await run_in_threadpool(authenticate, …)` in `admin_token` (earlier it ran directly in the event loop, ~0.2 s per attempt) |
| a CPU-heavy loop | `await loop.run_in_executor(process_pool, fn, …)` | — |

## Dependency Injection { #di }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. Request"]
        direction LR
        A["POST /api/news<br>Authorization: Bearer …"] --> B["middleware: request_context →<br>SecurityHeaders → rate_limit"]
    end
    subgraph S2["2. Route and body"]
        direction LR
        C["route found"] --> D{"is the body<br>JSON?"}
        D -->|no| E["422 json_invalid"]
    end
    subgraph S3["3. Dependencies"]
        direction LR
        F["require_admin<br>token → sub"] --> G["get_db<br>session, up to yield"]
        F -->|"no token"| H["401"]
    end
    subgraph S4["4. Body fields and parameters"]
        direction LR
        N{"is NewsCreate<br>valid?"} -->|no| O["422"]
    end
    subgraph S5["5. Endpoint"]
        direction LR
        I["create_news(body, repo)"] --> J["return NewsRow"]
    end
    subgraph S6["6. After the endpoint"]
        direction LR
        K["get_db after yield<br>COMMIT (scope=function)"] --> L["response_model<br>NewsOut → JSON"]
        L --> M["201 Created"]
    end
    S1 --> S2
    S2 --> S3
    S3 --> S4
    S4 --> S5
    S5 --> S6

    class A,B,C,F,G,I,J,K,L step
    class D,N decision
    class M success
    class E,H,O error
```

Dependencies run **before** FastAPI reports field errors: `POST /api/news` without a token and with
a wrong body gives `401`, not `422`. Only a body that is not JSON at all is rejected before the dependencies. In the output, `без токена, погане тіло` means "no token, bad body", and `не JSON` "not JSON":

```text
без токена, погане тіло → 401 {"detail":"потрібен токен: Authorization: Bearer <access_token>"}
без токена, не JSON → 422 {"detail":[{"type":"json_invalid","loc":["body",0],"msg":"JSON decode error",…
```

| Rule | Why |
|---|---|
| a resource for the whole process (pool, client) goes in `lifespan`, a connection per request goes in a dependency | a pool per request destroys the point of a pool |
| dependency parameters work like route parameters: a `pool` without a marker becomes a **query parameter** | take the pool from `request.app.state`, not from a parameter |
| cleanup is `try/finally` or `async with` around `yield` | otherwise the resource is not closed on an exception |
| `COMMIT` after `yield` only with `scope="function"` | by default the code after `yield` runs **after** the response |

In detail: [Dependencies](../03_fastapi_core/dependencies.md).

## The connection pool { #pool }

In the output, `нове з'єднання` means "a new connection" and `з пулу` "from the pool":

```text
нове з'єднання: 21.3 мс | з пулу: 1.58 мс
```

(a local PostgreSQL in Docker; over a network the difference is bigger). PostgreSQL has
`max_connections = 100` by default: each application process with its own pool takes a share.

```mermaid
sequenceDiagram
    participant A as Request A
    participant B as Request B
    participant C as Request C
    participant P as Pool (max 2)
    participant DB as PostgreSQL
    A->>P: acquire()
    P-->>A: connection 1
    B->>P: acquire()
    P-->>B: connection 2
    C->>P: acquire()
    Note over C,P: none free, C waits (the event loop is free)
    A->>DB: SELECT
    DB-->>A: rows
    A->>P: release() → connection 1
    P-->>C: connection 1
    C->>DB: SELECT
```

| Where | Setting |
|---|---|
| News Hub, PostgreSQL | `create_async_engine(url, pool_size=10, max_overflow=20, pool_pre_ping=True)` in `news_hub/db.py` |
| Alembic migrations | `poolclass=pool.NullPool`: one connection per run (`migrations/env.py`) |
| shutdown | `await engine.dispose()` in `lifespan` |
| asyncpg directly | `await asyncpg.create_pool(dsn, min_size=…, max_size=…, command_timeout=…)` in `lifespan`, `async with pool.acquire() as conn:` in a dependency |

## Repository { #repository }

The endpoint does not know SQL: it calls `repo.find(...)`, `repo.create(item)`. The repository is the only place with queries to
the table.

| | Without a repository | With a repository |
|---|---|---|
| SQL | scattered over endpoints | in one class |
| a test of business logic | needs a database | a replaced repository or a test database |
| another database | changes in endpoints | another implementation of the same contract |

In News Hub these are `BaseRepository[ModelT]` (`get`, `add`, `delete`, `count`) and `NewsRepository`, `SourceRepository`,
`SubscriptionRepository` in `news_hub/repository.py`; they are connected with `RepoDep = Annotated[NewsRepository,
Depends(get_repo)]`. News Hub tests do not replace the repository with an in-memory fake; they give it a real one on in-memory
SQLite (and PostgreSQL in CI): this way the SQL is checked too. In detail: [step 3](../tutorials/03_sqlalchemy_alembic/repository.md).

## Unit of Work { #uow }

Several changes, one transaction: either all of them (`COMMIT`) or none (`ROLLBACK`).

```python
class UnitOfWork:
    """ROLLBACK only if there was no COMMIT."""
    def __init__(self, pool): self._pool = pool
    async def __aenter__(self):
        self.conn = await self._pool.acquire()
        self._tx = self.conn.transaction()
        await self._tx.start()
        self._committed = False
        return self
    async def commit(self):
        await self._tx.commit(); self._committed = True
    async def __aexit__(self, exc_type, exc, tb):
        try:
            if not self._committed:
                await self._tx.rollback()
        finally:
            await self._pool.release(self.conn)


async def transfer(uow, amount):
    async with uow:
        await uow.conn.execute("UPDATE accounts SET balance = balance - $1 WHERE id = 1", amount)
        if amount > 100:
            raise ValueError("ліміт переказу")
        await uow.conn.execute("UPDATE accounts SET balance = balance + $1 WHERE id = 2", amount)
        await uow.commit()
```

Accounts `(1, 500), (2, 100)`, transfers of `50` and `200` (the second fails in the middle). The output says: "transfer 200: transfer limit", "balances", "free connections in the pool: 2 of 2":

```text
переказ 200: ліміт переказу
баланси: [(1, 450), (2, 150)]
вільних з'єднань у пулі: 2 з 2
```

The first write-off of the second transfer is rolled back, and the connections returned to the pool.

!!! warning "`rollback()` in `__aexit__` without a condition"
    The common scheme "`__aexit__` always calls `rollback()`, after `commit()` it does nothing" does not work with asyncpg:
    `InterfaceError: cannot rollback; the transaction is already committed`. Roll back only
    an uncommitted transaction, or just use `async with conn.transaction():`.

In News Hub the Unit of Work is a SQLAlchemy session per request: `get_db` does `COMMIT` if the endpoint finished without
an exception and `ROLLBACK` if it raised one; `scope="function"` lets the client learn about a failed `COMMIT`
(`500`, not `201`). In detail: [A session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

## Microservices { #microservices }

| Element | Role |
|---|---|
| API Gateway (nginx, Traefik) | TLS, routing to services, limits |
| service | its own code, its own database, its own deployment |
| BFF (Backend for Frontend) | gathers data from several services for one client: `await asyncio.gather(...)` |
| message queue (RabbitMQ, Kafka) | events between services without waiting for an answer |

The price is the network between the parts (latency, failures, retries), separate deployments and logs. News Hub is one service behind nginx
with PostgreSQL and Redis; the bot runs in the same process (webhook) or in a separate container (polling). When it is worth
splitting: [Part X](../10_docker_and_ci/README.md).

## Production { #production }

In the output below, `клієнт` means "client" and `пул SQLAlchemy` "the SQLAlchemy pool":

```text
клієнт → nginx (TLS, X-Forwarded-For, client_max_body_size) → uvicorn → FastAPI → пул SQLAlchemy → PostgreSQL
                                                                                → Redis
```

| Question | How News Hub does it | Step |
|---|---|---|
| how many processes | 1 uvicorn process per container (`WEB_CONCURRENCY` is 1 by default); scale by the number of containers | [10](../tutorials/10_docker/index.md), [11](../tutorials/11_compose_deploy/deploy.md) |
| startup order | `postgres` (healthy) → `migrate` (code 0) → `api` (healthy) → `nginx` | [11](../tutorials/11_compose_deploy/startup_order.md) |
| health | `/health`: the process is alive; `/health/ready`: database and Redis | [10](../tutorials/10_docker/health_shutdown.md) |
| shutdown | the exec form of `CMD`: uvicorn receives `SIGTERM` | [10](../tutorials/10_docker/health_shutdown.md) |
| the real client IP | `FORWARDED_ALLOW_IPS` = the nginx address | [11](../tutorials/11_compose_deploy/nginx_real_ip.md) |
| secrets | `.env` outside git and the image; `$` goes in single quotes | [11](../tutorials/11_compose_deploy/env_secrets.md) |
| headers and documentation | `SecurityHeadersMiddleware` (pure ASGI) on every response; `DOCS_ENABLED=false` in Compose, so `/docs` and `/openapi.json` → `404`; nginx `server_tokens off` | [Secrets and headers](../08_security/secrets_and_headers.md#news-hub-fixes) |
| checks before merging | pytest ×2 Python, minimum versions, PostgreSQL, `alembic check`, mypy, image + smoke; "dependencies and secrets": the lock matches `requirements.txt`, `pip-audit`, gitleaks | [12](../tutorials/12_ci_cd/what_to_check.md) |

The advice "(2 × cores) + 1 workers" is from the Gunicorn documentation for synchronous workers. An async uvicorn worker
holds many requests itself, so there are usually no more processes than cores; in containers it is one process and several
copies of the container. `uvicorn news_hub.api:app --workers 4` runs several processes in one container, each with its own
connection pool.

## Checklist before deployment { #checklist }

- [ ] There are no blocking calls in `async def` (`time.sleep`, `requests`, synchronous database drivers).
- [ ] The connection pool and clients are created in `lifespan` and closed there too.
- [ ] Dependencies with `yield` clean up in `finally`; `COMMIT` uses `scope="function"`.
- [ ] CPU-heavy work goes to a process pool or a separate worker.
- [ ] SQL is in repositories; one transaction per request.
- [ ] `response_model` on every endpoint: internal fields do not leak out.
- [ ] Migrations are applied in a separate step before the API starts; `alembic check` in CI.
- [ ] Secrets come from environment variables, not from code or the image; a secret scanner over the git history in CI.
- [ ] The image dependencies come from a lock file with hashes (`pip install --require-hashes`), the lock is checked with `pip-audit`.
- [ ] Security headers on every response; `/docs` is off on a public server if the API is not public.
- [ ] `/health` and `/health/ready` are separate; the Compose healthcheck is on readiness.
- [ ] Number of processes × pool size < PostgreSQL `max_connections`.

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/): `APIRouter` and several files; [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/): HTTPS, restarts, several processes.
