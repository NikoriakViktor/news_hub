---
title: "Docker Exercises for Python: Build and Fix an Image"
description: "Docker practice on a Python project: checking the image, a checklist, common errors, a bot from the same image, a move to Python 3.13 and a bug hunt."
---

# Docker Exercises for Python: Build and Fix an Image

**In short.** To practise Docker, build the image and check that it has no `.env` or tests and that the process does not run as root. Then start a Telegram bot from the same image, move to a newer Python version and find the mistake in someone else's `Dockerfile`.

## Check that the step works { #check }

From the folder `steps/10_docker`:

```text
$ pip install -r requirements-dev.txt
$ pytest -q -p no:cacheprovider
........................................................................ [ 11%]
…
..............................                                           [100%]
606 passed, 8 deselected in 42.19s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Compared with step 9 (600 tests) 6 were added: three for `/health/ready` (`tests/integration/test_health.py`), two for `env_lines`, with and without quotes, and `test_redis_down_readiness_still_reports_it`: Redis is unavailable, the feed is `200` from the database, and `/health/ready` honestly says `503`. `8 deselected` means 2 `llm` tests and 6 `docker` tests: `pytest.ini` switches them off by default (`addopts = -m "not llm and not docker"`).

The image is code too, and it is checked with tests:

```text
$ pytest -m docker -q -p no:cacheprovider
......                                                                   [100%]
6 passed, 608 deselected in 29.93s
```

This run is from a copy of the project in the Linux file system (see the warning below).

`tests/docker/test_image.py` builds the image from a copy of the project into which we deliberately put what has no right to get into the image: a `.env` with a "secret", a `.venv`, a database file, a `__pycache__` in `news_hub/`. Then come real `docker run` and `docker stop`. Without Docker the tests are skipped (`skipif`, with the Ukrainian reason `немає Docker`, "no Docker").

| Test | What it checks |
|---|---|
| `test_local_files_are_not_in_the_image` | `.env`, `.venv`, `tests`, `news_hub.db`, `requirements-dev.txt` are not in `/app`; there is no `__pycache__` and no `*.pyc`, neither in the root nor in subfolders; the "secret" is not in `docker history --no-trunc` |
| `test_dev_dependencies_are_not_installed` | `import pytest` / `mypy` / `fakeredis` fails in the image |
| `test_runs_as_non_root_and_cannot_change_code` | UID 10001; `touch /app/news_hub/api.py` fails, `touch /data/probe` succeeds |
| `test_healthcheck_reports_healthy` | the container status becomes `healthy` (with `--health-interval=1s`) |
| `test_docker_stop_is_graceful` | `docker stop -t 10` takes less than 8 s, code 0, `Application shutdown complete` in the log |
| `test_migrations_run_on_a_volume` | `alembic upgrade head` in a container on a volume → `alembic current` shows `(head)` |

Each breakage of the `Dockerfile` (shell form of `CMD`, no `USER app`, no `.env` in `.dockerignore`, `HEALTHCHECK` on another port) turns at least one test red.

!!! warning "Building from a Windows disk in WSL"
    Run from `/mnt/c/…`, the image tests gave `1 failed, 5 passed in 95.50s`: `test_runs_as_non_root_and_cannot_change_code` failed, because files on this disk have permissions `777`, and `COPY` carries them into the image ([details](user_data_env.md#user)). From a `git clone` into a Linux file system: `6 passed`.

## Checklist { #checklist }

- [ ] `docker build -t news_hub:10 .` builds; `docker images news_hub:10` shows hundreds of MB, not gigabytes.
- [ ] `docker run --rm news_hub:10 ls -A /app` shows only `alembic.ini`, `data`, `migrations`, `news_hub`, `pyproject.toml`, `requirements.txt`.
- [ ] After a change in one `.py` the rebuild takes seconds, all steps before `COPY . .` are `CACHED`.
- [ ] `docker run --rm news_hub:10 whoami` → `app`; `touch /app/news_hub/api.py` → `Permission denied`.
- [ ] News collected in one container are visible in a new container with the same volume.
- [ ] Without the `news` network `/health/ready` → `503` with `"redis":"ConnectionError"`, while `/health` → `200`.
- [ ] `docker ps` shows `(healthy)`.
- [ ] `docker stop -t 10 api` takes 1–2 s, `ExitCode` 0, the log has `Application shutdown complete`.
- [ ] `pytest -m docker`: `6 passed`.

## Typical mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| `docker run … cat /app/.env` shows keys | `.env` is not in `.dockerignore` | add `.env` and `.env.*`; rebuild; replace the keys that already got into the image |
| a gigabyte image, `COPY . .` is hundreds of MB | `.venv` got into the context | `.venv/` in `.dockerignore` |
| `__pycache__` in the image although it is in `.dockerignore` | the pattern `__pycache__` covers only the context root | `**/__pycache__`, `**/*.py[cod]` |
| every rebuild installs all dependencies | `COPY . .` before `pip install` | first `COPY requirements.txt .` + `pip install`, then `COPY . .` |
| `(sqlite3.OperationalError) unable to open database file` on `alembic upgrade head` | the database is in `/app`, and `app` cannot write there | `DATABASE_URL` on `/data` and `-v news_data:/data` |
| `/health/ready` → `"redis":"ConnectionError"`, the log says `connecting to localhost:6379` | `localhost` in a container is the container itself | `--network news` and `REDIS_URL=redis://redis:6379/0` |
| `curl localhost:8000` from the computer: `Connection refused` | no `-p 8000:8000`, or uvicorn listens on `127.0.0.1` | `-p 8000:8000`; `--host 0.0.0.0` (the step's `CMD` already does it) |
| `Exited (3)`, `RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш …` | quoted values in `--env-file` | `python -m news_hub.security --env-file` gives lines without quotes |
| `docker stop` takes 10 s, `exit 137` | shell form of `CMD`: `/bin/sh` gets `SIGTERM` | exec form: `CMD ["uvicorn", …]` |
| `exit 137` after 1–2 s, although the log has `Finished server process` | a shorter `docker stop` waiting time on the machine | `docker stop -t 10`; check `docker inspect -f '{{.Config.StopTimeout}}'` |
| `test_runs_as_non_root_and_cannot_change_code` is red in WSL | files from `/mnt/c` have permissions `777` | build from a copy in a Linux folder |
| the bot in a container answers `😕 Щось пішло не так` ("Something went wrong"), the log says `connecting to redis:6379. Name or service not known` | the bot container is not in the `news` network | `--network news` |
| the bot in a container cannot reach the API | `API_URL` is not set or points to `localhost` | `-e API_URL=http://api:8000` (the name of the API container) |

## Practice { #practice }

### Worked example: the bot from the same image { #worked-example }

The task: run the Telegram bot in polling mode ([step 9](../09_telegram_bot/polling_webhook.md#polling)) in a container. Without a real Telegram: against the Telegram Bot API twin on your computer, with the training token `123456:TEST-TOKEN`.

Before writing the command, remember whom the bot talks to in step 9:

- **Telegram** (here, the twin), over HTTP, to receive messages and answer;
- **the News Hub API**: the bot is only a client of the API ([step 9](../09_telegram_bot/bot_structure.md#client)): it takes news through `GET /api/events`, not from the database;
- **Redis**: the rate limit and the dialog state (FSM).

Each of the three must be reachable **from the bot container**. Hence the plan:

1. **No new image is needed.** The bot is another process of the same application: we override the command after the image name.
2. **API and Redis are reached by name in the `news` network**: `API_URL=http://api:8000`, `REDIS_URL=redis://redis:6379/0`.
3. **The twin is on the computer.** The name of the computer from inside a container is `host.docker.internal`; the twin must listen on `0.0.0.0`, not only on `127.0.0.1`.
4. **The token signing key** comes from the same `.env` as for the API: the bot signs requests with a token with the `bot` role, and the API checks the signature with the same `JWT_SECRET`.

??? question "Think: why not give the bot `DATABASE_URL` and the `news_data` volume, like the API, and let it read the news straight from the database?"
    Because in step 9 the bot is a **client of the API**; it does not touch the database at all. All the rules (who can see what, the rate limit, the news format) live in the API, and the bot gets them together with the answer. If the bot read the database directly, these rules would have to be duplicated. Besides, two processes writing to one SQLite file get in each other's way. So the bot needs only the API address.

```bash
python -m tests.telegram_twin --host 0.0.0.0 --port 18081     # "Telegram" on your computer

docker run -d --name bot --network news \
    --add-host host.docker.internal:host-gateway \
    -e REDIS_URL=redis://redis:6379/0 -e API_URL=http://api:8000 \
    -e BOT_TOKEN=123456:TEST-TOKEN -e TELEGRAM_API_URL=http://host.docker.internal:18081 \
    --env-file .env news_hub:10 python -m news_hub.bot

curl -X POST localhost:18081/_twin/say -d '{"text": "/news 3", "chat_id": 1001}'
curl 'localhost:18081/_twin/sent?chat_id=1001'
```

(Port 18081 only because 8081 was busy on the machine where the measurements were made. The `api` and `redis` containers are started as in [chapter 3](user_data_env.md#localhost).)

```text
$ curl -X POST localhost:18081/_twin/say -d '{"text": "/news 3", "chat_id": 1001}'
{"mode": "polling", "queued": 1}
$ docker logs bot
2026-12-16 11:22:52,854 INFO aiogram.dispatcher: Start polling
2026-12-16 11:22:52,856 INFO aiogram.dispatcher: Run polling for bot @news_hub_bot id=123456 - 'news_hub'
2026-12-16 11:22:56,919 INFO httpx: HTTP Request: GET http://api:8000/api/events?skip=0&limit=4&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:22:56,939 INFO httpx: HTTP Request: GET http://api:8000/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:22:56,950 INFO aiogram.event: Update id=1 is handled. Duration 67 ms by bot id=123456

відповідь бота (з /_twin/sent, початок):
📰 <b>Свіжі новини</b> · 1–3

<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · 4 хв тому</i>
…
```

In this output, `відповідь бота (з /_twin/sent, початок)` means "the bot's answer (from `/_twin/sent`, the beginning)"; the answer itself is in Ukrainian: a "Fresh news" heading and the first story.

The log shows the whole way: the twin gave an update → the bot asked the API **by the name** `api` (`GET http://api:8000/api/events?…`) → it answered in "Telegram". The news are the 168 that the API collected ([chapter 3](user_data_env.md#volume)).

Three details, each from this step:

- `host.docker.internal` is the name of your computer from inside a container (`localhost` would be the container itself). On Linux `--add-host …:host-gateway` adds it, Docker Desktop does it by itself;
- the twin listens on `0.0.0.0`: on `127.0.0.1` only the computer itself sees it. That is why in step 10 the twin got the `--host` option;
- `api` and `redis` are container names in the `news` network; outside it they do not exist.

### Change the example { #modify }

1. Start the bot **without** `--network news`. What will `docker logs bot` show when `/start` arrives, and what will the user get?
2. Start the API with `-e WEB_CONCURRENCY=2`. How many processes will `docker top api` show?

??? success "What the run shows"

    1. The bot starts: it reaches "Telegram" through `host.docker.internal`, not through the `news` network. But on a message the log shows:

        ```text
        socket.gaierror: [Errno -2] Name or service not known

        The above exception was the direct cause of the following exception:

        redis.exceptions.ConnectionError: Error -2 connecting to redis:6379. Name or service not known.
        2026-12-16 11:23:19,647 INFO aiogram.event: Update id=3 is handled. Duration 3523 ms by bot id=123456
        ```

        and the twin received one answer: `😕 Щось пішло не так. Спробуй ще раз трохи пізніше.` ("Something went wrong. Try again a little later."). The name `redis` is known only in the `news` network. The error was caught by the bot's error handler ([step 9](../09_telegram_bot/bot_structure.md#errors)): the user got a human answer instead of silence, and the details are in the log.
    2. Four Python processes: the main uvicorn, `multiprocessing.resource_tracker` and two workers (`spawn_main`). The memory is 561.8 MiB against 271.8 MiB with one process: each worker imports all the libraries ([measurements](health_shutdown.md#workers)).

### Try it yourself: an image on Python 3.13 { #python-313 }

Make the Python version a build parameter:

```dockerfile
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
```

**Acceptance criteria:**

- `docker build --build-arg PYTHON_VERSION=3.13 -t news_hub:10-py313 .` builds;
- `docker run --rm news_hub:10-py313 python --version` → `Python 3.13.…`;
- `pytest -m docker` is green for both images: the `image` fixture in `tests/docker/test_image.py` can take the version from an environment variable and pass `--build-arg`.

In [step 12](../12_ci_cd/index.md) CI runs the tests on two Python versions with a matrix; the image there is built once, on `python:3.12-slim`. This parameter is the way to build the image with a matrix too.

### Find the bug { #find-bug }

The Dockerfile works: the image builds, `curl /health` answers `{"status":"ok"}`. But it has three problems.

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --uid 10001 app
USER app
ENV GEMINI_API_KEY=AIzaSyD-book-demo-key-not-real-0000000
CMD uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
```

The output:

```text
$ echo "# fb" >> news_hub/models.py && time docker build -q -t findbug .
real    0m34.137s

$ docker history findbug --no-trunc --format '{{.CreatedBy}}' | grep GEMINI
ENV GEMINI_API_KEY=AIzaSyD-book-demo-key-not-real-0000000

$ time docker stop -t 10 fb
real    0m10.321s
$ docker inspect -f '{{.State.ExitCode}}' fb
137
```

??? success "Answer"

    1. **`COPY . .` before `pip install`.** A change in any file invalidates the dependency layer: 34 s for every rebuild instead of 1.3 s. First `COPY requirements.txt .` and `pip install`, then `COPY . .` ([Docker Layer Caching: Stop Reinstalling pip Packages](layers_cache.md)).
    2. **The key is in the image.** `ENV` in a Dockerfile is written into the image metadata: `docker history` and `docker inspect` show it to everyone who has the image. Pass the key at start time: `--env-file .env` or `-e`, and in Compose, `env_file` / secrets.
    3. **Shell form of `CMD`.** PID 1 is `/bin/sh`, which does not pass `SIGTERM` to uvicorn: `docker stop` waits 10 s and kills it (`137`), `lifespan` does not run. Exec form: `CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]`.

    Bonus: without `.dockerignore`, `COPY . .` also takes `.env` and `.venv`; without `ENV DATABASE_URL=…/data/…` SQLite will try to write into `/app`, where `app` has no rights.

    `curl /health` shows none of this: all the problems are not about **whether** the application works but about how it is built, what lies in it and how it stops. That is why the image is checked by separate tests (`tests/docker/`).

## Summary { #summary }

| Concept | What to remember |
|---|---|
| image / container | a recipe and snapshot / a running process; one image, many containers and roles (API, migrations, bot) |
| context and `.dockerignore` | only what is needed to run goes into the image; `.env`, `.venv`, tests, databases do not; patterns are counted from the root, `**/` covers any folder |
| `requirements.txt` / `requirements-dev.txt` | runtime dependencies go into the image; pytest, mypy, fakeredis only locally and in CI |
| layers and cache | from rare changes to frequent ones: base image → dependencies → code |
| secrets | only at start time; `ENV` in a Dockerfile and `COPY .env` stay visible in the image forever |
| user | not root, a fixed UID 10001; the code belongs to root, the data to the user |
| data | the `/data` volume; the container can be removed at any time |
| network | `localhost` is the container itself; others by name in a shared network; listen on `0.0.0.0`; `-p` for the computer |
| `--env-file` | values are literal, quotes included; `python -m news_hub.security --env-file` |
| health | `/health`: alive (`HEALTHCHECK`), `/health/ready`: ready (database, Redis), `503` |
| shutdown | exec form of `CMD`: PID 1 is the application, `SIGTERM` → `lifespan` → exit 0; shell form → 10 s and 137 |
| processes | one per container; for more, `WEB_CONCURRENCY` or the number of containers |

## Self-check { #self-check }

1. Why does `RUN rm .env` after `COPY . .` not remove the secret from the image?
2. Only `requirements.txt` changed. Which layers are rebuilt, and which come from the cache?
3. Why a separate `/data` if the container already has its own file system?
4. How does `/health` differ from `/health/ready`, and why does `HEALTHCHECK` ask `/health`?
5. What does exit code 137 mean, and how can you avoid it?
6. Why does uvicorn in a container listen on `0.0.0.0`?
7. Why does a `.env` with lines `ADMIN_PASSWORD_HASH='$2b$…'` work with `export` but not with `docker run --env-file`?

??? success "Answers"

    1. An image is a stack of layers. `COPY` created a layer with `.env`, `RUN rm` created a new layer without the file, but the previous layer stayed in the image and can be extracted with `docker save`.
    2. `FROM`, `ENV`, `WORKDIR` come from the cache; `COPY requirements.txt`, `RUN pip install` and everything after them (`useradd`, `COPY . .`) run again, because the previous layer changed.
    3. The container file system disappears together with the container, and the user `app` cannot write to `/app` either. The volume lives separately: a new image version, a new container, the same data.
    4. `/health`: the process answers; `/health/ready`: the database and Redis are available too. If `HEALTHCHECK` asked about the database, a PostgreSQL failure would make the API "unhealthy" and (in an orchestrator) force it to be restarted, and a restart would not fix the database.
    5. 128 + 9: the process was killed with `SIGKILL` because it did not finish within the given time after `SIGTERM`. Most often it is the shell form of `CMD`: `/bin/sh` gets the signal, not the application. Less often it is too short a `docker stop` waiting time.
    6. `127.0.0.1` inside a container is the container itself; connections from outside (through `-p` or from another container) arrive on another interface.
    7. The shell removes the quotes, and the variable gets the hash. `--env-file` takes the value literally: `'$2b$…'` with quotes is not a bcrypt hash, `load_admin_settings` raises `RuntimeError`, and the application does not start (`Exited (3)`).

## What comes next { #next }

**Growth point.** The image is the same everywhere, but to make it work you typed four commands in the right order: the network, Redis, the migrations, the API. On a server a mistake in the order shows up in front of real people. Who will remember the order instead of you?

[Step 11. Docker Compose and Deployment](../11_compose_deploy/index.md): the network, the volume, the start order (first the database, then migrations, then the API, when `/health/ready` answers) and nginx in one `docker-compose.yml`; PostgreSQL instead of SQLite; deployment to a server.

**Official documentation:** [FastAPI in Containers](https://fastapi.tiangolo.com/deployment/docker/): the image and the start command; [Dockerfile reference](https://docs.docker.com/reference/dockerfile/): `USER`, `CMD`, `HEALTHCHECK`.
