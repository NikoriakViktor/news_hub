---
title: "docker compose depends_on: Wait for DB and Migrations"
description: "Why depends_on does not wait for a ready database: condition service_healthy, healthcheck, a separate Alembic migration service that runs once."
---

# docker compose depends_on: Wait for DB and Migrations

**In short.** A plain `depends_on` waits only for the container to start, not for the database to be ready. Give the database a `healthcheck` and write `condition: service_healthy` in `depends_on`. Move migrations into a separate service that runs once, and let the API wait for it with `service_completed_successfully`.

> Step 11 · section 1 of 6. Code: [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml).
> Theory: [Part X. Docker and CI/CD](../../10_docker_and_ci/README.md). An example to run: [`examples/compose_deploy/startup_race.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/startup_race.py).

!!! tip "Interactive diagram"
    [A request in production: nginx → api → PostgreSQL / Redis, healthcheck and startup order](../../interactive/compose_request_flow.html){ target=_blank }

> **What you will take away from this section.** You will describe the whole News Hub system in one file and start it with one command. You will see during a real startup how "the container is started" differs from "the service is ready". And you will understand why database migrations are a separate one-off service, not the first line of the API command.

## The task { #task }

After step 10 you have the `news_hub` image. To get it working, you create a network by hand, start Redis, run the migrations in a separate container, pass the variables and keep an eye on the order. These are four commands, and each one is waiting for you to make a mistake.

Now all of this has to be described in **one file** and started with **one command**. At the same time:

- the API must not accept requests while there are no tables (the migrations have not run yet);
- nginx must not return `502` while the API is starting;
- the start command must **wait** until the whole system is ready, and fail with a reason if something did not come up.

??? question "Think: you write “first the database, then the API” in the file. Docker started the database container, and a second later the API. Can the API crash with “cannot connect to the database”?"
    It can. Docker starts a **process** in a container. But after the process starts, PostgreSQL spends a few more seconds getting ready: it creates files, recovers the journal, reads the configuration. Only then does it begin to accept connections. "The process is started" and "the service is ready" are different moments in time.

    So "first the database" is not enough. You need "first a **ready** database". Below you will see both variants during a startup.

## Idea: a restaurant opens in the morning { #idea }

Imagine a restaurant before opening. The cook has arrived at work, but that does not mean the oven is hot yet. The host does not let guests into the room until the kitchen says "ready". And the cleaner prepares the room once before opening and goes home. The cleaner does not walk between the tables all day.

Compose has the same roles:

- **the order of arrival** is `depends_on`: who waits for whom;
- **"ready"** is a `healthcheck`: a command that checks that the service can really work, not just that the process is alive;
- **"wait until they say 'ready'"** is `condition: service_healthy`;
- **the cleaner** is the `migrate` service: it runs `alembic upgrade head` once before opening and exits. Its condition is `service_completed_successfully`;
- **the host at the door** is nginx: it lets guests (requests) in only when a ready API is already standing behind it.

## First, plain Python { #plain-python }

First let's test the idea itself without Docker. The script [`startup_race.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/startup_race.py) starts a "database" in a thread: the process starts at once, but it accepts connections only after 2 seconds. The "API" connects twice: immediately (this is how `depends_on` without a condition behaves) and after a readiness check (this is how `condition: service_healthy` behaves).

```python title="examples/compose_deploy/startup_race.py (main part)"
def database(delay: float) -> None:
    print(f"{t()}  база: процес запущено, готуюсь…")
    time.sleep(delay)                                     # initialisation: files, journal, config
    server = socket.create_server(("127.0.0.1", PORT))
    print(f"{t()}  база: приймаю з'єднання")
    ...

def healthy(retries: int = 10, interval: float = 0.5) -> bool:
    """Like a healthcheck: try to connect every interval seconds, at most retries times."""
    for attempt in range(1, retries + 1):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
            ...
            return True
        except ConnectionRefusedError:
            ...
            time.sleep(interval)
    return False
```

```text
$ python examples/compose_deploy/startup_race.py
t= 0.0 с  база: процес запущено, готуюсь…
--- 1. service_started: API стартує, щойно процес бази існує
t= 0.1 с  api: ConnectionRefusedError: [Errno 111] Connection refused
--- 2. service_healthy: спершу дочекатися перевірки готовності
t= 0.1 с  healthcheck: спроба 1 — ще ні
t= 0.6 с  healthcheck: спроба 2 — ще ні
t= 1.1 с  healthcheck: спроба 3 — ще ні
t= 1.6 с  healthcheck: спроба 4 — ще ні
t= 2.0 с  база: приймаю з'єднання
t= 2.1 с  healthcheck: спроба 5 — healthy
t= 2.1 с  api: база відповіла 'ok'
```

In the output, `база: процес запущено, готуюсь…` means "database: process started, getting ready…", and `база: приймаю з'єднання` means "database: accepting connections".

??? question "Think: the second version works. What hurts in it when there are not two services but five (database, Redis, migrations, API, nginx)?"
    You would have to write a waiting loop for every "who waits for whom" pair, each with its own check: a connection for the database, `PING` for Redis, an HTTP request for the API. You have to keep the order in your head: migrations after the database, the API after the migrations and Redis, nginx after the API. On top of that, every service has to be restarted if it crashes, and you need to see which one is in which state right now.

    This is exactly the job of Docker Compose. You describe **what** depends on what and **how** to check readiness, and Compose takes over the waiting, the order and the restarts.

## Compose in a minute { #compose-basics }

**Docker Compose** reads `docker-compose.yml` and creates everything described there: containers, networks, volumes. Here are the keys that appear in News Hub:

```yaml
services:
  api:                                  # service name = name in the network (redis://redis:6379)
    build: .                            # or image: nginx:1.27-alpine
    env_file: .env                      # variables for the process in the container
    environment:
      REDIS_URL: redis://redis:6379/0
    depends_on:
      redis:
        condition: service_healthy      # wait for "healthy", not just "started"
    healthcheck: {test: [...], interval: 10s}
    volumes: [pgdata:/var/lib/postgresql/data]
    ports: ["80:80"]                    # expose to the outside (only what is needed)
    profiles: [polling]                 # start only with --profile polling
volumes:
  pgdata:
```

Let's read it in order. Each key under `services` is a **service**: one or several identical containers. The service name also becomes a name in the Compose network: the API reaches Redis at `redis://redis:6379`, not by IP. `build: .` says "build an image from the `Dockerfile` in this folder", and `image:` says "take a ready one". `env_file` and `environment` are the environment variables of the process in the container. `volumes` is data that outlives the container. `ports` is what to expose to the outside. `profiles` marks services that start only on request.

The commands are the same story: there are not many, and each one answers one question.

- **"Start everything and tell me whether it worked"**: `docker compose up -d --build --wait`. `--build` builds the images, `-d` runs in the background, `--wait` waits until all services are healthy, and if one is not, it returns an error code with the reason.
- **"What is running now?"**: `docker compose ps`; with `-a` also those that have already exited.
- **"What is it saying?"**: `docker compose logs -f api`: the log of one service.
- **"Let me look inside"**: `docker compose exec api sh`: a command in a running container.
- **"Stop"**: `docker compose down`. With `-v` it also deletes the volumes, **that is, the data**.
- **"What exactly did you read?"**: `docker compose config`: the file after all variables are substituted. This is the first thing to check for any error.

## The problem: "started" does not mean "ready" yet { #problem }

The shortest way to write a dependency is a list: `depends_on: [api]`. It means only "create the `api` container earlier". To see the difference live, nginx was started with such a dependency (an override `depends_on: !override [api]` on top of the step file), and `/health/ready` was requested through nginx every 2 seconds:

```text
$ docker compose -f docker-compose.yml -f started.override.yml config --format json   # що вийшло з depends_on: [api]
{'api': {'condition': 'service_started', 'required': True}}

$ docker compose -f docker-compose.yml -f started.override.yml up -d      # і одразу опитування localhost/health/ready
      5 t=2s: 000                        ← t = 2…10 с: nginx ще не створено (чекає, поки api хоча б запуститься)
      3 t=14s: 502                       ← t = 14, 16, 18 с: nginx уже працює, uvicorn ще ні
     12 t=20s: 200
```

(The left column shows how many polls in a row returned the same code; `000` means the connection was refused and there is no response at all.)

??? question "Think: where did the three `502`s come from if nginx was waiting for `api`?"
    nginx waited until the `api` container **started**: a list in `depends_on` means `condition: service_started`. The uvicorn process in the container already exists, but it is still importing modules and running `lifespan`. nginx accepts a connection from the client and forwards the request to `api:8000`, where nobody is listening yet. nginx answers `502 Bad Gateway`: "the one I pass the request to did not answer".

    The user sees a server error exactly in the seconds when you have "just updated the site".

The same happens with the database: the `postgres` container is "started" within a second, but it begins to accept connections a few seconds later, and an API without a condition crashes with `ConnectionRefusedError`, just like in the [plain Python](#plain-python) version.

The basis of the step file is the `docker-compose.yml` of a backend starter template (the services `bot`, `nginx`, `postgres`, `redis`, `migrate`). It had exactly these three problems.

**The first: `depends_on: [bot]` on nginx.** This is the same `service_started` as above: `502` while the API is starting.

**The second: a healthcheck through `curl`.** A check like `curl -f http://localhost:8000/health` seems the most obvious one. But an image based on `python:3.12-slim` has no `curl`:

```text
$ docker run --rm --entrypoint sh news_hub:11 -c 'command -v curl; echo "curl: код $?"; command -v python'
curl: код 127
/usr/local/bin/python
```

Code `127` means "command not found". A healthcheck that cannot run never succeeds: the service stays "unhealthy" forever, and everything that waits for it with `service_healthy` never starts. Python is always there in the image, so we check with it.

**The third: `POSTGRES_PASSWORD: password` right in the file.** The database password is in git, available to everyone who clones the repository. More about this in [section 3](env_secrets.md).

## The change: conditions in `depends_on` and `migrate` { #change }

Here is the step file, shortened to what concerns the startup order:

```yaml title="docker-compose.yml (shortened)"
name: news_hub

x-app: &app                                  # shared by migrate, api, bot: a YAML anchor
  build: .
  image: news_hub:11
  env_file: .env
  environment: &app-env
    # Service addresses use names in the Compose network, not localhost (step 10)
    DATABASE_URL: postgresql+asyncpg://${POSTGRES_USER:-news}:${POSTGRES_PASSWORD:?задай POSTGRES_PASSWORD у .env}@postgres:5432/${POSTGRES_DB:-news_hub}
    REDIS_URL: redis://redis:6379/0
  networks: [backend]

services:
  postgres:
    image: postgres:16-alpine
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 5s
      timeout: 5s
      retries: 10

  redis:
    image: redis:7-alpine
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]

  migrate:
    <<: *app
    command: ["alembic", "upgrade", "head"]
    healthcheck:
      disable: true                # the image HEALTHCHECK asks :8000/health, and migrations run no server
    depends_on:
      postgres:
        condition: service_healthy
    restart: "no"

  api:
    <<: *app
    depends_on:
      migrate:
        condition: service_completed_successfully
      redis:
        condition: service_healthy
    healthcheck:
      # readiness (database and Redis), not just "the process is alive": nginx starts when the API can really answer
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"]
      interval: 10s
      timeout: 5s
      retries: 5
      start_period: 60s
      start_interval: 2s

  nginx:
    image: nginx:1.27-alpine
    depends_on:
      api:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1/nginx-health"]   # nginx:alpine has curl

  bot:
    <<: *app
    profiles: [polling]
    depends_on:
      api:
        condition: service_healthy # without the API the bot has nothing to show (and the api has already waited for the migrations)
      redis:
        condition: service_healthy
```

Let's go through it from simple to complex.

### Who waits for whom { #conditions }

`depends_on` is now not a list but a dictionary with a **condition** for each dependency. There are two conditions.

`condition: service_healthy` means "wait until the service healthcheck reports success". This is how `migrate` waits for `postgres`, `api` waits for `redis`, and `nginx` and `bot` wait for `api`.

`condition: service_completed_successfully` means "wait until the container **exits with code 0**". This is the condition for one-off tasks. This is how `api` waits for `migrate`: the migrations must not just start, they must finish successfully.

Together this makes a chain: `postgres` healthy → `migrate` has done its work → `api` healthy → `nginx`. Redis starts in parallel with the database, and `api` waits for it too.

### How to check readiness { #healthchecks }

Every service has a check that **can actually run** in its image.

- `postgres`: `pg_isready`, a utility from the PostgreSQL image itself; it asks the server "are you accepting connections?".
- `redis`: `redis-cli ping`; the answer `PONG` means "ready".
- `api`: `python -c "urllib.request.urlopen(…)"`; the slim image has only Python, so we write the check in it.
- `nginx`: `curl`; the `nginx:alpine` image has it (`docker run --rm nginx:1.27-alpine sh -c 'command -v curl'` → `/usr/bin/curl`).

Why does `api` ask `/health/ready` and not `/health`? The image from step 10 has its own `HEALTHCHECK` on `/health`: "the process is alive". For `docker run` this is enough. But in Compose nginx depends on `api`, and it needs **readiness**: the database and Redis respond. `/health/ready` checks exactly that.

The parameters of the `api` healthcheck make sense too. `start_period: 60s`: failed checks do not count during the first 60 seconds, so the API has time to start. `start_interval: 2s`: during this period, check every 2 seconds instead of every 10. So the API becomes healthy within seconds after it is really ready, without waiting for the next ten-second check.

??? question "Think: the step 10 image has a `HEALTHCHECK` that asks `:8000/health`. The `migrate` and `bot` services run the same image. What happens if you do not write `healthcheck: disable: true` for them?"
    They inherit the `HEALTHCHECK` of the image. But `migrate` (`alembic upgrade head`) and `bot` (Telegram polling) do not listen on port 8000. The check will never pass, and Compose will treat them as "unhealthy". For `bot` this means that `docker compose up --wait` fails with an error even though the bot works. `disable: true` says: "this role has no health check".

### One description, several roles: `x-app` { #anchors }

`migrate`, `api`, `bot` and `twin` run **the same** image `news_hub:11`, only with a different command. To avoid repeating `build`, `image`, `env_file`, the variables and the network four times, the shared part is described once:

- `x-app: &app` is a YAML **anchor** named `app`. Compose skips keys that start with `x-`: it is a place for templates like this.
- `<<: *app` means "insert everything from the anchor `app` here". Then the service adds its own: `command`, `depends_on`, `healthcheck`.
- `environment: &app-env` is a separate anchor for the variables. `api` writes `<<: *app-env` and adds its own (`FORWARDED_ALLOW_IPS`, [section 2](nginx_real_ip.md)) without repeating `DATABASE_URL`.

### Two dollars: `$${POSTGRES_USER}` { #double-dollar }

Compose substitutes `${…}` itself, before anything starts, from its own variables (from `.env` and from the environment). And `$$` means "leave one `$` as it is". In the `postgres` healthcheck Compose does not touch `$${POSTGRES_USER}`: the shell **inside** the `postgres` container expands it, where `POSTGRES_USER` is set.

??? question "Think: what if the healthcheck said `${POSTGRES_USER}` with a single `$`?"
    Compose would substitute the value itself, while reading the file. If the variable is in `.env`, the result is the same. But if it is not there (for `postgres` the default `news` is set only in the `environment` block), Compose substitutes an empty string with a warning, and the check becomes `pg_isready -U  -d `. Two dollars say: "this is not for you, Compose, this is for the shell in the container".

`${POSTGRES_PASSWORD:?…}` is a required variable: without it `docker compose` refuses to work and explains why. Details are in [section 3](env_secrets.md).

### Release is separate from running { #release }

You could run the migrations as the first line of the `api` command: `alembic upgrade head && uvicorn …`. People often do that (`entrypoint.sh`). But migrations are a step of **releasing** a new version. It has to run **once**, before the new version starts working.

Imagine that `api` runs in several copies ([section 5](deploy.md#replicas)). Every copy starts the same `CREATE TABLE` at the same time, and the second one crashes on a duplicate table. That is why:

- `migrate` is a separate service with the same image: `alembic upgrade head`, `restart: "no"`, it exits;
- `api` waits for `service_completed_successfully`: if the migrations fail, the API does not start at all instead of working with the old schema;
- `api` is the "work": any number of copies, and none of them changes the schema.

??? question "Think: in step 10 the migrations were run by a separate `docker run --rm … alembic upgrade head`. Why is the `migrate` service better than this command?"
    You must not forget the command, and you must run it **at the right moment**: after the database but before the API. The `migrate` service is part of the system description: Compose itself runs it after the database has become healthy, and itself holds `api` back until the migrations have exited with code 0. The order is written in a file, not in the memory of the person who updates the server.

The same split in a Django project (`migrate` and `collectstatic` as a separate `release` service, and `web` in several copies) is covered in the [Django book](https://nikoriak.dev/notes_chat_app/en/).

## The result: the startup timeline { #result }

A run with the step file (project name, port and subnet as in the [note on the step page](index.md#run)):

```text
$ time docker compose up -d --wait
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  Exited
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy

real    0m34.967s

$ docker compose ps
SERVICE    STATUS                    PORTS
api        Up 23 seconds (healthy)   8000/tcp
nginx      Up 13 seconds (healthy)   0.0.0.0:8091->80/tcp, [::]:8091->80/tcp
postgres   Up 33 seconds (healthy)   5432/tcp
redis      Up 33 seconds (healthy)   6379/tcp

$ docker compose ps -a | grep migrate
migrate Exited (0) 24 seconds ago

$ curl localhost:8091/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}}
```

`8000/tcp`, `5432/tcp`, `6379/tcp` without an arrow mean that the port exists only inside the Compose network; only `nginx` is exposed to the outside. `migrate` is not in the plain `ps`: it exited with code 0, and that is the correct state.

??? question "Think: why has `api` been running for 23 seconds and `postgres` for 33? Weren't they started with one command?"
    With one command, but not at the same time. `api` waited until `postgres` became healthy and then until `migrate` finished. Those ten seconds of difference are the waiting on the `depends_on` conditions. And `nginx` is another 10 seconds younger: it waited until `api` became healthy.

What started when (from `docker inspect`: `State.StartedAt`, `State.FinishedAt`, the healthcheck log), counted from the start of `postgres`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1 ["t = 0 s: services without dependencies"]
        direction LR
        P1["postgres: starting"] --> R1["redis: starting"]
    end
    subgraph T2 ["t ≈ 5.8 s: pg_isready and redis-cli ping"]
        direction LR
        P2["postgres: healthy"] --> M2["migrate starts"]
    end
    subgraph T3 ["t ≈ 9.9 s: alembic upgrade head"]
        direction LR
        M3["migrate: exit 0<br>0001 → 0010"] --> A3["api starts<br>t ≈ 10.2 s"]
    end
    subgraph T4 ["t ≈ 19.6 s: /health/ready → 200"]
        direction LR
        A4["api: healthy"] --> N4["nginx starts<br>t ≈ 20.1 s"]
    end
    subgraph T5 ["within 35 s of the command: curl /nginx-health"]
        direction LR
        N5["nginx: healthy"] --> W5["up --wait<br>returns 0"]
    end
    T1 --> T2 --> T3 --> T4 --> T5

    class P1,R1,M2,A3,N4 step
    class P2,M3,A4,N5,W5 success
```

The `api` healthcheck log shows how `start_interval: 2s` works: three checks about 2 s apart returned code 1 (not ready yet), the fourth returned 0. nginx checks itself once every 10 s and has no `start_interval`, so the longest stretch is between "nginx starts" and "healthy". The whole command takes 35 s.

The `migrate` log shows ten versions of the schema from steps 3, 7, 8 and 9:

```text
$ docker compose logs --no-log-prefix migrate | grep "Running upgrade"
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

The same polling of `/health/ready` every 2 s as at the top of the page, but with the step file:

```text
      9 t=2s: 000                        ← nginx ще не створено: з'єднання відхилено
     13 t=23s: 200
```

Not a single `502`: nginx appears only when a ready API is already behind it. While nginx is not there, the client gets "connection refused" (`000`), not an error from the server.

## The migrations failed, so the API does not start { #migrate-fails }

??? question "Think: a migration failed (an error in SQL, no such version). Which is better: that the API starts anyway, or that it does not start at all?"
    That it does not start. An API with new code over an old schema means errors on every request that touches the new columns, and possibly damaged data. It is better to start nothing and honestly say why than to start a system that quietly works wrong.

A check: the `migrate` command was replaced with `alembic upgrade 9999` (an override `command: ["alembic", "upgrade", "9999"]`), and there is no such version.

```text
$ docker compose -f docker-compose.yml -f badmigrate.override.yml up -d --wait
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  service "migrate" didn't complete successfully: exit 255
service "migrate" didn't complete successfully: exit 255
$ echo $?
1

$ docker compose ps -a --format '{{.Service}} {{.Status}}'
api Created                              ← створено, але не запущено
migrate Exited (255) Less than a second ago
nginx Created
postgres Up 9 seconds (healthy)
redis Up 9 seconds (healthy)

$ docker compose logs --no-log-prefix migrate | tail -2
ERROR [alembic.util.messaging] Can't locate revision identified by '9999'
FAILED: Can't locate revision identified by '9999'
```

This is exactly how it should be: `up --wait` returns `1` and names the service, `api` and `nginx` are only created, and the reason is in the `migrate` log.

## The rule { #rule }

!!! tip "Rule"
    `depends_on` only with a `condition`: `service_healthy` for servers, `service_completed_successfully` for one-off tasks. Write the healthcheck with a tool that exists in the image, and use it to check **readiness**, not that the process is alive. Migrations are a separate one-off service, not the first line of the server command.

**Documentation:** [Compose file reference](https://docs.docker.com/reference/compose-file/), [services: `depends_on`, `healthcheck`, `profiles`](https://docs.docker.com/reference/compose-file/services/), [startup order](https://docs.docker.com/compose/how-tos/startup-order/).

## Summary { #summary }

- "The container is started" and "the service is ready" are different moments. Between them are seconds when clients get `502` or `ConnectionRefusedError`.
- `depends_on` with a list waits only for the start (`service_started`). Readiness comes from `condition: service_healthy` together with a healthcheck, and the successful end of a one-off task from `service_completed_successfully`.
- A healthcheck must be runnable in the image (a slim image has no `curl`) and must check what the dependent service needs: for nginx, the readiness of the API (`/health/ready`).
- Migrations are the `migrate` service: once, before the API, with an exit code that stops the startup if something is wrong.
- `docker compose up -d --wait` returns either 0 (everything is healthy) or an error code with the name of the service.

## Check yourself { #self-check }

1. How does `depends_on: [api]` differ from `depends_on: {api: {condition: service_healthy}}`?
2. Why is the `api` healthcheck written in Python and not with `curl`?
3. What is `$$` for in `pg_isready -U $${POSTGRES_USER}`?
4. What does `docker compose ps -a` show if a migration failed?

??? success "Answers"
    1. The first form waits only until the `api` container is **created and started** (`service_started`). By then nginx already accepts requests and returns `502`: three polls in a row in the check. The second form waits until the `api` healthcheck reports success.
    2. An image based on `python:3.12-slim` has no `curl` (`command -v curl` gives code 127). A healthcheck that cannot run never passes, and everything that waits for `service_healthy` does not start. Python is always in the image.
    3. `$$` means "leave `$` as it is". Compose does not substitute the variable itself; the shell inside the `postgres` container expands it, where `POSTGRES_USER` is set.
    4. `migrate` is `Exited (255)`, `api` and `nginx` are `Created` (created but not started), `postgres` and `redis` are healthy. The `up --wait` command itself returns code 1 with the message `service "migrate" didn't complete successfully`.

## Reference { #reference }

| Entry | What it means |
|---|---|
| `x-app: &app` and `<<: *app` | a YAML anchor: the shared part of the services of one image is described once |
| `environment: &app-env` and `<<: *app-env` | shared variables; a service adds its own without repeating the rest |
| `condition: service_healthy` | wait until the service healthcheck reports success |
| `condition: service_completed_successfully` | wait until the container exits with code 0 |
| `healthcheck: disable: true` | turn off the HEALTHCHECK inherited from the image |
| `start_period: 60s`, `start_interval: 2s` | failures do not count during the first 60 s; a check every 2 s |
| `$${VAR}` | the variable is expanded by the shell in the container, not by Compose |
| `${VAR:?текст}` | a required variable: without it, an error with this text |

| Command | What it does |
|---|---|
| `docker compose up -d --build --wait` | build, run in the background, wait for healthy (or fail with a reason) |
| `docker compose ps`, `ps -a` | the state of the services; with `-a` also the exited ones |
| `docker compose logs -f api` | the log of one service |
| `docker compose exec api sh` | a command in a running container |
| `docker compose down` / `down -v` | stop and remove the containers / and the volumes (data!) |
| `docker compose config` | the file after variable substitution |

**Next:** [nginx X-Forwarded-For and uvicorn: Get the Real Client IP](nginx_real_ip.md): what changes for the API when a proxy stands in front of it.
