---
title: "Docker Healthcheck without curl and Graceful Shutdown"
description: "How to write a Docker healthcheck for Python without curl, health vs ready endpoints, why docker stop waits 10 seconds and how to fix CMD."
---

# Docker Healthcheck without curl and Graceful Shutdown

**In short.** A slim image has no `curl`, so check the application with Python: `python -c` with `urllib.request.urlopen`. If `docker stop` waits 10 seconds and kills the process with code `137`, write `CMD` as a list in square brackets: then uvicorn receives the signal and closes connections itself.

> Step 10 · chapter 4 of 4. Code: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/api.py), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile), [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/integration/test_health.py).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

> **What you will take away from this chapter.** How Docker learns that the application is not just "running" but really works; how "alive" differs from "ready"; and why one bracket in `CMD` decides whether the application closes its connections on shutdown or gets killed after 10 seconds.

## The task { #task }

The container is running. Docker sees only one thing: whether the PID 1 process is working or not. But a process may be working and not answering, or it may answer while the database is unavailable. And it must be stopped so that it has time to close the connections to the database, Redis and the bot session: that is the code after `yield` in `lifespan` ([step 1](../01_fastapi_basics/index.md)).

Two questions and one requirement:

- **alive?** the process answers over HTTP;
- **ready?** the database and Redis are available, requests can be sent;
- `docker stop` must end the application in seconds, with code 0 and an executed `lifespan`.

## First, without Docker { #plain-python }

When you ran `fastapi dev` in a terminal, **you yourself** answered all three questions:

- "alive?": you looked at the terminal: there are log lines, `curl localhost:8000/health` answers;
- "ready?": you remembered that you had started `docker compose up redis`, and you saw errors in the log if you forgot;
- "stop it": you pressed `Ctrl+C`, uvicorn got `SIGINT`, printed `Shutting down` and ran the code after `yield` in `lifespan`.

In a container you are not there. Docker is only a program: it sees that the PID 1 process exists, and nothing more. So these three answers have to be **given to it in a form it understands**: an HTTP endpoint, a check command and a signal that reaches uvicorn.

## The idea: the doctor on duty { #idea }

In a hospital the doctor on duty walks through the wards twice:

- **"Is the patient breathing?"** Quickly, without equipment. No: call intensive care (restart).
- **"Can the patient be sent to a procedure?"** Are the test results ready, does the X-ray work? No: the procedure is postponed, and the patient is **not** resuscitated: they are alive, only the X-ray broke.

And when the shift ends, the doctor does not run away in the middle of an operation: they are warned in advance (`SIGTERM`), finish what they started, hand over the records (`lifespan`) and leave. If they do not manage in the given time, they are taken out by force (`SIGKILL`).

| Hospital | News Hub in a container |
|---|---|
| "breathing?" | `GET /health`: `HEALTHCHECK` |
| "can go to a procedure?" | `GET /health/ready`: database and Redis |
| intensive care | container restart |
| "the shift is over, finish up" | `SIGTERM` from `docker stop` |
| taken out by force | `SIGKILL`, `exit 137` |

## Change 1: `/health` and `/health/ready` { #ready }

| Endpoint | Question | Who asks | What to do if it fails |
|---|---|---|---|
| `GET /health` | does the process answer? | the image `HEALTHCHECK` | restart the container |
| `GET /health/ready` | are the database and Redis available? | a load balancer, Compose (step 11) | do not send requests, wait |

Why not one check: if the database went down, restarting the API will not help, it only creates a wave of restarts. That is why `/health` does not touch the database, while `/health/ready` says what exactly is missing, without the database address and the error text (they are only in the log). The strings in the code below are in Ukrainian; the log messages say "readiness: the database is unavailable" and "readiness: Redis is unavailable":

```python title="news_hub/api.py (fragment)"
@app.get("/health", tags=["system"], summary="Процес живий (liveness)", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["system"], summary="База й Redis доступні (readiness)", description=READY_DOC,
         responses={200: {"description": "База й Redis відповідають.",
                         "content": {"application/json": {"example": {
                             "status": "ok", "checks": {"database": "ok", "redis": "ok"}}}}},
                    503: {"description": "База чи Redis недоступні: сервер живий, але запити з даними не обробить.",
                         "content": {"application/json": {"example": {
                             "status": "unavailable", "checks": {"database": "ok", "redis": "ConnectionError"}}}}}})
async def ready(db: SessionDep, redis: RedisDep) -> JSONResponse:
    """Outwards, only "ok" or the exception name: the database address and the error text stay in the log."""
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as error:
        logger.warning("readiness: база недоступна: %s", error)
        checks["database"] = type(error).__name__
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as error:
        logger.warning("readiness: Redis недоступний: %s", error)
        checks["redis"] = type(error).__name__
    ok = all(value == "ok" for value in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks},
                        status_code=200 if ok else 503)
```

- `SessionDep`, `RedisDep` are the same dependencies as in other endpoints (steps 3 and 4): we check exactly the connections the application uses.
- `except Exception` is appropriate here: any error means "not ready", and its type is a hint for a person (`OperationalError`, `ConnectionError`).
- Both endpoints are in `PUBLIC` in `tests/integration/test_admin_api.py`: Docker and a load balancer ask without a token.

### Why Redis lives in `app.state` and is not created for every request { #app-state }

`RedisDep` does not create a client: `get_redis` takes the ready object from `request.app.state.redis`. `lifespan` creates it once at startup and closes it after `yield`:

```python title="news_hub/api.py (lifespan fragment)"
    app.state.redis = make_redis()       # tables are created by a migration: alembic upgrade head
    app.state.llm = make_llm()           # None: there is no key, analysis will answer 503
    …
    yield
    …
    if app.state.llm is not None:
        await app.state.llm.aclose()     # the HTTP session of the LLM client
    await app.state.redis.aclose()       # after shutdown: close the connection to Redis
    await engine.dispose()               # and the database connection pool
```

**All** the long-lived resources from steps 4–9 are kept this way: the Redis client, the news cache on top of it, the HTTP clients (LLM, bot, web search). There are three reasons, and all three show up in a container:

1. **A connection pool.** A Redis client or an HTTP client keeps open TCP connections and reuses them. A new client for every request means a new connection every time: slow, and under load you run out of ports and Redis connection limits.
2. **One point of closing.** What `lifespan` opened, it also closes after `yield`. That is the "proper shutdown": as soon as `SIGTERM` reaches uvicorn ([below](#stop)), it runs these `aclose()` calls. Nobody can close on shutdown a resource created "somewhere in a handler".
3. **Readiness checks the real thing.** `/health/ready` pings the same object from `app.state` that `/api/news` and the bot work through. Checking a separate, just created client could say "ok" while the working pool is broken (for example, `REDIS_URL` is read differently).

A database session, by contrast, is **per request** (`get_db`, step 3): it carries the transaction of one request. The connection pool under it (`engine`) is also one per process, and `engine.dispose()` closes it in the same `lifespan`.

??? question "Think: `WEB_CONCURRENCY=2`. How many Redis clients will there be in the container?"
    Two: each worker is a separate Python process with its own `lifespan` and its own `app.state`. Objects in memory are not shared between processes. So everything shared between processes (the cache, the rate limit, the collector slot `collector:slot`) lives **in Redis itself**, not in `app.state`: `app.state` holds only the client, that is, the "phone", not the "data".

The way of a `GET /health/ready` request when Redis is unavailable (as in [chapter 3](user_data_env.md#localhost)):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1 ["1. dependencies"]
        direction LR
        D1["SessionDep<br>database session"] ~~~ D2["RedisDep<br>redis://localhost:6379"]
    end
    subgraph R2 ["2. database"]
        direction LR
        B1["SELECT 1"] --> B2["checks.database<br>= ok"]
    end
    subgraph R3 ["3. Redis"]
        direction LR
        P1["PING"] --> P2["Connection refused"] --> P3["log: WARNING<br>checks.redis = ConnectionError"]
    end
    subgraph R4 ["4. response"]
        direction LR
        O1{"all ok?"} -- "no" --> O2["503<br>status: unavailable"]
    end
    R1 --> R2 --> R3 --> R4

    class D1,D2,B1,P1 step
    class B2 success
    class P2 error
    class P3 warning
    class O1 decision
    class O2 error
```

## The result: three cases in the tests { #ready-tests }

```python title="tests/integration/test_health.py (fragment)"
MISSING_DB = "sqlite+aiosqlite:////nonexistent-dir/secret-name.db"


def test_database_down_is_503_but_process_is_alive(anon: TestClient) -> None:
    break_database()
    response = anon.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "OperationalError", "redis": "ok"}
    assert "secret-name" not in response.text             # the database path/address goes to the log only, not outside
    assert anon.get("/health").status_code == 200         # liveness does not depend on the database: do not restart
```

```text
$ pytest -q tests/integration/test_health.py
...                                                                      [100%]
3 passed in 0.81s
```

??? question "Think: why does the test check that `secret-name` is not in the response?"
    `/health/ready` is public: it is asked without a token (Docker, a load balancer). If the response contained the error text, then together with `OperationalError` the path to the database file or the PostgreSQL address with the user name would go outside. The test guarantees that the detailed error stays in the log and only the exception name goes outside.

The test imitates an unavailable database with an SQLite file in a directory that does not exist, and unavailable Redis with port 1, where nobody listens. The third test: everything is available → `200` and `{"status": "ok", "checks": {"database": "ok", "redis": "ok"}}`.

## Change 2: `HEALTHCHECK` without curl { #healthcheck }

```dockerfile title="Dockerfile (fragment)"
# "Is the process alive?": python from the image, because slim has no curl. /health does not touch the database (see api.py).
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
```

```text
$ docker run --rm news_hub:10 which curl          # нічого, exit 1
```

The comment in this output means "nothing, exit 1".

| Parameter | Value | What it means |
|---|---|---|
| `--interval` | `30s` | check once every 30 s |
| `--timeout` | `5s` | a check longer than 5 s has failed; that is why `urlopen` has `timeout=4`, less than 5 |
| `--start-period` | `30s` | failures in the first 30 s do not count: importing aiogram, google-genai and anthropic takes a few seconds |
| `--retries` | `3` | `unhealthy` after three failures in a row |

??? question "Think: why not put the `/health/ready` check into `HEALTHCHECK`, since it is more precise?"
    Because `HEALTHCHECK` answers the question "restart it?". If Redis goes down, `/health/ready` says `503`, Docker marks the container `unhealthy`, and an orchestrator starts restarting it. A restart will not fix Redis, but every new container will again fail the check: a wave of restarts instead of one "wait a moment". Readiness is asked by whoever decides **where to send requests** (Compose, a load balancer), not by whoever decides whom to kill.

`urlopen` raises an exception on a connection error and on a code ≥ 400 → `python -c` ends with code 1 → the check has failed. The address is `127.0.0.1`: the check runs **inside** the container.

```text
$ docker ps
NAMES     STATUS
api       Up 3 seconds (health: starting)
…
api       Up 18 seconds (healthy)
```

`healthy` appeared before 30 s had passed: during the start period Docker checks more often (`--start-interval`, 5 s by default). The test `test_healthcheck_reports_healthy` starts the container with `--health-interval=1s` so as not to wait.

## Change 3: `CMD` in exec form { #stop }

`docker stop` sends the process with **PID 1** the `SIGTERM` signal and waits (10 seconds by default, `-t` changes it). If it has not finished, `SIGKILL` follows, with no chance to clean up. Who PID 1 is depends on the form of `CMD` (the comments below say "exec form: PID 1 is uvicorn" and "shell form: PID 1 is /bin/sh -c"):

```dockerfile
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]   # exec form: PID 1 is uvicorn
CMD uvicorn news_hub.api:app --host 0.0.0.0 --port 8000                      # shell form: PID 1 is /bin/sh -c
```

```text
$ docker top api
COMMAND
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000

$ docker top api-shell-form
COMMAND
/bin/sh -c uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
```

(The PID column is removed here: `docker top` shows process numbers from the machine's side, and they are different every time.) Inside the container the first process is PID 1 (`Finished server process [1]` in the log below).

```mermaid
sequenceDiagram
    participant D as docker stop
    participant S as PID 1: /bin/sh -c
    participant U as uvicorn
    participant E as PID 1: uvicorn
    Note over D,U: shell form
    D->>S: SIGTERM
    Note over S: sh does not pass the signal to its child process
    D-->>D: waits 10 s
    D->>S: SIGKILL (everything in the container)
    Note over U: lifespan not executed, exit 137
    Note over D,E: exec form
    D->>E: SIGTERM
    E->>E: wait for requests, lifespan:<br>close Redis, database, bot
    E-->>D: exit 0 in 1–2 s
```

```text
--- exec-форма
$ time docker stop -t 10 api
real    0m1.762s
$ docker inspect -f '{{.State.ExitCode}}' api
0
$ docker logs api
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Application shutdown complete.
INFO:     Finished server process [1]

--- shell-форма
$ time docker stop -t 10 api-shell-form
real    0m10.335s
$ docker inspect -f '{{.State.ExitCode}}' api-shell-form
137
```

The two headings in this output, `exec-форма` and `shell-форма`, mean "exec form" and "shell form".

??? question "Think: in the shell form uvicorn also runs and can also handle `SIGTERM`. Why did it not finish by itself?"
    Because the signal **did not reach** it. `docker stop` sends `SIGTERM` only to PID 1, and PID 1 here is `/bin/sh -c`. This `sh` started uvicorn as a child process and waits for it; it cannot forward signals to children. PID 1 is also special for the Linux kernel: it ignores signals without an explicit handler. So `sh` silently lets `SIGTERM` pass, uvicorn knows nothing about it, and after 10 s the kernel kills everything with `SIGKILL`.

137 = 128 + 9 (`SIGKILL`). The shell-form log has neither `Shutting down` nor `Application shutdown complete`: `lifespan` did not run, the connections were not closed.

`-t 10` here is the same value as the default, written out explicitly (the test `test_docker_stop_is_graceful` does this too). If the Docker settings on your machine have a shorter waiting time, the application may be killed in the middle of a proper shutdown: `exit 137` even with the exec form. Check it: `docker inspect -f '{{.Config.StopTimeout}}' api`.

## Change 4: one process per container { #workers }

The starter `Dockerfile` ran `--workers 4`. The memory of three containers 25 s after start:

```text
$ docker stats --no-stream
NAME      MEM USAGE / LIMIT
old1      1.065GiB / …      ← старий образ, --workers 4
api1      271.8MiB / …      ← крок 10, один процес
api2      561.8MiB / …      ← крок 10, -e WEB_CONCURRENCY=2
```

In this output, `старий образ` means "old image" and `крок` means "step". Each worker is a separate process with all the libraries:

```text
$ docker top api2
COMMAND
/usr/local/bin/python3.12 /usr/local/bin/uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
/usr/local/bin/python3.12 -B -c from multiprocessing.resource_tracker import main;main(…)
/usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; spawn_main(…) --multiprocessing-fork
/usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; spawn_main(…) --multiprocessing-fork
```

In a container it is better to have **one process per container** and to scale by the number of containers ([step 11](../11_compose_deploy/index.md)): then the memory limit, the restart and the log concern one process. If you still need several, `-e WEB_CONCURRENCY=2` (uvicorn reads this variable itself, 1 by default), without rebuilding the image.

??? question "Think: with the collector on a schedule ([step 9](../09_telegram_bot/scheduled_collector.md)) and `WEB_CONCURRENCY=2`, how many times per interval will the news be collected?"
    Once. Each worker starts its own `run_schedule` loop, but before collecting both do `SET collector:slot NX EX …` in the **shared** Redis, and only one gets the slot. The same will happen with two containers in step 11. That is exactly why coordination is in Redis, not in the memory of a process.

## The rule { #rule }

!!! tip "Rule"
    Two checks: `/health` means "the process is alive" (`HEALTHCHECK`, does not touch the database), `/health/ready` means "the dependencies are available" (`503`, only the error name goes outside). `CMD` only in exec form (a JSON array), so that PID 1 is the application and `SIGTERM` starts `lifespan`. One process per container; for more, add containers.

## Summary { #summary }

1. **Two checks.** `/health`: "the process answers" (for `HEALTHCHECK`, without the database); `/health/ready`: "the database and Redis are available" (`503` otherwise, only the exception name goes outside).
2. **Long-lived clients live in `app.state`**, created and closed in `lifespan`; readiness checks exactly them.
3. **`HEALTHCHECK` without curl**: `python -c "urllib.request.urlopen(…)"`, with `timeout` smaller than `--timeout`.
4. **Exec form of `CMD`**: PID 1 is uvicorn, `SIGTERM` → `lifespan` → exit 0 in 1.8 s. Shell form: 10 s and `exit 137`.
5. **One process per container**: 272 MiB against 562 MiB with two workers and 1.07 GiB with the old four; scale by the number of containers.

## Reference { #reference }

| What | Command / value |
|---|---|
| health status | `docker ps` → `(health: starting)`, `(healthy)`, `(unhealthy)` |
| check details | `docker inspect -f '{{json .State.Health}}' api` |
| processes in the container | `docker top api` |
| stop with a waiting time | `docker stop -t 10 api` |
| exit code | `docker inspect -f '{{.State.ExitCode}}' api`; 0: by itself, 137: `SIGKILL` |
| memory | `docker stats --no-stream` |
| number of workers | `-e WEB_CONCURRENCY=2` |

## Check yourself { #check }

1. The database went down. What will `/health` answer, what will `/health/ready` answer, and what will Docker do?
2. You wrote `CMD ["sh", "-c", "alembic upgrade head && uvicorn news_hub.api:app --host 0.0.0.0"]`. This is the exec form. Will the shutdown be proper?
3. Why close the Redis client in `lifespan` if the process is ending anyway?

??? success "Answers"

    1. `/health` → `200`, `/health/ready` → `503` with `"database": "OperationalError"`. Docker will do nothing: `HEALTHCHECK` asks `/health`, the container stays `healthy`. A load balancer (step 11) stops sending requests until the database is back.
    2. No. The form is exec, but PID 1 is now `sh`, and uvicorn is its child: the same problem as in the shell form. The fix is `exec uvicorn …` inside the line (then `sh` replaces itself with uvicorn) or, better, migrations in a separate container, as in [chapter 3](user_data_env.md#volume).
    3. To finish properly what was started: wait for answers to the commands already sent and close the connections instead of cutting them. For HTTP clients (LLM, bot) also so as not to leave unclosed sessions with warnings in the log. And most of all, it is cheap, because everything that was opened lies in one place, `app.state`.

**Next:** [Checkpoint](checkpoint.md): image tests, practice, self-check.

**Official documentation:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/): `USER`, `CMD`, `HEALTHCHECK`; [Uvicorn: Settings](https://uvicorn.dev/settings/): shutdown, proxies, workers.
