---
title: "Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates"
description: "How to deploy a Docker Compose project to a VPS: a user and SSH key, the firewall, why Docker bypasses ufw, HTTPS, updates, downtime and two API copies."
---

# Deploy Docker Compose to a VPS: Firewall, HTTPS, Updates

**In short.** On the server create a separate user, log in with an SSH key, open ports 22, 80 and 443, get the project with git and run `docker compose up -d --build --wait`. Do not publish database ports: Docker opens them around `ufw`. For HTTPS use certbot or Caddy.

> Step 11 · section 5 of 6. Code: [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml), [`docker-compose.dev.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.dev.yml), [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/nginx/nginx.conf).

> **What you will take away from this section.** You will walk the road from an empty server to a `/health/ready` answer, exposing only the proxy. You will see why Docker gets around the firewall and how to avoid it. You will measure how many seconds the site is unavailable during an update, and you will run the API in two copies so that the login limit stays one for both.

## The task { #task }

So far the stack has lived on your computer. Now it has to move to a server on the internet, where anyone can knock: Olena from her browser, Telegram with its webhook, and bots that guess passwords. You need to:

- expose only what is needed;
- update the stack after every `git pull` with one command;
- run the API in several copies when needed.

!!! warning "What was checked here and what was not"
    The server is an ordinary Linux with Docker (a VPS for a few dollars a month). The server steps below (user,
    SSH, firewall, DNS, certificate) are standard, but **they were not carried out on a real server for this page**.
    Everything that concerns the stack itself (`up --wait`, updates and downtime, replicas, the ports of the dev file) was checked
    locally with the same commands, and the outputs below come from those runs.

??? question "Think: on your computer the database port `5432` is open, and nothing bad happens. Why is this dangerous on a server?"
    A home computer is usually behind a router, and you cannot reach it directly from the internet. A server has a public address: bots scan its ports around the clock, and an open PostgreSQL gets password guessing attempts within minutes. On a server every open port is a door that someone is sure to try.

## Idea: the restaurant moves to a real street { #idea }

While the restaurant worked "at home", you could leave the doors unlocked. On the street the rules are different:

- **There is one entrance for guests, the front one.** The other doors (pantry, kitchen) are inside and cannot be seen from the street. For us: only nginx is exposed on 80/443, the database and Redis have no `ports`.
- **The keys are in a safe, and only the owner has the key to the safe.** For us: `.env` with permissions 600.
- **Repairs without closing.** While the kitchen tiles are being replaced, the room is closed for a few minutes; to never close at all, you need two kitchens and taking turns. For us: an update gives a few seconds of downtime, and with no downtime you need two copies and restarting them one at a time.
- **The second cook keeps the same order book.** If every cook writes orders in a personal notebook, a guest gets two dishes or none. For us: two copies of the API are possible only when the shared state (limits, cache, tasks) is in Redis and not in the memory of a process.

## The server: from an empty machine to `/health/ready` { #server }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    S1["server: user deploy,<br>login by SSH key only"]
    S2["Docker Engine + Compose<br>firewall: 22, 80, 443"]
    S3["git clone"]
    S4[".env from .env.example<br>chmod 600 .env"]
    S5["docker compose up -d --build --wait"]
    S6{"curl /health/ready<br>→ 200?"}
    S7["DNS → server IP,<br>TLS: certbot or Caddy"]
    S8["cron: scripts/backup.sh<br>every night"]
    S9["docker compose logs api"]
    S1 --> S2 --> S3 --> S4 --> S5 --> S6
    S6 -- "yes" --> S7 --> S8
    S6 -- "no" --> S9 --> S5

    class S1,S2,S3,S5 step
    class S4 warning
    class S6 decision
    class S7,S8 success
    class S9 error
```

```bash
# 1. on the server (Ubuntu 24.04), once, as root
adduser deploy && usermod -aG docker deploy      # the docker group is effectively root: trusted people only
# key login; in /etc/ssh/sshd_config: PasswordAuthentication no
ufw allow OpenSSH && ufw allow 80,443/tcp && ufw enable

# 2. as deploy
git clone https://github.com/NikoriakViktor/news_hub.git ~/news_hub
cd ~/news_hub/steps/11_compose_deploy
cp .env.example .env && chmod 600 .env && nano .env
docker compose up -d --build --wait
curl localhost/health/ready
```

Let's go through this list.

**The user `deploy` in the `docker` group.** You do not work as root every day: a mistake in a command run as root breaks the whole server. But the `docker` group is effectively root too: whoever can run containers can mount any folder of the server into a container. So only trusted people are in this group.

**Login by key only.** `PasswordAuthentication no`: the SSH password cannot be guessed, because nobody logs in with a password at all.

**`ufw`: only 22, 80, 443.** SSH for you, HTTP and HTTPS for everyone.

**`chmod 600 .env`.** Only the owner can read and write it: the file holds the database password, the admin hash, the JWT secret and the bot token.

**`up -d --build --wait`** returns a code ≠ 0 if something did not become healthy, so a "green" command already means "the system works" ([section 1](startup_order.md#result)).

**`HTTP_PORT` in `.env`** is for when port 80 on the server is already taken by another nginx (which then proxies to `HTTP_PORT`).

!!! warning "Docker and the firewall"
    `ports: ["5432:5432"]` opens a port **bypassing ufw**: Docker writes iptables rules itself. That is why the database and Redis have no ports at all in `docker-compose.yml`, and for development there is a separate `docker-compose.dev.yml` with the address `127.0.0.1`. This file is not used on a server.

??? question "Think: you turned on ufw and allowed only 22, 80, 443. Why is a database port written as `5432:5432` still reachable from the internet?"
    ufw is a set of iptables rules. When Docker publishes a port, it also writes its own iptables rules, and it puts them **before** the ufw rules. A packet to a published container port lands in the Docker chain and never reaches ufw. So the protection here is not the firewall but having no `ports` on the database at all, or the address `127.0.0.1` in `ports` if the port is needed only on the machine itself.

What `docker-compose.dev.yml` gives (from `docker compose config`):

```text
$ docker compose -f docker-compose.yml -f docker-compose.dev.yml config --format json   # ports кожного сервісу
postgres [{'host_ip': '127.0.0.1', 'target': 5432, 'published': '5432'}]
redis    [{'host_ip': '127.0.0.1', 'target': 6379, 'published': '6379'}]
api      None
nginx    [{'target': 80, 'published': '8091'}]
```

The comment in the output says "the ports of each service". Without `host_ip` a port listens on `0.0.0.0`, on all addresses of the machine, like `nginx`. With `127.0.0.1`, only on the machine itself.

## HTTPS { #https }

There is no TLS in the `nginx.conf` of the step: it listens only on `listen 80`. On a server HTTPS is a must: Telegram sends a webhook only to `https://`, and over http the admin password and the token in the `Authorization` header travel in plain text through every router between Dmytro and the server.

There are two typical ways.

**certbot on the server.** It gets a Let's Encrypt certificate; a `listen 443 ssl` block with `ssl_certificate` / `ssl_certificate_key` is added to `nginx.conf` (the files are mounted into the nginx container as a volume), plus a redirect from 80 to 443. The certificate is valid for 90 days, so certbot has to renew it on a schedule, and nginx has to reload it.

**Caddy in front of the stack.** A separate proxy that obtains and renews certificates itself. The stack listens on `HTTP_PORT`, Caddy listens on 80/443 and proxies to it.

After that `X-Forwarded-Proto $scheme` in nginx passes `https` to the application, and `TELEGRAM_WEBHOOK_URL=https://<domain>/api/telegram/webhook`. If Caddy terminates TLS, then for nginx the request comes over http, and Caddy has to set `X-Forwarded-Proto`.

## Updates and downtime { #update }

```bash
git pull && docker compose up -d --build --wait
```

??? question "Think: you changed one line in `news_hub/api.py` and ran this command. Which containers will Compose restart, and which will it leave alone?"
    Only those whose configuration or image changed. A code change gives a new `news_hub:11` image, and `migrate` and `api` run from it: Compose recreates them. `postgres`, `redis` and `nginx` come from other images and have the same configuration, so they keep running. Let's check.

A check: one line in `news_hub/api.py` (the version number) was changed in a copy of the step, and the same command was run while a `GET /api/news/count` request went through nginx every 0.5 s (request timeout 2 s):

```text
$ docker compose up -d --build --wait
 news_hub:11  Built
 Container nh11book-postgres-1  Running
 Container nh11book-redis-1  Running
 Container nh11book-migrate-1  Recreated     ← нова версія: міграції знову, один раз
 Container nh11book-api-1  Recreated
 Container nh11book-nginx-1  Running
 …
 Container nh11book-api-1  Healthy
 Container nh11book-nginx-1  Healthy

$ sort poll.txt | uniq -c                 # коди відповідей за час оновлення
      2 000
     17 200
     10 502
перший не-200 → останній не-200: 9,4 с
```

In the output, `нова версія: міграції знову, один раз` means "new version: migrations again, once", and the last line says "first non-200 → last non-200: 9.4 s". What we see here:

- **Only what changed is restarted**: `postgres`, `redis`, `nginx` are `Running`, `migrate` and `api` are `Recreated`, because the image changed.
- **Migrations again, but with no changes.** `alembic upgrade head` on a database that already has all the migrations does nothing and exits with code 0. A new migration in the code would run exactly here, once, before the new `api`.
- **Downtime of ~9 s**: while the old `api` is stopping and the new one is not ready yet, nginx answers `502`; two requests that fell exactly on the stop did not get an answer within 2 s (`000`).

With no downtime you need two copies restarted one at a time, or a new stack next to the old one and a switch in nginx (blue-green). For a learning project a few seconds are an acceptable price for simplicity.

## Several copies of the API { #replicas }

News Hub keeps the rate limit, the cache and the statuses of background tasks in Redis (step 4), not in the memory of a process. So the API can run in several copies:

```bash
docker compose up -d --scale api=2 --wait
```

```text
 Container nh11book-api-1  Healthy
 Container nh11book-api-2  Healthy
```

??? question "Think: the second copy is healthy. Will nginx start splitting requests between the two copies right away?"
    No. In `upstream news_hub_api { server api:8000; }` nginx turned the name `api` into an address **once, at startup**, when there was one copy. It does not know about the second one until it reloads the configuration.

A check: four login attempts, counting which copy received them (by each one's log):

```text
401 401 401 401
api-1: 4  api-2: 0
```

All of them went to the first copy. Reload the configuration:

```bash
docker compose exec nginx nginx -s reload        # nginx asks Compose DNS again: api → 2 addresses
```

After that 40 sequential requests split `api-1: 21, api-2: 19`, and 40 simultaneous ones `20 / 20`. And the login limit is **one for both copies**:

```text
$ for i in $(seq 1 12); do curl … -X POST localhost:8091/api/admin/token …; done
401 401 401 401 401 429 429 429 429 429 429 429
api-1: 6, api-2: 6
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1
```

The requests split evenly, and the sixth attempt is `429`: there is one counter, in Redis.

??? question "Think: what if the rate limit lived in a Python dictionary inside the process?"
    Each copy would count its own five attempts. With two copies the attacker would have ten attempts instead of five, with N copies 5·N. The protection would get weaker exactly when you scale the application. Shared state between copies lives only in Redis or a database.

!!! note "Why a short series can go to one copy"
    nginx has several worker processes (`worker_processes auto`, by the number of cores, 16 in this run), and each has its own
    round-robin counter. The first 12 login attempts right after `reload` in this run all landed on `api-1`; the next
    forty requests split 21 / 19, and another 12 login attempts 6 / 6. Over a longer series the distribution evens out.

This is exactly where you see why `migrate` is separate: `--scale api=2` creates two copies of `api`, and the migrations run once, before them ([section 1](startup_order.md#release)).

## Where to run it { #where-to-run }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0["application ready<br>to publish"]
    Q1{"do you want to run<br>the server yourself?"}
    Q2{"dozens of servers,<br>autoscaling, no downtime?"}
    P["PaaS: Render, Fly.io, Railway<br>image + managed database"]
    C["VPS + Docker Compose<br>this step"]
    K["Kubernetes"]
    Q0 --> Q1
    Q1 -- "no" --> P
    Q1 -- "yes" --> Q2
    Q2 -- "no" --> C
    Q2 -- "yes" --> K

    class Q0 step
    class Q1,Q2 decision
    class C success
    class P,K step
```

The same image suits all three: PaaS and Kubernetes run a container with the same environment variables and health checks (`/health` is alive, `/health/ready` is ready). Compose on one server is the simplest option, where every part of the system is visible. What changes when someone else manages the server is covered in [step 15](../15_cloud/index.md).

## The rule { #rule }

!!! tip "Rule"
    Only the proxy is exposed (80/443); the database and Redis have no `ports`, because Docker opens ports bypassing the firewall. Secrets are in `.env` with permissions 600. An update is `git pull && docker compose up -d --build --wait`, and a "green" command means "it works". Copies of the API are possible only when all shared state (limits, cache, tasks) is in Redis or a database, not in the memory of a process.

**Documentation:** [Docker: packet filtering and firewalls](https://docs.docker.com/engine/network/packet-filtering-firewalls/), [certbot](https://certbot.eff.org/).

## Summary { #summary }

- The server: a separate user, key login, a firewall on 22/80/443, `.env` with permissions 600.
- Docker publishes ports bypassing ufw: the database and Redis are protected by having no `ports`; dev ports are only on `127.0.0.1`, in a separate file.
- HTTPS is a must (the Telegram webhook, passwords and tokens): certbot with `listen 443 ssl`, or Caddy in front of the stack.
- `git pull && docker compose up -d --build --wait` restarts only what changed; the downtime is seconds (~9 s in the check).
- `--scale api=2` works because the state is in Redis; after scaling, run `nginx -s reload`.

## Check yourself { #self-check }

1. Why does `ufw deny 5432` not protect a database with `ports: ["5432:5432"]`?
2. What will `docker compose up -d --build --wait` recreate after a change in one `.py` file?
3. After `--scale api=2` all requests go to `api-1`. Why, and what should you do?
4. Why did the login limit stay at "5 attempts" although there are two copies of the API?

??? success "Answers"
    1. Docker writes its own iptables rules for published ports, and they fire before ufw. The protection is not to publish the port at all, or to publish it on `127.0.0.1`.
    2. `migrate` and `api` (they come from the `news_hub:11` image, which changed). `postgres`, `redis`, `nginx` are `Running` and left alone.
    3. nginx resolved the address of the name `api` at startup, when there was one copy. `docker compose exec nginx nginx -s reload`, and it asks the Compose DNS again.
    4. The counter is in Redis (`rate:login:10.28.0.1`), shared by both copies. In the check 12 attempts split 6 / 6, and `429` came from the sixth.

**Next:** [Postgres Backup in Docker: pg_dump, Restore and a Check](backup_restore.md): what to do when the data is gone.
