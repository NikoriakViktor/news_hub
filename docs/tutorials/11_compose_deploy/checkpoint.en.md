---
title: "Docker Compose Exercises: a Backup Job and Two API Copies"
description: "Docker Compose practice: checking the whole stack, a checklist, common errors, two API copies with one limit, a scheduled backup and a bug hunt."
---

# Docker Compose Exercises: a Backup Job and Two API Copies

**In short.** To practise Docker Compose, start the whole stack and check it with the checklist, then run two copies of the API and make sure they share the login limit. The task to do on your own is a service that backs up the database on a schedule. At the end find a mistake in a configuration.

> **What this page is for.** You have put together the whole stack: the startup order, nginx, the secrets, the background bot registration, the server and the backup. Here you will check that the step really works, go through the checklist, sort out common mistakes and fix it all in memory with practice.

## Check that the step works { #check }

From the folder `steps/11_compose_deploy`:

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 11%]
…
.................................                                        [100%]
609 passed, 8 deselected in 42.48s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Compared with step 10 (606 tests), 3 were added:

- `tests/unit/test_security.py::test_truncated_hash_fails_at_startup`: a truncated hash (as after the Compose substitution) gives a `RuntimeError` at startup, a full one passes ([section 3](env_secrets.md#startup-check));
- `tests/integration/test_telegram_webhook.py::test_api_starts_while_telegram_is_down`: Telegram is unavailable and the API starts; the registration is retried and finishes when "Telegram" appears ([section 4](external_services.md#result));
- `tests/integration/test_telegram_webhook.py::test_wrong_token_does_not_stop_api`: a wrong token (401): the bot is turned off, the API works.

8 deselected are the tests with the `llm` marker (real model calls) and `docker` (building the image, step 10): they run only explicitly, `pytest -m llm` / `pytest -m docker`. For this page `pytest -m docker` was not run in step 11 (in step 12 it was, [there](../12_ci_cd/checkpoint.md#check)).

The stack itself (startup order, nginx and the client IP, `.env`, Telegram, updates, copies, backup) was checked live with the commands from the sections of the step. Part of this moves to CI in [step 12](../12_ci_cd/index.md).

??? question "Think: 609 tests are green. Does that prove that `docker-compose.yml` is correct?"
    No. None of these tests reads `docker-compose.yml` or `nginx.conf`: they run the application directly, with an in-memory SQLite and fakeredis. The startup order, the trust in nginx, the quotes in `.env` and the closed database ports are checked only by starting the stack itself. So the checklist below is about the stack, and step 12 adds a smoke test that does this automatically.

## Checklist { #checklist }

- [ ] `cp .env.example .env` without filling it in → `docker compose config` fails with `задай POSTGRES_PASSWORD у .env` ("set POSTGRES_PASSWORD in .env").
- [ ] `docker compose up -d --build --wait` returns 0; in `docker compose ps` four services are `(healthy)`, `migrate` is `Exited (0)`.
- [ ] `curl localhost/health/ready` → `{"status":"ok","checks":{"database":"ok","redis":"ok"}}`.
- [ ] Only the nginx port is exposed: in `ps`, `api`, `postgres` and `redis` have a port without `0.0.0.0:…->`.
- [ ] 7 failed logins with a made-up `X-Forwarded-For` → `401 ×5, 429 ×2`; Redis has one key `rate:login:<your address>` (`--scan --pattern 'rate:*'`; next to it `login:fail:…`, the counter of failures per name from step 8, which does not depend on the address).
- [ ] `curl -s -o /dev/null -w '%{http_code}' localhost/docs` → `404` (Compose sets `DOCS_ENABLED=false`); `curl -sI localhost/nginx-health` → `Server: nginx` without a version; `curl -s -D - -o /dev/null localhost/api/news/count` → there is `x-content-type-options: nosniff`.
- [ ] A hash without quotes in `.env` → `api` does not start, with `RuntimeError … в одинарних лапках` ("in single quotes").
- [ ] A bot with `TELEGRAM_API_URL=http://twin:8081` but without `--profile twin` → `api` is healthy, and the log says `Telegram недоступний … повтор через …` ("Telegram unavailable … retry in …").
- [ ] `./scripts/backup.sh` → `DELETE /api/news` → `./scripts/restore.sh …` → `count` is 168 again.
- [ ] You can explain why nginx overwrites `X-Forwarded-For` if uvicorn trusts only nginx anyway.

## Common mistakes { #mistakes }

Each row is a symptom you will see, the cause and what to do. Most of these messages appeared while the pages of the step were being checked.

| Symptom | Cause | What to do |
|---|---|---|
| `failed to create network …_edge: … invalid pool request: Pool overlaps with other one on this address space` | the machine already has a Docker network that overlaps `172.28.0.0/24` (in the check it was `172.28.0.0/16` of another project) | find it: `docker network inspect $(docker network ls -q) --format '{{.Name}} {{range .IPAM.Config}}{{.Subnet}}{{end}}'`; set a free subnet and an nginx address inside it in `.env` (or in the shell environment): `EDGE_SUBNET=10.231.9.0/24`, `NGINX_IP=10.231.9.10`; do not edit `docker-compose.yml`: both `ipv4_address` and `FORWARDED_ALLOW_IPS` take `NGINX_IP` |
| `required variable POSTGRES_PASSWORD is missing a value: задай POSTGRES_PASSWORD у .env` | there is no `.env` or the password is empty | `cp .env.example .env` and fill it in |
| `The "ZxGuur…" variable is not set. Defaulting to a blank string.` | a value with `$` in `.env` without quotes | single quotes: `ADMIN_PASSWORD_HASH='$2b$12$…'` |
| `dependency failed to start: container …-api-1 is unhealthy`, and `logs api` shows `RuntimeError: ADMIN_PASSWORD_HASH …` | the hash is truncated (see the row above), or it is a password and not a hash | `python -m news_hub.security`, the lines exactly as printed |
| `service "migrate" didn't complete successfully: exit 255` | a migration failed: `docker compose logs migrate` | fix the migration; the API deliberately does not start without it |
| `Bind for 0.0.0.0:80 failed: port is already allocated` | port 80 is taken by another server | `HTTP_PORT=8080` in `.env` |
| nginx answers `502` for the first seconds | `depends_on` without a `condition` (`service_started`) | `condition: service_healthy` |
| Redis has only `rate:login:<nginx address>`, all clients share the limit | uvicorn does not trust `X-Forwarded-For` from nginx: `FORWARDED_ALLOW_IPS` does not match the `ipv4_address` of nginx | one and the same address in both places (`NGINX_IP`) |
| `{"status":"unavailable","checks":{"database":"ConnectionRefusedError",…}}` while `ps` shows `(healthy)` | `localhost` in `DATABASE_URL` inside a container is the container itself | the service name: `@postgres:5432` |
| a new copy of `api` after `--scale` gets no requests | nginx resolved the `api` addresses at startup | `docker compose exec nginx nginx -s reload` |
| `./scripts/backup.sh`: `service "postgres" is not running` although the stack works | the stack was started with `-p <name>`, and the script looks for the `news_hub` project | `COMPOSE_PROJECT_NAME=<name> ./scripts/backup.sh` |

## Practice { #practice }

### A worked example: two copies of the API and one limit { #worked-example }

The task: run `api` in two copies and make sure that the login rate limit has not doubled.

1. **Where the state lives.** Limits, cache and task statuses are in Redis (step 4), not in the memory of a process. So copies can be started without code changes.
2. **Whether there is a race at startup.** The migrations are the `migrate` service, run once ([section 1](startup_order.md#release)). `--scale api=2` does not duplicate the migrations.
3. **Whether nginx sees the new copy.** No, until it reloads the configuration: it resolved the `api` addresses at startup.
4. **The check.** 12 failed logins: if the limit is shared, `429` comes from the sixth attempt, no matter which copy answered.

```bash
docker compose up -d --scale api=2 --wait
docker compose exec nginx nginx -s reload
for i in $(seq 1 12); do curl -s -o /dev/null -w "%{http_code} " -X POST localhost/api/admin/token \
    -H 'Content-Type: application/json' -d '{"username":"admin","password":"guess'$i'"}'; done
```

```text
 Container nh11book-api-1  Healthy
 Container nh11book-api-2  Healthy
401 401 401 401 401 429 429 429 429 429 429 429
api-1: 6, api-2: 6
rate:login:10.28.0.1
```

The requests split evenly, and there is one limit. The details, including what happened before `nginx -s reload` and right after it, are in [Deploying to a Server: several copies of the API](deploy.md#replicas).

### Modify the example { #modify }

1. Set `FORWARDED_ALLOW_IPS: 127.0.0.1` (the uvicorn default) for `api`. Which key will appear in Redis after a login attempt?
2. In `nginx.conf` replace `$remote_addr` in `X-Forwarded-For` with `$proxy_add_x_forwarded_for`, and leave `FORWARDED_ALLOW_IPS` alone. Will a client get around the limit with a made-up header? And what if `FORWARDED_ALLOW_IPS: "*"` as well?

??? success "What the run showed"

    1. `rate:login:10.28.0.10`, the nginx address in the check subnet `10.28.0.0/24` (with the default one, `172.28.0.10`): uvicorn
       no longer trusts its header, and all clients are "one person" again.
    2. With trust in nginx only, no: `401 ×5, 429 ×2`, the key is the real address (uvicorn 0.58 takes the rightmost
       address it does not trust). With `"*"`, yes: 8 attempts, 8 keys `rate:login:10.66.0.1…8`, not a single `429`.
       Details: [Two layers](nginx_real_ip.md#two-layers).

### Try it yourself: a scheduled backup in Compose { #backup-service }

Add a `backup` service with the `backup` profile: the `postgres:16-alpine` image, every N seconds (for testing; once a day on a server) it runs `pg_dump | gzip` into the `backups` volume and keeps the last 7 files.

**Acceptance criteria:**

- the database password comes from `.env`, not from `docker-compose.yml`;
- `set -euo pipefail`: an unavailable database leaves not a single empty file;
- `./scripts/restore.sh` restores the database from a file made by the service;
- without `--profile backup` the service does not start; with it, it waits for `postgres` to be healthy.

### Find the mistake { #find-bug }

```yaml
services:
  db:
    image: postgres:16-alpine
    environment:
      POSTGRES_DB: news_hub
      POSTGRES_USER: news
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    ports:
      - "5432:5432"
  api:
    image: news_hub:11
    environment:
      DATABASE_URL: postgresql+asyncpg://news:${POSTGRES_PASSWORD}@localhost:5432/news_hub
      REDIS_URL: redis://redis:6379/0
    ports:
      - "8080:8000"
    depends_on: [db, redis]
  redis:
    image: redis:7-alpine
```

```text
$ docker compose up -d && sleep 40 && docker compose ps
SERVICE   STATUS                    PORTS
api       Up 42 seconds (healthy)   0.0.0.0:8080->8000/tcp, [::]:8080->8000/tcp
db        Up 42 seconds             0.0.0.0:5432->5432/tcp, [::]:5432->5432/tcp
redis     Up 42 seconds             6379/tcp
$ curl localhost:8080/health/ready
{"status":"unavailable","checks":{"database":"ConnectionRefusedError","redis":"ok"}}
```

`docker compose ps` says "healthy". What is wrong? Find three problems.

??? success "Answer"

    1. **`localhost` in `DATABASE_URL`.** In the `api` container `localhost` is `api` itself, and there is no database there:
       `ConnectionRefusedError`. The address is the service name: `@db:5432`.
    2. **The database port is open to the whole world.** `"5432:5432"` is `0.0.0.0:5432` (you can see it in `ps`), and on a server
       Docker lets it through bypassing ufw. `api` does not need this port: they are in the same network. For development use
       `127.0.0.1:5432:5432` in a separate file, like `docker-compose.dev.yml`.
    3. **`depends_on` without conditions and without migrations.** `api` starts as soon as the `db` container is started, not ready,
       and nobody creates the tables. You need a healthcheck on `db`, `condition: service_healthy` and a separate `migrate`
       with `service_completed_successfully`.

    It is "healthy" because the image HEALTHCHECK asks `/health` (the process is alive), and that is true: `curl localhost:8080/health`
    → `{"status":"ok"}`. Readiness for work is shown by `/health/ready`, and this is what the `api` healthcheck checks in the step.

    Bonus: `POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}` without `:?`, so a forgotten `.env` gives only a warning and an empty
    password, not an error.

## Summary { #summary }

What you can do now, and where it was:

- **Startup order** ([section 1](startup_order.md)). `depends_on` only with a `condition`: `service_healthy` for servers, `service_completed_successfully` for one-off tasks. A healthcheck with a tool that exists in the image; for the API in Compose, readiness (`/health/ready`); `disable: true` for roles without a server. Migrations are a separate one-off `migrate` service, `api` can have any number of copies. The shared part of the services of one image is written once, through `x-app: &app` and `<<: *app`.
- **nginx** ([section 2](nginx_real_ip.md)). `X-Forwarded-For $remote_addr` + `FORWARDED_ALLOW_IPS` = the nginx address; `Host $http_host`; `/nginx-health`; `server_tokens off`.
- **Networks and ports** ([sections 2 and 5](deploy.md#server)). Only nginx is exposed; the database and Redis have no `ports`; Docker bypasses ufw; dev ports are on `127.0.0.1` in a separate file.
- **`.env`** ([section 3](env_secrets.md)). Outside git; values with `$` in single quotes; `${VAR:?…}` for required ones; the full format is checked at startup.
- **External services** ([section 4](external_services.md)). Telegram and LLM unavailable, the API still starts; registration in the background with retries.
- **Updates** ([section 5](deploy.md#update)). `git pull && docker compose up -d --build --wait`: only what changed is restarted; the downtime is seconds.
- **Backup** ([section 6](backup_restore.md)). `pg_dump` with `pipefail` and a temporary file; check by restoring; a copy on another server.

## Self-check { #self-check }

1. How does `depends_on: [api]` differ from `condition: service_healthy`?
2. Why are the migrations a separate service and not the first line of the `api` command?
3. Why does nginx overwrite `X-Forwarded-For` if uvicorn trusts only nginx anyway?
4. In `.env` without quotes there is `ADMIN_PASSWORD_HASH=$2b$12$abc…`. What will the application get, and what will it do?
5. Why do `migrate` and `bot` have `healthcheck: disable: true` in Compose?
6. Telegram is unavailable at startup. What happens to the API in step 10 and in step 11?
7. What should you check after every backup?

??? success "Answers"

    1. A list means `service_started`: it waits until the container **starts** (the API does not answer yet, nginx returns
       `502`, three polls in a row in the check, about 6 s). `service_healthy` waits until the healthcheck reports success.
    2. Several copies of `api` would run the same migrations at the same time and conflict. Release happens once
       (`service_completed_successfully`), work runs in N copies. And if the migrations fail, `api` does not start at all.
    3. Trusting only nginx closes the direct bypass (someone in the network calls `api:8000` with a made-up
       header). Overwriting guarantees that one address reaches the API, the one nginx saw, regardless of
       how another reader of the header (a log, another server, another uvicorn version) parses the list. Uvicorn 0.58 with
       trust in nginx only also takes the right address from an appended list, but with `"*"` an appended list is a bypass.
    4. Compose substitutes nothing for `$abc…` (up to the first `.` or `/`, or to the end of the line) with the warning
       `variable is not set`. The application gets a truncated hash, `BCRYPT_HASH.fullmatch` fails: a `RuntimeError`
       at startup, `api` is unhealthy. In step 10 (the "starts with `$2`" check) the application started, and login answered `500`.
    5. The image HEALTHCHECK asks `:8000/health`, and they run no server: they would be "unhealthy" forever, and
       `up --wait` would fail.
    6. Step 10: `TelegramNetworkError` in `lifespan` → "Application startup failed" → a restart loop, the news
       is unavailable. Step 11: `api` is healthy, the registration is a background task with pauses of 1, 2, 5, 10, 30 s; when
       Telegram appears, you get `бот зареєстрований (спроба N)` ("bot registered (attempt N)"). A wrong token gives one `ERROR`, and the API works.
    7. That it can be restored from: `restore.sh` on a copy of the stack and a check of the data (`count`). Plus a copy of the file on another
       server.

## What is next { #next }

**Growth point.** One command now updates the server. It will roll out broken code just as fast: nothing makes you run the 609 tests first. "I usually run them" means "one day I will forget".

[Step 12. CI/CD on GitHub Actions](../12_ci_cd/index.md): tests on several Python versions, `mypy --strict`, building the image and checking the whole stack in CI on every pull request, publishing the image.

**Official documentation:** [Docker Compose](https://docs.docker.com/compose/): several services together; [Deployment Concepts](https://fastapi.tiangolo.com/deployment/concepts/): HTTPS, restarts, several processes.
