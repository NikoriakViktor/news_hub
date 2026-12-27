---
title: "FastAPI Dockerfile: slim Image, Multi-Stage Build, CMD"
description: "How to write a Dockerfile for FastAPI: the start command, layers and image size, slim vs Alpine, a multi-stage build, CMD, HEALTHCHECK and clean shutdown."
---

# FastAPI Dockerfile: slim Image, Multi-Stage Build, CMD

**In short.** Take the `python:3.12-slim` base image, first copy the dependency file and install it, then the code, and describe the start as a list: `CMD ["fastapi", "run", "main.py"]`. This order speeds up the build, and the list form lets the server receive the stop signal and finish its requests.

> **What you will take away from this chapter.** First you will run a FastAPI application on a server by hand, without Docker: `fastapi run` and `uvicorn`, the `0.0.0.0` address, several workers. You will see why "it works on my machine" guarantees nothing on another machine. Then you will pack the application together with Python and its dependencies into an **image** and learn what its size depends on: the base image, the layers, the multi-stage build. The trickiest part comes last: which process becomes the main one in a container, and why `docker stop` sometimes waits 10 seconds and kills the application in the middle of a request. Code: [`examples/docker_ci/app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/app), versions: Docker 29.1, Docker Desktop in WSL2; FastAPI 0.168.1, uvicorn 0.57.

## Story: "it works on my machine" { #story }

Dmytro writes the backend of News Hub, a news aggregator built with FastAPI. Taras writes the mobile client and finally wants to connect to a real server, not to Dmytro's laptop. Dmytro copies the code to a server and runs it the same way he does every day at home. And he gets this:

```text
$ python -c "import sys, fastapi; print(sys.version.split()[0], 'fastapi', fastapi.__version__)"     # ноутбук Дмитра
3.12.3 fastapi 0.168.1

$ docker run --rm -v "$PWD":/app:ro -w /app python:3.12-slim python -u -c "import sys; print(sys.version.split()[0]); import fastapi"    # чиста машина
3.12.16
Traceback (most recent call last):
  File "<string>", line 1, in <module>
ModuleNotFoundError: No module named 'fastapi'
exit=1
```

The comments in this output say "Dmytro's laptop" and "a clean machine". The "clean machine" here is a container from the official `python:3.12-slim` image: it has Python and nothing else.

??? question "Think: the code is the same, Python is from the same 3.12 branch. What is missing on the clean machine? Name at least three things."
    1. **Dependencies.** On the laptop FastAPI was installed into `.venv` some time ago, and the server does not have it.
    2. **The same versions.** Even Python differs: `3.12.3` versus `3.12.16`. And packages installed "today" may have different versions from the ones on the laptop.
    3. **Startup settings.** Which command, which address, which port, which environment variables, as which user.

    All of this lives in Dmytro's head and on his laptop. The server knows nothing about it. Docker makes everything that is needed travel **together with the code**.

## First, without Docker: a server by hand { #plain-python }

Before packing the application, let's see how it is started on a server at all. The example is [`examples/docker_ci/app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py): a small FastAPI application with `/health`, `/whoami` (who handled the request), `/io` (waiting) and `/cpu` (computing).

A **server** here is a program that listens on a network port, accepts HTTP requests and passes them to the application. For FastAPI this is **uvicorn**, an ASGI server. You can start it with three commands.

### `fastapi dev`: for development { #fastapi-dev }

You already know this command from your first steps:

```text
$ fastapi dev main.py --port 18194

 ⚡️ Starting FastAPI in development mode

 🐍 Using import string: main:app

 🌐 Server started at http://127.0.0.1:18194
    Documentation at http://127.0.0.1:18194/docs

  Logs:

INFO:     Will watch for changes in these directories: ['…/p10']
INFO:     Uvicorn running on http://127.0.0.1:18194 (Press CTRL+C to quit)
INFO:     Started reloader process [1220880] using WatchFiles
INFO:     Started server process [1220883]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220883 uid=1000
INFO:     Application startup complete.
```

Two words in the log matter: **`127.0.0.1`** and **`reloader`**. The server listens only to its own machine and watches the files: you change the code and it restarts.

### `fastapi run`: for a server { #fastapi-run-manual }

For a server, the FastAPI documentation suggests `fastapi run`:

```text
$ fastapi run main.py --port 18190

 ⚡️ Starting FastAPI in production mode

 🐍 Using import string: main:app

 🌐 Server started at http://0.0.0.0:18190
    Documentation at http://0.0.0.0:18190/docs

  Logs:

INFO:     Started server process [1220228]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220228 uid=1000
INFO:     Application startup complete.
INFO:     Uvicorn running on http://0.0.0.0:18190 (Press CTRL+C to quit)
INFO:     127.0.0.1:58940 - "GET /whoami HTTP/1.1" 200 OK
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1220228]
```

??? question "Think: compare it with `fastapi dev`. What changed in the log, and why is that right for a server?"
    - **`production mode`** and **no `reloader`**. There is no point in watching files on a server: nobody edits code there, and watching eats resources.
    - **`0.0.0.0` instead of `127.0.0.1`.** `127.0.0.1` means "this machine only": nobody from outside can connect to such a server. `0.0.0.0` means "all the network addresses of the machine": requests are accepted from everywhere. That is exactly what a server that Taras connects to needs.
    - The last lines are a **clean shutdown**: on `SIGTERM` (a signal that says "please finish") the server waited for the requests, ran `lifespan shutdown` and exited. We will come back to signals: there is a trap with them in a container.

A short cheat sheet from `fastapi run --help`:

| Option | Default | What it does |
|---|---|---|
| `--host` | `0.0.0.0` | which addresses to listen on |
| `--port` | `8000` (or the `PORT` variable) | which port |
| `--reload` / `--no-reload` | `no-reload` | restart when files change, for development only |
| `--workers` | — | several worker processes; incompatible with `--reload` |
| `--root-path` | — | the application is published behind a proxy under a prefix (`/api`) |
| `--proxy-headers` / `--no-proxy-headers` | `proxy-headers` | take the client address and the scheme from the `X-Forwarded-*` headers |
| `--forwarded-allow-ips` | — | which addresses to trust in these headers |

Workers, the proxy and the prefix have their own chapter, [uvicorn, nginx and HTTPS](production_server.md). Here it is enough to know that they exist.

### `uvicorn` directly { #uvicorn-manual }

`fastapi run` is a thin wrapper: it finds the application and calls uvicorn. You can start the same server without it:

```text
$ uvicorn main:app --port 18192
INFO:     Started server process [1220715]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220715 uid=1000
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:18192 (Press CTRL+C to quit)
```

??? question "Think: why is this way of starting dangerous for a server, even though it works?"
    The address is `127.0.0.1`. uvicorn has a different default from `fastapi run`: it listens only to its own machine. On a laptop you will not notice, because the browser is on the laptop too. On a server (and in a container) requests from outside will not get through. So with uvicorn you write the address explicitly: `uvicorn main:app --host 0.0.0.0 --port 8000`.

`main:app` is an **import string**: "the `main` module, the `app` variable in it". `fastapi run` finds it by itself (the log says `Using import string: main:app`), but you have to tell uvicorn.

### Several processes: `--workers` { #workers-manual }

One Python process does computations on only one processor core. To use several cores, you start several **workers**: copies of the application in separate processes that listen on the same port:

```text
$ fastapi run main.py --port 18193 --workers 2
…
INFO:     Uvicorn running on http://0.0.0.0:18193 (Press CTRL+C to quit)
INFO:     Started parent process [1220810]
INFO:     Started server process [1220819]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220819 uid=1000
INFO:     Application startup complete.
INFO:     Started server process [1220820]
INFO:     Waiting for application startup.
INFO:     app startup: pid=1220820 uid=1000
INFO:     Application startup complete.
```

The main process (`parent process`) does not handle requests itself: it starts the workers and watches them. Each worker ran its own `lifespan startup`, so each has its own connections and its own in-memory cache.

??? question "Think: six `curl /whoami` requests in a row to two workers. How many requests does each one get?"
    Intuition says "three each". Here is the result, the `pid` field from the six responses:

    ```text
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    {"pid":1220820,"uid"
    ```

    One worker handled all six. It is not uvicorn that spreads requests between workers but the operating system kernel, and it does not take turns. For requests that wait (database, network) this is no trouble: one async worker serves them concurrently. For computations it is trouble. The measurements are in the section on [how many workers](production_server.md#workers).

Stopping two workers is also done properly: each one ran `lifespan shutdown`:

```text
INFO:     Received SIGTERM, exiting.
INFO:     Terminated child process [1220819]
INFO:     Terminated child process [1220820]
INFO:     Waiting for child process [1220819]
INFO:     Shutting down
INFO:     Shutting down
INFO:     Waiting for application shutdown.
INFO:     Waiting for application shutdown.
INFO:     app shutdown: connections closed
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1220819]
INFO:     Application shutdown complete.
INFO:     Finished server process [1220820]
INFO:     Waiting for child process [1220820]
INFO:     Stopping parent process [1220810]
```

### What hurts when you start it by hand { #manual-pain }

The server works. But remember Dmytro's story. To start the application like this on a server, you have to do all of this **by hand**: install the right Python version, create a venv, install the same dependency versions, not forget `--host 0.0.0.0`, set up starting after the machine reboots and restarting after a crash. And repeat all of it on every server, in CI and on the laptop of everyone who wants to help.

The FastAPI documentation calls these **deployment concepts**: HTTPS, running on startup, restarts after a crash, several copies, memory, steps before starting (migrations). Docker covers some of them by itself, and the rest together with Compose and a proxy ([part overview](README.md#concepts)).

## Idea: the application together with everything it needs { #idea }

Imagine that you give a friend not a borscht recipe ("buy beetroot, boil…") but a **ready frozen portion in a container**. The friend does not know what beetroot you used or what stove you have. They just reheat it and get exactly that borscht.

- A **`Dockerfile`** is the recipe: "take Python 3.12, install these packages, put the code in, start it like this".
- An **image** is a frozen portion made by this recipe: a file system with Python, packages and code, plus an instruction on what to run. An image does not change.
- A **container** is a reheated portion: a running image with a process working in it right now. You can start as many containers as you like from one image.
- A **registry** (Docker Hub, `ghcr.io`) is the freezer the server takes the image from: `docker pull`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph I1["1 · recipe"]
        direction LR
        D["Dockerfile<br>+ code"] --> B["docker build"]
    end
    subgraph I2["2 · frozen portion"]
        direction LR
        IM["image part10-slim<br>Python + packages + code"]
    end
    subgraph I3["3 · reheated portions"]
        direction LR
        C1["container 1<br>laptop"]
        C2["container 2<br>server"]
        C3["container 3<br>CI"]
    end
    I1 --> I2 --> I3

    class D,B step
    class IM success
    class C1,C2,C3 step
```

Now "it works on my machine" means "the image works". And the image is the same everywhere.

??? question "Think: if the image already has everything that is needed, what must NOT be in it?"
    Secrets (`.env`, passwords, API keys): the image is copied to a registry, and everyone who downloads it can read them. Tests, the `.venv` from the laptop, caches: they take up space and are not needed to run. Compilers: they are needed only for the build. What exactly `.dockerignore` cuts off is covered in [step 10: what gets into the image](../tutorials/10_docker/image_contents.md). And how to get rid of the compiler is [below](#multi-stage).

## Problem { #problem }

A five-line `Dockerfile` works on the first try. But the image weighs 1.7 GB, the process runs as root, and `docker stop` waits 10 seconds every time and kills the application in the middle of a request. Each of these problems is easy to miss, because the container "works".

In [step 10](../tutorials/10_docker/index.md) we covered what of this concerns News Hub: what gets into the image, the order of layers, the user, the volume, `HEALTHCHECK`, the exec form of `CMD`. This page is about what was left out there: which command goes into `CMD` (`fastapi run` or `uvicorn`), which base image to choose, when a multi-stage build is needed, how `ENTRYPOINT` combines with `CMD`, and why the `SIGTERM` signal sometimes does not arrive even with the exec form.

## Mental model { #mental-model }

A few words you will need further on:

- A **layer** is a snapshot of the file system changes after one `Dockerfile` instruction. An image is a stack of layers.
- The **build context** is the folder that `docker build` sends to Docker; `COPY` takes files from it. `.dockerignore` crosses out what is not needed.
- **PID 1** is the first process in a container (PID is the process number). The container lives as long as PID 1 lives.
- A **signal** is a short message from the system to a process. `SIGTERM` means "please finish", and the process can clean up after itself. `SIGKILL` means "right now", and the process dies without any chance.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    C["build context<br>minus .dockerignore"] --> B["docker build:<br>instruction = layer"]
    D["Dockerfile"] --> B
    B --> I["image: read-only<br>layers + metadata"]
    I --> R["docker run:<br>writable layer on top"]
    R --> P["PID 1: the process<br>from ENTRYPOINT + CMD"]
    P -->|"docker stop"| S{"PID 1 handles<br>SIGTERM?"}
    S -->|"yes"| OK["clean shutdown,<br>exit 0"]
    S -->|"no"| K["after 10 s SIGKILL,<br>exit 137"]

    class C,D,B,I,R,P step
    class S decision
    class OK success
    class K error
```

An image consists of layers; a container consists of the same layers plus a thin writable layer above them. The metadata instructions `CMD`, `ENTRYPOINT`, `USER`, `HEALTHCHECK`, `ENV` create no layers with files, but they decide **which process** becomes PID 1 and which user it runs as.

The examples of this page are in [`examples/docker_ci/app/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/main.py): a FastAPI application with `/health`, `/whoami`, `/io`, `/cpu` and five `Dockerfile`s that differ in one decision. Dependencies: `fastapi`, `uvicorn[standard]`, `redis`, `gunicorn`, `uvicorn-worker`. The measurements were made on Docker 29.1 (Docker Desktop, WSL2).

The main [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile) of the example:

```dockerfile title="examples/docker_ci/app/Dockerfile"
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# 1. dependencies: they rarely change, so the layer is cached
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. a non-root user with a fixed UID
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

# 3. the code goes last, owned by root: app cannot overwrite it
COPY . .
USER app

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

# exec form: PID 1 is uvicorn, so SIGTERM from `docker stop` reaches it
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
```

## The start command: `fastapi run` or `uvicorn` { #cmd }

The last line of the `Dockerfile`, `CMD`, says which process to start in the container. There are two ways here, and both are right.

**What the FastAPI documentation shows.** An image with `fastapi[standard]` and the `fastapi run` command in exec form (a JSON array):

```dockerfile
CMD ["fastapi", "run", "app/main.py", "--port", "80"]
```

`fastapi run` listens on `0.0.0.0` by itself, turns off reloading on changes and enables `--proxy-headers` by default. For a first image it is the simplest option.

**What News Hub does.** Steps 10–12 start uvicorn directly and keep `fastapi[standard]` only in `requirements-dev.txt`, for `fastapi dev` on the laptop:

```dockerfile title="steps/12_ci_cd/Dockerfile (fragment)"
# The number of processes is the WEB_CONCURRENCY variable (uvicorn reads it itself), default 1:
# in a container we scale by the number of containers (step 11), not with --workers inside.
CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

??? question "Think: the example image has `fastapi` but not `fastapi[standard]`. What happens if you run `fastapi run` in it?"
    The `fastapi` command is in the image (the `fastapi` package itself installs it), but it will not work:

    ```text
    $ docker run --rm part10-slim fastapi run main.py
    …
    RuntimeError: To use the fastapi command, please install "fastapi[standard]":

    	pip install "fastapi[standard]"

    exit=1
    ```

    The `fastapi` command lives in a separate package, `fastapi-cli`, which is installed only with `fastapi[standard]`.

How much does `fastapi[standard]` cost in the image? Take the same example `Dockerfile`, add the line `fastapi[standard]>=0.121` to `requirements.txt` and replace `CMD` with `["fastapi", "run", "main.py", "--port", "8000"]`. Both images were built on the same day:

```text
$ docker image ls part10-*
IMAGE                ID             DISK USAGE   CONTENT SIZE   EXTRA
part10-cli:latest    3206504e2ec5        311MB         71.3MB
part10-slim:latest   554a20be7dac        248MB         58.8MB

$ docker run --rm part10-slim pip list | wc -l      # з двома рядками заголовка
26
$ docker run --rm part10-cli pip list | wc -l
65
```

The comment in this output says that the count includes two header lines.

`fastapi[standard]` added 39 packages and 63 MB: `fastapi-cli`, `fastapi-cloud-cli`, `typer`, `rich`, `jinja2`, `email-validator`, `python-multipart`, `httpx`, `sentry-sdk`, the `opentelemetry-*` packages and others. The News Hub application does not need them to run. The figures differ a little from those in the section on [base images](#base-image): that image was built earlier, with older package versions.

And `fastapi run` works just as well in a container:

```text
$ docker exec p10-cli sh -c 'cat /proc/1/cmdline | tr "\0" " "'
/usr/local/bin/python3.12 /usr/local/bin/fastapi run main.py --port 8000
docker stop: 0.69 s exit=0
…
INFO:     Started server process [1]
INFO:     app startup: pid=1 uid=10001
…
INFO:     app shutdown: connections closed
INFO:     Application shutdown complete.
INFO:     Finished server process [1]
```

PID 1 is the Python process in which both `fastapi run` and uvicorn work. It receives `SIGTERM` itself and shuts down cleanly.

| | `CMD ["fastapi", "run", …]` | `CMD ["uvicorn", …]` (News Hub) |
|---|---|---|
| dependencies in the image | `fastapi[standard]`: +39 packages, +63 MB in the example | `fastapi` + `uvicorn[standard]` |
| address | `0.0.0.0` by default | you have to write `--host 0.0.0.0` |
| trusting a proxy | `--proxy-headers` is on; whom to trust: `--forwarded-allow-ips` or `FORWARDED_ALLOW_IPS` | the same: `--proxy-headers` is on, `FORWARDED_ALLOW_IPS` ([behind a proxy](production_server.md#proxy-headers)) |
| number of processes | `--workers` or `WEB_CONCURRENCY` | `--workers` or `WEB_CONCURRENCY` |
| where to find the application | finds it itself (`main.py`, `app/main.py`…) or `[tool.fastapi] entrypoint` | an explicit import string: `news_hub.api:app` |

In the end both commands start the same uvicorn, so `WEB_CONCURRENCY` and `FORWARDED_ALLOW_IPS` work in both: `fastapi run` without `--workers` but with `WEB_CONCURRENCY=2` also started two processes (`Started parent process`, two `app startup` lines). News Hub chose uvicorn not because of features but because of **size and explicitness**: the image holds only what is needed to run, and all the startup options are visible in one `CMD` line.

??? question "Think: News Hub writes `--host 0.0.0.0` explicitly. What happens if you forget it?"
    Here is the example image started with `uvicorn main:app --port 8000`, without `--host`:

    ```text
    --- 1. uvicorn без --host
    INFO:     Uvicorn running on http://127.0.0.1:8000 (Press CTRL+C to quit)
    curl: (56) Recv failure: Connection reset by peer
     curl exit=56
    --- 2. CMD образу (--host 0.0.0.0)
    INFO:     Uvicorn running on http://0.0.0.0:8000 (Press CTRL+C to quit)
    {"status":"ok"} curl exit=0
    ```

    The two section labels say "uvicorn without --host" and "the image CMD". In a container, `127.0.0.1` is the container itself. A request from the computer through `-p 127.0.0.1:18195:8000` arrives at a different network interface of the container, and nobody is listening there. The server "works", the log is clean, and Taras gets a broken connection. The classic "it works on my machine", only now you know the reason.

## Layers: what takes up space { #layers }

The image is built. The first thing that surprises a beginner is its size. `docker history` shows every instruction and how much it added:

```text
$ docker history part10-slim --format 'table {{.CreatedBy}}\t{{.Size}}'
CREATED BY                                      SIZE
CMD ["uvicorn" "main:app" "--host" "0.0.0.0"…   0B
HEALTHCHECK &{["CMD" "python" "-c" "import u…   0B
EXPOSE [8000/tcp]                               0B
USER app                                        0B
COPY . . # buildkit                             20.5kB
RUN /bin/sh -c useradd --uid 10001 --no-crea…   49.2kB
RUN /bin/sh -c pip install --no-cache-dir -r…   53.3MB
COPY requirements.txt . # buildkit              12.3kB
WORKDIR /app                                    8.19kB
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFER…   0B
CMD ["python3"]                                 0B
…                                               (шари python:3.12-slim)
RUN /bin/sh -c set -eux;   savedAptMark="$(a…   41.4MB
```

The line `(шари python:3.12-slim)` means "the layers of python:3.12-slim". Read it from the bottom up: first the layers of the base image `python:3.12-slim`, then our instructions in the order of the `Dockerfile`.

??? question "Think: what in this list weighs the most: your code, the libraries or something else?"
    - **The code is 20 kB, the dependencies are 53 MB, and the rest is the base image.** What you write weighs almost nothing. The size is decided by the choice of base and dependencies.
    - The instructions `CMD`, `USER`, `EXPOSE`, `HEALTHCHECK` are `0B`: they are metadata, not files.

Two more rules about layers:

- **Deleting in a later layer frees no space.** `RUN pip install …` followed by `RUN rm -rf /root/.cache`: the cache stays in the previous layer. A layer is a snapshot, and the next layer only hides the file, it does not erase it. You have to clean up in the same `RUN`. The simplest way is not to create a cache at all: `pip install --no-cache-dir`, `apt-get install … && rm -rf /var/lib/apt/lists/*`.
- **The order of layers decides the caching.** Docker rebuilds a layer if its instruction or the files it copies have changed, and **all the layers after it**. Why `requirements.txt` is copied before the code, and what happens with the opposite order (128 s instead of 0.1 s for every code change), is shown in [step 10: layers and cache](../tutorials/10_docker/layers_cache.md#wrong-order).

## The base image: full, slim, Alpine { #base-image }

The `FROM` line chooses the **base image**: a ready file system on which our layers are placed. For Python there are three popular options. Here is the same application with the same dependencies on different bases ([`Dockerfile.naive`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.naive), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile), [`Dockerfile.alpine`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.alpine)):

??? question "Think: "slim" means "trimmed down". How big can the difference between the full `python:3.12` and `python:3.12-slim` be: 10%? Twice?"
    Much bigger. Real measurements:

    ```text
    $ docker image ls
    IMAGE                    DISK USAGE   CONTENT SIZE
    part10-naive:latest          1.71GB          444MB      ← FROM python:3.12
    part10-slim:latest            246MB         58.2MB      ← FROM python:3.12-slim
    part10-alpine:latest          138MB         33.3MB      ← FROM python:3.12-alpine
    ```

    The full image is almost 7 times bigger than slim.

`CONTENT SIZE` is how much the server downloads on `docker pull` (compressed layers). `DISK USAGE` is how much the image takes up unpacked.

| Base | What's inside | When |
|---|---|---|
| `python:3.12` | Debian with compilers, headers, git, curl | a build stage where something is compiled; not for running |
| `python:3.12-slim` | Debian without build tools, glibc | the usual choice for running Python |
| `python:3.12-alpine` | Alpine, **musl** instead of glibc, busybox | when every megabyte counts and all dependencies have `musllinux` wheels |

**glibc** and **musl** are two different standard C libraries. Python and all compiled extensions rely on them.

**Alpine for Python is not always a win.** A wheel is a package already built for a specific platform. `manylinux` wheels are built for glibc and do not fit Alpine. If there is no `musllinux` wheel, `pip` builds the package from source. Then you have to put `gcc` and headers into the image, the build takes minutes, and the gain in size disappears. For the dependencies of this example, wheels exist:

```text
Downloading httptools-0.9.0-cp312-cp312-musllinux_1_2_x86_64.whl (536 kB)
Downloading pydantic_core-2.50.4-cp312-cp312-musllinux_1_1_x86_64.whl (2.5 MB)
Downloading uvloop-0.23.0-cp312-cp312-musllinux_1_2_x86_64.whl.metadata (5.1 kB)
```

So Alpine came out 108 MB smaller. Before you switch, check every dependency: `pip download --only-binary=:all: --platform musllinux_1_2_x86_64 -r requirements.txt`. Besides wheels, musl differs from glibc in the behavior of the DNS resolver and locales and in the speed of the memory allocator. Usually this does not matter, but if something behaves strangely only in an Alpine image, this is often the reason. The safe default is `slim`.

## Multi-stage builds { #multi-stage }

**The task.** A dependency has no wheel for your platform and has to be compiled. The build needs `build-essential` (≈ 440 MB in this example), but running does not.

??? question "Think: the compiler is needed for a minute of building, and after that it only takes up space and gives an attacker a tool. How do you get the compiled package without a compiler in the image?"
    Build in one image and copy the result into another. That is a **multi-stage build**: the `Dockerfile` has several `FROM` lines, each starts a new stage, and the final image is only the last stage.

[`Dockerfile.multistage`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/Dockerfile.multistage) imitates such a dependency: `--no-binary httptools` makes `pip` build `httptools` from source.

```dockerfile title="examples/docker_ci/app/Dockerfile.multistage (fragment)"
FROM python:${PYTHON}-slim AS builder
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt .
RUN pip install --no-cache-dir --no-binary "$NO_BINARY" -r requirements.txt

FROM python:${PYTHON}-slim AS runtime
ENV PATH=/opt/venv/bin:$PATH
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=builder /opt/venv /opt/venv      # only the venv: no gcc, no headers
```

Step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1["1 · stage builder"]
        direction LR
        A1["slim + build-essential"] --> A2["venv /opt/venv<br>httptools from source"]
    end
    subgraph M2["2 · stage runtime"]
        direction LR
        B1["clean slim<br>+ user app"] --> B2["COPY --from=builder<br>/opt/venv"]
    end
    subgraph M3["3 · result"]
        direction LR
        C1["image: runtime only<br>263 MB"]
        C2["builder with gcc<br>700 MB, left out"]
    end
    M1 --> M2 --> M3

    class A1,A2,B1,B2 step
    class C1 success
    class C2 warning
```

```text
#9 7.322   Building wheel for httptools (pyproject.toml): started
#9 13.72   Building wheel for httptools (pyproject.toml): finished with status 'done'

$ docker image ls
part10-builder:latest     700MB    171MB      ← --target builder: так виглядав би образ «усе в одному»
part10-multi:latest       263MB   62.1MB      ← фінальний етап
part10-slim:latest        246MB   58.2MB      ← без компіляції взагалі
```

The comments in this output say: `--target builder` is "what an all-in-one image would look like", then "the final stage" and "without compilation at all".

- **The final image gets only what is copied with `COPY --from`.** The compiler, the headers and the apt cache stayed in `builder`. Without a multi-stage build the image would weigh 700 MB.
- **A virtual environment is a convenient unit to copy.** Everything installed is in one folder, and `PATH=/opt/venv/bin:$PATH` makes it active. Python in `runtime` must be **the same version and the same base** as in `builder` (that is why `ARG PYTHON` is shared): compiled modules are tied to the Python version and libc.
- **`--target builder`** builds only the intermediate stage. This is how you check that it works, or run tests in it.

??? question "Think: `part10-multi` (263 MB) is bigger than `part10-slim` (246 MB). Why, and when is a multi-stage build worth the effort then?"
    **If there is nothing to compile, multiple stages give nothing.** `part10-multi` is 17 MB bigger than `part10-slim` because the venv has its own `pip`. You use stages when there is something to leave behind: a compiler, Node for building a frontend, tools for downloading models.

## `ENTRYPOINT` and `CMD` { #entrypoint }

Sometimes you need to do something before the server starts: check variables, wait for a file, assemble a config. There is a second instruction for this, `ENTRYPOINT`.

`CMD` is the default command, `ENTRYPOINT` is the program that the arguments are passed to. Docker glues them together like this:

| `ENTRYPOINT` | `CMD` | What runs | `docker run образ alembic upgrade head` (`образ` is the image name) |
|---|---|---|---|
| — | `["uvicorn", "main:app"]` | `uvicorn main:app` | `alembic upgrade head` (CMD is replaced) |
| `["/entrypoint.sh"]` | `["uvicorn", "main:app"]` | `/entrypoint.sh uvicorn main:app` | `/entrypoint.sh alembic upgrade head` |
| `/entrypoint.sh` (shell form) | anything | `/bin/sh -c /entrypoint.sh`: **CMD is ignored** | the same, the arguments are lost |

The **exec form** is a JSON array `["program", "argument"]`: Docker starts the program directly. The **shell form** is an ordinary string: Docker runs `/bin/sh -c "string"`, and the shell becomes PID 1.

An `ENTRYPOINT` script is needed when something has to be prepared before starting. The main rule is that the last line is `exec "$@"` ([`entrypoint.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/entrypoint.sh)):

```sh title="examples/docker_ci/app/entrypoint.sh"
#!/bin/sh
set -e
echo "entrypoint: підготовка (тут могли б бути міграції чи перевірка змінних), далі: $*"
exec "$@"
```

The `echo` line prints: "entrypoint: preparation (migrations or a variable check could be here), next:" followed by the command. `"$@"` is all the arguments of the script, that is, `CMD`. `exec` **replaces** the shell process with the process from `CMD`.

??? question "Think: what if you write just `"$@"`, without `exec`? The command will run anyway. What changes?"
    What changes is **who is PID 1**. Without `exec` ([`entrypoint-noexec.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/app/entrypoint-noexec.sh)) the shell stays PID 1:

    ```text
    --- exec "$@"
    1 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000
    --- "$@" без exec
    1 /bin/sh /entrypoint.sh uvicorn main:app --host 0.0.0.0 --port 8000
    7 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app --host 0.0.0.0 --port 8000

    --- exec:    docker stop: 0.42 s   exit=0     INFO: app shutdown: connections closed
    --- без exec: docker stop: 10.29 s  exit=137   (рядка про shutdown немає)
    ```

    `без exec` in this output means "without exec", and `рядка про shutdown немає` means "there is no line about shutdown". `docker stop` sends `SIGTERM` only to PID 1. The shell does not pass it on, and uvicorn knows nothing. After 10 seconds Docker sends `SIGKILL`: exit 137 (128 + 9), and `lifespan shutdown` does not run.

This is the same trap as the shell form of `CMD` in [step 10](../tutorials/10_docker/health_shutdown.md#stop), only hidden in a script: everything in the `Dockerfile` is in exec form, and the signal still does not reach the application.

The arguments of `docker run` replace `CMD`, and the script stays. `--entrypoint` replaces the script itself:

```text
$ docker run --rm part10-ep-exec python -c "import os; print('override CMD, uid', os.getuid())"
entrypoint: підготовка (тут могли б бути міграції чи перевірка змінних), далі: python -c import os; print('override CMD, uid', os.getuid())
override CMD, uid 10001
$ docker run --rm --entrypoint id part10-ep-exec
uid=10001(app) gid=10001(app) groups=10001(app)
```

## PID 1 and signals { #signals }

It may seem that the exec form solves everything. But PID 1 in a container is special even then.

??? question "Think: an ordinary Python script without any signal handler receives `SIGTERM`. On a laptop it exits at once. What about in a container where it is PID 1?"
    It does not exit. The Linux kernel **does not apply the default action** to signals that PID 1 does not handle itself. For an ordinary process, `SIGTERM` without a handler means "exit". For PID 1 it means nothing. This is how the kernel protects the main process of the system from being killed by accident, and in a container the main process is your application.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1. docker stop -t 10"]
        direction LR
        A1["SIGTERM"] --> A2["PID 1 only"]
    end
    subgraph S2["2. who is PID 1"]
        direction LR
        B1{"has a handler for<br>SIGTERM?"}
        B2["uvicorn, gunicorn:<br>yes"]
        B3["python script.py,<br>sh without trap: no"]
        B1 -->|"yes"| B2
        B1 -->|"no"| B3
    end
    subgraph S3["3. result"]
        direction LR
        C1["lifespan shutdown,<br>exit 0"]
        C2["signal ignored,<br>after 10 s SIGKILL, 137"]
    end
    S1 --> S2
    B2 --> C1
    B3 --> C2

    class A1,A2 step
    class B1 decision
    class B2,C1 success
    class B3,C2 error
```

A check: a custom worker `python -c "…time.sleep(600)"` without a signal handler, in exec form.

```text
без обробника SIGTERM (без --init): 12.98 s   exit=137
без обробника SIGTERM --init:        0.24 s   exit=143
```

The two lines compare "no SIGTERM handler" without `--init` and with `--init`.

- **`docker run --init`** (in Compose, `init: true`) makes a small program, `docker-init` (tini), PID 1. It forwards signals to the child process and cleans up zombie processes (finished processes whose exit status nobody has "collected"). The child Python receives `SIGTERM` like an ordinary process and exits (143 = 128 + 15).
- **Your own workers** (a queue, a scheduler, a bot) need a handler: `signal.signal(signal.SIGTERM, …)` or `loop.add_signal_handler(...)`. aiogram, arq, Celery and uvicorn set it up themselves.
- The time between `SIGTERM` and `SIGKILL` is set by `docker stop -t`, `--stop-timeout` or `stop_grace_period` in Compose. The default is 10 s, but the Docker settings on a machine can change it. Check: `docker inspect -f '{{.Config.StopTimeout}}' контейнер` (`контейнер` is the container name). What happens to a request that takes longer is in the chapter [uvicorn, nginx and HTTPS](production_server.md#graceful).

??? question "Think: `--init` forwards signals. Will it save an entrypoint script without `exec`?"
    **`--init` does not cure a missing `exec`.** With `entrypoint-noexec.sh` and `--init`, the shell receives the signal. The shell exits, the container stops, and uvicorn dies with it without ever running `lifespan`:

    ```text
    1 /sbin/docker-init -- /entrypoint.sh uvicorn main:app …
    7 /bin/sh /entrypoint.sh uvicorn main:app …
    8 /usr/local/bin/python3.12 /usr/local/bin/uvicorn main:app …
    docker stop: 0.40 s   exit=143      (рядка «app shutdown» немає)
    ```

    The note in brackets says there is no "app shutdown" line. The stop is fast but not clean: the database connection is not closed, and requests are cut off.

## `HEALTHCHECK` { #healthcheck }

The container is running. But "the process is alive" does not yet mean "the application answers". `HEALTHCHECK` in a `Dockerfile` is a command that Docker itself runs periodically inside the container. Exit code `0` means `healthy`:

```text
$ docker ps --format '{{.Status}}'
Up 1 second (health: starting)
Up 8 seconds (healthy)
$ docker inspect -f '{{range .State.Health.Log}}{{.ExitCode}} {{.Start.Format "15:04:05"}}{{end}}' part10-health
0 03:57:04
```

??? question "Think: why does the example's `HEALTHCHECK` use Python with `urllib` and not the usual `curl http://127.0.0.1:8000/health`?"
    The command runs **inside the container**: the program it needs must be in the image. `slim` has no `curl`, so the check is written in Python with `urllib`. Adding `curl` just for the check means an extra package and extra attack surface.

- `healthy` by itself restarts nothing. The status is read by Compose (`depends_on: condition: service_healthy`, `up --wait`), by Swarm and by a person looking at `docker ps`. Kubernetes does not use the `HEALTHCHECK` from the image, it has its own `livenessProbe` and `readinessProbe`.
- What exactly to check (`/health` versus `/health/ready`) is in [step 10](../tutorials/10_docker/health_shutdown.md#ready).

## Scanning the image { #scan }

The base image and the dependencies get CVEs from time to time (publicly known vulnerabilities, each with a number like `CVE-2024-12345`). A scanner compares the packages in an image with a vulnerability database:

```bash
docker scout quickview part10-slim             # Docker Scout (in Docker Desktop)
trivy image --severity HIGH,CRITICAL part10-slim
```

!!! warning "Not run here"
    `docker scout` on the author's machine required signing in to Docker Hub, and Trivy is not installed. There is no scan output on this page.

??? question "Think: without a scanner, how can you estimate which of the images `part10-naive` and `part10-slim` will have more vulnerabilities?"
    By the size of the content: `part10-naive` has 7 times more content than `part10-slim`, and so more packages in which CVEs can be found.

A smaller base, updating the base (`docker build --pull`) and rebuilding the image regularly give more than any scanner. In CI, scanning is a separate step after the build ([CI/CD](ci_cd.md#image)). In step 12, News Hub scans not the whole image but the Python dependencies from `requirements.lock` (`pip-audit`, [supply chain](ci_cd.md#supply-chain)). This check does not see the Debian packages from the base image.

## In News Hub { #news-hub }

[`steps/12_ci_cd/Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) is a single-stage `python:3.12-slim`:

- **Dependencies come from `requirements.lock` with hashes** (step 12 only). The dependency layer is now built not from `requirements.txt` but from the lock file:

    ```dockerfile title="steps/12_ci_cd/Dockerfile (fragment)"
    COPY requirements.lock .
    RUN pip install --no-cache-dir --require-hashes -r requirements.lock
    ```

    `requirements.txt` describes ranges (`fastapi>=0.166`): with them, two rebuilds a week apart can give different versions, and the image that was checked in CI is not the one that reaches the server. `requirements.lock` is generated from it (`uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock`). It holds the exact versions of all 68 packages, including the dependencies of dependencies, and the `sha256` of every file. `--require-hashes` will not install a package that has no hash or whose hash does not match: a file swapped on PyPI or on the way will not be installed. `requirements.txt` keeps its ranges. It is what the project **supports**, and CI checks the lower bounds in a separate job ([step 12: minimum versions](../tutorials/12_ci_cd/what_to_check.md#min-versions)). The lock is what the project **ships**. The layer cache is now invalidated when the lock changes. CI checks whether the lock matches `requirements.txt` and whether it contains known vulnerabilities ([supply chain](ci_cd.md#supply-chain)). In steps 10–11 the image still installs dependencies from `requirements.txt`.

- **`fastapi[standard]` is only in `requirements-dev.txt`.** There is no `fastapi-cli` in the image, so `CMD` starts uvicorn directly ([the start command](#cmd)). On the laptop `fastapi dev` works as usual.
- **The base is `slim`, without a multi-stage build.** All dependencies (`asyncpg`, `uvloop`, `bcrypt`, `pydantic-core`) have `manylinux` wheels, so there is nothing to compile. A second stage would only add a venv.
- **`CMD` in exec form, no `ENTRYPOINT`.** Migrations are run not by a script before startup but by a separate `migrate` service in Compose. This way they run once and not in every copy of the API ([step 11: release apart from run](../tutorials/11_compose_deploy/startup_order.md#release)).
- **The other processes come from the same image with `CMD` replaced:** `command: ["alembic", "upgrade", "head"]`, `command: ["python", "-m", "news_hub.bot"]`. `dp.start_polling` in aiogram 3 sets up the `SIGTERM` and `SIGINT` handlers itself by default (`handle_signals=True`), so the bot does not need `--init`.
- The `app` user with UID 10001, a `HEALTHCHECK` in Python, `.dockerignore`, `WEB_CONCURRENCY`: see [step 10](../tutorials/10_docker/index.md).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `uvicorn main:app` without `--host` in a container | the server listens on the container's `127.0.0.1`; from outside, `Connection reset by peer` | `--host 0.0.0.0` or `fastapi run` |
| `CMD ["fastapi", "run", …]` without `fastapi[standard]` in the image | `RuntimeError: To use the fastapi command, please install "fastapi[standard]"` | install `fastapi[standard]` or run `uvicorn` |
| `fastapi dev` on a server | file watching, `127.0.0.1` only | `fastapi run` or `uvicorn --host 0.0.0.0` |
| `FROM python:3.12` for running | 1.7 GB, compilers in the production image | `python:3.12-slim`; the full one only in a build stage |
| Alpine "because it is smaller", without checking wheels | building from source, minutes, gcc in the image | `pip download --only-binary=:all: --platform musllinux_…` before switching |
| `RUN rm -rf` of a cache as a separate layer | the size does not change | clean up in the same `RUN`, or use `--no-cache-dir` |
| `runtime` on a different Python version from `builder` | `ImportError` from compiled modules | a shared `ARG PYTHON` for both `FROM` lines |
| an `ENTRYPOINT` script without `exec "$@"` | PID 1 is the shell, `docker stop` takes 10 s, exit 137 | `exec "$@"` as the last line |
| `ENTRYPOINT` in shell form | `CMD` and the `docker run` arguments are ignored | `ENTRYPOINT ["/entrypoint.sh"]` |
| your own worker without a `SIGTERM` handler | it ignores `docker stop`, exit 137 | a signal handler or `init: true` |
| migrations in the API's `ENTRYPOINT` | they run in every copy at the same time | a separate one-off `migrate` service |
| `pip install -r requirements.txt` with ranges | every build may take different versions | a lock with exact versions and `--require-hashes` |

## Debugging { #debugging }

| Symptom | Check |
|---|---|
| `Connection reset by peer` / `Connection refused` from your computer | the log: `Uvicorn running on http://127.0.0.1` means you need `--host 0.0.0.0`; is there a `-p` in `docker run` |
| the image is bigger than you expected | `docker history образ` (the image name): which layer; `docker image ls`: `CONTENT SIZE` |
| `docker stop` takes 10 s | who is PID 1: `docker top контейнер` (the container name) or `cat /proc/1/cmdline` in the container |
| exit 137 | `docker inspect -f '{{.State.ExitCode}} {{.State.OOMKilled}}'`: SIGKILL from `stop` or from running out of memory |
| `exec format error` at startup | the script has no `#!` line; the image was built for a different architecture (arm64/amd64) |
| `no such file or directory` for an existing `/entrypoint.sh` | CRLF line endings (a file from Windows): the kernel looks for `/bin/sh\r` |
| `permission denied` on `/entrypoint.sh` | no execute bit: `COPY --chmod=755` |
| the container has the wrong code | the cache of the `COPY . .` layer or an old tag: `docker build --no-cache`, check `docker image ls` |
| `unhealthy` | `docker inspect -f '{{json .State.Health}}'`: the output of the latest checks |

## Security { #security }

- **Not root.** `USER app` with a fixed UID, and the code belongs to root: a compromised process cannot rewrite the code and does not get root in the container. `touch /app/hack.py` as `app` → `Permission denied`.
- **The final image has no compiler, git or curl.** What is not there, an attacker cannot use. This is the main benefit of a multi-stage build for security, not only for size. For the same reason the News Hub image has no `fastapi[standard]`: fewer packages means less to update.
- **Secrets go neither into layers nor into `ARG`.** `ARG` and `ENV` are visible in `docker history` and `docker inspect`. A file that was copied and deleted later stays in a layer. A build-time secret is passed with `RUN --mount=type=secret`, and a run-time one with environment variables ([step 10](../tutorials/10_docker/user_data_env.md#env-file)).
- **The base tag pins the Python version but not the patches.** `python:3.12-slim` is updated when fixes come out. Rebuild the image regularly with `--pull`. For full reproducibility the tag is pinned by digest (`python:3.12-slim@sha256:…`), but then you have to update it yourself.
- **Exact versions with hashes.** A lock file and `pip install --require-hashes` guarantee that the image holds exactly the packages that were checked, not swapped ones.
- **A scanner does not replace updates**, it only shows what to update.

## Questions { #questions }

1. How does `fastapi run` differ from `fastapi dev`? And from `uvicorn main:app` without options?
2. Why does News Hub run `uvicorn` in the image and not `fastapi run`?
3. Why does `RUN rm -rf /root/.cache/pip` as a separate instruction not make the image smaller?
4. When does an Alpine image take longer to build and come out bigger than `slim`?
5. What gets into the final image of a multi-stage build?
6. Why did `part10-multi` come out bigger than `part10-slim`?
7. What happens to `CMD` if `ENTRYPOINT` is written in shell form?
8. Why must an `ENTRYPOINT` script end with `exec "$@"`?
9. A Python script without a signal handler in exec form: why does `docker stop` still wait 10 s?
10. Will `--init` help if the entrypoint script has no `exec`?

??? success "Answers"

    1. `fastapi run` is production mode: no file watching and on `0.0.0.0`; `fastapi dev` restarts on changes and runs on `127.0.0.1`. `uvicorn main:app` without options also listens only on `127.0.0.1`.
    2. To make the image smaller: `fastapi run` needs `fastapi[standard]` (+39 packages, +63 MB in the example), and uvicorn is there already. The features are the same: both read `WEB_CONCURRENCY` and `FORWARDED_ALLOW_IPS`; the startup options are visible explicitly in `CMD`.
    3. Every instruction is a layer; the files of the previous layer stay in the image, and deleting only hides them in a new layer. You have to clean up in the same `RUN` or not create a cache (`--no-cache-dir`).
    4. When a dependency has no `musllinux` wheel: `pip` compiles from source, `gcc` and headers are needed, and the build takes minutes.
    5. Only the final stage and what was copied with `COPY --from=…`; not the compilers and caches of the intermediate stages.
    6. There was nothing to compile, and the venv has its own `pip`; multiple stages are useful when there is something to leave in `builder`.
    7. It is ignored: `/bin/sh -c script` runs, and neither `CMD` nor the `docker run` arguments are passed.
    8. `exec` replaces the shell with the application process: it becomes PID 1 and receives `SIGTERM` itself. Without `exec` the shell receives the signal and does not pass it on.
    9. The kernel does not apply the default action to signals of a PID 1 without a handler; `SIGTERM` is ignored, and after 10 s comes `SIGKILL`, exit 137.
    10. No: tini passes the signal to the shell, the shell exits, the container stops, and the application is killed without `lifespan`.

## What's next { #next }

[FastAPI Docker Compose: PostgreSQL, Redis, healthcheck](compose.md): the image is ready; now come several containers that have to find each other, start in the right order and not lose data.

**Sources:** FastAPI — [FastAPI in Containers — Docker](https://fastapi.tiangolo.com/deployment/docker/), [Run a Server Manually](https://fastapi.tiangolo.com/deployment/manually/), [Deployments Concepts](https://fastapi.tiangolo.com/deployment/concepts/), [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/); Docker — [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) (sections "ENTRYPOINT", "Understand how CMD and ENTRYPOINT interact", "HEALTHCHECK"), [Multi-stage builds](https://docs.docker.com/build/building/multi-stage/), [Building best practices](https://docs.docker.com/build/building/best-practices/), [docker container run — `--init`](https://docs.docker.com/reference/cli/docker/container/run/#init), [Build secrets](https://docs.docker.com/build/building/secrets/); [Docker Official Images — python](https://hub.docker.com/_/python) (the `slim` and `alpine` variants); Python Packaging — [Platform compatibility tags](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/) (manylinux, musllinux); [tini](https://github.com/krallin/tini).
