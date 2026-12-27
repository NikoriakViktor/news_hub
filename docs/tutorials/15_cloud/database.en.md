---
title: "asyncpg sslmode Error: Cloud PostgreSQL URL, Migrations"
description: "How to connect FastAPI to a cloud PostgreSQL: No module named psycopg, unexpected keyword argument sslmode, secrets and migrations without downtime."
---

# asyncpg sslmode Error: Cloud PostgreSQL URL, Migrations

**In short.** A cloud database gives an address in the `psql` format, and `asyncpg` does not understand it: hence the errors `No module named 'psycopg'` and `unexpected keyword argument 'sslmode'`. Change the start to `postgresql+asyncpg://`, `sslmode` to `ssl`, and remove `channel_binding`. Add a new column with a migration before the new code.

> **Why this page.** You will connect the application to a database that somebody else runs, hide the passwords and learn to change the schema while two versions of the code are running.

## A File Next Door No Longer Saves You { #file }

Without `DATABASE_URL` News Hub writes to `news_hub.db` next to itself. On a laptop this is handy. In the cloud there can be zero, one or three copies.

??? question "Think: two copies, each with its own SQLite file. Olena subscribed to the word “Харків” (Kharkiv). Will she see this subscription in a minute?"
    It depends on which copy answers: one has the subscription, the other does not. And when both fall asleep and new ones wake up, there may be no file at all. The same with the login attempt counters if you replace Redis with `fakeredis`.

So what is shared lives outside: PostgreSQL and Redis at separate hosting providers. FastAPI Cloud can connect Neon or Supabase for the database and Redis Cloud for Redis. You connect them in the panel, and `DATABASE_URL` and `REDIS_URL` appear in the application. These are exactly the names News Hub reads.

It would seem that all is done.

## An Address the Driver Does Not Understand { #url }

Database hosting providers give the address in `psql` format. Dmytro tries one in a rehearsal, with a PostgreSQL that accepts TLS:

```text
postgresql://news:…@127.0.0.1:55432/news?sslmode=require&channel_binding=require
```

```text
$ alembic upgrade head
ModuleNotFoundError: No module named 'psycopg'
```

Strange: nobody asked for `psycopg`. The address did. Without a driver name SQLAlchemy takes its default, while News Hub has `asyncpg`. Dmytro adds `postgresql+asyncpg://`:

```text
TypeError: connect() got an unexpected keyword argument 'sslmode'
```

`sslmode` is a `psql` word. In `asyncpg` the same parameter is called `ssl`, and it does not know `channel_binding`.

??? question "Think: you can fix the address by hand in the panel. Why does Dmytro write a function?"
    The integration creates the address. The password or the database changes, it writes a new one, again in its own format, and the application falls a month after everyone forgot about the edit.

```python
def async_url(url: str) -> str:
    parsed = make_url(url)
    if parsed.drivername not in ("postgresql", "postgres"):
        return url
    query = dict(parsed.query)
    query.pop("channel_binding", None)
    if (mode := query.pop("sslmode", None)) is not None:
        query["ssl"] = mode
    return parsed.set(drivername="postgresql+asyncpg", query=query).render_as_string(hide_password=False)


DATABASE_URL = async_url(os.getenv("DATABASE_URL") or "sqlite+aiosqlite:///news_hub.db")
```

Note `hide_password=False`. Without it SQLAlchemy puts `***` instead of the password, and the database politely refuses.

The same address after the fix: the migrations passed, and the database confirms that the connection is encrypted:

```text
$ alembic upgrade head
…
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, …
```

```text
SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()
→ (True, 'TLSv1.3')
```

The function does not touch the addresses of step 11, where the driver is named. Compose works as it did.

!!! note "`require` encrypts but does not verify"
    `sslmode=require` does not check whose certificate is at the other end. For that there is `verify-full`. If the database hosting supports it, it is better.

## Secrets { #secrets }

The `.env` file goes nowhere, so the values have to be passed separately. The command is:

```bash
fastapi cloud env set SCRAPE_INTERVAL_MINUTES 60 --no-redeploy
```

And Dmytro does not write a secret into the command: it would stay in the terminal history. He feeds it through standard input:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))" > /tmp/webhook_secret
fastapi cloud env set WEBHOOK_SECRET --secret --value-stdin --no-redeploy < /tmp/webhook_secret
```

The scheduler needs the same string too, in the repository secrets. After that the file is deleted.

| Flag | Why |
|---|---|
| `--secret` | the value is encrypted, and you can no longer read it in the panel |
| `--value-stdin` | the value does not get into the command history |
| `--no-redeploy` | without it **every** variable starts a new deployment |

The documentation warns: an ordinary variable cannot be made secret later. If you made a mistake, delete it and create it again.

We did not run these commands; the flags are taken from `fastapi cloud env set --help`.

## Migrations: Two Versions at Once { #migrations }

In Compose the order is simple: stop, `alembic upgrade head`, start. Nobody noticed a few seconds of downtime.

The cloud does not make downtime. It starts the new version **next to** the old one and moves the requests over gradually. So for some time two different versions of the code read one database.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    Q{"what does<br>the migration do?"}
    A1["adds a column:<br>migration first"] --> A2["then the new code"]
    R1["removes a column:<br>first code without it"] --> R2["then the migration"]
    OK["both versions<br>work all the time"]
    Q -- "adds" --> A1
    Q -- "removes" --> R1
    A2 --> OK
    R2 --> OK

    class Q decision
    class A1,A2,R1,R2 step
    class OK success
```

??? question "Think: Dmytro wants to rename the column `lead` to `summary`. Is that an addition or a removal?"
    Both at once, so one migration will not do. Add `summary`, deploy code that writes into both, move the old values, deploy code with `summary` only, and only then remove `lead`. It takes long. That is why names should be chosen right the first time.

Dmytro runs migrations from his computer, before deployment:

```bash
read -rs DATABASE_URL && export DATABASE_URL
alembic upgrade head
```

`read -rs` waits until you paste the address and does not show it on the screen.

And if the new version is bad? In the panel you can bring back the previous deployment. This does **not** bring back the database. If the migration only added, the old code will not notice it: one more reason not to mix adding with removing.

## Check Yourself { #self-check }

1. Why does `asyncpg` not accept an address with which `psql` works?
2. Why `--no-redeploy` if you have to set eight variables?
3. Why is a column removed after deployment and not before?

??? success "Answers"

    1. The driver is different, and its parameters have their own names: `ssl` instead of `sslmode`.
    2. Otherwise there will be eight deployments, the first seven with incomplete settings.
    3. The old code is still running and reads it. Remove it earlier and you break it.

Next: [Checkpoint](checkpoint.md).

**Official documentation:** [Deployments and Database Migrations](https://fastapicloud.com/docs/builds-and-deployments/database-migrations/): the order of migrations; [Environment Variables](https://fastapicloud.com/docs/builds-and-deployments/environment-variables/): variables and secrets; [Neon](https://fastapicloud.com/docs/integrations/neon-integration/) and [Redis Cloud](https://fastapicloud.com/docs/integrations/redis-integration/): integrations.
