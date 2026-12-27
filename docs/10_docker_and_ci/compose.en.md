---
title: "FastAPI Docker Compose: PostgreSQL, Redis, healthcheck"
description: "What Docker Compose is and how to run FastAPI with a database and Redis: networks, .env variables, depends_on with healthcheck, volumes, profiles."
---

# FastAPI Docker Compose: PostgreSQL, Redis, healthcheck

**In short.** Docker Compose starts several containers from one `compose.yaml` file. Services reach each other by name, for example `redis:6379`. To make the API wait for the database, give the database a `healthcheck` and set `condition: service_healthy` in `depends_on`. A volume keeps the database data.

> **What you will take away from this chapter.** One container is not a system yet. News Hub needs Redis, a database and nginx next to the API. First you will assemble such a system by hand with `docker run` commands and see how many traps there are. Then you will describe it in one `compose.yaml` file and work out how Compose is built: names and networks (why a service name is an address), three different ways to pass variables, the startup order, volumes that survive `down`, profiles and the merging of several files. Code: [`examples/docker_ci/compose/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/docker_ci/compose), versions: Docker 29.1, Docker Compose 2.40.

## Story: half a page of instructions { #story }

Taras tests the News Hub mobile client and wants to start the backend on his own machine, so as not to depend on Dmytro's laptop. The API image exists already ([previous chapter](docker_image.md)). But the API counts visits in Redis, and nginx has to publish it to the outside with HTTPS. Dmytro sends Taras the instructions: "first start Redis, then the API with the `REDIS_URL` variable, then nginx with the config and certificates, and don't forget the network".

Taras starts Redis and the API, and gets `Internal Server Error`.

## First, without Compose: `docker run` by hand { #by-hand }

The real commands. Redis is a container named `redis`, the API is the `part10-slim` image from the example, which is told where to look for Redis:

```text
$ docker run -d --name redis redis:7-alpine
$ docker run -d --name p10api -p 127.0.0.1:18199:8000 -e REDIS_URL=redis://redis:6379/0 part10-slim
$ curl -s 127.0.0.1:18199/visits
Internal Server Error
```

The API log (`docker logs p10api`):

```text
redis.exceptions.ConnectionError: Error -2 connecting to redis:6379. Name or service not known.
```

??? question "Think: the container is called `redis`, and it is running. Why doesn't the API know this name?"
    Both containers ended up in Docker's **default network** (`bridge`). In it, containers see each other only by IP address, and **nobody resolves names**. DNS by container name works only in your **own** networks, the ones you create:

    ```text
    $ docker network create p10net
    $ docker network connect p10net redis
    $ docker run -d --name p10api --network p10net -p 127.0.0.1:18199:8000 -e REDIS_URL=redis://redis:6379/0 part10-slim
    $ curl -s 127.0.0.1:18199/visits
    {"visits":1}
    $ curl -s 127.0.0.1:18199/visits
    {"visits":2}
    ```

    Now it works. And still ahead are nginx with a port, a config and certificates, a volume for the Redis data and the right startup order.

What hurts in the manual way:

1. **Every container is a command with a dozen flags.** Make a mistake in one, and the system "works", but not the way you meant.
2. **You have to remember the network, the volume and the startup order.** They are not in any file, only in your head and in the chat.
3. **All of it has to be repeated** on Taras's laptop, in CI and on the server, and in the same way.
4. **You clean up by hand too**: stop and remove the containers and the network without touching the data volume.

## Idea: a description of the system instead of instructions { #idea }

Compare two ways of explaining how to fit out a kitchen. The first is instructions: "first put in the stove, then connect the gas, then…". The second is a **plan of the kitchen**: where the stove stands, where the pipe goes, what is connected to what. With a plan anyone will fit out the kitchen the same way, and you can check at any moment that everything is in place.

**Docker Compose** is a plan of a system of containers. The `compose.yaml` file describes **what should exist**: which services (containers), from which images, in which networks, with which volumes and variables, and who waits for whom. The `docker compose up` command brings reality into line with the file, and `docker compose down` removes everything it created.

- A **service** is the description of a container (or of several identical copies) in `compose.yaml`: `api`, `redis`, `nginx`.
- A **project** is everything Compose has created from one file; it has a name.
- A **network** is a virtual network in which containers see each other by service names.
- A **volume** is data storage that lives apart from the container and survives its removal.

## Problem { #problem }

The application needs Redis and nginx. Three `docker run` commands with a dozen flags each, a network, a volume, the right startup order, and all of it the same on the laptop, in CI and on the server. Compose describes this system in one file. But it is easy to make a mistake in it that does not show: a `.env` that "does not reach" the container, a database port open to the world, `down -v` that wipes the data, a development file that was quietly picked up on the server.

[Step 11](../tutorials/11_compose_deploy/index.md) covers the News Hub stack: the startup order with `condition`, `migrate`, YAML anchors, `$` in `.env`, nginx, deployment. This page is about how Compose works in general: names and networks, three ways to pass variables, the life of volumes, profiles and the merging of several files.

## Mental model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    F["compose.yaml<br>+ override files"] --> M["merging files"]
    E[".env, shell variables"] --> I["interpolation<br>${...}"]
    M --> I --> C["project model<br>docker compose config"]
    C --> N["networks<br>project_name"]
    C --> V["volumes<br>project_name"]
    C --> S["containers<br>project-service-N"]
    S -.->|"DNS by<br>service name"| N

    class F,E,M,I step
    class C success
    class N,V,S step
```

Compose first **merges** the files, then **substitutes** the variables, and only after that creates resources. `docker compose config` shows the result of the first two steps. It is the first thing to look at when anything behaves in a way you do not understand.

The example of this page is [`examples/docker_ci/compose/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.yaml): `api` (the image from the [page about the image](docker_image.md)), Redis with a volume, nginx with TLS, two networks, a `tools` profile. Docker Compose 2.40. The core of the file:

```yaml title="examples/docker_ci/compose/compose.yaml (shortened)"
name: part10-compose

services:
  api:
    build: ../app
    image: part10-api
    environment:
      REDIS_URL: redis://redis:6379/0               # the service name, not localhost
    depends_on:
      redis:
        condition: service_healthy
    networks: [backend, edge]

  redis:
    image: redis:${REDIS_TAG:-7-alpine}
    volumes:
      - redisdata:/data                             # a named volume: survives down, but not down -v
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
    networks: [backend]

  nginx:
    image: nginx:1.27-alpine
    ports:
      - "127.0.0.1:${HTTPS_PORT:?задай HTTPS_PORT у .env}:443"
    depends_on:
      api:
        condition: service_healthy
    networks:
      edge:
        ipv4_address: 10.231.7.10

volumes:
  redisdata:

networks:
  backend: {}
  edge:
    ipam:
      config:
        - subnet: 10.231.7.0/24
```

The message `задай HTTPS_PORT у .env` means "set HTTPS_PORT in .env". Compare this with the manual commands: everything Dmytro wrote in the chat is now in a file. One command brings up the whole system and waits until it is healthy:

```text
$ docker compose up -d --build --wait
 Container part10-compose-redis-1  Healthy
 Container part10-compose-api-1  Healthy
 Container part10-compose-nginx-1  Healthy
real	0m26.440s

$ docker compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
SERVICE   STATUS                    PORTS
api       Up 22 seconds (healthy)   127.0.0.1:18111->8000/tcp
nginx     Up 16 seconds (healthy)   127.0.0.1:18112->443/tcp
redis     Up 28 seconds (healthy)   127.0.0.1:18113->6379/tcp
```

`-d` runs in the background, `--build` builds the `api` image, `--wait` waits until all services are `healthy`.

## The project and names { #project }

??? question "Think: you have two `deploy/` folders, for two different projects, each with its own `compose.yaml` without `name:`. What can go wrong?"
    Without `name:`, the folder name becomes the project name. Both projects are called `deploy`: they share volumes and get in each other's way, and `docker compose down` in one stops the containers of the other.

`name: part10-compose` in the file is the **project name**. The names of everything Compose creates come from it: the containers `part10-compose-api-1`, the networks `part10-compose_edge`, the volumes `part10-compose_redisdata`. Without `name:`, the folder name is used. Then two different projects in folders with the same name (`app/`, `deploy/`) share volumes and get in each other's way, and `docker compose down` in one stops the containers of the other. The name is overridden with `-p` or the `COMPOSE_PROJECT_NAME` variable. This is exactly how CI brings up several copies of the stack on one machine.

## Networks: a service name is an address { #networks }

You have already seen it: names do not work in Docker's default network. Compose creates its own networks for the project. In every network of the project Compose runs DNS: a service name resolves to the address of its container (or to several addresses if there are several copies). A container sees only the services it shares a network with:

```yaml title="examples/docker_ci/compose/compose.yaml (fragment)"
services:
  api:   { networks: [backend, edge] }
  redis: { networks: [backend] }          # nginx cannot reach Redis
  nginx: { networks: { edge: { ipv4_address: 10.231.7.10 } } }
```

??? question "Think: nginx and Redis are in the same project. Can nginx find Redis by name?"
    No: they have no network in common. `getent hosts` asks DNS the way a program would look up an address by name:

    ```text
    $ docker compose exec nginx getent hosts api
    10.231.7.2        api  api
    nginx→api exit=0
    $ docker compose exec nginx getent hosts redis
    nginx→redis exit=2                         ← імені redis у мережі edge немає
    $ docker compose exec api python -c "import socket; print('api→redis', socket.gethostbyname('redis'))"
    api→redis 192.168.48.2
    ```

    The note in this output says "there is no name redis in the edge network". `api` is in both networks and sees both neighbors. nginx sees only `api`.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph EDGE["edge network"]
        direction LR
        N["nginx<br>10.231.7.10"]
    end
    subgraph BACK["backend network"]
        direction LR
        R[("redis")]
    end
    A["api<br>in both networks"]
    U["internet"] -->|"port 443"| N
    N -->|"api:8000"| A
    A -->|"redis:6379"| R
    N -.->|"no: there is no name<br>redis in edge"| R

    class N,A step
    class R success
    class U warning
```

- **`localhost` in a container is the container itself.** You reach Redis as `redis://redis:6379`, not `localhost` ([step 10](../tutorials/10_docker/user_data_env.md#localhost)).
- **Two networks make an access boundary.** nginx, which faces the internet, has no route to Redis and the database. If it is broken into, the data cannot be reached from there.
- **A fixed address (`ipv4_address`) is rarely needed.** Here it is needed so that uvicorn knows whom to trust in `X-Forwarded-For` ([uvicorn, nginx and HTTPS](production_server.md#proxy-headers)). For it the network needs its own `subnet`, and it must not overlap with other networks of the machine.

### `ports` and access from outside { #ports }

Services in the same network do not need `ports`: they connect directly, to any port. `ports` publishes a port **on the machine**: it opens a door from the outside world into the container:

| Entry | Who can connect |
|---|---|
| no `ports` | only containers of the same networks |
| `"127.0.0.1:18113:6379"` | only processes on the machine itself |
| `"6379:6379"` | **anyone** who can see the machine, bypassing `ufw` ([step 11](../tutorials/11_compose_deploy/deploy.md#server)) |

??? question "Think: the server has the `ufw` firewall on, and port 6379 is closed in it. Does that protect Redis with `ports: ["6379:6379"]`?"
    No. Docker adds its own rules that bypass `ufw`, and a published port is open to everyone who can see the server. So the database and Redis are not published at all, and for development you write `127.0.0.1:` before the port.

`expose:` publishes nothing. It only documents which port the service listens on.

## Variables: three different mechanisms { #variables }

Settings (the Redis address, the database password, the log mode) are passed to a container as **environment variables**: `NAME=value` pairs that the process reads at startup. Compose has three mechanisms for this, and they are easy to confuse:

| Mechanism | Who reads it | Where it goes |
|---|---|---|
| `.env` next to `compose.yaml` | Compose itself | only into **substitution** of `${...}` in the file; not into the container |
| `env_file: app.env` | Compose | into the environment of the process in the container |
| `environment:` | Compose | into the environment of the process; beats `env_file` |

??? question "Think: one variable `GREETING` is set in three places: `.env` has `from-dotenv`, `app.env` has `from-env-file`, and `environment:` says `FROM_INTERPOLATION: ${GREETING}`. What will the container see in `GREETING` and in `FROM_INTERPOLATION`?"
    ```text
    $ docker compose run --rm show                     # env у контейнері
    FROM_INTERPOLATION=from-dotenv                     ← ${GREETING} підставив Compose з .env
    GREETING=from-env-file                             ← у контейнер прийшло з env_file
    LITERAL_DOLLAR=$HOME                               ← $$HOME у файлі: $ лишився як є
    ONLY_IN_ENV_FILE=yes

    --- + environment: {GREETING: from-environment}
    GREETING=from-environment                          ← environment перемагає env_file
    ```

    The notes in this output say: "env in the container", "Compose substituted ${GREETING} from .env", "it arrived in the container from env_file", "$$HOME in the file: $ stayed as is" and "environment beats env_file".

    `.env` affected only the text of the file (`${GREETING}`), while the container got the `GREETING` variable itself from `env_file`. When the same variable was set in `environment:`, it won.

`.env` does not pass variables into the container. They get there only if the file is explicitly listed in `env_file:`, as in News Hub (`env_file: .env`), or the variable is mentioned in `environment:`.

### Interpolation { #interpolation }

**Interpolation** is the substitution of variable values into the text of `compose.yaml` in place of `${...}`. Compose does it before the containers are created:

```text
.env: TAG=1.27-alpine, EMPTY=
image: nginx:${TAG}                         nginx:1.27-alpine
${EMPTY:-fallback}                          fallback         ← :- порожнє = не задане
${EMPTY-fallback}                           ''               ← -  порожнє — це значення
${NOT_DEFINED:-fallback}                    fallback
TAG=1.29-alpine docker compose config       nginx:1.29-alpine  ← змінна оболонки перемагає .env
${HTTPS_PORT:?задай HTTPS_PORT у .env}      error while interpolating services.nginx.ports.[]:
                                            required variable HTTPS_PORT is missing a value: задай HTTPS_PORT у .env
```

The notes in this output say: "`:-` treats empty as unset", "`-`: empty is a value" and "a shell variable beats `.env`"; `задай HTTPS_PORT у .env` means "set HTTPS_PORT in .env".

- **`${VAR:?message}`** is a required variable. Compose refuses to start, with an explanation, instead of substituting an empty database password.
- **A shell variable beats `.env`.** A forgotten `export TAG=…` in the terminal silently changes the image. When the behavior is strange, look at `docker compose config`.
- **`$` in values.** Compose substitutes both `${VAR}` and `$VAR`, so a bcrypt hash `$2b$12$…` in `.env` without single quotes gets cut. Pydantic-settings reads the same file by different rules ([`$` in `.env`](../02_typing_and_pydantic/settings.md#dollar), [step 11](../tutorials/11_compose_deploy/env_secrets.md#dollar)). In `compose.yaml` itself a literal `$` is written as `$$`.

??? question "Think: why `${HTTPS_PORT:?…}` if you can simply write `${HTTPS_PORT}`?"
    Without `:?`, an unset variable becomes an empty string, and Compose calmly starts the system with an empty value: with the port `127.0.0.1::443` (an error somewhere deeper) or, worse, with an empty database password. With `:?` the start stops at once, with your explanation.

## Startup order: `depends_on` { #depends-on }

The API does not work without Redis, and nginx does not work without the API. So the startup order matters. `depends_on` says what a service waits for and **in what state**:

| Condition | Waits until the dependency… | What it is for |
|---|---|---|
| `service_started` (the list form `depends_on: [redis]`) | is created and started | almost nothing: "started" ≠ "ready" |
| `service_healthy` | has passed its healthcheck | the database, Redis, the API before nginx |
| `service_completed_successfully` | has finished with code 0 | migrations, a one-off data load |

??? question "Think: why does "the container is started" not yet mean "you can connect"?"
    A container starts in a fraction of a second, but the database inside prepares its files for a few more seconds and only then opens the port. An API that started right after "started" gets `Connection refused`. `service_healthy` waits until the dependency's healthcheck says "ready".

Why the list form is not enough, and how this shows in the News Hub startup timeline, is shown in [step 11: startup order](../tutorials/11_compose_deploy/startup_order.md#problem). Two more keys:

- **`restart: true`**: restart the service when Compose restarts the dependency:

    ```text
    $ docker compose restart redis
     Container part10-compose-redis-1  Restarting
     Container part10-compose-redis-1  Healthy
     Container part10-compose-api-1  Restarting      ← бо в api: depends_on: redis: restart: true
    ```

    The note in this output says "because api has `depends_on: redis: restart: true`". This works only for actions of Compose itself (`restart`, `up` with a new version). If Redis crashes by itself, nobody restarts `api`. The application has to survive a broken connection on its own.

- **`required: false`**: the dependency is optional: if it did not start or is unavailable, Compose only warns and does not stop the start.

`depends_on` works **only during startup**. If the database restarts in the middle of work, Compose will not notice. Handling connection errors and answering `503` on `/health/ready` is the application's own job.

## Volumes: what survives `down` { #volumes }

A container is temporary: it is removed and created again at every update. But the database data must live longer. For that it is put into a **volume**.

??? question "Think: the visit counter in Redis has reached 3. What happens to it after `docker compose down` and a new `up`? And after `down -v`?"
    ```text
    $ curl -sk https://localhost:18112/visits      # тричі
    {"visits":1}{"visits":2}{"visits":3}
    $ docker compose down                           # контейнери й мережі видалено
    $ docker volume ls | grep part10
    part10-compose_redisdata                        ← том лишився
    $ docker compose up -d --wait && curl …/visits
    {"visits":4}
    $ docker compose down -v
     Volume part10-compose_redisdata  Removed
    $ docker compose up -d --wait && curl …/visits
    {"visits":1}                                    ← дані зникли
    ```

    The notes in this output say: "three times", "containers and networks removed", "the volume stayed" and "the data is gone". `down` removes containers and networks but not volumes. `-v` removes volumes too, along with the data.

| Entry in `volumes:` | What it is | When |
|---|---|---|
| `redisdata:/data` | a **named volume**, managed by Docker | service data: the database, Redis |
| `./nginx.conf:/etc/nginx/conf.d/default.conf:ro` | a **bind mount**, a file from the machine | configs, code in development; `:ro` means read-only |
| no `volumes:` | the writable layer of the container | disappears with `docker compose rm` and at every re-creation |

`down -v` is the most dangerous Compose command: it removes databases together with containers. On a server you do not type it "out of habit". Make a backup before any action with volumes ([step 11: backup and restore](../tutorials/11_compose_deploy/backup_restore.md)).

## Profiles: services "on demand" { #profiles }

Sometimes you need a service that must not start every time: a Redis console, a one-off script. A service with `profiles:` does not start with `docker compose up`. It runs only when the profile is enabled:

```text
$ docker compose config --services
redis
api
nginx
$ docker compose --profile tools config --services
redis
api
nginx
redis-cli
$ docker compose --profile tools run --rm redis-cli      # command: redis-cli -h redis get visits
3
```

Profiles suit tools (a database console, one-off scripts), modes of operation (a bot in polling mode instead of a webhook) and twins of external services for development.

## Several files: override and prod { #override }

On his laptop Taras finds it handy to see the API and Redis ports and to have a detailed log. On the server there must be none of this. Instead of two almost identical files you take a **base** file and an **addition** to it.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q{"is -f given?"}
    A["compose.yaml<br>+ compose.override.yaml"]
    B["only the listed files,<br>in order"]
    D["development: ports<br>on 127.0.0.1, debug"]
    P["-f compose.yaml<br>-f compose.prod.yaml"]
    S["server: restart,<br>logs, grace period"]
    Q -- "no" --> A --> D
    Q -- "yes" --> B --> P --> S

    class Q decision
    class A,B,P step
    class D warning
    class S success
```

Compose **picks up** `compose.override.yaml` next to `compose.yaml` **by itself** if `-f` is not given. Development conveniences go there ([`compose.override.yaml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/docker_ci/compose/compose.override.yaml)): the API and Redis ports on `127.0.0.1`, `UVICORN_LOG_LEVEL: debug`. On the server the files are listed explicitly, and the override is not included:

```text
$ docker compose -f compose.yaml -f compose.prod.yaml ps --format 'table {{.Service}}\t{{.Ports}}'
SERVICE   PORTS
api       8000/tcp                       ← порту 18111 з override немає
nginx     127.0.0.1:18112->443/tcp
redis     6379/tcp
$ docker inspect -f 'log={{.HostConfig.LogConfig.Type}} {{.HostConfig.LogConfig.Config}} restart={{.HostConfig.RestartPolicy.Name}} stop_timeout={{.Config.StopTimeout}}' part10-compose-api-1
log=json-file map[max-file:3 max-size:10m] restart=unless-stopped stop_timeout=30
```

??? question "Think: the base file has `ports: [18120]`, and the override has `ports: [18121]`. How many ports will be open: one (18121) or two?"
    Two. This is how the values are merged (output of `docker compose config`):

    ```text
    compose.yaml                 command [nginx …]       ports [18120]          env {A: base, B: base}
    + add.yaml                   command [nginx-debug …] ports [18120, 18121]   env {A: base, B: override, C: override}
    + reset.yaml (!reset, !override)                     ports []               env {Z: only}
    ```

- **Scalars and `command` are replaced**, maps (`environment`, `labels`) are merged by key, and port lists are **appended**. You cannot remove a port of the base file from an override by simply repeating the key.
- **`!reset []`** clears a value, **`!override`** replaces it completely, without merging.
- A mistake that often goes unnoticed: someone ran a plain `docker compose up` on the server, and the development `compose.override.yaml` opened ports. That is why in News Hub the development file is called `docker-compose.dev.yml`: it is included only with an explicit `-f`.

!!! tip "Interactive diagram"
    [A request in production: nginx → api → PostgreSQL / Redis, healthcheck and startup order](../interactive/compose_request_flow.html){ target=_blank }

## In News Hub { #news-hub }

[`steps/12_ci_cd/docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml):

| Mechanism | How it is in News Hub | Where it is explained |
|---|---|---|
| project name | `name: news_hub` | — |
| networks | `backend` (api, database, Redis, migrations, bot), `edge` (nginx ↔ api) with `subnet: ${EDGE_SUBNET:-172.28.0.0/24}` and a fixed nginx address `${NGINX_IP:-172.28.0.10}` | [step 11: nginx](../tutorials/11_compose_deploy/nginx_real_ip.md#change) |
| ports | only nginx (`${HTTP_PORT:-80}:80`); the database and Redis have no `ports` | [step 11: deployment](../tutorials/11_compose_deploy/deploy.md#server) |
| variables | `env_file: .env` for api/bot/migrate + `environment` with `DATABASE_URL` assembled from `${POSTGRES_*}`; `${POSTGRES_PASSWORD:?…}` | [step 11: secrets](../tutorials/11_compose_deploy/env_secrets.md) |
| a safe default | `DOCS_ENABLED: ${DOCS_ENABLED:-false}` in `api`: on the server `/docs`, `/redoc` and `/openapi.json` are off unless `.env` explicitly says `true` (without the variable the application itself turns them on) | [uvicorn, nginx and HTTPS](production_server.md#news-hub) |
| `depends_on` | `postgres` healthy → `migrate` completed → `api` healthy → `nginx` | [step 11: startup order](../tutorials/11_compose_deploy/startup_order.md#change) |
| volumes | `pgdata` for PostgreSQL; `nginx.conf` is a `:ro` bind mount | [step 11: backup](../tutorials/11_compose_deploy/backup_restore.md) |
| profiles | `polling` (the bot as a separate process), `twin` (a Telegram twin) | [step 11: external services](../tutorials/11_compose_deploy/external_services.md#twin) |
| several files | `docker-compose.dev.yml` only with `-f`: the database and Redis ports on `127.0.0.1` | [step 11: deployment](../tutorials/11_compose_deploy/deploy.md#server) |

What News Hub does not have: `logging:` with `max-size`, and `stop_grace_period`. Both matter on a server ([uvicorn, nginx and HTTPS](production_server.md#logs)).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| two `docker run` containers in the default network, addressing by name | `Name or service not known` | your own network (`docker network create`) or Compose |
| expecting variables from `.env` in the container | the variable is missing | `env_file: .env` or `environment: X: ${X}` |
| `localhost:6379` in the application | `Connection refused` | the service name: `redis:6379` |
| `ports: ["5432:5432"]` on a database | the database is open to the internet, bypassing the firewall | no `ports`; for development, `127.0.0.1:5432:5432` in a separate file |
| `depends_on: [db]` | the API starts before the database is ready | `condition: service_healthy` + a database healthcheck |
| `down -v` "to start clean" | the database data is deleted | `down`; delete a volume deliberately, after a backup |
| no `name:` | projects with the same folder name share volumes | `name:` in the file, or `-p` |
| `compose.override.yaml` with development ports | on the server, `up` without `-f` opens ports | on the server always explicit `-f`, or an override with a different name |
| a `ports` key in an override to "remove" a port | the ports were added | `ports: !reset []` |
| `ipv4_address` without your own `subnet` | `invalid config for network …: no configured subnet contains IP address` | an `ipam.config.subnet` that does not overlap with other networks of the machine |

## Debugging { #debugging }

In the commands below, `сервіс` / `інший` stand for service names (this one / another one), `контейнер` for a container name and `проєкт_том` for `project_volume`.

| Question | Command |
|---|---|
| what Compose will really run | `docker compose config` (after merging and substitution) |
| which variables Compose sees for substitution | `docker compose config --environment` (careful: it prints secrets too) |
| what arrived in the container | `docker compose exec api env` |
| why a service does not start | `docker compose ps -a` (exit code), `docker compose logs --tail 50 сервіс` |
| why it is `unhealthy` | `docker inspect -f '{{json .State.Health}}' контейнер` |
| who sees whom in the network | `docker compose exec сервіс getent hosts інший` |
| which ports are open to the outside | `docker compose ps --format '{{.Service}} {{.Ports}}'`: look for `0.0.0.0` |
| what is going on with volumes | `docker volume ls`, `docker volume inspect проєкт_том` |

## Security { #security }

- **Only the proxy faces outside.** Everything else has no `ports` or sits on `127.0.0.1`. Docker publishes ports bypassing `ufw`.
- **Separate the networks.** A service that faces the internet must not have a route to the database.
- **Secrets are not in the file.** `.env` is in `.gitignore` and `.dockerignore`, and the repository has `.env.example`. `${VAR:?}` does not let the system start without them.
- **Environment variables are visible** in `docker inspect` and `/proc/1/environ`. For critical secrets Compose has `secrets:`: the file is mounted into `/run/secrets/<name>` and does not show up in `inspect`.
- **`:ro` for config bind mounts.** A process in the container cannot rewrite the nginx config on the machine.
- **A bind mount of the Docker socket** (`/var/run/docker.sock`) gives a container full control over the machine. Do not mount it into application services.

## Questions { #questions }

1. Why could the API not find Redis by name when both were started with a plain `docker run`?
2. Where do the names `part10-compose-api-1` and `part10-compose_redisdata` come from?
3. Why can nginx not resolve the name `redis` while `api` can?
4. How does `"127.0.0.1:5432:5432"` differ from `"5432:5432"`?
5. A variable is in `.env`, but `env` in the container does not show it. Why?
6. Which wins: `environment:`, `env_file:` or a shell variable with `${VAR}`?
7. How does `${X:-def}` differ from `${X-def}`?
8. What remains after `docker compose down`, and what after `down -v`?
9. Why is `compose.override.yaml` dangerous on a server?
10. How do you remove, from an override, a port declared in the base file?

??? success "Answers"

    1. The default `bridge` network does not resolve container names; DNS by name exists only in your own networks, which Compose creates itself.
    2. From the project name (`name:` or the folder name) + the service name + the copy number; for volumes and networks, the project + `_` + the name.
    3. nginx is only in the `edge` network, and `redis` only in `backend`. Compose DNS resolves names only in shared networks.
    4. The first listens only on the machine itself; the second listens on all addresses, so it is reachable from the network, and Docker opens it bypassing the firewall.
    5. `.env` next to `compose.yaml` is only for substituting `${...}` in the file; variables get into the container through `env_file:` or `environment:`.
    6. In the container, `environment:` beats `env_file:`. For `${VAR}` substitution, a shell variable beats `.env`.
    7. `:-` substitutes the default for both an unset and an empty variable; `-` only for an unset one.
    8. After `down`, volumes and images remain; after `down -v`, named volumes are removed along with the data.
    9. Compose picks it up by itself if `-f` is not given: development ports and settings end up on the server.
    10. `ports: !reset []` in the override; simply repeating the `ports` key adds ports instead of replacing them.

## What's next { #next }

[FastAPI in Production: uvicorn Workers, nginx and HTTPS](production_server.md): the stack comes up; now, how many processes to run, what changes behind nginx and TLS, and how to stop the server without cutting off requests.

**Sources:** Docker Docs — [Compose file reference](https://docs.docker.com/reference/compose-file/) (sections "services: depends_on", "networks", "volumes", "profiles"), [Merge Compose files](https://docs.docker.com/compose/how-tos/multiple-compose-files/merge/), [Interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/), [Environment variables precedence](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/), [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/), [Specify a project name](https://docs.docker.com/compose/how-tos/project-name/), [Secrets in Compose](https://docs.docker.com/compose/how-tos/use-secrets/); [Networking overview — bridge network driver](https://docs.docker.com/engine/network/drivers/bridge/) (the difference between the default and a user-defined network).
