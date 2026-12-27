---
title: "Docker Non-Root User for Python: Volumes and env-file"
description: "How to run a Python container as a non-root user: useradd with a UID, USER, volume permission denied, variables with env-file and why localhost fails."
---

# Docker Non-Root User for Python: Volumes and env-file

**In short.** Create a user with a fixed number in the `Dockerfile`, for example `useradd --uid 10001 app`, and add `USER app`. Give the data folder to this user and mount it as a volume, otherwise you get `permission denied`. Pass secrets with `--env-file`. And `localhost` inside a container means the container itself.

> Step 10 · chapter 3 of 4. Code: [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile), [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/security.py).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md).

> **What you will take away from this chapter.** Under which name the application runs in a container, where it keeps the database so that it survives a new version, how it gets secrets, and why `localhost` suddenly stops meaning "my computer".

## The task { #task }

The image is built. Now: under which name it runs, where it writes the database and how it gets its settings:

- a hacked process must not get root and rewrite the application code;
- the database must not disappear together with the container;
- `REDIS_URL`, `JWT_SECRET`, keys are given at start time, not stored in the image;
- other containers and your computer must be able to reach the API.

## First, without Docker { #plain-python }

How it was before step 10, when you ran `fastapi dev` on your machine:

| Question | The answer without Docker | Why this is bad on a server |
|---|---|---|
| under which name? | yours: your user can write anywhere in your home folder | a hacked process can rewrite the code and read everything you can read |
| where is the database? | `news_hub.db` in the project folder | the project folder = the code; updating the code (`git pull`, a new version) risks the data too |
| where do secrets come from? | `export JWT_SECRET=…` in the terminal or a `.env` next to the code | the secret lives next to the code and easily gets where it should not |
| how to find Redis? | `localhost:6379`: your computer | a container has its own `localhost` |

Docker does not cancel any of these questions: it makes you answer them **explicitly**.

## The idea: a hotel room { #idea }

A guest in a hotel lives in a room, but the room is not theirs:

- **the furniture and walls belong to the hotel**: the guest uses them but does not rebuild them (the code belongs to root, `app` only reads it);
- **there is a safe for your own things**: you can open it and fill it (the `/data` volume belongs to `app`);
- **the guest checks out and the room is cleaned**, but things from the luggage room stay, and the guest will take them next time (the container is removed, the volume stays);
- **the room key is given at the reception at check-in**, not built into the door (secrets come at start time, `--env-file`);
- **"dial 0" from the room reaches the reception of this hotel**, not your flat (`localhost` in a container is the container itself).

## The change: the `Dockerfile` of step 10 { #dockerfile }

```dockerfile title="Dockerfile"
FROM python:3.12-slim

# Python in a container: do not write .pyc (the image file system is read-only for the user app),
# unbuffered stdout (print shows up in `docker logs` at once), pip without a new-version check and without
# the "pip as root" warning (normal in a container: there is no separate system Python to break here).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. A user without root: a hacked process will not get root in the container.
#    A fixed UID, so that volume permissions match between rebuilds and machines.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app /data

COPY . .

USER app

# SQLite by default lives on the /data volume (the user app cannot write to /app, and the data would vanish
# with the container). PostgreSQL and Redis come through environment variables at start time, not in the image.
ENV DATABASE_URL=sqlite+aiosqlite:////data/news_hub.db

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

`HEALTHCHECK` and `CMD` are in [chapter 4](health_shutdown.md). What changed compared with the starter `Dockerfile`:

| Was | Became | Why |
|---|---|---|
| `adduser … appuser` (whatever UID comes out) | `useradd --uid 10001 … app` | a fixed UID: volume permissions are the same after a rebuild and on another machine |
| the user is created after `COPY . .` | the same, the code owner is root | `app` cannot change the application code even if the process is hacked |
| the database is `news_hub.db` in `/app` (the current folder) | `DATABASE_URL=…////data/news_hub.db`, `/data` belongs to `app` | a user without root cannot write to `/app`; the data is on a volume, not in the container |
| — | `PYTHONUNBUFFERED=1` | `print` and the log go to `docker logs` at once, not in blocks |
| — | `PYTHONDONTWRITEBYTECODE=1` | no `.pyc` is written: `/app` is read-only, and the container file system is temporary anyway |
| — | `PIP_DISABLE_PIP_VERSION_CHECK`, `PIP_ROOT_USER_ACTION` | pip does not go online for a new version and does not warn "as root" during the build |
| — | `EXPOSE 8000` | documentation: which port the application listens on; only `-p` at start time opens a port |
| `--workers 4` | one process; `WEB_CONCURRENCY` if needed | [chapter 4](health_shutdown.md#workers) |

??? question "Think: why does `USER app` stand **after** `COPY . .`, not right after `useradd`?"
    `USER` changes the user for all **following** `RUN` instructions and for running the container. If it stood earlier, `RUN pip install` or `mkdir /data && chown app /data` would already run as `app` and fail with `Permission denied`. (`COPY`, by the way, creates files owned by root even after `USER`, unless you pass `--chown`.)

    So `USER app` at the end means: the **build** runs as root (install packages, create `/data`), and the **work** runs as `app`. You can build with rights and work without them.

The four slashes in `sqlite+aiosqlite:////data/news_hub.db`: three are part of the URL scheme (`sqlite:///`), the fourth is the start of the absolute path `/data/…`. With three slashes the path would be relative (`data/news_hub.db` in `/app`).

## The result: who runs in the container { #user }

```text
$ docker run --rm news_hub:10 whoami
app
$ docker run --rm news_hub:10 id
uid=10001(app) gid=10001(app) groups=10001(app)
$ docker run --rm news_hub:10 ls -ld /app /app/news_hub/api.py /data
drwxr-xr-x 1 root root   4096 Dec 16 11:15 /app
-rw-r--r-- 1 root root 154862 Dec 16 08:20 /app/news_hub/api.py
drwxr-xr-x 2 app  root   4096 Dec 16 11:16 /data
$ docker run --rm news_hub:10 touch /app/news_hub/api.py
touch: cannot touch '/app/news_hub/api.py': Permission denied
$ docker run --rm news_hub:10 touch /app/news_hub.db
touch: cannot touch '/app/news_hub.db': Permission denied
$ docker run --rm news_hub:10 touch /data/probe          # exit 0
```

The code belongs to root and is read-only for `app`; writing is possible only in `/data`. That is why the default `DATABASE_URL` points there: with the database in `/app` the application simply could not create the file.

??? question "Think: what is this protection for, if an attacker who hacked the process is “inside” anyway?"
    "Inside the process" is not the same as "owner of everything". If, through a vulnerability in a library, someone makes the process run their code, then as root they could quietly rewrite `api.py` (for example, add forwarding of tokens to themselves), and this change would live until a restart. As `app` they cannot do it: the code is read-only. The protection does not make a hack impossible, but it makes it **smaller**.

!!! warning "File permissions come from the build context"
    `COPY` carries file permissions as they are in the folder. If you build an image from a Windows disk in WSL (`/mnt/c/…`), all files there have permissions `777`, and the image gets this (in the output below, the last comment says that `app` can rewrite the code):

    ```text
    $ docker run --rm news_hub:10 ls -l /app/news_hub/api.py
    -rwxrwxrwx 1 root root … /app/news_hub/api.py
    $ docker run --rm news_hub:10 touch /app/news_hub/api.py   # exit 0 — app може переписати код
    ```

    The owner is root, but anyone can write. The test `test_runs_as_non_root_and_cannot_change_code` catches this: run from `/mnt/c/…`, `pytest -m docker` gave `1 failed, 5 passed`, and from a copy of the project in the Linux file system, `6 passed`. In WSL, build from a copy in a Linux folder (`git clone` into `~/…`); in CI the image is built from a clean `git checkout`, where the permissions are ordinary (`644`).

## The volume: data outlives the container { #volume }

The database schema is created by a separate container from the same image, on the `news_data` volume:

```text
$ docker run --rm -v news_data:/data news_hub:10 alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
```

The descriptions of the migrations in this log are in Ukrainian; each line applies one revision, from 0001 (the news table) to 0010 (analytics).

??? question "Think: why are migrations a separate container and not the first line in the application's `lifespan`?"
    Because it is a separate action with its own life cycle. If you start two API containers (step 11), both will begin migrating the same database at the same time. If a migration fails, the application does not start, and nobody knows in what state the schema was left. A separate container is one person or one step in Compose that runs **once**, ends with code 0 or 1, and only then the API starts. The image is the same, the command is different.

The migration container finished and was removed (`--rm`), and the tables stayed in the volume. `-v news_data:/data` is a named volume: Docker creates it by itself on first use.

We collect the news (the admin token as in [step 8](../08_security/index.md)), remove the API container and start a new one:

```text
$ curl -X POST localhost:8000/api/scrape -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"source": "snapshot"}'
{"source":"snapshot","mode":"async","total_time":0.0,"pages":[],"news_found":168,"news_valid":168,"news_saved":168,"news_total":168,"rejected":[]}
$ curl localhost:8000/api/news/count
{"count":168}
$ docker rm -f api
$ docker run -d --name api … -v news_data:/data … news_hub:10
$ curl localhost:8000/api/news/count
{"count":168}
```

The volume now holds `news_hub.db` (192 512 bytes) and the SQLite journal `news_hub.db-journal`; both are owned by `app`. The database file belongs to `app` (UID 10001). That is why the UID is fixed: a new version of the image with the same UID will open the same file.

## `localhost` in a container is the container itself { #localhost }

We start the API while Redis runs separately, "on `localhost`", as in [step 4](../04_middleware_redis/index.md):

```text
$ docker run -d --name api -p 8000:8000 -v news_data:/data news_hub:10
$ curl localhost:8000/health
{"status":"ok"} 200
$ curl localhost:8000/health/ready
{"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}} 503
$ docker logs api
… WARNING news_hub: readiness: Redis недоступний: Error 111 connecting to localhost:6379. Connection refused.
… INFO news_hub: … GET /health/ready → 503 8.1 ms
```

The warning in this log says in Ukrainian: "readiness: Redis is unavailable".

??? question "Think: the API started and `/health` answered `200`, although Redis is unavailable. Why did the application not fail at once, as it does with a wrong `ADMIN_PASSWORD_HASH`?"
    Because the Redis client connects **lazily**: in `lifespan` ([step 4](../04_middleware_redis/index.md)) only the client object is created in `app.state`, and the TCP connection opens on the first command. So the start succeeds, and only a request that needs Redis learns that it is missing. With `ADMIN_PASSWORD_HASH` it is the opposite: the startup code checks it (fail fast, step 8). `/health/ready` exists exactly for such "quiet" breakages ([chapter 4](health_shutdown.md#ready)).

A container has its own network: `localhost` is the container itself, and there is no Redis there. Containers see each other by **name** in a shared network:

```bash
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
```

```text
$ curl localhost:8000/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}} 200
```

`-p 8000:8000` opens a container port to your computer: on the left the computer port, on the right the container port. That is why uvicorn listens on `0.0.0.0` and not on `127.0.0.1`: on `127.0.0.1` inside the container nobody from outside could reach it, neither through `-p` nor from another container.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    DF["Dockerfile<br>+ .dockerignore"]
    IMG["image news_hub:10<br>python + dependencies + code"]
    ENVF[".env<br>secrets, not in the image"]
    subgraph HOST ["your computer"]
        C["curl / browser<br>localhost:8000"]
        subgraph NET ["network news"]
            API["container api<br>uvicorn, user app"]
            MIG["migration container<br>alembic upgrade head"]
            RED["container redis"]
        end
        VOL[("volume news_data<br>/data/news_hub.db")]
    end
    DF -- "docker build" --> IMG
    IMG -- "docker run" --> API
    IMG -- "docker run --rm" --> MIG
    ENVF -- "--env-file" --> API
    C -- "-p 8000:8000" --> API
    API -- "redis://redis:6379" --> RED
    API --> VOL
    MIG --> VOL

    class DF,ENVF warning
    class IMG decision
    class API,MIG step
    class RED,VOL,C success
```

| What | Where it lives | When it changes |
|---|---|---|
| Python, libraries, code | image | when a new version is built |
| settings and secrets | environment variables (`-e`, `--env-file`) | at start time; the same image in tests and on a server |
| data | volume | while working; outlives the container and a new version of the image |

## `--env-file` takes the value literally { #env-file }

`python -m news_hub.security` from [step 8](../08_security/index.md) prints lines for `export` in a shell, in single quotes, because a bcrypt hash contains `$`. `docker run --env-file` does not remove quotes:

```text
$ cat .env
ADMIN_PASSWORD_HASH='$2b$12$ef/LlazLBMrY…'
JWT_SECRET='NbqY16cXL0q5cYJOCDRUzTlB9tV0…'
$ docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
$ docker ps -a
NAMES     STATUS
api       Exited (3) 1 second ago
$ docker logs api
RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль; згенеруй: python -m news_hub.security

ERROR:    Application startup failed. Exiting.
```

The `RuntimeError` in the log says in Ukrainian: "`ADMIN_PASSWORD_HASH` must be a bcrypt hash (`$2b$…`), not a password; generate it with `python -m news_hub.security`".

??? question "Think: why do the same quoted lines work with `export` in a terminal?"
    Because the **shell** removes the quotes: `export X='$2b$…'` writes `$2b$…` without quotes into the variable, and the single quotes also stop the shell from substituting `$2b` as a variable. `docker run --env-file` is not a shell: it reads the line `X=…` and takes everything after `=` literally.

The value of the variable is `'$2b$12$…'` together with the quotes, and that is no longer a bcrypt hash. It is good that the application **failed at once** (fail fast, step 8) instead of silently working without the admin part.

That is why in step 10 `security.py` got the `--env-file` option, which prints lines without quotes:

```python title="news_hub/security.py (fragment)"
def env_lines(password: str, quoted: bool = True) -> list[str]:
    """The ADMIN_PASSWORD_HASH and JWT_SECRET lines.

    quoted=True: for `export` in a shell and the Compose `.env`: the hash contains `$`, and single quotes stop its substitution.
    quoted=False: for `docker run --env-file` (step 10): there the value is taken literally, quotes included,
    and a hash in quotes is no longer a hash, so the application does not start.
    """
    q = "'" if quoted else ""
    return [f"ADMIN_PASSWORD_HASH={q}{hash_password(password)}{q}", f"JWT_SECRET={q}{secrets.token_urlsafe(48)}{q}"]
```

You can also generate them in the image itself, since Python with the libraries is already there (the prompt `Пароль адміністратора:` means "Administrator password:"):

```text
$ docker run --rm -it news_hub:10 python -m news_hub.security --env-file
Пароль адміністратора:
ADMIN_PASSWORD_HASH=$2b$12$.pEbfXfaQEytBeJz0Jvgzum…
JWT_SECRET=2nzDsOgDUB7bRD16J8vcGHaQwWnMb7lBn-dN0IS…
```

With these lines in `.env`:

```text
$ docker ps
NAMES     STATUS
api       Up 3 seconds (health: starting)
$ curl localhost:8000/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}} 200
```

The test `test_env_lines_give_a_working_hash` checks both variants: with quotes `load_admin_settings` fails with `bcrypt`, without quotes it gives working settings. Compose in [step 11](../11_compose_deploy/index.md) reads `.env` differently: there the quotes are removed.

## What goes where { #how-to-choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0["a new value<br>or file"]
    Q1{"secret?<br>key, password, token"}
    Q2{"the same for all<br>runs of this version?"}
    Q3{"changes while the<br>application works?"}
    A1["environment variable<br>at start: --env-file / secrets"]
    A2["into the image: ENV / COPY<br>in the Dockerfile"]
    A3["volume: -v name:/data"]
    A4["environment variable<br>at start: -e"]
    X["never: ENV in Dockerfile,<br>COPY .env"]

    Q0 --> Q1
    Q1 -- "yes" --> A1
    A1 -.-> X
    Q1 -- "no" --> Q3
    Q3 -- "yes" --> A3
    Q3 -- "no" --> Q2
    Q2 -- "yes" --> A2
    Q2 -- "no" --> A4

    class Q0 step
    class Q1,Q2,Q3 decision
    class A1,A2,A3,A4 success
    class X error
```

Examples from News Hub: `GEMINI_API_KEY`, `BOT_TOKEN`, `JWT_SECRET` → at start time (secret); `data/rbc_news_snapshot.json`, `migrations/` → into the image; `news_hub.db` → volume; `REDIS_URL`, `WEB_CONCURRENCY`, `SCRAPE_INTERVAL_MINUTES` → `-e` (different on a laptop and on a server). `DATABASE_URL` in the image is only a default value; `-e DATABASE_URL=postgresql+asyncpg://…` overrides it.

## The rule { #rule }

!!! tip "Rule"
    The container runs as a user without root with a fixed UID; the code belongs to root, and only the data volume is writable. Settings and secrets come as environment variables at start time, never in the image. Other containers are reached by name in a shared network, because `localhost` in a container is the container itself; the server listens on `0.0.0.0`.

## Summary { #summary }

1. **Not root, a fixed UID.** `useradd --uid 10001`, `USER app`; the code belongs to root, `app` only reads it.
2. **Data lives on a volume.** `/data` belongs to `app`; the default `DATABASE_URL` points there; the container can be removed, the volume stays.
3. **Migrations are a separate container** from the same image, before the API starts.
4. **`localhost` in a container is the container itself.** Reach neighbors by name in a shared network; the server listens on `0.0.0.0`; `-p` is for your computer.
5. **Secrets come at start time.** `--env-file` takes the value literally: no quotes (`python -m news_hub.security --env-file`).
6. **File permissions come from the context.** Build from a Linux file system, not from `/mnt/c`.

## Reference { #reference }

| Command | What it does |
|---|---|
| `docker run --rm <образ> id` | which user the image runs as |
| `-v news_data:/data` | the named volume `news_data` in the `/data` folder of the container |
| `docker network create news`, `--network news` | a shared network: containers see each other by name |
| `-p 8000:8000` | computer port → container port |
| `-e KEY=value`, `--env-file .env` | environment variables at start time |
| `docker volume rm news_data` | remove the volume together with the data |

In these commands `<образ>` means `<image>`.

## Check yourself { #check }

1. You rebuilt the image and accidentally changed the user UID to 10002. What happens to the existing database in the volume?
2. Why is `DATABASE_URL` in the image not a secret, while `JWT_SECRET` is?
3. The API is in a container, PostgreSQL is on your computer (not in Docker). Which database address do you pass in `DATABASE_URL`?

??? success "Answers"

    1. The file `news_hub.db` belongs to UID 10001, and the process is 10002: the permissions `rw-r--r--` give it only reading, and the first write fails with an SQLite error. That is why the UID is fixed.
    2. `sqlite+aiosqlite:////data/news_hub.db` is a path inside the container, the same for everyone and without a password. `JWT_SECRET` gives the right to sign admin tokens: whoever has seen it is an admin.
    3. Not `localhost` (that is the container itself) but `host.docker.internal`, the name of your computer from inside a container (on Linux, with `--add-host host.docker.internal:host-gateway`), as in the [worked example](checkpoint.md#worked-example).

**Next:** [Docker Healthcheck without curl and Graceful Shutdown](health_shutdown.md): how Docker learns that the application is alive, and how to stop it without losses.

**Official documentation:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/): `USER`, `CMD`, `HEALTHCHECK`; [Settings and Environment Variables](https://fastapi.tiangolo.com/advanced/settings/): settings through Pydantic.
