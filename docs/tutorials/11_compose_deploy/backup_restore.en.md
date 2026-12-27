---
title: "Postgres Backup in Docker: pg_dump, Restore and a Check"
description: "How to back up PostgreSQL in Docker Compose: a script with pg_dump and gzip, why an archive is empty without pipefail, restore with psql and a check."
---

# Postgres Backup in Docker: pg_dump, Restore and a Check

**In short.** For a backup run `pg_dump` inside the database container with `docker compose exec` and compress the result. Be sure to write `set -euo pipefail` in the script, otherwise a failure leaves an empty archive that looks real. Consider a backup ready only after a trial restore.

> Step 11 · section 6 of 6. Code: [`scripts/backup.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/backup.sh), [`scripts/restore.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/scripts/restore.sh). An example to run: [`examples/compose_deploy/pipefail.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/pipefail.sh).

> **What you will take away from this section.** You will write a backup script that returns a non-zero code on any error and leaves no "successful" empty archive. You will understand what `set -euo pipefail`, a temporary file and `trap` are for. And you will go through the full cycle "backup → accident → restore" on the real stack, because a backup that nobody has restored from is not a backup yet.

## The task { #task }

The News Hub data lives in the `pgdata` volume. The volume survives restarts and container updates, but it does not survive `docker compose down -v`, a mistaken `DELETE /api/news`, a broken disk or a failed migration.

We need a copy of the database that can be made with one command (and every night from cron), and above all **one you can actually restore from**.

??? question "Think: every night cron runs the backup script, and a new file appears in the folder. Three months later the database is gone. What can go wrong during the restore although the backups were “being made”?"
    A lot. The files may be empty: `pg_dump` failed (the database was unavailable, the password changed), and the archiver created a file anyway. The dump may not restore over an existing database because of table conflicts. Nobody has ever run the restore script. And the disk with the backups may have died together with the database. Below you will see how to close each of these holes.

## Idea: photos of your documents and checking that they are readable { #idea }

Imagine you photograph your passport in case you lose it. If the camera lens is covered, the phone still saves a black frame with the right file name and date. You see "passport photo, 15 March" in the gallery and you are calm. Until you need it.

A reliable backup is three habits:

- **check that the shot really worked**, not just that a file appeared. For us: `set -euo pipefail`, so a `pg_dump` failure makes the whole script fail;
- **do not leave black frames with the right name**. For us: a temporary file and `mv` only after success, and `trap` cleans up what was not finished;
- **open the photo and read it from time to time**. For us: a restore on a copy of the stack and a check of the data.

## First, plain bash { #plain-shell }

The pipeline `pg_dump | gzip > file` has a trap that is easy to miss. The script [`pipefail.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/pipefail.sh) replaces `pg_dump` with a function that fails the way `pg_dump` does with an unavailable database:

```bash title="examples/compose_deploy/pipefail.sh"
cd "$(mktemp -d)"
fake_pg_dump() { echo "pg_dump: connection refused" >&2; return 1; }

fake_pg_dump | gzip > without.sql.gz
echo "без pipefail:  код конвеєра $?, файл $(stat -c %s without.sql.gz) байт — «успішний» порожній бекап"

set -o pipefail
fake_pg_dump | gzip > with.sql.gz
echo "з pipefail:    код конвеєра $?"
```

```text
$ bash examples/compose_deploy/pipefail.sh
pg_dump: connection refused
без pipefail:  код конвеєра 0, файл 20 байт — «успішний» порожній бекап
pg_dump: connection refused
з pipefail:    код конвеєра 1
```

The two result lines mean: "without pipefail: pipeline code 0, file 20 bytes, a 'successful' empty backup" and "with pipefail: pipeline code 1".

??? question "Think: `pg_dump` failed. Why is the code of the whole pipeline `0` without `pipefail`?"
    Without `pipefail` the code of a pipeline is the code of the **last** command. The last one is `gzip`, and it honestly compressed the empty input into a 20-byte archive and finished successfully. Cron sees `0`, and a file with the right date appears in the folder. With `pipefail` the code of the pipeline is the code of the first command that failed, that is, `1`.

    But even with `pipefail` the file `with.sql.gz` **stayed on the disk**, empty. The temporary file and the `trap` in the step script protect against this.

## The change: `backup.sh` { #backup }

```bash title="scripts/backup.sh"
#!/usr/bin/env bash
# Back up the news_hub database from the PostgreSQL container. Step 11.
#   ./scripts/backup.sh [folder]         → backups/news_hub-20260928-101500.sql.gz
# On a server: every night from cron:  15 3 * * *  cd /srv/news_hub && ./scripts/backup.sh >> backups/backup.log 2>&1
set -euo pipefail        # pipefail: without it a failed pg_dump would give a "successful" empty archive

cd "$(dirname "$0")/.."
dir="${1:-backups}"
mkdir -p "$dir"
file="$dir/news_hub-$(date +%Y%m%d-%H%M%S).sql.gz"
trap 'rm -f "$file.tmp"' EXIT                   # failed halfway: we do not leave an unfinished file

# --clean --if-exists: the dump has DROP before CREATE, so restoring also works over an existing database
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' \
    | gzip > "$file.tmp"
mv "$file.tmp" "$file"
echo "бекап: $file ($(du -h "$file" | cut -f1))"
```

Let's go through it line by line.

**`set -euo pipefail`.** Three safety catches together. `-e`: stop at the first command with a non-zero code. `-u`: an undeclared variable is an error (a typo in a name does not become an empty string). `pipefail`: the code of the pipeline <code>pg_dump &#124; gzip</code> is the code of the first command that failed, as in the example above.

**`cd "$(dirname "$0")/.."`.** The script works from any current folder: cron runs it from the home folder, and `docker compose` has to see `docker-compose.yml` and `.env`.

**`file.tmp`, then `mv`.** A file with the right name appears only when the dump has been written in full. `mv` within one folder is an instant operation: the file is either there whole or not at all.

**`trap 'rm -f "$file.tmp"' EXIT`.** Whatever happens (success, an error, `set -e`), the temporary file is removed when the script exits. No empty "backups" are left.

**`exec -T`.** Without a pseudo-terminal: the `pg_dump` output goes into the pipeline byte for byte, without conversion of line endings.

**`sh -c '… "$POSTGRES_USER" …'` in single quotes.** The shell **inside** the container, where the variables are set, expands them, so the password and user name do not get into the script.

**`--clean --if-exists --no-owner`.** The dump has `DROP … IF EXISTS` before every `CREATE`, so you can restore over an existing database; and it is not tied to an owner.

The script prints `бекап: <file> (<size>)` ("backup").

## The change: `restore.sh` { #restore }

```bash title="scripts/restore.sh"
#!/usr/bin/env bash
# Restore the news_hub database from a backup. Step 11.   ./scripts/restore.sh backups/news_hub-….sql.gz
# The current data in the database WILL BE REPLACED with the data from the backup.
set -euo pipefail

cd "$(dirname "$0")/.."
if [[ $# -ne 1 || ! -f "$1" ]]; then
    echo "usage: scripts/restore.sh BACKUP.sql.gz" >&2
    exit 2
fi

gunzip -c "$1" | docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -q -o /dev/null'
docker compose exec -T redis redis-cli FLUSHDB > /dev/null     # the feed and statistics cache is from the old data
echo "відновлено з $1"
```

- **A check of the argument**: without a file the script does nothing, explains how to call it and returns `2` (the usual code for "called wrong").
- **`-v ON_ERROR_STOP=1`**: the first SQL error stops `psql` with a code ≠ 0 instead of going on as if nothing had happened. The commands already run stay in the database; for an "all or nothing" restore, add `--single-transaction` to `psql` as well.

The last line prints `відновлено з <file>` ("restored from").

??? question "Think: why clear Redis after restoring the database? There is no news in it."
    It holds the cache of the feed and statistics from step 4: the answers of `GET /api/news` and `GET /api/news/stats`, saved for 60 seconds. They were computed from the data **before** the restore. Without `FLUSHDB` the API would keep serving the old picture for a while, for example a feed without news after the "accident" although the database is already full.

Step by step, what happens with `backup.sh` when the database is unavailable:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. pipeline"]
        direction LR
        A1["docker compose exec<br>pg_dump"] --> B1["gzip<br>→ file.tmp"]
    end
    subgraph S2 ["2. pipeline code"]
        direction LR
        A2{"pipefail:<br>pg_dump = 0?"}
    end
    subgraph S3 ["3. result"]
        direction LR
        C3["mv file.tmp file<br>echo бекап"]
        D3["set -e: exit, code 1<br>trap: rm file.tmp"]
    end
    S1 --> S2
    A2 -- "yes" --> C3
    A2 -- "no" --> D3

    class A1,B1 step
    class A2 decision
    class C3 success
    class D3 error
```

## The result: backup → "accident" → restore { #result }

The news was collected from a snapshot (`POST /api/scrape` with `{"source": "snapshot"}`, 168 items), and then:

```text
$ curl localhost:8091/api/news/count
{"count":168}
$ ./scripts/backup.sh
бекап: backups/news_hub-20261216-111837.sql.gz (24K)

$ curl -X DELETE localhost:8091/api/news -H "Authorization: Bearer $TOKEN"      # «аварія»
$ curl localhost:8091/api/news/count
{"count":0}

$ ./scripts/restore.sh backups/news_hub-20261216-111837.sql.gz
відновлено з backups/news_hub-20261216-111837.sql.gz
$ curl localhost:8091/api/news/count
{"count":168}
```

The comment `«аварія»` in the output means "accident". Without an argument:

```text
$ ./scripts/restore.sh; echo "код: $?"
usage: scripts/restore.sh BACKUP.sql.gz
код: 2
```

A backup when the database is not working:

```text
$ docker compose stop postgres && ./scripts/backup.sh; echo "код: $?"
 Container nh11book-postgres-1  Stopped
service "postgres" is not running
код: 1
$ ls backups/
news_hub-20261216-111837.sql.gz          ← лише попередній, жодного порожнього файлу
```

In the last two outputs `код` means "exit code", and the comment says "only the previous one, not a single empty file". Compare with [plain bash](#plain-shell): there, without `pipefail`, a failed dump gave code 0 and a 20-byte archive. Here there is code 1 for cron and no file that you could wrongly trust.

!!! note "The Compose project name"
    The scripts call `docker compose exec` without `-p`, so they work with the stack named `news_hub` (the `name:` key in
    `docker-compose.yml`). If the stack was started with another name (`docker compose -p …`), set it for the scripts too:
    `COMPOSE_PROJECT_NAME=<name> ./scripts/backup.sh`. This is how they were run for this page.

## On a server { #server }

```bash
crontab -e
# every night at 03:15: the line from the backup.sh comment; the path is the stack folder on the server (in the deploy chapter it is ~/news_hub/steps/11_compose_deploy)
15 3 * * *  cd /srv/news_hub && ./scripts/backup.sh >> backups/backup.log 2>&1
```

- `backups/` is in `.gitignore`: database dumps do not get into git. And it is in `.dockerignore`, so not into the image either.
- Copy the backup file **to another server** too, or to object storage: the disk may die together with the database.
- Clean up old backups: the step script does not delete them.
- From time to time, restore onto a copy of the stack (another project name, another `HTTP_PORT`) and check the data, as above.

??? question "Think: `>> backups/backup.log 2>&1` in the cron line. What gets there on the night the database went down, and who will read it?"
    `service "postgres" is not running` gets there (it is `stderr`, hence `2>&1`). But nobody reads the log until trouble happens. Code 1 from the script is a signal you can hang a notification on (an email, a Telegram message), for example `./scripts/backup.sh || curl …`. The step script does not do this, but an honest exit code is what makes such a notification possible at all.

## The rule { #rule }

!!! tip "Rule"
    A backup that has never been restored from is not a backup. A backup script with `set -euo pipefail` and a temporary file, so that a failure gives a code ≠ 0 and **not a single** "successful" empty archive. After restoring, clear the cache that survived from the old data.

**Documentation:** [`pg_dump`](https://www.postgresql.org/docs/16/app-pgdump.html), [`psql`](https://www.postgresql.org/docs/16/app-psql.html).

## Summary { #summary }

- The `pgdata` volume survives a restart, but not `down -v`, a mistaken `DELETE` or a broken disk.
- Without `pipefail` the pipeline code is the code of `gzip`; a failed `pg_dump` gives a "successful" 20-byte archive.
- A temporary file, `mv` after success and `trap … EXIT`: a file with a backup name appears only when whole.
- `--clean --if-exists` in the dump and `ON_ERROR_STOP=1` in `psql`: a restore over an existing database and with a stop at the first error; after it, `FLUSHDB` for the cache.
- The check of a backup is a restore: in the check 168 → `DELETE` → 0 → `restore.sh` → 168.

## Check yourself { #self-check }

1. Why is the backup script "successful" without `pipefail` when the database is unavailable?
2. What are `$file.tmp` and `mv` for if there is `pipefail`?
3. What will `restore.sh` do without an argument, and with what code?
4. What should you check after every backup?

??? success "Answers"
    1. The code of a pipeline without `pipefail` is the code of the last command, `gzip`, and it successfully compresses the empty input.
    2. `pipefail` gives the right code, but the file that `gzip` wrote into appears anyway. The temporary file and `trap` guarantee that a file with a backup name exists only when the dump has been written in full.
    3. It prints `usage: scripts/restore.sh BACKUP.sql.gz` and exits with code 2, changing nothing.
    4. That it can be restored from: `restore.sh` on a copy of the stack and a check of the data (`count`). Plus a copy of the file on another server.

**Next:** [Checkpoint](checkpoint.md): tests, practice, self-check.
