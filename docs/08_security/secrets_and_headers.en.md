---
title: "Security Headers, Secrets and HTTPS Setup for FastAPI"
description: "What to set up before running FastAPI in production: a strong secret and its rotation, security headers, allowed hosts, HTTPS behind nginx and login limits."
---

# Security Headers, Secrets and HTTPS Setup for FastAPI

**In short.** Create a random secret, for example with `secrets.token_urlsafe(32)`, and keep it in environment variables, not in the code. Add security headers, allow only your own hosts, set up trust in the proxy to see the real IP, do not write tokens to the log, and limit login attempts.

> **What you will take away from this chapter.** Passwords are hashed, tokens are signed, webhooks are checked, but all of this rests on a few lines in environment variables and on what stands **around** the code: nginx, response headers, logs, the counter of login attempts. You will see how a weak secret gets broken on someone else's laptop without a single request to the server, how to change a key without logging everyone out, which headers protect the user's browser, why an application behind nginx "sees" all clients from one address and how not to let a client choose its own IP, how tokens get into logs, and by which key to count login attempts. Code: [`examples/security/headers_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/headers_plain_demo.py) (plain Python) and [`examples/security/headers_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/headers_demo.py) (FastAPI, Starlette, uvicorn, PyJWT), versions: FastAPI 0.168.1, PyJWT 2.15, uvicorn 0.57.

## Story: the Secret from the Example { #story }

Dmytro is deploying News Hub to a server. The code has been checked by tests, the admin logs in and gets a JWT. To save time he copied `.env` from the example in the README:

```text
JWT_SECRET=change-me
```

In front of the server stands nginx, so in the application log all requests come from the address `172.28.0.10`. The login limit "5 attempts in 5 minutes from one address" fires after anybody's fifth attempt, and Dmytro "temporarily" allows uvicorn to trust the `X-Forwarded-For` header from everyone.

The attacker does not have to register. **One** token is enough for them, say, from an error log that somebody posted to a shared chat.

??? question "Think: the attacker has one real token of an ordinary user and no access to the server at all. What can they do if the secret is `change-me`?"
    Everything. An HS256 signature is checked **without the server**: a token and a candidate secret are enough. The attacker goes through words on their laptop for as long as they like, and no login limit sees it. Once the secret is found, they sign a new token with `role: admin` and any lifetime. The server accepts it as genuine: the signature is correct. What this looks like in code is [below](#plain-python).

And the "temporary" trust in `X-Forwarded-For` means that any client writes its own IP into the header, and the login limit no longer works. About this in the [section on proxies](#proxy).

## First, Plain Python { #plain-python }

Let us put JWT and FastAPI aside. A token is just "data + signature". We will make it with the standard library: the data is JSON in base64, the signature is the HMAC-SHA256 of the data with a key (HMAC is a "signature with a key": a hash that only someone who knows the key can compute; details in [Webhook Signature Verification in Python with HMAC](webhooks_and_signatures.md)).

```python title="headers_plain_demo.py (fragment)"
def sign(payload: dict, key: str) -> str:
    """A "data.signature" token: the data is base64 JSON, the signature is HMAC-SHA256 of the data."""
    body = b64(json.dumps(payload).encode())
    signature = b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def verify(token: str, key: str) -> bool:
    body, signature = token.split(".")
    expected = b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    return hmac.compare_digest(signature, expected)
```

First, where to get the key. The first thing that comes to mind is the `random` module, with the server start time as the seed (the number `random` starts its sequence from):

```python title="headers_plain_demo.py (fragment)"
started = int(time.time())
random.seed(started)                                          # a "random" key, the seed is the server start time
key_random = f"{random.getrandbits(128):032x}"
for guess_seed in range(started - 3600, started + 1):         # the attacker goes through the last hour
    ...
```

Then a key "like in the example" and one intercepted token:

```python title="headers_plain_demo.py (fragment)"
weak = "change-me"
token = sign({"sub": "olena", "role": "user"}, weak)          # one token the attacker has seen
wordlist = ["secret", "password", "admin", "jwt-secret", "change-me", "changeme"] + [f"key{n}" for n in range(20_000)]
for n, guess in enumerate(wordlist, 1):
    if verify(token, guess):
        forged = sign({"sub": "olena", "role": "admin"}, guess)
        ...
```

```text
--- 1. random — не для секретів: зерно з часу вгадується
   ключ з random: 87a8830a9e34…
   зловмисник відтворив ключ: перебрав 3601 зерен за останню годину
--- 2. підпис слабким ключем і перебір офлайн
   токен: eyJzdWIiOiAib2xlbmEiLCAicm9sZS…
   дані без ключа: {'sub': 'olena', 'role': 'user'}
   ключ знайдено за 5 спроб (0.0001 с): 'change-me'
   підроблений токен з role=admin проходить перевірку сервера: True
--- 3. скільки спроб на секунду і що дає secrets
   HMAC-SHA256 на одному ядрі Python: ≈ 881,997 спроб/с
   secrets.token_urlsafe(32): 43 символів, 256 біт
   перебрати 2**256 ключів з цією швидкістю: ≈ 4.2e+63 років
```

(In the output, `не для секретів` means "not for secrets", `зерно з часу вгадується` "a time-based seed can be guessed", `перебрав ... зерен` "went through ... seeds", `ключ знайдено за 5 спроб` "the key was found in 5 attempts", `підроблений токен` "forged token", `спроб/с` "attempts per second", `років` "years".)

??? question "Think: what hurts here? Name three things."
    1. **`random` is predictable.** It is a generator for simulations and games: knowing the seed, anyone can reproduce the sequence. A seed from the time means a few thousand options per hour, and going through them takes a moment. For secrets Python has the `secrets` module: it takes randomness from the operating system.
    2. **Checking a signature does not need the server.** The `verify` function is a few lines that the attacker runs at home: almost a million attempts per second on one Python core, and a graphics card thousands of times more. The login limit, logs, blocking: none of them sees offline guessing.
    3. **A found key is not "one token was read" but "we issue any tokens".** A forged token with `role=admin` passes the server's check, because it is signed with the same key.

    A long random key (`secrets.token_urlsafe(32)`, 256 bits) cannot be guessed: ≈ 4·10⁶³ years even at this speed. What protects a secret is not the "secrecy of the word" but the **number of options**.

The same happens with a JWT: it is the same "data.signature", only with a standard header. The same with PyJWT is below.

## The Problem { #problem }

Passwords are hashed, tokens are signed, webhooks are checked, and all of it rests on a few lines in environment variables. The secret `change-me` from the example is guessed offline in a few attempts. An application behind nginx sees all clients from one address, and if it trusts the `X-Forwarded-For` header, the client chooses its own IP and bypasses the login limit. `request.url_for` builds links from the `Host` that the attacker sent. The token from a password reset address ends up in the access log. These are not separate vulnerabilities of the code but the **setup around** it, what OWASP calls Security Misconfiguration ([API8](owasp_api_top10.md#api8)).

## Mental Model { #mental-model }

Imagine the application as an office in a business center. The guard at the entrance (nginx) checks passes and writes down who came. The reception (middleware) trusts the records of **its own** guard only, not the visitor's words "they let me in". The keys to the safe (secrets) do not lie on the table and are not shared "one for everyone". And pass numbers are not copied into the visitors' log.

A request goes through these layers:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    C["client"] --> N["nginx<br>TLS, X-Forwarded-*"]
    N --> P["ProxyHeaders<br>trust only nginx"]
    P --> T{"TrustedHost:<br>our Host?"}
    T -- "no" --> E400["400"]
    T -- "yes" --> L["login limit<br>IP + name"]
    L --> A["route<br>secrets from env"]
    A --> H["response +<br>security headers"]
    A -.-> LOG["log<br>without secrets"]

    class C,N,A step
    class P,L warning
    class T decision
    class E400 error
    class H,LOG success
```

The order matters: `ProxyHeadersMiddleware` is the **outer** one (in Starlette, the one added last), so that all the layers inside already see the real IP and scheme.

??? question "Think: why exactly the outer one? What happens if the login limit is outside and `ProxyHeadersMiddleware` inside?"
    Middleware runs from the outer to the inner. If the limit is outside, it sees the request **before** `ProxyHeadersMiddleware` has put in the client's real address, that is, with the address of nginx. All clients fall into one counter: anybody's five attempts block everyone. So the layer that fixes the address and scheme is the very first on the request's path.

Next, from simple to complex: first the secrets (code only), then the response headers, then `Host` and the proxy (code + infrastructure), logs, and finally the login limit, where you have to weigh one attack against another.

## Secrets { #secrets }

A **secret** is a value known only to the server (and possibly a trusted second party): the JWT signing key, the webhook signing key, the session cookie key. Unlike a person's password, nobody memorizes it, so it can and must be long and completely random.

### A Weak Secret Is Broken Offline { #weak-secret }

What we did by hand in [plain Python](#plain-python), now with PyJWT. An HS256 signature (HMAC-SHA256, the same as above) is checked without the server: having **one** token (from a log, from `localStorage`, from their own login), an attacker goes through secrets on their own machine for as long as they like. [`examples/security/headers_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/headers_demo.py):

```python title="headers_demo.py (fragment)"
token = jwt.encode({"sub": "olena", "role": "user"}, weak, algorithm="HS256")          # an intercepted token
for n, guess in enumerate(wordlist, 1):
    try:
        jwt.decode(token, guess, algorithms=["HS256"])
    except jwt.InvalidSignatureError:
        continue
    forged = jwt.encode({"sub": "olena", "role": "admin"}, guess, algorithm="HS256")
```

```text
--- 1. слабкий секрет JWT ламається офлайн
   PyJWT: InsecureKeyLengthWarning — The HMAC key is 9 bytes long, which is below the minimum rec…
   секрет знайдено за 5 спроб: 'change-me'; підроблено role=admin: admin
   secrets.token_urlsafe(32): 43 символів, 256 біт випадковості
```

(`слабкий секрет JWT ламається офлайн` means "a weak JWT secret is broken offline", `секрет знайдено за 5 спроб` "the secret was found in 5 attempts", `43 символів` "43 characters".)

??? question "Think: PyJWT did warn about the short key. Why is that not enough?"
    The warning (`InsecureKeyLengthWarning`) goes into a log and does not stop the application. Nobody reads the startup log, and the server honestly works with the key `change-me`. The defense is a check **at startup**: if the key is shorter than 32 characters, the application does not start and says what is wrong. News Hub does this ([below](#news-hub)).

- **A secret only from `secrets`**: `secrets.token_urlsafe(32)` gives 32 random bytes (256 bits). `random`, UUID, a "made-up word": no.
- **No default value.** `os.getenv("JWT_SECRET", "change-me")` in public code is a secret everyone knows. No variable means the application does not start ([Settings](../02_typing_and_pydantic/settings.md#startup)).
- **A separate secret for each purpose**: JWT signature, webhook signature, session cookie. A leak of one does not open the rest, and each can be changed separately.
- **PyJWT warns** about a key shorter than 32 bytes (`InsecureKeyLengthWarning`), but nobody reads warnings in a log. The length is checked at startup.

Where to keep them and how not to print them (`SecretStr`, `.env` outside git, `secrets_dir`): [Settings from the environment](../02_typing_and_pydantic/settings.md#secret). How secrets reach the container and CI: [step 11](../tutorials/11_compose_deploy/env_secrets.md) and [step 12](../tutorials/12_ci_cd/permissions_and_publish.md#secrets).

### Key Rotation through `kid` { #key-rotation }

**Rotation** is a planned replacement of a key: once a year, when an admin leaves, after a suspected leak. The JWT secret is changed on schedule or after a leak. If you simply replace it, everyone is logged out at once: old tokens are signed with the old key, and the new one does not accept them.

Smoother is like changing the locks at a building entrance: for a while both old and new keys work, then the old ones stop. For JWT this means several keys with names, and the name of the key in the token header (`kid`, key id).

```python title="headers_demo.py (fragment)"
keys = {"2026-10": secrets.token_urlsafe(32), "2026-11": secrets.token_urlsafe(32)}
CURRENT = "2026-11"


def verify(token: str) -> dict:
    kid = jwt.get_unverified_header(token).get("kid")       # the header is not checked yet: only choosing a key from OUR OWN dictionary
    if kid not in keys:
        raise jwt.InvalidTokenError(f"невідомий kid {kid!r}")
    return jwt.decode(token, keys[kid], algorithms=["HS256"])
```

```text
--- 2. ротація ключа JWT через kid
   під час ротації: старий → olena | новий → olena
   старий після видалення ключа: InvalidTokenError — невідомий kid '2026-10'
   kid=../../etc/passwd: InvalidTokenError — невідомий kid '../../etc/passwd'
```

(`під час ротації: старий → olena | новий → olena` means "during rotation: old → olena | new → olena", `старий після видалення ключа` "the old one after the key is removed", `невідомий kid` "unknown kid".)

- New tokens are signed with `CURRENT`; old ones are checked with their own key while it is in the dictionary. After the token lifetime the old key is deleted.
- **`kid` is data from the attacker** (the header is not checked yet). Only a lookup in your own dictionary: not a file path, not SQL, not a URL to download a key from.
- After a **leak** there is no smooth rotation: the old key is deleted at once, and everyone logs in again.

??? question "Think: why would an attacker need `kid=../../etc/passwd`?"
    If the server builds a path to a key file out of `kid` (`open(f"keys/{kid}")`), the attacker chooses **which file** the signature will be checked with. A file with known content (`/dev/null`, a system file), and they sign the token with that content as the key. The same with SQL (`SELECT key WHERE id = '{kid}'`): injection. The token header is read **before** the signature is checked, so it is ordinary untrusted input. In the example `kid` is only looked up in the server's own dictionary, and an unknown value gives `InvalidTokenError`.

!!! warning "A secret that got into git is compromised"
    Deleting the commit will not help: the history may already have been copied (forks, CI cache, local clones). The secret is changed, and the old one is considered known to everyone. Whoever knows the signing secret issues "real" tokens for anybody, with any `exp`, without any password.

## Security Headers { #security-headers }

So far we talked about the server. Now about the user's **browser**. **Security headers** are lines in the response with which the server tells the browser: "handle this response with care". It is like a "fragile, do not turn over" sticker on a parcel: it does not act on a robot courier (a script, a bot), but it protects a human courier (the browser) from typical mistakes.

A JSON API does not render HTML, but a browser may open the response: an error, a file, `/docs`. A few headers close whole classes of attacks. The simplest way is middleware:

```python title="headers_demo.py (fragment)"
@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if not request.url.path.startswith("/docs"):         # Swagger UI pulls scripts from a CDN: a strict CSP would break it
        response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        response.headers.setdefault("Cache-Control", "no-store")
    if request.url.scheme == "https":                    # HSTS only makes sense in an HTTPS response
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response
```

```text
--- 3. заголовки безпеки
   /api/me: {'x-content-type-options': 'nosniff', 'referrer-policy': 'no-referrer', 'content-security-policy': "default-src 'none'; frame-ancestors 'none'", 'cache-control': 'no-store'}
   /docs: CSP: None | зовнішні скрипти: ['https://cdn.jsdelivr.net']
   docs_url=None: /docs → 404 | /openapi.json → 404
```

(`заголовки безпеки` means "security headers", `зовнішні скрипти` "external scripts".)

What each header means in simple words:

- **`nosniff`**: "do not guess". Without it the browser may decide that JSON or text "looks like HTML" and execute a script inside.
- **CSP** (Content-Security-Policy) is a list of "where this page may load scripts, styles, images from". `default-src 'none'`: from nowhere; `frame-ancestors 'none'`: nobody may embed the page into an `<iframe>`.
- **HSTS** (HTTP Strict Transport Security): "go to this site only over HTTPS, even if the user typed `http://`". The browser remembers this for `max-age` seconds.
- **`Referrer-Policy`**: what the browser writes in the `Referer` header when the user goes from our page to someone else's. `no-referrer`: nothing.
- **`Cache-Control: no-store`**: "do not keep this response in a cache", neither in the browser nor on a proxy.

| Header | Against what | For a JSON API |
|---|---|---|
| `X-Content-Type-Options: nosniff` | the browser "guesses" the type and executes JSON/text as HTML or a script | always |
| `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'` | an API response opened as a page loads nothing and is not embedded into an `<iframe>` | always, except `/docs` |
| `Cache-Control: no-store` | responses with personal data and tokens in a proxy or browser cache | for authenticated responses |
| `Strict-Transport-Security` | the first `http://` request is intercepted before the redirect to HTTPS | only over HTTPS; start with a small `max-age` |
| `Referrer-Policy: no-referrer` | an address with a token goes in `Referer` to other sites | always |
| `X-Frame-Options: DENY` | clickjacking in old browsers | `frame-ancestors` in CSP replaces it |

**Clickjacking** is when another site shows your page in an invisible `<iframe>` on top of its own "Win a prize" button, and the user actually presses a button on your page.

??? question "Think: the output shows that `/docs` has no CSP. Is this a bug in the middleware?"
    No, a deliberate exception. Swagger UI, which shows `/docs`, loads scripts and styles from `https://cdn.jsdelivr.net`, as the "external scripts" line shows. `default-src 'none'` would forbid them, and instead of documentation there would be an empty page. So either an exception for `/docs` (as here) or your own copies of the Swagger UI files on your server. And in production the documentation is often switched off altogether, see the last line of the output: with `docs_url=None` and `openapi_url=None` both addresses give `404`.

- **`/docs` and CSP.** FastAPI's Swagger UI loads scripts and styles from `cdn.jsdelivr.net`; `default-src 'none'` will break it. Either an exception for `/docs`, as here, or your own copies of the files ([FastAPI — Custom Docs UI Static Assets](https://fastapi.tiangolo.com/how-to/custom-docs-ui-assets/)).
- **`/docs` in production** is a complete map of the API for anyone. For a public API this is fine; for an internal one, `docs_url=None, openapi_url=None` from the settings.
- **HSTS cannot be undone for `max-age`.** The browser remembers "HTTPS only" as long as it was told; a certificate mistake, and the site is unreachable. Start with minutes.
- **Set them in one place.** Headers added by nginx (`add_header`) and those added by the application are easy to double or lose; `setdefault` in the middleware does not overwrite existing ones.
- **`@app.middleware("http")` is not free.** Each such layer is a `BaseHTTPMiddleware` that wraps the response and changes when background tasks finish relative to it. Headers do not need the body, so in an application with `BackgroundTasks` it is better to set them with a pure ASGI middleware, as in News Hub below.

## `Host` and `TrustedHostMiddleware` { #trusted-host }

Every HTTP request contains a `Host` header, the name of the site the client is addressing (`Host: api.example.com`). One server can serve several sites and tells them apart by `Host`. But it is a **string from the client**: anything can be written there.

`request.url_for(...)` and `request.base_url` build an address from the `Host` header, and the client sends it:

```text
--- 4. Host-заголовок і TrustedHostMiddleware
   без TrustedHost, Host: evil.example → 200 {'link': 'http://evil.example/reset/t0k3n'}
   з TrustedHost,   Host: evil.example → 400 Invalid host header
   з TrustedHost,   Host: api.example.com → 200 {'link': 'http://api.example.com/reset/t0k3n'}
```

??? question "Think: the attacker will not receive the victim's email. How does the link `http://evil.example/reset/t0k3n` help them?"
    The victim receives the email, a real email from the real service, so they trust it and click the link. But the link leads to the attacker's domain, and the **real reset token** arrives at their server in the request path. The attacker then opens `https://api.example.com/reset/t0k3n` and sets their own password.

The attacker requests a password reset for the victim with `Host: evil.example`, and the victim gets an email with a real token pointing to the attacker's site. The defense has two layers: `TrustedHostMiddleware(allowed_hosts=["api.example.com"])` (`ALLOWED_HOSTS` in Django does the same, [the Django book](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/django_security_architecture_full/)), and addresses in emails taken from the settings, not from the request. `nginx` with `server_name _` passes any `Host` on.

## HTTPS and the Client's IP behind a Proxy { #proxy }

A **reverse proxy** is a server that stands in front of the application and receives all requests instead of it: nginx, a cloud load balancer. It terminates TLS (decrypts HTTPS), serves static files and passes the request on as ordinary HTTP. Like a secretary who takes calls and transfers them to the director: the director hears only the secretary's voice.

TLS is usually terminated by nginx (or the balancer), and the application receives ordinary HTTP from the proxy's address. The proxy passes the real address and scheme in the headers `X-Forwarded-For` (XFF, "for whom I am forwarding", the client's address) and `X-Forwarded-Proto` ("by which protocol the client came", `http` or `https`), and the client itself can send them too. uvicorn has `ProxyHeadersMiddleware`, which reads these headers **only from trusted addresses** (`--forwarded-allow-ips`, the variable `FORWARDED_ALLOW_IPS`; `127.0.0.1` by default):

```text
--- 5. за проксі: IP клієнта і схема
   ProxyHeaders не підключено             → {'client': '172.28.0.10', 'scheme': 'http'} HSTS: False
   напряму від клієнта, довіряємо nginx   → {'client': '203.0.113.7', 'scheme': 'http'} HSTS: False
   через nginx (172.28.0.10)              → {'client': '1.2.3.4', 'scheme': 'https'} HSTS: True
   trusted_hosts='*', напряму             → {'client': '1.2.3.4', 'scheme': 'https'} HSTS: True
   XFF «підробка, справжній» через nginx  → {'client': '198.51.100.9', 'scheme': 'https'}
```

In every line the client sends `X-Forwarded-For: 1.2.3.4` and `X-Forwarded-Proto: https`.

(In the output, `не підключено` means "not connected", `напряму від клієнта, довіряємо nginx` "directly from the client, we trust nginx", `через nginx` "through nginx", `напряму` "directly", `підробка, справжній` "forged, real".)

??? question "Think: in the second and fourth lines the client came directly, with the same headers. Why is the result different?"
    The difference is **whom** uvicorn trusts. In the second line only nginx (`172.28.0.10`) is trusted, and the request came from `203.0.113.7`: the headers were ignored, and the application sees the real connection address. In the fourth, `trusted_hosts="*"`: trust everyone. The client wrote `1.2.3.4` and `https` in the headers, and the application believed it. The `X-Forwarded-For` header is not a fact but a **claim** by whoever sent it; only your own proxy's claim can be believed.

- **Without proxy headers** all clients are `172.28.0.10` (nginx): one limit counter for everyone.
- **We trust only nginx**: a client that came directly achieved nothing with its "address".
- **`trusted_hosts="*"`**: the forgery works, anyone chooses their own IP and scheme. This is how the login limit is bypassed (a walkthrough on a real Compose setup is in [step 11](../tutorials/11_compose_deploy/nginx_real_ip.md#trust-all)).
- **The chain `1.2.3.4, 198.51.100.9`**: uvicorn goes right to left and takes the first address that is **not** a trusted proxy. So even if the proxy appends the address to the client's header, the result is correct, as long as only your own proxy is trusted.

### Step by Step: Where `ProxyHeadersMiddleware` Takes the Address From { #proxy-trace }

The last line of the output: the client `198.51.100.9` sent `X-Forwarded-For: 1.2.3.4`, nginx (`172.28.0.10`) appended the real address:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. who connected"]
        direction LR
        a1["connection from<br>172.28.0.10"] --> a2{"address among<br>trusted ones?"}
        a2 -- "no" --> a3["ignore the headers<br>client = connection address"]
    end
    subgraph S2 ["2. X-Forwarded-For from right to left"]
        direction LR
        b1["1.2.3.4, 198.51.100.9"] --> b2{"198.51.100.9<br>a trusted proxy?"}
    end
    subgraph S3 ["3. result"]
        direction LR
        c1["client = 198.51.100.9<br>forged 1.2.3.4 discarded"]
        c2["scheme = https<br>from X-Forwarded-Proto"]
    end
    S1 -- "yes, it is nginx" --> S2
    S2 -- "no, it is the client" --> S3

    class a1,b1 step
    class a2,b2 decision
    class a3 warning
    class c1,c2 success
```

The address the client wrote itself (`1.2.3.4`) stands **to the left** of the one nginx appended, so uvicorn never gets to it.

The second half is the scheme. Whether the application considers a request secure depends on `X-Forwarded-Proto`:

```text
--- 6. HTTPSRedirectMiddleware за проксі
   без ProxyHeaders, nginx уже зняв TLS → 307 https://api.example.com/api/me (і так щоразу)
   з ProxyHeaders                        → 200 {'client': '172.28.0.10', 'scheme': 'https'}
```

(`nginx уже зняв TLS` means "nginx has already terminated TLS", `і так щоразу` "and so every time".)

`HTTPSRedirectMiddleware` without proxy headers sees `http` in every request, even one that came to nginx over HTTPS, and redirects forever. The same goes for HSTS, `url_for` and `Secure` cookies: everything that depends on the scheme works correctly behind a proxy only with trusted `X-Forwarded-Proto`.

## Logs without Secrets { #logging }

Logs live longer than tokens, more people read them, and they are copied into collection systems. Here is what gets in there without any evil intent:

```text
--- 7. журнали без секретів
   INFO "GET /reset?token=t0k3n-from-email HTTP/1.1" 200
   INFO headers={'authorization': 'Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJvbGVuYSJ9.XiY0NoflXMXLS-7LmC3yY1ztSuP-PbWgUw2PbJGl9Tc', 'user-agent': 'curl/8'}
   INFO "GET /reset?token=*** HTTP/1.1" 200
   INFO headers={'authorization': 'Bearer ***', 'user-agent': 'curl/8'}
```

??? question "Think: the first two lines were written not by an attacker but by an ordinary access log and a debugging line. Why is this dangerous?"
    Because a log is a copy of secrets that lives longer than the secrets themselves and is available to more people: admins, support, the log collection system, whoever pasted a piece of the log into a ticket. A line with `Authorization: Bearer …` is a ready token: it can be put into a request to act on Olena's behalf until `exp`. And it was from such a line in the [story](#story) that the attacker took a token for offline guessing of the secret.

A log filter that masks known formats of secrets (the bottom two lines of the output):

```python title="headers_demo.py (fragment)"
class RedactSecrets(logging.Filter):
    PATTERNS = [(re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+"), r"\1***"),
                (re.compile(r"((?:token|password|secret|api_key)=)[^&\s]+", re.I), r"\1***")]

    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern, replacement in self.PATTERNS:
            message = pattern.sub(replacement, message)
        record.msg, record.args = message, None
        return True
```

- **Secrets not in the URL.** The uvicorn and nginx access logs write the path **together with the query**. A token in a link from an email is unavoidable, so it is single-use and short-lived; API tokens go only in headers.
- **Do not log headers and bodies whole.** `Authorization`, `Cookie`, `X-Api-Key`, `password` fields: either do not write them at all or mask them. A filter is insurance, not the main protection: regular expressions will miss a format they did not foresee.
- **Validation errors.** `422` and `ValidationError` contain `input`, the value that failed validation; for a password field that is the password ([Settings](../02_typing_and_pydantic/settings.md#startup)).
- **But do log security events**: failed logins, `403`, rejected signatures, limit hits, with IP and name, without the password. This is what OWASP Top 10:2025 calls A09 Security Logging and Alerting Failures.

## Login Attempt Limit { #login-rate-limit }

A slow hash makes every attempt expensive ([Passwords](passwords.md#cost)), a limit restricts their number. The question is **by which key** to count. First, three attacks that have to be told apart:

- **Brute force**: many passwords against **one** account.
- **Credential stuffing**: the attacker takes "email + password" pairs that leaked from another site and tries them on ours: people use one password everywhere.
- **Password spraying**: **one** common password (`Qwerty123!`) against thousands of different accounts, one or two attempts on each, so that no lockout fires.

```text
--- 8. ліміт входу: ключ — IP, ім'я чи обидва
   20 спроб з 20 IP на olena     → заблоковано {'ip': 0, 'user': 15}
   20 спроб з одного IP на 20 імен → заблоковано {'ip': 15, 'user': 0}
```

(`20 спроб з 20 IP на olena → заблоковано` means "20 attempts from 20 IPs against olena → blocked", `з одного IP на 20 імен` "from one IP against 20 names".)

??? question "Think: in each line one of the counters blocked nothing. Which attack does each of them miss?"
    The per-IP counter does not see the first line: 20 different addresses (a botnet means thousands of infected computers) make one attempt each on `olena`, and no IP reaches five. The per-name counter does not see the second: one address tries 20 different names, and each name has only one attempt. So there are two counters, and each catches what the other misses.

| Attack | Per-IP limit | Per-name limit |
|---|---|---|
| guessing one account's password from a botnet (credential stuffing, brute force) | does not see it: each IP makes one attempt | catches it |
| one common password against thousands of accounts from one IP (password spraying) | catches it | does not see it: each name gets one attempt |
| the same from a botnet | no | no: wider signals are needed, such as the share of failed logins, CAPTCHA, a second factor |

So there are two counters: per IP and per name (better, per pair and separately per name with a higher ceiling). The per-name limit has a price: an attacker can **deliberately** block someone else's account. Instead of a full block: a growing delay, CAPTCHA after N attempts, a notification to the owner; a login from an already known device or IP may be left uncounted. The response is `429` with `Retry-After`. How the counter itself is built (Redis `INCR` + `EXPIRE NX`, a fixed window): [Rate limit in step 4](../tutorials/04_middleware_redis/rate_limit.md).

### Step by Step: a Login Attempt with Two Counters { #login-trace }

This is how the admin login in News Hub works ([below](#news-hub-fixes)): first the per-IP counter (middleware), then the per-name one (`LoginGuard` in `admin_token`), and only then bcrypt.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. per-IP limit"]
        direction LR
        a1["rate:login:IP<br>INCR"] --> a2{"more than 5 attempts<br>in 300 s?"}
        a2 -- "yes" --> a3["429 Retry-After"]
    end
    subgraph S2 ["2. per-name limit"]
        direction LR
        b1["login:fail:<br>sha256(name)"] --> b2{"20 failures<br>in 900 s?"}
        b2 -- "yes" --> b3["429, bcrypt<br>does not run"]
    end
    subgraph S3 ["3. password"]
        direction LR
        c1["bcrypt in the<br>thread pool"] --> c2{"matched?"}
        c2 -- "no" --> c3["401, failures +1"]
        c2 -- "yes" --> c4["token, the name<br>counter is reset"]
    end
    S1 -- "no" --> S2
    S2 -- "no" --> S3

    class a1,b1,c1 step
    class a2,b2,c2 decision
    class a3,b3 warning
    class c3 error
    class c4 success
```

## In News Hub { #news-hub }

| Topic | News Hub (step 12) |
|---|---|
| secrets | `JWT_SECRET`, `WEBHOOK_SECRET` ≥ 32 characters, `ADMIN_PASSWORD_HASH` a full bcrypt hash; otherwise the application does not start; `python -m news_hub.security` prints `secrets.token_urlsafe(48)` |
| where the secrets are | `.env` outside git, `.env.example` in the repository; Compose `env_file: .env`; CI: GitHub secrets ([step 11](../tutorials/11_compose_deploy/env_secrets.md), [step 12](../tutorials/12_ci_cd/permissions_and_publish.md#secrets)) |
| secrets in git history | the `supply-chain` job in CI: gitleaks 8.30.1 over the whole history, with `.gitleaks.toml` (an allowlist of four learning values) |
| separate secrets | JWT, webhook, Telegram (`TELEGRAM_WEBHOOK_SECRET`, 32–256 characters): three different variables |
| rotation | no `kid`: changing `JWT_SECRET` logs everyone out |
| security headers | `SecurityHeadersMiddleware` (`middleware.py`, pure ASGI) on every response, including `429` and `404`: `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`; CSP `default-src 'none'; frame-ancestors 'none'` everywhere except `/docs` and `/redoc` |
| `/docs` | `DOCS_ENABLED` (`true` by default; `0`/`false`/`no`/`off` means off): without it `/docs`, `/redoc` and `/openapi.json` are `404`; Compose sets `DOCS_ENABLED: ${DOCS_ENABLED:-false}` |
| nginx | `server_tokens off`: `Server: nginx` without a version; adds no headers of its own; HSTS only in a future `listen 443 ssl` block |
| `TrustedHost` | none, nginx has `server_name _`; the application does not build addresses from `Host` (`url_for` is not used), so for now this has no consequences |
| HTTPS | TLS is terminated before nginx (certbot or Caddy, [step 11](../tutorials/11_compose_deploy/deploy.md#https)); `nginx.conf` passes `X-Forwarded-Proto` |
| client IP | nginx **overwrites** `X-Forwarded-For` with the connection address; `FORWARDED_ALLOW_IPS: ${NGINX_IP:-172.28.0.10}`: uvicorn trusts only nginx with a fixed address ([step 11](../tutorials/11_compose_deploy/nginx_real_ip.md#change)) |
| logs | `request_context` writes `request.url.path` without the query; tokens only in headers; startup errors without secret values |
| login limit | two counters: per IP, 5 attempts in 300 s (`rate:login:<ip>`, counts all); per name, `LoginGuard`, 20 **failed** ones in 900 s from all addresses together (`LOGIN_FAIL_LIMIT`, `LOGIN_FAIL_WINDOW`) |
| the response with the token | `Cache-Control: no-store`; bcrypt in `run_in_threadpool` |

??? question "Think: nginx in News Hub **overwrites** `X-Forwarded-For` instead of appending to it. What does this give compared with the chain from the example?"
    The client's value simply disappears: only the address nginx saw in the connection reaches the application. The forged `1.2.3.4` does not even get to the left end of the chain, and correctness no longer depends on how uvicorn parses the list. The application trusts only one fixed address (`172.28.0.10`), so a client that somehow reached uvicorn directly changes nothing with its header.

### Before → After { #news-hub-fixes }

**Login limit.** *Before:* a counter only per IP. Guessing the password of the single admin from many addresses was limited only by the cost of bcrypt: see the line "20 attempts from 20 IPs against olena → blocked `{'ip': 0, …}`" from the [demo above](#login-rate-limit). *After:* `LoginGuard` in `security.py` counts failed logins per name, with the key `login:fail:<sha256(casefold(name))[:32]>`, `INCR` + `EXPIRE NX` in one transaction. The name is in the key as a hash: an arbitrary string from the client does not get into Redis. Past the limit `POST /api/admin/token` answers at once with `429`, `Retry-After` and «забагато невдалих входів під цим іменем; спробуй через N с» ("too many failed logins under this name; try again in N s"), without even running bcrypt; a successful login resets the counter. The counter itself on the new code (fakeredis):

```text
межа: 20 невдач за 900 с; ключ: login:fail:8c6976e5b5410415bde908bd4dee15df
після 19 невдач: retry_after = 0
після 20-ї (як 'Admin'): retry_after = 900
інше ім'я 'editor': retry_after = 0
після вдалого входу: retry_after = 0
```

(`межа: 20 невдач за 900 с` means "limit: 20 failures in 900 s", `після 19 невдач` "after 19 failures", `після 20-ї` "after the 20th", `інше ім'я` "another name", `після вдалого входу` "after a successful login".)

??? question "Think: the 20th failure came as `'Admin'`, and the first 19 as `'admin'`. Why did it go into the same counter?"
    Because the key is computed from `casefold(name)`, a string brought to one letter case. Otherwise an attacker would bypass the limit by alternating `admin`, `Admin`, `ADMIN`, `aDmin`…, and each variant would have its own 20 attempts.

The last line is a direct call of `succeeded`: through the API you cannot reach the password check while blocked. The price is the one from the [table above](#login-rate-limit): an attacker can close the login for the real admin too for 15 minutes. For a single admin this was chosen deliberately: it is better than unlimited guessing. It is proved by the tests `test_login_guard_counts_per_name_and_resets_on_success` (`tests/unit/test_security.py`) and `test_login_lockout_counts_failures_per_name_from_any_address` (`tests/integration/test_admin_api.py`). The second test removes the per-IP limit (this imitates a thousand addresses): 20 times `401`, then `429` even for the correct password, while another name still gets `401`.

**Headers and `/docs`.** *Before:* not a single security header either in the application or in `nginx.conf`; `/docs` and `/openapi.json` were an open map of the API on a public server; `Server: nginx/<version>`. *After:* `SecurityHeadersMiddleware`, `DOCS_ENABLED=false` in Compose, `server_tokens off`. An interesting detail is why the middleware is pure ASGI and not one more `@app.middleware("http")`. With a third `BaseHTTPMiddleware` layer the background analysis tests began to fail occasionally (`KeyError: 'job_id'`): this layer changed when background tasks finish relative to the response. Measured on `pytest -m integration` of step 8: the old code, 0 failures in 8 runs; with an extra `BaseHTTPMiddleware`, 3 in 20; with pure ASGI, 0 in 25. It is a race: on another machine or in another step it may not show up, so the fix is in the layer, not in the tests. The layer stands between `request_context` and `rate_limit`, so a `429` gets the headers too. It is proved by `test_security_headers_on_every_answer` (headers on `200`, `404` and `401`; on `/docs`, no CSP but with `X-Frame-Options`), `test_docs_enabled` (7 values of the variable) and the checks in `smoke.sh` of step 12: through nginx `/docs` → `404`, `X-Content-Type-Options: nosniff`, `Server: nginx` without a version.

**The response with the token.** *Before:* no `Cache-Control`, and bcrypt in `async def` occupied the event loop during the check ([Passwords](passwords.md#news-hub)). *After:* `Cache-Control: no-store` (checked by `tests/integration/test_admin_api.py`) and `await run_in_threadpool(authenticate, …)`.

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a default secret in the code | everyone who saw the code knows the secret | no default value, a check at startup |
| a short or "made-up" HS256 secret | offline guessing with one intercepted token | `secrets.token_urlsafe(32)` and longer |
| a secret from `random` | the seed is guessed, the sequence reproduced | only `secrets` |
| one secret for everything | a leak of one opens everything | a separate one for each purpose |
| `kid` as a file path or a key in SQL | injection through the token header | only a lookup in your own dictionary |
| `FORWARDED_ALLOW_IPS=*` / `trusted_hosts="*"` | the client chooses its own IP and scheme | the address of your proxy |
| `HTTPSRedirectMiddleware` behind a proxy without proxy headers | an endless redirect | `ProxyHeadersMiddleware` with a trusted proxy, or a redirect in nginx |
| links from `request.url_for` without `TrustedHost` | an email with the attacker's domain | `TrustedHostMiddleware` and the address from the settings |
| a strict CSP on `/docs` too | Swagger UI does not load | an exception for `/docs` or your own static files |
| HSTS with a large `max-age` at once | a TLS mistake, and the site is unreachable for months | start with minutes |
| tokens in the query | the token is in access logs and `Referer` | headers; single-use short tokens in links |
| logging `request.headers` whole | `Authorization` and cookies in the logs | an allowlist of log fields |
| a login limit only per IP | guessing from many addresses | IP and name |
| a per-name limit with a full block | anyone blocks someone else's account | a delay, CAPTCHA, a notification |
| one more `@app.middleware("http")` just for headers | a different order of background task completion, unstable tests | a pure ASGI middleware |

## Debugging { #debugging }

- **Which headers really reach the client?** `curl -sI https://api.example.com/api/news`, through nginx and not directly to uvicorn: the proxy may add or remove headers.
- **Which address does the application see?** A temporary endpoint or a log line with `request.client.host` and `request.url.scheme`; compare with `$remote_addr` in the nginx log.
- **Checking the configuration before deploy.** Django has `manage.py check --deploy` for this (`DEBUG`, `SECRET_KEY`, `ALLOWED_HOSTS`, HSTS, `Secure` cookies). FastAPI has nothing built in: the same list of checks is done by startup code (fail fast) and tests: "the application does not start without `JWT_SECRET`", "`/docs` is off in production".
- **Are there secrets in git?** `git log -p | grep -E 'SECRET|PASSWORD|TOKEN'` is rough; more precise are scanners such as `gitleaks` in CI and GitHub secret scanning. The scanner also finds learning values (tokens in tests and examples): they are added to the allowlist by name, not by switching the rule off.

## Security and Limits { #security }

- **Headers are only for the browser.** A script or a bot ignores them; they do not protect against attacks on the API, only against attacks through the user's browser.
- **TLS up to the application itself or only up to the proxy?** Between nginx and the API in one private Compose network it is ordinary HTTP. If the network is shared with others (a cloud, several servers), use TLS there too.
- **A secret in process memory** can be read by anyone with access to the process or the container's environment variables (`docker inspect`). Secret stores (Vault, cloud KMS, Docker secrets) narrow the circle of those who see it, but do not remove the secret from memory.
- **A limit is not authentication.** It slows guessing down but does not stop a distributed attack; for people, a second factor.

## Check Yourself { #questions }

1. Why do the length and randomness of an HS256 secret matter, and not just "that nobody knows it"?
2. How do you change the JWT secret without logging everyone out at once?
3. Why can the `kid` value not be trusted?
4. Why is `FORWARDED_ALLOW_IPS=*` dangerous? What does the application see without any proxy headers?
5. Why can `HTTPSRedirectMiddleware` behind nginx redirect endlessly?
6. How can the `Host` header make password reset dangerous?
7. Why does a strict CSP break `/docs`?
8. Why is a login limit only per IP not enough, and only per name dangerous?
9. Why must a secret not be generated with the `random` module?

??? success "Answers"

    1. The signature is checked offline: with one token, the secret is guessed on your own machine without limits. A short or dictionary secret is found in seconds.
    2. Several keys with names (`kid` in the token header): new ones are signed with the new key, old ones are checked with the old one until their lifetime passes; then the old one is deleted.
    3. The token header is read before the signature is checked: it is data from the attacker. Only a lookup in your own dictionary of keys.
    4. uvicorn trusts `X-Forwarded-For` from anyone: the client chooses its IP and bypasses limits. Without proxy headers the application sees the proxy's address for all clients.
    5. TLS is terminated at nginx and `http` reaches the application; without trusted `X-Forwarded-Proto` the middleware sees `http` in every request and redirects to `https` every time.
    6. `url_for` builds a link from the request's `Host`: the attacker requests a reset with `Host: evil.example`, and the victim gets a real token pointing to a foreign domain.
    7. Swagger UI loads scripts and styles from `cdn.jsdelivr.net`, and `default-src 'none'` forbids any external resources.
    8. Only per IP does not see guessing one account from many addresses; only per name lets anyone block someone else's account and does not see "one password, many names".
    9. `random` is a predictable generator: knowing the seed (for example, the start time), the sequence is reproduced; in the example the key was found by going through the seeds of the last hour. For secrets use `secrets`, which takes randomness from the OS.

## What's Next { #next }

[OWASP API Top 10 Explained with FastAPI Examples](owasp_api_top10.md): all the chapters of this part gathered into one risk map: what is covered and what is not.

**Sources:** Python — [`secrets`](https://docs.python.org/3/library/secrets.html), [`random`](https://docs.python.org/3/library/random.html), [`hmac`](https://docs.python.org/3/library/hmac.html), [`logging` — Filter](https://docs.python.org/3/library/logging.html#filter-objects); [PyJWT — Usage](https://pyjwt.readthedocs.io/en/stable/usage.html); Starlette — [Middleware: TrustedHostMiddleware, HTTPSRedirectMiddleware](https://starlette.dev/middleware/); uvicorn — [Settings: proxy headers](https://uvicorn.dev/settings/#http), [Deployment: running behind a proxy](https://uvicorn.dev/deployment/#running-behind-nginx); FastAPI — [Behind a Proxy](https://fastapi.tiangolo.com/advanced/behind-a-proxy/), [Custom Docs UI Static Assets](https://fastapi.tiangolo.com/how-to/custom-docs-ui-assets/); OWASP — [HTTP Headers Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/HTTP_Headers_Cheat_Sheet.html), [Secrets Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html), [Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html), [Authentication Cheat Sheet — login throttling](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html), [Credential Stuffing Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Credential_Stuffing_Prevention_Cheat_Sheet.html); [MDN — Strict-Transport-Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Strict-Transport-Security); Django — [Deployment checklist](https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/).
