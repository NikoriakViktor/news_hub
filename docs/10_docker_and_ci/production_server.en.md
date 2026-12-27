---
title: "FastAPI in Production: uvicorn Workers, nginx and HTTPS"
description: "How to run FastAPI in production: uvicorn or gunicorn, how many workers, graceful shutdown, the real client IP behind nginx, HTTPS, logs and updates."
---

# FastAPI in Production: uvicorn Workers, nginx and HTTPS

**In short.** On a server run `fastapi run` or `uvicorn` without `--reload` and put nginx in front of it to accept HTTPS. Workers help when the code computes a lot, but do not set more of them than the cores the container is allowed. If requests only wait for the database or the network, one async worker is often enough.

> **What you will take away from this chapter.** You will understand what happens to a FastAPI application that works on a server for months rather than five minutes on a laptop. First you will write your own "process manager" in plain Python: a main process starts workers and brings back the one that crashed. Then you will see how uvicorn and gunicorn do the same, and measure how many workers a container with a CPU limit really needs. After that come three things that break unnoticed: stopping in the middle of a request, the client address behind nginx, and a log that eats the disk. Code: [`examples/docker_ci/server/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/server), [`examples/docker_ci/app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py), [`scripts/load.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/scripts/load.py), the [`compose/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/compose) stack; versions: Docker 29.1, Docker Desktop in WSL2, 16 cores; uvicorn 0.57, gunicorn 27.0, uvicorn-worker 0.4.

## Story: the first week on the server { #story }

Dmytro has finally brought News Hub up on a server: the image ([FastAPI Dockerfile](docker_image.md)), Compose with nginx, Redis and a database ([Docker Compose](compose.md)). Taras has switched the mobile client to the real address. The first week brings four strange messages:

1. "The log says `Worker was sent SIGKILL! Perhaps out of memory?`, and everything keeps working. Who restarted it?"
2. Taras advises: "The server has 16 cores, set 33 workers, the formula is 2 × cores + 1." The memory runs out, and nothing got faster.
3. After every update a few users see cut-off requests.
4. The limit "5 login attempts a minute" blocks **all** users at once: for the application they all come from one address.

And a month later the server disk fills up completely, and the database goes down.

??? question "Think: which of these problems does Docker solve, and which does it not?"
    Docker gives the same environment and restarts the container (`restart: unless-stopped`). But it does not know **how many processes** to start inside, **how long to wait** for unfinished requests on a stop, **whom to trust** in the `X-Forwarded-For` header, or **how much log** to keep. These are settings of the three layers that stand between the user and your code: the proxy, the process manager and the ASGI server itself. This page is about them.

## First, plain Python: a process manager by hand { #plain-python }

Let's start with the first message. Who restarted the worker? To understand, we will write such a "supervisor" ourselves, with the standard library only. The main process starts two workers (child Python processes), every 0.2 s asks each one "are you alive?" (`poll()`) and starts a new one in place of a dead one:

```python title="examples/docker_ci/server/plain_supervisor.py (fragment)"
def start_worker() -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-c", WORKER])


workers = [start_worker() for _ in range(2)]
...
os.kill(victim.pid, signal.SIGKILL)                  # like kill -9 or the kernel OOM killer

while time.monotonic() < deadline:                   # the supervision loop: which worker has died?
    for i, w in enumerate(workers):
        code = w.poll()
        if code is not None:
            print(f"головний: воркер {w.pid} помер (код {code}) — запускаю нового")
            workers[i] = start_worker()
    time.sleep(0.2)

for w in workers:                                    # stop: SIGTERM to all and wait
    w.send_signal(signal.SIGTERM)
```

```text
$ python server/plain_supervisor.py
головний процес 1280677: запускаю 2 воркери
  воркер 1280678: старт
  воркер 1280679: старт
--- kill -9 воркера 1280678
головний: воркер 1280678 помер (код -9) — запускаю нового
  воркер 1280684: старт
--- SIGTERM усім: [1280684, 1280679]
  воркер 1280684: SIGTERM, завершуюсь
  воркер 1280679: SIGTERM, завершуюсь
головний: воркер 1280684 завершився з кодом 0
головний: воркер 1280679 завершився з кодом 0
```

In this output, `головний` is the main process and `воркер` is a worker: the main process starts two workers, one is killed with `kill -9`, the main process reports that it died and starts a new one, and on `SIGTERM` both workers finish with code 0.

Thirty lines, and we have a main process that keeps two workers alive and stops them cleanly. Code `-9` means "killed by signal 9" (`SIGKILL`): that is how the Linux kernel kills a process that has run out of memory.

??? question "Think: our supervisor works. What does it lack to serve HTTP?"
    - **A shared port.** All workers have to listen on the same port `8000`. Our supervisor knows nothing about sockets: they have to be opened in the main process and passed to the children (or each one has to open it with `SO_REUSEPORT`).
    - **A check for "hung".** `poll()` sees only a **dead** worker. A worker stuck in an endless loop is alive and will just hang there.
    - **Waiting for requests.** When stopping, a worker must first finish the accepted requests, not exit at once.
    - **Restarts against memory leaks**, "add a worker" signals, logs.

    All of this has already been written: **uvicorn** (`--workers`) and **gunicorn**. Our supervisor is there so that you see there is no magic inside them.

## Idea: the dining room, the kitchen and the cooks { #idea }

Imagine a restaurant. Guests do not walk straight into the kitchen:

- The **floor manager** (the proxy, nginx) meets guests at the door, checks the booking, takes them to a table and passes the order to the kitchen. On the order they write the table number, otherwise the kitchen will not know who the dish is for.
- The **head chef** (the process manager) does not cook. They decide how many cooks are on the shift today and put in a new one if someone falls ill in the middle of the evening.
- The **cooks** (uvicorn workers) cook. Each handles several orders at once: while the soup is boiling, they chop a salad (this is async, the event loop).

When the restaurant closes, the floor manager stops letting guests in, and the cooks **finish cooking** what they have already accepted. But if the owner turns off the power after 10 seconds, the unfinished dishes just stay on the stove.

Each role is configured separately, and a mistake in one does not show from another. A floor manager who writes "table 1" on every order does not break the kitchen: all the dishes are simply carried to one table.

## Problem { #problem }

`fastapi dev` on a laptop and a process that serves users for months are different things. On a server you have to decide how many processes to start and who restarts them when one crashes. A request arrives through nginx over HTTPS, so the application has to learn the real client address and the fact that the connection was secure. During an update you have to stop without cutting off requests. The log must not eat the whole disk.

In [step 11](../tutorials/11_compose_deploy/index.md) all of this is done for News Hub: nginx overwrites `X-Forwarded-For`, uvicorn trusts only nginx, there is HTTPS through certbot or Caddy, and an update costs 7 seconds of downtime. This page explains the mechanisms in general and measures what was left aside there: workers under a CPU limit, the process manager, stopping with unfinished requests, the scheme and the prefix behind a proxy.

## Mental model { #mental-model }

```mermaid
sequenceDiagram
    participant C as Client
    participant N as nginx :443
    participant M as uvicorn / gunicorn<br>main process
    participant W as worker (process)
    participant A as FastAPI app

    C->>N: HTTPS GET /whoami
    Note over N: TLS is terminated here
    N->>W: HTTP GET /whoami<br>X-Forwarded-For: client address<br>X-Forwarded-Proto: https
    Note over W: ProxyHeadersMiddleware:<br>connection from a trusted address?
    W->>A: scope: client, scheme=https
    A-->>W: JSON
    W-->>N: 200
    N-->>C: 200 (HTTPS)
    Note over M,W: the main process watches the workers<br>and restarts those that crash
    M->>W: SIGTERM on stop:<br>wait for requests, lifespan shutdown
```

Three layers: the **proxy** (TLS, the first line of defense, static files, limits), the **process manager** (how many workers, restarts, signals), the **ASGI worker** (event loop, requests, `lifespan`). Each is configured separately, and a mistake in one does not show from another.

The examples are in [`examples/docker_ci/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/README.md): an application with `/whoami` (who handled the request and what it sees), `/io` (waiting, like a database query) and `/cpu` (computing, like password hashing), [`scripts/load.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/scripts/load.py) (N concurrent requests: the time and how many different processes answered), a Compose stack with nginx and TLS.

## The process manager: uvicorn or gunicorn { #process-manager }

Both options do the same as our supervisor: they start a main process and N workers, but they also open one socket that all the workers listen on:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 -b 0.0.0.0:8000
```

`-k uvicorn_worker.UvicornWorker` tells gunicorn: "be only the supervisor yourself, and run uvicorn as the workers". gunicorn is a server for WSGI (synchronous Python), so it serves an ASGI application like FastAPI only through such a worker class.

This is what `docker top` shows in the two containers: one parent process and two children.

```text
=== p10ps-g processes
PID       PPID      COMMAND
3863255   3863232   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
3863317   3863255   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
3863318   3863255   /usr/local/bin/python3.12 /usr/local/bin/gunicorn main:app -k uvicorn_worker.UvicornWorker -w 2 …
=== p10ps-u processes
PID       PPID      COMMAND
3863303   3863279   /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000 --workers 2
3863320   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.resource_tracker import main;main(6)
3863321   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; …
3863322   3863303   /usr/local/bin/python3.12 -B -c from multiprocessing.spawn import spawn_main; …
```

??? question "Think: we `kill -9` one worker in each container. What will we see in the log?"
    The same as with our supervisor: the main process notices the death and starts a new worker. The real logs:

    ```text
    === gunicorn після kill -9 одного воркера
    [1] [ERROR] Worker (pid:7) was sent SIGKILL! Perhaps out of memory?
    [33] [INFO] Booting worker with pid: 33
    [33] [INFO] app startup: pid=33 uid=10001
    === uvicorn після kill -9 одного воркера
    INFO:     Waiting for child process [8]
    INFO:     Child process [8] died
    INFO:     Started server process [36]
    INFO:     app startup: pid=36 uid=10001
    ```

    And this is the answer to the first message of the story: the worker was restarted by the **main process**. The new worker ran its own `lifespan startup`: it has new connections and an empty in-memory cache.

Both restarted the worker. Modern uvicorn watches its child processes itself, so gunicorn is no longer required for this. The differences that remain are in the details:

| | `uvicorn --workers N` | `gunicorn -k uvicorn_worker.UvicornWorker` |
|---|---|---|
| dependencies | uvicorn only | gunicorn + `uvicorn-worker` |
| restarting a crashed worker | yes | yes |
| restart after N requests (against memory leaks) | `--limit-max-requests` (+ `-jitter`) | `--max-requests` (+ `--max-requests-jitter`) |
| a hung worker | `--timeout-worker-healthcheck`: how long to wait for a worker to answer the check | `--timeout`: a worker silent for longer is killed |
| hooks, changing the number of workers with signals (`SIGTTIN`/`SIGTTOU`), `SIGHUP` | no | yes |
| the number from `WEB_CONCURRENCY` | yes | yes |
| Windows | yes | no (Unix only) |

The row about a **hung** worker is what our supervisor lacked. Both servers periodically ask a worker "are you alive?" and kill the one that stays silent. `poll()` saw only dead ones.

!!! warning "gunicorn 27 and a user without a home folder"
    The gunicorn 27 log has `[ERROR] Control server error: [Errno 13] Permission denied: '/home/app'`.
    The new version creates a control socket in `~/.gunicorn/`, and the `app` user created with `--no-create-home`
    has no home folder. The server works anyway. You can remove the error with the `--no-control-socket` flag or
    with a path, `--control-socket /tmp/gunicorn.ctl`. gunicorn 27 also has its own `-k asgi` class; it was not tested here.

The old way, `-k uvicorn.workers.UvicornWorker`, is deprecated. The worker class now lives in the `uvicorn-worker` package.

## How many workers { #workers }

The second message of the story: "16 cores means 33 workers". Let's check what workers really give.

The measurement: a container with `--cpus 4` (no more than 4 cores of processor time), two kinds of load. `/io?seconds=0.5`: 200 concurrent requests, each **waits** 0.5 s (like a database query). `/cpu`: 32 concurrent requests, each **computes** 0.45 s of pure Python (like password hashing). One `/cpu` request:

```text
$ python scripts/load.py "http://127.0.0.1:18210/cpu?rounds=1000000" 1
1 запитів: 0.45 с, коди {200: 1}, процесів 1
```

??? question "Think before you look at the measurements: how long will 200 requests with 0.5 s of waiting take in one worker? And 32 requests with 0.45 s of computing in four workers on 4 CPUs?"
    - Waiting: one async worker serves them **concurrently**: while one request waits, the event loop takes another. So about 0.5 s plus overhead, not 200 × 0.5 = 100 s.
    - Computing: computing holds the GIL, so one process does them **one by one**: 32 × 0.45 ≈ 14 s. Four processes on four cores, ideally, 14 / 4 ≈ 3.6 s.

    Here is what really came out:

```text
=== --cpus 4, --workers 1      36.46MiB
200 запитів: 0.77 с, коди {200: 200}, процесів 1
32 запитів: 14.06 с, коди {200: 32}, процесів 1
32 запитів: 14.74 с, коди {200: 32}, процесів 1
=== --cpus 4, --workers 4      165.4MiB
200 запитів: 0.78 с, коди {200: 200}, процесів 4
32 запитів: 11.55 с, коди {200: 32}, процесів 2
32 запитів: 7.50 с, коди {200: 32}, процесів 4
=== --cpus 4, --workers 8      303.8MiB
200 запитів: 0.84 с, коди {200: 200}, процесів 8
32 запитів: 6.76 с, коди {200: 32}, процесів 7
32 запитів: 8.00 с, коди {200: 32}, процесів 8
```

In this output, `запитів` means requests, `с` seconds, `коди` status codes, and `процесів` is the number of processes that answered. (The machine was busy with other containers too during the measurements, so the seconds jump between runs. The conclusions do not change.)

- **Waiting needs no processes.** One process handled 200 requests of 0.5 s in 0.77 s: while a request waits, the event loop serves the others. Four and eight workers added nothing, only memory: 36 → 165 → 304 MiB.
- **Computing needs cores, not workers.** 4 workers on 4 CPUs would ideally give 3.6 s, but the result was 7.5–11.5 s. The OS kernel spreads connections between processes, and unevenly: in the first run only **two** of the four workers answered, the rest got not a single request. 8 workers on 4 CPUs took 7–8 s. More processes than cores only adds memory and context switching. Why the spread is uneven is shown in [ASGI and WSGI: `--workers`](../04_async/asgi_vs_wsgi.md#workers).
- **Heavy computing inside a request is an architecture problem.** It is moved out of the event loop into a process pool ([Why the Server Freezes](../04_async/blocking_code.md#cpu)) or into a task queue with separate workers ([background tasks](../06_middleware_cache_jobs/background_jobs.md#queue)).

The "2 × cores + 1" formula is gunicorn's recommendation for **synchronous** workers, which stand idle while waiting: while one waits for the database, another computes. An async worker is not idle while waiting anyway, so the formula does not fit it.

??? question "Think: even if you apply the formula, how many cores will Python see in a container with `--cpus 4` on a 16-core machine?"
    Intuition says "4". The output:

    ```text
    $ docker run --rm --cpus 4 part10-slim sh -c 'nproc; python -c "import os; print(os.cpu_count(), len(os.sched_getaffinity(0)))"; cat /sys/fs/cgroup/cpu.max'
    16
    16 16
    400000 100000                ← квота cgroup: 400 мс CPU на кожні 100 мс = 4 CPU
    $ docker run --rm --cpuset-cpus 0-3 part10-slim …
    4
    16 4
    max 100000
    ```

    `--cpus 4` (and `deploy.resources.limits.cpus` in Compose, and Kubernetes limits) restricts **time**, not the set of cores. `nproc` and `os.cpu_count()` see all 16 cores of the machine. A formula computed inside the container will start 33 workers on 4 CPUs. Only `--cpuset-cpus` (pinning to particular cores) changes what `nproc` sees.

The number of workers is set **explicitly** (`WEB_CONCURRENCY`), not computed.

**A practical rule for containers:** one worker per container, scale by the number of containers ([step 10: one process per container](../tutorials/10_docker/health_shutdown.md#workers), [step 11: several copies of the API](../tutorials/11_compose_deploy/deploy.md#replicas)). Then Docker or an orchestrator becomes the "head chef": it restarts a crashed container and sees every process separately. Several workers in one container make sense when there is no orchestrator and there are several cores. Remember: each worker has its own database connection pool, so it is N workers × `pool_size` connections.

## Stopping with unfinished requests { #graceful }

The third message: "after every update a few requests get cut off". An update is a `docker stop` of the old container. `docker stop` sends `SIGTERM` (a polite "please finish"), waits 10 seconds and, if the process is still alive, sends `SIGKILL` (kills without warning).

On `SIGTERM` uvicorn stops accepting new connections and **waits** for the already accepted requests, then runs `lifespan shutdown`. The same thing our supervisor did, but with HTTP.

??? question "Think: an `/io?seconds=5` request is already running, and a second later we call `docker stop -t 10`. What will the client get? And if the request takes 30 seconds?"
    A 5 s request will make it: uvicorn waits for it, and the client gets `200`. A 30 s request will not: after 10 s Docker sends `SIGKILL`, and the process dies in the middle of the request. Let's check, together with a third variant where uvicorn limits the waiting itself:

```text
=== uvicorn (за замовчуванням)
запит /io?seconds=5: код 200 за 5.459625 с      curl exit=0
docker stop -t 10: 4.53 s   exit=0
INFO:     Shutting down
INFO:     Waiting for connections to close. (CTRL+C to force quit)
INFO:     172.17.0.1:47396 - "GET /io?seconds=5 HTTP/1.1" 200 OK
INFO:     app shutdown: connections closed

=== uvicorn --timeout-graceful-shutdown 1
запит /io?seconds=5: код 500 за 2.390630 с      curl exit=0
docker stop -t 10: 2.00 s   exit=0
ERROR:    Cancel 1 running task(s), timeout graceful shutdown exceeded
INFO:     172.17.0.1:35776 - "GET /io?seconds=5 HTTP/1.1" 500 Internal Server Error
asyncio.exceptions.CancelledError: Task cancelled, timeout graceful shutdown exceeded
INFO:     app shutdown: connections closed

=== запит довший за час очікування: /io?seconds=30, docker stop -t 10
запит /io?seconds=30: код 000 за 12.065135 с      curl exit=52 (Empty reply from server)
docker stop -t 10: 10.42 s   exit=137
INFO:     Shutting down
INFO:     Waiting for connections to close. (CTRL+C to force quit)
```

In this output, `запит` is the request and `код` its status code; the three sections are uvicorn with default settings, uvicorn with `--timeout-graceful-shutdown 1`, and "a request longer than the waiting time". Look at the last line of each log. In the first two cases there is `app shutdown: connections closed`: `lifespan` ran and the connections were closed. In the third this line is **missing**: the process was killed earlier, and the code after `yield` in `lifespan` did not run at all. Exit code 137 = 128 + 9, that is, "killed by signal 9".

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1["1. SIGTERM"]
        direction LR
        A1["new connections:<br>refused"] --> A2["unfinished ones:<br>wait"]
    end
    subgraph T2["2. did the request finish?"]
        direction LR
        B1{"before --timeout-<br>graceful-shutdown?"}
        B2{"before stop_grace_period<br>(10 s)?"}
    end
    subgraph T3["3. result"]
        direction LR
        C1["200, lifespan,<br>exit 0"]
        C2["CancelledError → 500,<br>lifespan, exit 0"]
        C3["SIGKILL: cut off,<br>exit 137"]
    end
    T1 --> T2
    B1 -- "yes" --> C1
    B1 -- "no, uvicorn timeout" --> C2
    B1 -- "no timeout set" --> B2
    B2 -- "yes" --> C1
    B2 -- "no" --> C3

    class A1,A2 step
    class B1,B2 decision
    class C1 success
    class C2 warning
    class C3 error
```

- **Two clocks.** `--timeout-graceful-shutdown` (uvicorn) and `stop_grace_period` (Docker, 10 s by default). The uvicorn timeout must be **smaller** than Docker's: then the application cancels the requests itself, runs `lifespan` and closes the database connection. Otherwise `SIGKILL` arrives in the middle of work, and `lifespan` does not run at all.
- **Long requests are a reason to raise both**: `stop_grace_period: 30s` in Compose ([`compose.prod.yaml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.prod.yaml)) and `--timeout-graceful-shutdown 25`. In gunicorn `--graceful-timeout` does the same.
- **`BackgroundTasks` are waited for in the same way** (`Waiting for background tasks to complete.`) and are cut off by `SIGKILL` in the same way. Details: [background tasks: what happens on a restart](../06_middleware_cache_jobs/background_jobs.md#restart).
- **The signal has to reach uvicorn.** All of this works only when uvicorn is PID 1 in the container (the exec form of `CMD`). If there is a shell between Docker and uvicorn, `SIGTERM` will not reach uvicorn, and every stop ends with `SIGKILL` ([PID 1 and signals](docker_image.md#signals)).

??? question "Think: is the `500` in the second case better or worse than the broken connection in the third?"
    Better, even though it looks like an error. The client got a **response** and knows that the request failed: it can be repeated. The server ran `lifespan` and closed the connections to the database and Redis. In the third case the client got nothing (`Empty reply`), and the database saw a connection broken in the middle of a transaction. Best of all is for requests to finish in time: short requests and a `stop_grace_period` longer than the longest request.

!!! tip "Interactive diagram"
    [A request in production: nginx → api → PostgreSQL / Redis, healthcheck and startup order](../interactive/compose_request_flow.html){ target=_blank }

## Behind a proxy: client address and scheme { #proxy-headers }

The fourth message: the rate limit blocks everyone at once. The reason is in how nginx passes the request to the application.

nginx opens its **own** connection to the application. For uvicorn the client is now nginx, and the scheme is `http`, even if the user came over HTTPS. nginx passes the real values in the headers `X-Forwarded-For` (client address) and `X-Forwarded-Proto` (scheme), just as the floor manager writes the table number on the order.

### First, plain Python: whom to trust { #forwarded-plain }

Let's write a `client_ip()` function in three ways. The application knows `peer`, the address of whoever opened the TCP connection, and the request headers.

```python title="examples/docker_ci/server/forwarded_plain.py (fragment)"
def client_ip_peer(peer: str, headers: dict[str, str]) -> str:
    return peer                                                    # we ignore the headers


def client_ip_trust_all(peer: str, headers: dict[str, str]) -> str:
    return headers.get("x-forwarded-for", peer)                    # we trust anyone


def client_ip_trusted(peer: str, headers: dict[str, str], trusted: set[str]) -> str:
    if peer in trusted and "x-forwarded-for" in headers:           # the header only from a proxy
        return headers["x-forwarded-for"].split(",")[-1].strip()
    return peer
```

```text
$ python server/forwarded_plain.py
--- Олена через nginx: peer=10.231.7.10, X-Forwarded-For=93.184.216.34
   лише peer          → 10.231.7.10
   вірити всім        → 93.184.216.34
   вірити лише nginx  → 93.184.216.34
--- Тарас через nginx: peer=10.231.7.10, X-Forwarded-For=198.51.100.7
   лише peer          → 10.231.7.10
   вірити всім        → 198.51.100.7
   вірити лише nginx  → 198.51.100.7
--- зловмисник напряму, з підробкою: peer=203.0.113.66, X-Forwarded-For=6.6.6.6
   лише peer          → 203.0.113.66
   вірити всім        → 6.6.6.6
   вірити лише nginx  → 203.0.113.66
```

In this output the three cases are Olena through nginx, Taras through nginx, and an attacker connecting directly with a forged header. The three lines in each mean "peer only", "trust everyone" and "trust only nginx".

??? question "Think: which of the three versions is running in the News Hub of the story, and which one is right?"
    In the story the first one was running: "peer only". For the application, Olena and Taras are one client, `10.231.7.10` (nginx), so the limit of "5 attempts a minute" is counted for all of them together. The second version solves that but opens a hole: an attacker writes `X-Forwarded-For: 6.6.6.6` themselves and looks like a new client every time, so the limit is bypassed. The third one is right: **the header is trusted only when the connection came from a known proxy**.

It is the third version that is built into uvicorn. It puts the headers into `request.client` and `request.url.scheme` (`--proxy-headers` is on by default), but **only** for connections from addresses in `--forwarded-allow-ips` / `FORWARDED_ALLOW_IPS` (`127.0.0.1,::1` by default).

### The same in the Compose stack { #proxy-compose }

[`compose.yaml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.yaml): nginx with the fixed address `10.231.7.10` terminates TLS and proxies to `api`. `/whoami` shows what the application sees:

```text
--- FORWARDED_ALLOW_IPS не задано (127.0.0.1)
$ curl -sk https://localhost:18112/whoami
{"pid":1,"uid":10001,"client":"10.231.7.10","scheme":"http","url_for":"http://localhost:18112/whoami","root_path":""}

--- FORWARDED_ALLOW_IPS=10.231.7.10
$ curl -sk https://localhost:18112/whoami
{"pid":1,"uid":10001,"client":"10.231.7.1","scheme":"https","url_for":"https://localhost:18112/whoami","root_path":""}

--- напряму в api (порт з override), з підробленими заголовками
$ curl -s localhost:18111/whoami -H 'X-Forwarded-For: 6.6.6.6' -H 'X-Forwarded-Proto: https'
{"pid":1,"uid":10001,"client":"192.168.144.1","scheme":"http","url_for":"http://localhost:18111/whoami","root_path":""}
```

The three labels in this output say: `FORWARDED_ALLOW_IPS` is not set (`127.0.0.1`); it is set to `10.231.7.10`; a request straight to `api` (the port from the override) with forged headers.

- **Without trust in the proxy the client is nginx, and `url_for` gives `http://`**, even though the page was opened over HTTPS. Links in JSON, `RedirectResponse(request.url_for(...))` redirects, `Location` after `201`, the OAuth callback address: all of them lead to `http://`. The browser blocks mixed content, and the OAuth provider rejects the address.
- **Forged headers from an untrusted address are ignored**: `6.6.6.6` did not become the client. This is the third version of our function.
- **`10.231.7.1`, not your computer's address.** In Docker Desktop published ports pass through the Docker proxy, and from the container network the client looks like the network gateway. On a Linux server it is usually the real client address.
- **`FORWARDED_ALLOW_IPS='*'`** means trusting everyone, that is, the second version of our function. It is safe only when nobody but the proxy can physically connect to the application. How a forged `X-Forwarded-For` bypasses the rate limit is shown in [step 11](../tutorials/11_compose_deploy/nginx_real_ip.md#trust-all) and in [rate limiting](../06_middleware_cache_jobs/rate_limiting.md#client-key).

??? question "Think: in `nginx.conf`, nginx writes `X-Forwarded-For $remote_addr`. Why not `$proxy_add_x_forwarded_for`, which appends the address to the existing header?"
    `$proxy_add_x_forwarded_for` **appends**: if the client sent `X-Forwarded-For: 6.6.6.6` themselves, the application receives `6.6.6.6, 93.184.216.34`. The application then has to know how many proxies are in front of it to take the right element. `$remote_addr` **overwrites**: whatever the client writes, the application receives the address nginx saw the connection from. When nginx is the first and only proxy, overwriting is simpler and safer.

### A path prefix: `root_path` { #root-path }

Sometimes nginx publishes the API not from the root but under `/api/`: `location /api/ { proxy_pass http://app/; }` cuts off `/api` (because of the slash at the end of `proxy_pass`). The application knows nothing about the prefix, and its links lose `/api`.

??? question "Think: a user opened `https://localhost:18112/api/docs`. Where will Swagger UI try to load the schema from?"
    From `/openapi.json`, at the root of the site, without `/api`. The application thinks it lives at the root. Let's check, and then tell it about the prefix with `--root-path /api` (in the example it is the `UVICORN_ROOT_PATH` variable; uvicorn reads any option from a `UVICORN_…` variable).

```text
--- ROOT_PATH порожній
$ curl -sk https://localhost:18112/api/whoami
{… "url_for":"https://localhost:18112/whoami","root_path":""}        ← без /api
$ curl -sk https://localhost:18112/api/docs | grep -o "url: '[^']*'"
url: '/openapi.json'
--- ROOT_PATH=/api
{… "url_for":"https://localhost:18112/api/whoami","root_path":"/api"}
url: '/api/openapi.json'
/api/openapi.json → 200
```

In this output, `порожній` means "empty" and `без /api` means "without /api". Without `root_path`, Swagger UI at `/api/docs` asks for `/openapi.json` from the root. In the example this happens to work, because `location /` also leads to the API. If nginx published only `/api/`, the documentation would be empty.

## TLS { #tls }

TLS (what turns HTTP into HTTPS) is terminated at the proxy. The application receives plain HTTP inside a private network, and the certificates, protocols and renewals live in one place. Like a floor manager who checks guests once at the door, so the kitchen does not check them again:

```nginx title="examples/docker_ci/compose/nginx.conf (fragment)"
server {
    listen 80;
    return 301 https://$host$request_uri;      # http → https
}

server {
    listen 443 ssl;
    ssl_certificate     /etc/nginx/certs/cert.pem;
    ssl_certificate_key /etc/nginx/certs/key.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;
    location / {
        proxy_pass http://app;
        proxy_set_header Host              $http_host;
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```text
$ curl -s -o /dev/null -w '%{http_code}' http://localhost:18112/
400                              ← звичайний HTTP на порт HTTPS
```

The note in this output says "plain HTTP to the HTTPS port".

- The certificate in the example is self-signed ([`make_cert.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/make_cert.sh)), hence `curl -k`. On a server you get one from Let's Encrypt through certbot, or through Caddy, which obtains and renews certificates by itself ([step 11: HTTPS](../tutorials/11_compose_deploy/deploy.md#https)).
- A Let's Encrypt certificate is valid for 90 days. Renewal must be automatic, and nginx has to be reloaded after it: `nginx -s reload`.
- **HSTS** (`add_header Strict-Transport-Security "max-age=31536000" always;`) tells the browser to use only HTTPS, even for an `http://` link. Turn it on when HTTPS already works stably: you cannot quickly cancel a rule that the browser has saved.
- The certificate key is a secret: permissions `600`, it does not get into git (`certs/` is in the example's `.gitignore`).

## Logs { #logs }

The last problem of the story is the disk that filled up in a month.

??? question "Think: the application writes its log to stdout, as it should in a container. Where do these lines go, and who deletes them?"
    Docker saves the container's stdout and stderr into a file on the server disk, with the `json-file` driver. And **nobody deletes them**: by default the file has no size limit. A check of a container without settings:

    ```text
    $ docker inspect p10logdef -f 'log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}}'
    log=json-file map[]                              ← жодних max-size, max-file
    ```

    The note in this output says "no max-size, max-file at all".

    The access log of every request over months of work will fill the server disk, and then everything goes down, the database included.

The limits are set in Compose, or for all of Docker in `/etc/docker/daemon.json`:

```yaml title="examples/docker_ci/compose/compose.prod.yaml (fragment)"
x-logging: &logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "3"
```

The same `api` container started with `compose.prod.yaml`:

```text
$ docker compose -f compose.yaml -f compose.prod.yaml up -d --wait
$ docker inspect part10-compose-api-1 -f 'log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}} restart={{.HostConfig.RestartPolicy.Name}} stop_timeout={{.Config.StopTimeout}}'
log=json-file map[max-file:3 max-size:10m] restart=unless-stopped stop_timeout=30
```

Now the log takes no more than 3 × 10 MB per container, the container is restarted after a crash, and `docker stop` waits 30 s instead of 10.

- `PYTHONUNBUFFERED=1` in the image makes lines appear in `docker logs` right away and not in batches.
- Reading: `docker compose logs -f --since 10m api`, `docker compose logs --tail 100 nginx`.
- Write the access log **in one place**: either nginx or uvicorn (`--no-access-log`). Otherwise every request gets into the log twice. Only whoever stands first sees the client address correctly.
- When there are several servers, logs are collected centrally (Loki, ELK, a cloud service) and written as JSON, so that they can be searched by fields.

## Updates without downtime { #zero-downtime }

`docker compose up -d` with a new image stops the old container and starts a new one. Until the new one is healthy, nginx answers `502`: in step 11 that is ~7 seconds ([update and downtime](../tutorials/11_compose_deploy/deploy.md#update)).

??? question "Think: how can a restaurant change its menu without closing even for a minute?"
    Change the cooks **one at a time**: while one is changing clothes, another is cooking. Or open a second kitchen next door with the new menu, check it, and only then send the orders there. On a server both ways have their names:

| Way | How | Price |
|---|---|---|
| two copies restarted in turn | `--scale api=2`, update one at a time; nginx `proxy_next_upstream error timeout` passes the request to the live copy | all shared state lives in Redis or the database; migrations are compatible with the old version |
| blue-green | a new stack alongside, a check, switching the nginx upstream, `nginx -s reload` | twice the resources during the update |
| an orchestrator | Kubernetes, Swarm, PaaS do the rolling update themselves, based on the readiness check | more complex infrastructure |

Any of these ways requires **backward-compatible migrations**. During an update the old and the new versions work with the same schema at the same time. A column is added first, and the old one is removed only in the next release.

## In News Hub { #news-hub }

| What | News Hub | Code |
|---|---|---|
| process manager | uvicorn, one process; more with `WEB_CONCURRENCY` | [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) |
| scale | `docker compose up -d --scale api=2`; limits and cache in Redis | [step 11: several copies](../tutorials/11_compose_deploy/deploy.md#replicas) |
| proxy | nginx overwrites `X-Forwarded-For $remote_addr`; `FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}` | [`nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf), [step 11: nginx](../tutorials/11_compose_deploy/nginx_real_ip.md) |
| TLS | not in `nginx.conf`; certbot or Caddy on the server | [step 11: HTTPS](../tutorials/11_compose_deploy/deploy.md#https) |
| proxy timeout | `proxy_read_timeout 65s`: the Telegram webhook waits up to 60 s for an answer | `nginx.conf` |
| stopping | exec form of `CMD`; `lifespan` closes Redis, the LLM HTTP client, the bot and the database connection pool (`engine.dispose()`) | [step 10: health and shutdown](../tutorials/10_docker/health_shutdown.md#stop) |
| logs | container stdout; no `logging:` in compose | — |
| nginx version | `server_tokens off;`: the `Server` header and error pages show only `nginx`, without a version; the smoke test checks `Server: nginx` | [`nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/nginx/nginx.conf) |
| `/docs` on the server | `DOCS_ENABLED: ${DOCS_ENABLED:-false}` in Compose: `/docs`, `/redoc`, `/openapi.json` → 404 (the smoke test checks it); locally, without the variable, they are on | `api.py` (`docs_enabled()`), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml) |
| security headers | set by the application (`SecurityHeadersMiddleware`), nginx does not duplicate them; HSTS only in a future `listen 443 ssl` block | `middleware.py`, a comment in `nginx.conf` |
| update | `git pull && docker compose up -d --build --wait`, ~7 s of `502` | [step 11: update](../tutorials/11_compose_deploy/deploy.md#update) |

Why `lifespan` in particular matters for stopping. The Redis client, the LLM HTTP client and the News Hub bot are created in `lifespan` and live in `app.state`, because they are used not only by endpoints but also by middleware (rate limit), background tasks and the Redis listener for WebSocket. A `Depends` dependency cannot reach them: it lives only within an endpoint. So only the code after `yield` in `lifespan` can close them, and it runs only on a clean stop, without `SIGKILL`. For `Depends(..., scope="lifespan")` and `app.state`, see [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md).

Note: `proxy_read_timeout` in nginx is 65 s, while `stop_grace_period` is not set in Compose, so it is 10 s. A request that takes longer than 10 seconds will be cut off when `api` is updated. For a server it is worth adding `stop_grace_period` and log limits, as in the example's `compose.prod.yaml`.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `--workers $(nproc)` or "2 × cores + 1" in a container | `nproc` sees the machine's cores, not the `--cpus` quota: dozens of workers on 2 CPUs | an explicit `WEB_CONCURRENCY`; in a container, 1 |
| many workers for an I/O load | memory × N, no extra speed | one async worker; scale with containers |
| computing in a `def` endpoint "because there are many workers" | uneven spread, queues on one worker | a process pool or a task queue |
| `-k uvicorn.workers.UvicornWorker` | a deprecated path | `pip install uvicorn-worker`, `-k uvicorn_worker.UvicornWorker` |
| `FORWARDED_ALLOW_IPS` not set behind nginx | `client` is the nginx address, `url_for` gives `http://` | the proxy's address or subnet |
| `FORWARDED_ALLOW_IPS='*'` while the API is reachable directly | a forged address, limits bypassed | only the proxy's address; no `ports` for the API |
| an API under `/api/` without `root_path` | links and `/docs` without the prefix | `--root-path /api` |
| uvicorn timeout ≥ `stop_grace_period` | `SIGKILL` in the middle of requests, `lifespan` not run | a uvicorn timeout smaller than Docker's |
| `json-file` without `max-size` | the server disk filled with logs | `logging.options.max-size`, `max-file` |

## Debugging { #debugging }

| Symptom | Cause and check |
|---|---|
| `502 Bad Gateway` | the API is not started or not ready: `docker compose ps`, `logs api`; nginx remembered the old address after a re-creation: `nginx -s reload` |
| `504 Gateway Timeout` | the request takes longer than `proxy_read_timeout` (60 s by default) |
| all clients from one address | trust in the proxy: look at `request.client` through a `/whoami`-like endpoint, check `FORWARDED_ALLOW_IPS` |
| a redirect to `http://` behind HTTPS | no `X-Forwarded-Proto` in nginx, or no trust in uvicorn |
| `exit 137` on an update | requests longer than `stop_grace_period`; `docker inspect -f '{{.Config.StopTimeout}}'` |
| no `lifespan shutdown` lines in the log | the process was killed with `SIGKILL`: the signal did not reach uvicorn (shell form of `CMD`) or there was not enough time |
| `Worker … was sent SIGKILL! Perhaps out of memory?` | `docker inspect -f '{{.State.OOMKilled}}'`, `docker stats`: too many workers for the memory limit |
| workers are loaded unevenly | that is how the OS kernel spreads them; look at the PID in the log or the response |

## Security { #security }

- **The application is only behind the proxy.** `api` has no `ports` on the server, and `FORWARDED_ALLOW_IPS` holds only the proxy's address.
- **The proxy overwrites `X-Forwarded-For` instead of appending** (`$remote_addr`, not `$proxy_add_x_forwarded_for`), unless there is another trusted proxy in front of it.
- **TLS 1.2+**, a redirect from 80 to 443, HSTS after things are stable. The certificate key is `600`, outside git.
- **`client_max_body_size`** in nginx: a limit on the request body stops large requests before they reach Python.
- **Do not give away versions**: `server_tokens off;` in nginx (News Hub has it); `--no-server-header` in uvicorn if you do not need the `server: uvicorn` header.
- **API documentation on a public server is a map of all endpoints for anyone.** If users do not need it, it is turned off (`docs_url=None`, `openapi_url=None`), as with `DOCS_ENABLED=false` in News Hub.
- **Logs can contain secrets**: tokens in URLs, request bodies. Do not write bodies into the access log; secrets are not passed in the path.

## Questions { #questions }

1. What does the main process in `plain_supervisor.py` do, and what does it lack compared with uvicorn?
2. What did gunicorn and uvicorn do when a worker got `kill -9`? Why gunicorn, then?
3. Why did 8 workers not speed up 200 requests to `/io`?
4. Why did 4 workers on 4 CPUs take 7.5–11.5 s and not 3.6 s?
5. What will `nproc` show in a container with `--cpus 4` on a 16-core machine?
6. What happens to a 5 s request on `docker stop`, and what to a 30 s request?
7. Why make the uvicorn timeout smaller than `stop_grace_period`?
8. Which of the three versions of `client_ip()` is dangerous, and why?
9. Why does `url_for` return `http://` behind an HTTPS proxy without `FORWARDED_ALLOW_IPS`?
10. What does `root_path` give when nginx publishes the API under `/api/`?
11. What happens to the server disk after a year of work with the default `json-file` driver?

??? success "Answers"

    1. It starts workers, notices dead ones through `poll()` and starts new ones, and on stop sends `SIGTERM` and waits. It lacks a shared socket, detection of hung workers, waiting for requests, restarts against memory leaks.
    2. Both restarted the worker. gunicorn gives more control: `--max-requests`, `--timeout` for hangs, hooks, changing the number of workers with signals.
    3. The requests wait (`await asyncio.sleep`), they do not compute; one event loop serves them concurrently. Extra processes only take up memory.
    4. The OS kernel spreads connections between workers, unevenly (in one run only two of four answered); a worker that got more handles them one by one, because computing holds the GIL.
    5. 16: `--cpus` limits CPU time through a cgroup quota, not the number of visible cores.
    6. The 5 s request finishes with `200`, then `lifespan` and exit 0. The 30 s request is cut off by `SIGKILL` after 10 s: the client gets an empty reply, `lifespan` does not run, exit 137.
    7. Then the application cancels hung requests itself and runs `lifespan` (closes the connections) instead of being killed in the middle of work.
    8. "Trust everyone": anyone writes `X-Forwarded-For` themselves and poses as a different address, bypassing limits and blocks.
    9. uvicorn accepts `X-Forwarded-Proto` only from trusted addresses (`127.0.0.1` by default); the connection from nginx is plain HTTP.
    10. The application knows its prefix: `url_for` and the `openapi.json` address in `/docs` contain `/api`.
    11. The logs grow without limit and can fill the disk; you need `max-size` and `max-file`.

## What's next { #next }

[GitHub Actions for Python: CI/CD Pipeline Explained](ci_cd.md): the server is ready to take an image; now, how to check every change automatically and publish an image that can be deployed.

## Reference { #reference }

- **Process manager**: `uvicorn --workers N` or `gunicorn -k uvicorn_worker.UvicornWorker -w N`; in a container, 1 worker, scale with containers.
- **Workers**: waiting needs one async process; computing needs cores, not workers; `nproc` in a container lies, set `WEB_CONCURRENCY` explicitly.
- **Stopping**: `SIGTERM` → wait for requests → `lifespan shutdown`; `--timeout-graceful-shutdown` < `stop_grace_period`; exit 137 = `SIGKILL`.
- **Proxy**: `FORWARDED_ALLOW_IPS` = the nginx address; nginx `X-Forwarded-For $remote_addr`, `X-Forwarded-Proto $scheme`; under a prefix, `--root-path`.
- **TLS** at the proxy; Let's Encrypt is 90 days, renew automatically; HSTS after things are stable.
- **Logs**: `json-file` with `max-size`, `max-file`; the access log in one place.

**Sources:** Uvicorn — [Settings](https://uvicorn.dev/settings/) (`--workers`, `--proxy-headers`, `--forwarded-allow-ips`, `--root-path`, `--timeout-graceful-shutdown`), [Deployment](https://uvicorn.dev/deployment/); [uvicorn-worker](https://github.com/Kludex/uvicorn-worker); Gunicorn — [Settings](https://gunicorn.org/reference/settings/), [Design](https://gunicorn.org/design/) (section "How Many Workers?"); FastAPI — [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/), [Server Workers](https://fastapi.tiangolo.com/deployment/server-workers/); nginx — [ngx_http_proxy_module](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [Configuring HTTPS servers](https://nginx.org/en/docs/http/configuring_https_servers.html); Docker — [JSON File logging driver](https://docs.docker.com/engine/logging/drivers/json-file/), [Resource constraints: CPU](https://docs.docker.com/engine/containers/resource_constraints/#cpu); [MDN — Strict-Transport-Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security); [Let's Encrypt — FAQ](https://letsencrypt.org/docs/faq/).
