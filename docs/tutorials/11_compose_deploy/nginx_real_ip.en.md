---
title: "nginx X-Forwarded-For and uvicorn: Get the Real Client IP"
description: "Why an app behind nginx sees one address for everyone and how to get the real IP: X-Forwarded-For with remote_addr, FORWARDED_ALLOW_IPS and spoofing."
---

# nginx X-Forwarded-For and uvicorn: Get the Real Client IP

**In short.** Behind nginx the application sees the address of nginx, not of the client. Write `proxy_set_header X-Forwarded-For $remote_addr;` in nginx and let uvicorn trust only the nginx address with `FORWARDED_ALLOW_IPS`. Do not set it to `*`: then anyone can fake their address and get around the login limit.

> Step 11 · section 2 of 6. Code: [`nginx/nginx.conf`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/nginx/nginx.conf), [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/11_compose_deploy/docker-compose.yml) (the `api` and `nginx` services, the networks).
> Earlier steps: rate limit in [step 4](../04_middleware_redis/index.md), admin login in [step 8](../08_security/index.md). An example to run: [`examples/compose_deploy/forwarded_for.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/forwarded_for.py).

!!! tip "Interactive diagram"
    [A request in production: nginx → api → PostgreSQL / Redis, healthcheck and startup order](../../interactive/compose_request_flow.html){ target=_blank }

> **What you will take away from this section.** You will put nginx in front of the API and understand why after that the application "sees" only one client: nginx itself. You will see how one header gets around the password brute-force protection, and you will close this hole with two layers: overwriting in nginx and trusting only nginx in uvicorn.

## The task { #task }

Dmytro is the admin of News Hub. He logs in at `POST /api/admin/token` with his password. Somebody else is trying passwords at the very same login. Since step 8 a rate limit protects against this: five failed attempts from **one address** in five minutes, and after that `429`.

Now nginx stands in front of the API: it accepts connections from outside, and the API itself is not exposed. The rate limit must still count the attempts of **every client separately**: the attacker must hit `429`, and Dmytro must be able to log in as usual.

This is how the rate limit determines the "client":

```python title="news_hub/middleware.py (fragment)"
LOGIN_RATE_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "5"))         # step 8: login attempts per window
LOGIN_RATE_WINDOW = int(os.getenv("LOGIN_RATE_WINDOW", "300"))     # seconds
...
def rate_client(request: Request) -> str:
    """Whose request this is for the limit: the client address, or a person if a verified token says so (step 9)."""
    address = request.client.host if request.client else "unknown"
    ...
        key = f"rate:{action}:{client}"
```

The key in Redis is `rate:login:<client address>`, and the address is `request.client.host`: whoever opened the TCP connection to uvicorn.

??? question "Think: nginx and the API are two different containers. Who opens the TCP connection to uvicorn when Dmytro logs in through nginx?"
    nginx. Dmytro opens a connection to nginx, and nginx opens **its own**, separate connection to `api:8000`. For uvicorn the client is nginx. So `request.client.host` is the address of nginx, the same for Dmytro, for the attacker and for everyone else.

## Idea: a guard at the door and a visitor pass { #idea }

Imagine an office building. At the entrance there is a guard (nginx). The guard sees every visitor face to face and writes the visitor's name on a pass. The employees inside (the API) do not see the visitors themselves, only the passes.

- If the employees **do not read** the passes, then for them every visitor is "from the guard". This is problem 1 below.
- If the employees believe **any** pass, a visitor brings their own, written at home: "I am the director". And the guard only **adds** a name underneath, without crossing out what was brought. This is problem 2.
- The right way: the guard **crosses out** everything the visitor brought and writes their own (`$remote_addr`, what the guard sees personally). And the employees trust a pass **only from the hands of their own guard**. Someone who walked past the guard (through the back door) gets no trust for their pass: they are seen as they are.

The pass is the `X-Forwarded-For` header. The list of "whose passes to believe" is `FORWARDED_ALLOW_IPS` in uvicorn.

## First, plain Python { #plain-python }

First, without nginx and without uvicorn. The script [`forwarded_for.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/compose_deploy/forwarded_for.py) tries three ways to determine the client: by the connection only (peer), "trust everyone" (the leftmost address of the header) and "trust only nginx" (the header only from nginx, and from it the rightmost address that we do not trust):

```python title="examples/compose_deploy/forwarded_for.py (part 1)"
NGINX = "10.28.0.10"

def peer_only(peer: str, xff: str) -> str:
    return peer                                                  # ignore the header

def trust_all(peer: str, xff: str) -> str:
    return xff.split(",")[0].strip()                             # the leftmost one: "as written"

def trust_proxy(peer: str, xff: str, trusted: set[str]) -> str:
    if peer not in trusted:
        return peer                                              # not the proxy: do not trust the header
    for address in reversed([a.strip() for a in xff.split(",")]):
        if address not in trusted:
            return address                                       # the rightmost one we do not trust
    return peer
```

```text
$ python examples/compose_deploy/forwarded_for.py
--- 1. простий Python
Олена через nginx: peer=10.28.0.10, X-Forwarded-For: 93.184.216.34
    лише peer → 10.28.0.10     вірити всім → 93.184.216.34  вірити лише nginx → 93.184.216.34
зловмисник через nginx, nginx ДОПИСУЄ: peer=10.28.0.10, X-Forwarded-For: 6.6.6.6, 203.0.113.66
    лише peer → 10.28.0.10     вірити всім → 6.6.6.6        вірити лише nginx → 203.0.113.66
зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ: peer=10.28.0.10, X-Forwarded-For: 203.0.113.66
    лише peer → 10.28.0.10     вірити всім → 203.0.113.66   вірити лише nginx → 203.0.113.66
зловмисник напряму на api:8000: peer=10.28.0.3, X-Forwarded-For: 6.6.6.6
    лише peer → 10.28.0.3      вірити всім → 6.6.6.6        вірити лише nginx → 10.28.0.3
```

In this output the three columns are "peer only", "trust everyone" and "trust only nginx"; `ДОПИСУЄ` means "appends", `ПЕРЕЗАПИСУЄ` means "overwrites", `зловмисник` is "attacker" and `напряму` is "directly". The attacker is `203.0.113.66`, and `6.6.6.6` is what the attacker wrote into the header. The script labels the honest client "Olena": Dmytro's mum and Dmytro himself come in through nginx in the same way, and for nginx it is the same case.

??? question "Think: which column is correct in all four rows? And what is wrong with the other two?"
    Only "trust only nginx". "Peer only" sees everyone who goes through nginx as `10.28.0.10`: the honest client and the attacker become one person. "Trust everyone" returns the made-up `6.6.6.6` in two rows out of four: the attacker chooses who to be for the rate limit.

    But even "trust only nginx" gives the right answer in the "nginx APPENDS" row only because the function takes the **rightmost** address. Another reader of the header (a log, another server) may take the leftmost one. So it is better for nginx not to append but to **overwrite**: then there is one address in the header, and there is nothing to get wrong.

uvicorn can do the same: its `ProxyHeadersMiddleware` reads `X-Forwarded-For` from the addresses in the `FORWARDED_ALLOW_IPS` list. The second part of the script runs the same four cases through the real middleware of uvicorn 0.58:

```text
--- 2. uvicorn ProxyHeadersMiddleware: request.client.host
FORWARDED_ALLOW_IPS=127.0.0.1
    Олена через nginx                          → 10.28.0.10
    зловмисник через nginx, nginx ДОПИСУЄ      → 10.28.0.10
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 10.28.0.10
    зловмисник напряму на api:8000             → 10.28.0.3
FORWARDED_ALLOW_IPS=*
    Олена через nginx                          → 93.184.216.34
    зловмисник через nginx, nginx ДОПИСУЄ      → 6.6.6.6
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 203.0.113.66
    зловмисник напряму на api:8000             → 6.6.6.6
FORWARDED_ALLOW_IPS=10.28.0.10
    Олена через nginx                          → 93.184.216.34
    зловмисник через nginx, nginx ДОПИСУЄ      → 203.0.113.66
    зловмисник через nginx, nginx ПЕРЕЗАПИСУЄ  → 203.0.113.66
    зловмисник напряму на api:8000             → 10.28.0.3
```

The three blocks are the three columns of the plain Python version. The default value (`127.0.0.1`) is "peer only", `*` is "trust everyone", and the nginx address is "trust only nginx". Now let's check the same on the real stack.

## Problem 1: every client is nginx { #all-are-nginx }

Behind nginx, it is **nginx** that opens the connection to the API. It passes the real address in the `X-Forwarded-For` header, and uvicorn can take it from there, but only from addresses in the `FORWARDED_ALLOW_IPS` list. By default it contains `127.0.0.1`, while nginx in Compose is another container with another address.

A check: `FORWARDED_ALLOW_IPS=127.0.0.1` (the default), three failed login attempts through nginx:

```text
401 401 401
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.10                    ← адреса контейнера nginx
```

The comment in the output says "the address of the nginx container". For the application all clients are one address. One attacker, five wrong passwords, and **nobody**, Dmytro included, can log in for five minutes.

## Problem 2: "trust everyone" leaves no limit at all { #trust-all }

The first thing that comes to mind is `FORWARDED_ALLOW_IPS=*`. And in nginx people habitually write `$proxy_add_x_forwarded_for`, which **appends** the address to what the client sent. A check: eight attempts, and in each one the client sends `X-Forwarded-For: 10.66.0.<number>` itself:

```bash
for i in $(seq 1 8); do
  curl -s -o /dev/null -w "%{http_code} " -X POST localhost:8091/api/admin/token \
       -H 'Content-Type: application/json' -H "X-Forwarded-For: 10.66.0.$i" \
       -d '{"username":"admin","password":"guess'$i'"}'
done
```

```text
401 401 401 401 401 401 401 401          ← 429 так і не настав
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.66.0.1
rate:login:10.66.0.2
rate:login:10.66.0.3
rate:login:10.66.0.4
rate:login:10.66.0.5
rate:login:10.66.0.6
rate:login:10.66.0.7
rate:login:10.66.0.8
```

The comment in the output says "`429` never came". The client writes itself any "address" it likes, and every attempt comes from a "new IP". The password brute-force protection is bypassed with one header.

??? question "Think: the limit in step 8 is five attempts per address. How many attempts in five minutes does an attacker get with this configuration?"
    As many as they like: every attempt comes from a new "address", and each address has its own counter with a one in it. Step 8 also has a second counter, failures per **name** (`LOGIN_FAIL_LIMIT`, `login:fail:…`), and it does not depend on the address. Sooner or later it will close the login as `admin`, but then for everyone, Dmytro included. The per-address limit is needed precisely so that the attacker hits the wall first, not everyone together.

## The change: nginx overwrites, uvicorn trusts only nginx { #change }

Two things together. In nginx, **overwrite** the header with the address of whoever connected to nginx:

```nginx title="nginx/nginx.conf (main part)"
upstream news_hub_api {
    server api:8000;
}

server {
    listen 80;
    server_name _;

    client_max_body_size 1m;          # the API takes JSON, not files
    server_tokens off;                # no nginx version in the Server header and on error pages

    # The application sets the security headers itself (middleware.SecurityHeadersMiddleware); we do not repeat them here.
    # HSTS (Strict-Transport-Security) belongs only in a `listen 443 ssl` block, once there is TLS: it has no effect over http.

    # A check of nginx itself (Compose healthcheck): does not depend on the API
    location = /nginx-health {
        access_log off;
        return 200 "ok\n";
    }

    # WebSocket of the live feed (step 9): /ws/news, the same address headers plus Upgrade/Connection
    location /ws/ {
        proxy_pass http://news_hub_api;
        proxy_http_version 1.1;
        proxy_set_header Upgrade           $http_upgrade;
        proxy_set_header Connection        "upgrade";
        ...
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_read_timeout 3600s;         # the connection lives long; close it after more than an hour of silence
    }

    location / {
        proxy_pass http://news_hub_api;
        proxy_http_version 1.1;
        proxy_set_header Host              $http_host;
        # The real client IP: we OVERWRITE it, we do not append ($proxy_add_x_forwarded_for):
        # otherwise the client sends "X-Forwarded-For: anything" itself and bypasses the login rate limit (step 8).
        proxy_set_header X-Forwarded-For   $remote_addr;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 65s;           # the Telegram webhook waits up to 60 s for the answer
    }
}
```

`$remote_addr` is the address of whoever opened the connection to **nginx**, that is, the real client. `proxy_set_header X-Forwarded-For $remote_addr` replaces any header that came from the client with this single address.

In Compose, a fixed address for nginx and trust for it alone:

```yaml title="docker-compose.yml (fragment)"
  api:
    environment:
      <<: *app-env
      # Whom to trust in X-Forwarded-For: only nginx (the fixed address below). Otherwise the client IP gets forged.
      FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}
    networks: [backend, edge]

  nginx:
    ports:
      - "${HTTP_PORT:-80}:80"
    networks:
      edge:
        ipv4_address: ${NGINX_IP:-172.28.0.10}    # the same variable as FORWARDED_ALLOW_IPS in api

networks:
  backend: {}                      # api, database, Redis, migrations, bot
  edge:                            # nginx ↔ api
    ipam:
      config:
        # Taken on this machine (Pool overlaps…): set EDGE_SUBNET and NGINX_IP in .env, do not edit the files
        - subnet: ${EDGE_SUBNET:-172.28.0.0/24}
```

??? question "Think: why does nginx need a fixed address? Can't we just write `FORWARDED_ALLOW_IPS: nginx`?"
    uvicorn compares the address of the connection with the addresses in the list, not with names. Docker hands out container addresses itself, and after a restart the address may change. That is why the `edge` network has a given subnet, and nginx has a permanent `ipv4_address` in it. `FORWARDED_ALLOW_IPS` gets the same address.

The nginx address is written once, in the `NGINX_IP` variable, and both `FORWARDED_ALLOW_IPS` and `ipv4_address` take it from there, so they cannot drift apart. By default the `edge` network is `172.28.0.0/24`, and nginx is `172.28.0.10`.

If another Docker network already occupies this subnet on the machine, the startup fails before the first container. That is what happened on the machine where this page was checked (it already had a `172.28.0.0/16` network):

```text
$ docker compose up -d --wait
 Network nh11book_edge  Creating
 Network nh11book_edge  Error
failed to create network nh11book_edge: Error response from daemon: invalid pool request: Pool overlaps with other one on this address space
```

Then you set both variables together in `.env`; `NGINX_IP` must lie inside `EDGE_SUBNET`:

```bash title=".env (fragment)"
EDGE_SUBNET=10.28.0.0/24
NGINX_IP=10.28.0.10
```

`docker-compose.yml` does not change. Without the variables `docker compose config` shows the same `172.28.0.10` and `172.28.0.0/24`. How to find who has taken the subnet is in [Common mistakes](checkpoint.md#mistakes).

uvicorn reads `FORWARDED_ALLOW_IPS` itself (it is the environment variable for the `--forwarded-allow-ips` option), and reading proxy headers is on by default. The application code did not have to change: `request.client.host` simply becomes the real address.

```mermaid
sequenceDiagram
    participant C as client
    participant N as nginx 172.28.0.10
    participant U as uvicorn (api)
    participant R as Redis
    Note over C,R: before: $proxy_add_x_forwarded_for + FORWARDED_ALLOW_IPS=*
    C->>N: X-Forwarded-For: 10.66.0.1 (made up)
    N->>U: X-Forwarded-For: 10.66.0.1, client address
    Note over U: trusts everyone → client = the leftmost one, the made-up one
    U->>R: INCR rate:login:10.66.0.1
    Note over C,R: after: nginx overwrites, uvicorn trusts only nginx
    C->>N: X-Forwarded-For: 10.66.0.1 (made up)
    N->>U: X-Forwarded-For: client address ($remote_addr)
    U->>U: connection from 172.28.0.10, which is in FORWARDED_ALLOW_IPS
    U->>R: INCR rate:login:client address
```

How uvicorn picks the client address (step by step, for a request with the step code):

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. client → nginx"]
        direction LR
        A1["TCP from the client"] --> B1["client's header<br>X-Forwarded-For: 10.66.0.1"]
    end
    subgraph S2 ["2. nginx → api"]
        direction LR
        A2["proxy_set_header<br>X-Forwarded-For $remote_addr"] --> B2["header replaced<br>with the client address"]
    end
    subgraph S3 ["3. uvicorn: who is the connection from?"]
        direction LR
        A3{"connection address<br>in FORWARDED_ALLOW_IPS?"} -- "yes" --> B3["take the address<br>from X-Forwarded-For"]
        A3 -- "no" --> C3["header is ignored<br>client = connection address"]
    end
    subgraph S4 ["4. middleware"]
        direction LR
        A4["request.client.host"] --> B4["INCR rate:login:address"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,A2,A4 step
    class B1 warning
    class B2,B3,B4 success
    class A3 decision
    class C3 step
```

## The result { #result }

The same attempts with a made-up `X-Forwarded-For`, through nginx, with the step code, seven times:

```text
401 401 401 401 401 429 429
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1                     ← справжня адреса клієнта
$ curl -X POST localhost:8091/api/admin/token … (правильний пароль, з того самого комп'ютера)
{"detail":"забагато запитів: 5 за 300 с; спробуй через 299 с"}
```

In the output, `справжня адреса клієнта` means "the real client address", `правильний пароль, з того самого комп'ютера` means "the right password, from the same computer", and the response says "too many requests: 5 per 300 s; try again in 299 s".

??? question "Think: the requests came from the same computer where Docker runs. Why is the “real address” `10.28.0.1` and not `127.0.0.1`?"
    A request to `localhost:8091` reaches nginx through Docker port forwarding, and for nginx it arrives from the **gateway** of the `edge` network, the first address of the subnet `10.28.0.0/24`. With the default subnet it would be `172.28.0.1`. On a server this will be the public IP of the client.

The made-up `10.66.0.x` addresses did not reach Redis at all, and the right password from **this** address also waits five minutes, as it should: passwords were being guessed from this address.

Another client, a separate container in the `edge` network (say, Dmytro from another computer), logs in through nginx at the same time without any trouble, even though it also sends a made-up header:

```text
$ docker run --rm --network nh11book_edge curlimages/curl:8.11.1 sh -c '…'
    inet 10.28.0.3/24 brd 10.28.0.255 scope global eth0
{"access_token":"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdW…
```

And what if the same container goes **past nginx**, straight to `api:8000`, and puts in the header itself?

```text
$ curl -X POST http://api:8000/api/admin/token -H "X-Forwarded-For: 10.77.0.$i" …   # ×3
401 401 401
$ docker compose exec redis redis-cli --scan --pattern 'rate:*'
rate:login:10.28.0.1
rate:login:10.28.0.3                     ← заголовок проігноровано: 10.28.0.3 — не nginx
```

The comment in the output says "the header is ignored: `10.28.0.3` is not nginx". In the uvicorn log the client address is already the substituted one, with port `0` (nginx does not pass the client port):

```text
INFO:     10.28.0.1:0 - "GET /api/news/count HTTP/1.1" 200 OK
```

## Two layers, each closes its own hole { #two-layers }

??? question "Think: if uvicorn trusts only nginx, why also overwrite in nginx? And the other way round: if nginx overwrites, why limit the trust of uvicorn?"
    Each layer closes its own hole. **Trusting only nginx** closes the direct bypass: whoever reaches `api:8000` past nginx (another container in the network, a port opened by mistake) cannot claim to be anyone they like. **Overwriting in nginx** guarantees that one address reaches the API, the one nginx saw, and no reader of the header will take a made-up one. The check below covers all combinations.

All combinations were checked on uvicorn 0.58 (the version from the image; `requirements.txt` has `uvicorn[standard]>=0.30`). For each row there were seven attempts through nginx with a made-up header and three attempts directly to `api:8000`:

| nginx | `FORWARDED_ALLOW_IPS` | Through nginx, made-up header | Directly to `api:8000`, made-up header |
|---|---|---|---|
| `$remote_addr` (step code) | nginx only | `401 ×5, 429 ×2`, the key is the real address | ignored, the key is the real address |
| `$proxy_add_x_forwarded_for` | nginx only | `401 ×5, 429 ×2`, the key is the real address | ignored |
| `$remote_addr` | `*` | `401 ×5, 429 ×2`, the key is the real address | **`rate:login:10.77.0.1`, `.2`, `.3`: bypass** |
| `$proxy_add_x_forwarded_for` | `*` | **8 × `401`, 8 different keys: bypass** | **bypass** |
| any | `127.0.0.1` (default) | the key is the nginx address: all clients are one | — |

- **Trusting only nginx** closes the direct bypass (the third row shows what happens without it).
- **Overwriting in nginx** guarantees one address in the header. Even with an appended list, uvicorn takes the rightmost address it does not trust, so the second row works too. But then you no longer rely on the configuration but on the behaviour of a particular version; other readers of the header (logs, `X-Real-IP`, another server instead of uvicorn) may take the leftmost one, the made-up one.

That is why the step code has both layers.

## The rest of `nginx.conf` { #nginx-rest }

Every line of `nginx.conf` has its reason. Let's go through them.

**`upstream news_hub_api { server api:8000; }`.** `api` is the service name in the `edge` network. nginx resolves the address behind this name **once, at startup**: it will not see a new copy of `api` until `nginx -s reload` ([section 5](deploy.md#replicas)).

**`proxy_set_header Host $http_host`.** Pass `Host` together with the port, the way the client sent it. `$host` drops the port: an application that compares `Origin` with `Host` (CSRF in Django) behind nginx on port 8080 would reject every form.

**`X-Forwarded-Proto $scheme`.** `http` or `https`, so that the application behind the proxy knows how people reached it ([HTTPS](deploy.md#https)).

**`client_max_body_size 1m`.** nginx rejects a body larger than 1 MB (`413`), before Python. The application has the same limit since step 8 (`max_body_size`), but nginx does not even let such a request reach uvicorn. `max_length` in Pydantic is checked later still, after the body has been read.

**`server_tokens off`.** Without it nginx writes its version into the `Server: nginx/1.x.y` header and onto error pages (`502`, `413`), a hint about which known vulnerabilities of exactly this version to try. With it you get just `Server: nginx`:

```text
$ curl -sI localhost:8091/nginx-health | grep -i server
Server: nginx
```

The smoke test of [step 12](../12_ci_cd/what_to_check.md) checks the same thing.

**There are no security headers in nginx.** `X-Content-Type-Options`, `X-Frame-Options` and CSP are set by the application ([step 8](../08_security/admin_jwt.md#security-headers)), so they are the same with and without nginx, in tests and on the server. Repeating them with `add_header` in nginx would mean having two places that drift apart over time.

**No HSTS.** A browser honours `Strict-Transport-Security` only over `https`; its place is the `listen 443 ssl` block of whoever terminates TLS ([HTTPS](deploy.md#https)).

**`proxy_read_timeout 65s`.** The Telegram webhook waits up to 60 s for an answer, so nginx must not cut it off earlier.

**`location /ws/`.** The WebSocket of the live feed from step 9. Without `proxy_http_version 1.1` and the `Upgrade`/`Connection` headers nginx would turn the handshake into an ordinary request, and the browser would get `400` instead of `101 Switching Protocols`. `proxy_read_timeout 3600s`: the connection lives long; the server sends a ping every 25 s, so more than an hour of silence means the client is gone.

**`location = /nginx-health`.** The healthcheck of nginx itself, which does not depend on the API: otherwise nginx would become "unhealthy" every time the API restarts.

**Two networks are protection too.** The database and Redis are only in `backend`, nginx only in `edge`. Even if nginx is broken into, there is no route from it to `postgres:5432`, and the database and Redis have no exposed ports at all.

## The rule { #rule }

!!! tip "Rule"
    Behind a proxy the client address is a header, and anyone can write a header. The proxy **overwrites** `X-Forwarded-For` with the address it sees itself (`$remote_addr`), and the application trusts this header **only from the address of its own proxy** (`FORWARDED_ALLOW_IPS`), never `*`.

**Documentation:** [nginx `ngx_http_proxy_module`](https://nginx.org/en/docs/http/ngx_http_proxy_module.html), [nginx variables](https://nginx.org/en/docs/varindex.html), [uvicorn settings: `--proxy-headers`, `--forwarded-allow-ips`](https://www.uvicorn.org/settings/), [Compose networks](https://docs.docker.com/reference/compose-file/networks/).

## Summary { #summary }

- Behind a proxy `request.client.host` is the proxy address. Without settings, all clients are one person for the rate limit.
- The proxy passes the real address in `X-Forwarded-For`, but the client can write this header too.
- `FORWARDED_ALLOW_IPS=*` and an appended header (`$proxy_add_x_forwarded_for`) let an attacker choose any address, and the login limit stops working.
- The right way is two layers: nginx overwrites the header (`$remote_addr`), uvicorn trusts only the nginx address (`FORWARDED_ALLOW_IPS=${NGINX_IP}`), and the nginx address is fixed and written in one place.
- The rest of `nginx.conf`: `Host $http_host`, `client_max_body_size`, `server_tokens off`, the WebSocket location, its own `/nginx-health`; the two networks cut nginx off from the database.

## Check yourself { #self-check }

1. What will be in the rate limit key if you forget to set `FORWARDED_ALLOW_IPS`?
2. How does `$remote_addr` differ from `$proxy_add_x_forwarded_for`?
3. Why is `NGINX_IP` one variable for two places?
4. Someone got into the Docker network and calls `api:8000` directly with a made-up header. What protects the login limit?

??? success "Answers"
    1. The nginx address (`rate:login:10.28.0.10` in the check): by default uvicorn trusts only `127.0.0.1` and ignores the header from nginx. All clients share one counter.
    2. `$remote_addr` is only the address of whoever connected to nginx. `$proxy_add_x_forwarded_for` is what the client sent plus this address after a comma: the client's made-up value stays in the header.
    3. `FORWARDED_ALLOW_IPS` in `api` and `ipv4_address` in `nginx` must match. With one variable they cannot drift apart, even when the address has to be changed because of a taken subnet.
    4. Trusting only nginx: the connection does not come from `NGINX_IP`, so uvicorn ignores the header and sees the real address of the connection (`rate:login:10.28.0.3` in the check).

**Next:** [Secrets in `.env`](env_secrets.md): where the database password and the admin password hash come from.
