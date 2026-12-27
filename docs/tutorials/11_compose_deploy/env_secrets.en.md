---
title: "Docker Compose .env File: Secrets, Dollar Sign, Quotes"
description: "How to keep secrets for Docker Compose in a .env file: required variables, defaults, why a dollar sign breaks a password hash, and file permissions."
---

# Docker Compose .env File: Secrets, Dollar Sign, Quotes

**In short.** Keep secrets in `.env` next to `docker-compose.yml`, and put only `.env.example` without values into git. Write a required variable as `${VAR:?text}`: Compose does not start without it. Put a value with a `$` sign, such as a bcrypt hash, into single quotes, otherwise Compose cuts it.

> Step 11 · section 3 of 6. Code: [`.env.example`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/.env.example), [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/news_hub/security.py), [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/tests/unit/test_security.py).
> Theory: [`$` in `.env`](../../02_typing_and_pydantic/settings.md#dollar). An example to run: [`examples/compose_deploy/dollar.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/dollar.sh).

> **What you will take away from this section.** You will learn to keep passwords and keys out of git and out of the image, and to make required variables really required. You will see how a single `$` character in a password hash silently spoils the value on its way into the container, and how a check at startup turns this silent breakage into a clear message.

## The task { #task }

The stack from [section 1](startup_order.md) needs secrets: the database password, the admin password hash, the JWT secret, the bot token. They have to get into the containers, but **not into git** and not into the image. And what gets in must be exactly what you wrote, down to the last character.

??? question "Think: you wrote the admin password hash into a file, and the application started without a single error. Does that mean that exactly that hash got into the container?"
    No. Between the file and the process there is a middleman, Compose, and it **changes** the value if it sees a `$` in it. The application gets a string that looks like a hash and starts. And the admin login breaks only when Dmytro tries to log in. Below you will see exactly how this happens and how to make sure the application does not start with a spoiled value.

## Idea: a letter template with fields to fill in { #idea }

Imagine a template for a mailing: "Dear $name, your order $number…". The mailing program sees a `$` and puts a value in that place. If there is no value, it puts nothing.

Now imagine that the letter has to print the price "$20". The mailing program will see `$20` and try to substitute something. To print `$` as it is, the text has to be put in "quotes that say: do not substitute".

`.env` for Compose is exactly such a template. Compose reads every value and substitutes `$variables`. A bcrypt hash, `$2b$12$…`, looks to Compose like text with fields to fill in. **Single quotes** mean "print as it is".

## Change 1: `.env` outside git, required variables { #env-file }

All the variables of the stack are listed in `.env.example`: it is in git and holds no values. The real `.env` is created from it and kept only locally and on the server:

```bash title=".env.example (start)"
# Copy to .env and fill in: cp .env.example .env    (.env is in .gitignore and .dockerignore)
# Compose reads .env by itself: both for the ${VARIABLES} in docker-compose.yml and as env_file for api/bot.
# Values with `$` (a bcrypt hash) go ONLY in single quotes: without them Compose substitutes $variables and ruins the hash.

# PostgreSQL. A password without the characters @ : / ? # (it becomes part of a URL); generate one:
#   python -c "import secrets; print(secrets.token_urlsafe(24))"
POSTGRES_DB=news_hub
POSTGRES_USER=news
POSTGRES_PASSWORD=

# news_hub admin (step 8): python -m news_hub.security prints the lines, already in single quotes
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=
JWT_SECRET=
```

It goes on with the limit of failed logins for one name, `WEBHOOK_SECRET`, the LLM settings, the Telegram and bot variables, `HTTP_PORT=80`, the commented-out `EDGE_SUBNET` and `NGINX_IP`, and `DOCS_ENABLED`:

```bash title=".env.example (fragments)"
# Failed logins under one name (from all addresses together) after which login is closed for a window (seconds)
LOGIN_FAIL_LIMIT=20
LOGIN_FAIL_WINDOW=900

# Telegram (step 9), optional: without BOT_TOKEN there is no bot
BOT_TOKEN=
# Telegram ids of admins, comma-separated (🛠 Admin, /scrape). Works only together with the admin above (JWT_SECRET and the password hash):
# the bot signs short-lived tokens itself with this JWT_SECRET, so it does not need the admin password
BOT_ADMIN_IDS=
TELEGRAM_WEBHOOK_URL=
TELEGRAM_WEBHOOK_SECRET=
TELEGRAM_API_URL=

# nginx port on the server
HTTP_PORT=80

# The edge network (nginx ↔ api). By default 172.28.0.0/24 and nginx at 172.28.0.10. Docker says "Pool overlaps with
# other one on this address space": this subnet is taken on the machine, choose another one, NGINX_IP is an address from it
#EDGE_SUBNET=10.231.9.0/24
#NGINX_IP=10.231.9.10

# /docs, /redoc and /openapi.json on the server (the Compose default is false)
DOCS_ENABLED=false
```

Almost all of them are optional: without an LLM key the analysis answers `503`, without `BOT_TOKEN` there is no bot. `LOGIN_FAIL_*` is the counter of failures per name from [step 8](../08_security/admin_jwt.md#login-lockout). The comment above `BOT_ADMIN_IDS` is not a formality: `BOT_ADMIN_IDS` without `JWT_SECRET` and `ADMIN_PASSWORD_HASH` stops the startup of `api` and `bot` ([step 9](../09_telegram_bot/polling_webhook.md#bot-admins)).

**Compose reads the `.env` next to `docker-compose.yml` twice:**

1. for the `${VARIABLES}` in `docker-compose.yml` itself (`${POSTGRES_PASSWORD}`, `${HTTP_PORT:-80}`);
2. as `env_file: .env`, the environment variables of the process in the `migrate`, `api` and `bot` containers.

And in both cases the same `$` substitution rules apply. This matters below.

### A required variable: `${VAR:?…}` { #required }

The database password is no longer in the file, it is required:

```yaml
POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?задай POSTGRES_PASSWORD у .env}
```

The error text means "set POSTGRES_PASSWORD in .env".

??? question "Think: you copied `.env.example` to `.env` and forgot to write in the password. Which is better: that the stack starts with an empty password, or that it does not start?"
    That it does not start, and says why. An empty database password means either a database that anyone in the network can connect to, or an unclear authentication error somewhere in the `migrate` log. The message "set POSTGRES_PASSWORD in .env" before the first container starts saves half an hour of searching.

A check: `.env` is a freshly copied `.env.example`, the password is empty:

```text
$ cp .env.example .env && docker compose config > /dev/null; echo "exit=$?"
Error while interpolating x-app.environment.DATABASE_URL: required variable POSTGRES_PASSWORD is missing a value: задай POSTGRES_PASSWORD у .env
exit=1
```

The `${…}` form in Compose comes in three kinds, and the difference is what happens when the variable is missing or empty:

- `${VAR}`: an empty string and a warning. The startup goes on with an empty value.
- `${VAR:-news}`: the default value `news`. This is how `POSTGRES_USER` and `HTTP_PORT` are set.
- `${VAR:?text}`: an error with this text, nothing starts. This is how the database password is set.

The database password becomes part of `DATABASE_URL` (`postgresql+asyncpg://news:<password>@postgres:5432/…`), so it must not contain `@ : / ? #`: they have their own meaning in a URL. Hence `secrets.token_urlsafe`, which gives only letters, digits, `-` and `_`.

### A safe default value: `DOCS_ENABLED` { #docs-enabled }

**`DOCS_ENABLED` is in `docker-compose.yml`, not only in `.env`.** Locally (`fastapi dev` without the variable) `/docs` works, as in all the earlier steps. A server is another matter: Swagger and `/openapi.json` are a full map of the endpoints for anyone on the internet. So Compose turns them off for `api` itself, even if there is no line in `.env`:

```yaml title="docker-compose.yml (fragment)"
  api:
    environment:
      <<: *app-env
      FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}
      # /docs and /openapi.json on a server are a map of all endpoints for anyone; to enable: DOCS_ENABLED=true in .env
      DOCS_ENABLED: ${DOCS_ENABLED:-false}
```

`${DOCS_ENABLED:-false}` is the value from `.env`, and `false` if there is none. The safe value is the default; to turn on the documentation on a server, you have to write `DOCS_ENABLED=true` on purpose. It is checked in the smoke test of [step 12](../12_ci_cd/what_to_check.md): `/docs` through nginx → `404`.

## First, plain bash { #plain-shell }

Before looking at Compose, let's see how `$` behaves where you have already seen it, in bash. The script [`dollar.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/dollar.sh) assigns a bcrypt hash to a variable in three ways:

```bash title="examples/compose_deploy/dollar.sh"
hash_unquoted() { X=$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq; echo "$X"; }
echo "без лапок:       [$(hash_unquoted)]"
X="$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq"
echo "подвійні лапки:  [$X]"
X='$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq'
echo "одинарні лапки:  [$X]  (${#X} символів)"
```

```text
$ bash examples/compose_deploy/dollar.sh
без лапок:       [b2]
подвійні лапки:  [b2]
одинарні лапки:  [$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq]  (60 символів)
```

The three lines of output are labelled "no quotes", "double quotes" and "single quotes (60 characters)".

??? question "Think: only `b2` is left of 60 characters. Where did the rest go?"
    bash read `$2` as the second argument of the script (there is none, so it is empty), then `b`, then `$1` (the first argument, empty too) and `2`, and `$ZxGuur…` as a variable with that name, which does not exist either. Only `b` and `2` remain. Double quotes did not help: bash substitutes `$` inside them too. Only **single** quotes say "print as it is".

    Compose behaves similarly but not identically: it has no positional arguments, so it does not touch `$2b`. We will see the consequences now.

## The problem: `$` in a bcrypt hash { #dollar }

The lines for the admin come from `python -m news_hub.security` (step 8). For checking this page it printed:

```text
ADMIN_PASSWORD_HASH='$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq'
JWT_SECRET='…'                            ← 64 випадкові символи; тут не показуємо
```

The comment in the output says "64 random characters; not shown here". (These are the lines of a throwaway test stack; generate your own. Someone else's JWT secret lets you issue an admin token, so it is not printed even in a book.)

A bcrypt hash consists of three parts separated by `$`: `$2b` is the algorithm, `$12` is the cost (2¹² iterations), then 53 characters of salt and hash. What happens if you write the hash into `.env` **without quotes**? `docker compose config` shows what the container will get:

```text
$ grep HASH .env
ADMIN_PASSWORD_HASH=$2b$12$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq
$ docker compose config | grep -E "warn|ADMIN_PASSWORD_HASH"
level=warning msg="The \"ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq\" variable is not set. Defaulting to a blank string."
      ADMIN_PASSWORD_HASH: $$2b$$12
```

(Compose prints the warning once for every service that reads `.env`; only one is left here.)

Compose read `$ZxGuur…` as a variable: a name goes on until the first character that is not a letter, a digit or `_`, and this salt has no such characters, so everything up to the end of the line became the variable. There is no such variable, so Compose substituted nothing. `$2b` and `$12` survived: a variable name cannot start with a digit. In the `config` output `$$` is how a single `$` is written. So the container got `$2b$12`: 6 characters instead of 60.

??? question "Think: what if the salt contains a `.` or a `/` (they do occur)? What is left of the hash then?"
    More, but still not all. The variable name ends at the first `.` or `/`, and only the piece from `$` to that character disappears. For example, in the hash `$2b$12$pVoAkKpIgbdK5I.noUozvud…` the part `$pVoAkKpIgbdK5I` disappears, and `$2b$12.noUozvud…` remains: 45 characters instead of 60. How much disappears depends on the random salt. So the error is easy to miss: sometimes the hash is "almost whole".

With single quotes, nothing is substituted:

```text
$ docker compose config | grep ADMIN_PASSWORD_HASH      # ADMIN_PASSWORD_HASH='$2b$12$…' у .env
      ADMIN_PASSWORD_HASH: $$2b$$12$$ZxGuurHOqiMA2QqRNZdD2O2rMkCoE3VrFIEFjajENel6K3kwUyebq
```

To sum up how different tools treat quotes and `$`:

- **`export X='…'` in bash** removes the quotes; in single ones it does not substitute `$`, in double ones and without quotes it does.
- **`.env` for Compose** is the same: it removes the quotes; in single ones it does not substitute, in double ones and without quotes it does.
- **`docker run --env-file` (step 10)** is different: it **keeps** the quotes as part of the value and does not substitute `$` at all.

That is why `python -m news_hub.security` prints the lines in single quotes (for the shell and Compose), and with `--env-file` without quotes (for `docker run --env-file`, where the quotes would become part of the value).

## Change 2: a truncated hash stops the startup { #startup-check }

In step 8 `load_admin_settings` checked only that the hash "starts with `$2`". The truncated hash `$2b$12` passed this check, the application started, and the admin login failed with `500`: **while running**, on Dmytro's very first request, not at startup.

??? question "Think: which is better to check, “the string starts with `$2`” or “the string has the exact format of a bcrypt hash”? Why did the first check seem sufficient at all?"
    The first one protects against one mistake: someone wrote the password itself into the variable instead of the hash. It does protect against that. But a truncated hash also "starts with `$2`". The exact format (`$2b$`, two digits of cost, `$`, exactly 53 characters from the bcrypt alphabet) lets through neither a password, nor a stump, nor a hash with a tail.

Now it is the full format:

```python title="news_hub/security.py (fragment)"
BCRYPT_HASH = re.compile(r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}")     # $2b$12$ + salt and hash (22 + 31)
...
    if not BCRYPT_HASH.fullmatch(password_hash):
        # Step 11: not just "starts with $2". Compose substitutes $variables in an unquoted .env, and a truncated
        # hash "$2b$12" passed that check while login answered 500. Now it is an error at startup.
        raise RuntimeError("ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний "
                           "рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security")
```

`fullmatch`, not `match`: the whole string has to be a hash, with nothing extra and nothing missing. The message says at once what to fix (in Ukrainian): this has to be a bcrypt hash, not a password and not a truncated string; use single quotes in `.env` for Compose; and the command that generates correct lines. And a test for exactly this case:

```python title="tests/unit/test_security.py (fragment)"
def test_truncated_hash_fails_at_startup() -> None:
    """Step 11: Compose substitutes `$variables` in an unquoted .env, and only "$2b$12" is left of the hash.

    Earlier this passed the "starts with $2" check, the application started, and the admin login answered 500.
    """
    full = bcrypt_hash("s3cret")
    truncated = full[:6]                                              # "$2b$04", as after substitution
    with pytest.raises(RuntimeError, match="одинарних лапках"):
        load_admin_settings({"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": truncated})
    assert load_admin_settings({"JWT_SECRET": SECRET, "ADMIN_PASSWORD_HASH": full}) is not None
```

How the hash travels from `.env` to the check:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. line in .env"]
        direction LR
        A1{"in single<br>quotes?"} -- "yes" --> B1["60 characters<br>as written"]
        A1 -- "no" --> C1["$ZxGuur…<br>→ empty"]
    end
    subgraph S2 ["2. variable in the api container"]
        direction LR
        A2["$2b$12$ZxGu…yebq<br>or $2b$12"]
    end
    subgraph S3 ["3. load_admin_settings at startup"]
        direction LR
        A3{"BCRYPT_HASH<br>.fullmatch?"} -- "yes" --> B3["AdminSettings<br>API starts"]
        A3 -- "no" --> C3["RuntimeError<br>startup failed"]
    end
    S1 --> S2 --> S3

    class A1,A3 decision
    class B1,B3 success
    class C1 warning
    class C3 error
    class A2 step
```

## The result { #result }

```text
$ pytest -q tests/unit/test_security.py tests/integration/test_telegram_webhook.py
35 passed in 2.21s
```

And live: the same `.env` without quotes, `docker compose up -d --wait`:

```text
 Container nh11book-postgres-1  Healthy
 Container nh11book-redis-1  Healthy
 Container nh11book-migrate-1  Exited
 Container nh11book-api-1  Error
dependency failed to start: container nh11book-api-1 is unhealthy
$ echo $?
1

$ docker compose logs --no-log-prefix api | grep -E "RuntimeError|startup failed" | tail -2
RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$12$ + 53 символи), а не пароль і не обрізаний рядок; у .env для Compose — в одинарних лапках; згенеруй: python -m news_hub.security
ERROR:    Application startup failed. Exiting.

$ docker compose ps api --format '{{.Service}} {{.Status}}'
api Up Less than a second (health: starting)      ← restart: unless-stopped, перезапуск по колу
```

The comment in the output says "`restart: unless-stopped`, restarting in a loop". The error comes at startup, with an explanation of what to fix, and before the first user. With the quotes back, `up -d --wait` is green again, and `/health/ready` → `{"status":"ok","checks":{"database":"ok","redis":"ok"}}`.

??? question "Think: `api` restarts in a loop, and `nginx` never started. Is this bad or good?"
    Good. nginx waits for `api` with `service_healthy`, and without a healthy API it has nothing to show. Users get "connection refused", not a site where login does not work. And `up --wait` returns code 1: whoever updated the server sees at once that the update failed and goes to `logs api`.

## Permissions on `.env` and where it lives { #where }

- `.env` is in `.gitignore` (a new file of the step, together with `backups/`) and in `.dockerignore`: it never gets into the image, the variables arrive only at run time.
- On the server, `chmod 600 .env`: only the owner can read it ([Deploy to a VPS](deploy.md#server)).
- What is in a container is visible to anyone with access to Docker: `docker compose exec api env`, `docker inspect`. Access to Docker on a server is effectively root, so only trusted people get it.

## The rule { #rule }

!!! tip "Rule"
    Secrets go in `.env` outside git, required ones through `${VAR:?explanation}`. Values with `$` go in single quotes. And **check at startup** that exactly what you expect arrived (full format, length): then a spoiled value stops the startup instead of breaking the work.

**Documentation:** [Compose interpolation](https://docs.docker.com/reference/compose-file/interpolation/), [environment variables in Compose](https://docs.docker.com/compose/how-tos/environment-variables/).

## Summary { #summary }

- `.env.example` is in git, without values; `.env` is only local and on the server, in `.gitignore` and `.dockerignore`, with permissions 600 on the server.
- Compose reads `.env` twice: for `${…}` in `docker-compose.yml` and as container variables, and both times it substitutes `$variables`.
- `${VAR:?text}` makes a variable required, `${VAR:-value}` gives a safe default (`DOCS_ENABLED=false`).
- Without quotes Compose cuts a bcrypt hash down to `$2b$12` or to an "almost whole" string; single quotes keep it.
- A check of the full format at startup (`BCRYPT_HASH.fullmatch`) turns a silent login breakage into a `RuntimeError` with an explanation before the first user.

## Check yourself { #self-check }

1. How do `${VAR}`, `${VAR:-x}` and `${VAR:?x}` differ when the variable is missing?
2. Why is the database password generated with `secrets.token_urlsafe` and not with any characters?
3. In `.env` without quotes there is `ADMIN_PASSWORD_HASH=$2b$12$abc…`. What will the application get, and what will it do?
4. Why does `python -m news_hub.security --env-file` print the lines without quotes?

??? success "Answers"
    1. `${VAR}` gives an empty string and a warning; `${VAR:-x}` gives the value `x`; `${VAR:?x}` is an error with the text `x`, and nothing starts.
    2. The password becomes part of `DATABASE_URL`, and `@ : / ? #` have their own meaning in a URL. `token_urlsafe` gives only letters, digits, `-` and `_`.
    3. Compose substitutes nothing for `$abc…` (up to the first `.` or `/`, or to the end of the line) with the warning `variable is not set`. The application gets a truncated hash, `BCRYPT_HASH.fullmatch` fails: a `RuntimeError` at startup, `api` is unhealthy. In step 10 (the "starts with `$2`" check) the application started, and login answered `500`.
    4. `docker run --env-file` (step 10) does not remove quotes: they would become part of the value, and the hash would begin with `'`.

**Next:** [FastAPI Startup Fails on an External Service: How to Fix](external_services.md): what happens when the unavailable service is not ours but Telegram.
