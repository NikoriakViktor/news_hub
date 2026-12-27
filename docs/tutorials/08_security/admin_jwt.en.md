---
title: "FastAPI Admin Login: JWT, bcrypt and Attempt Limits"
description: "How to build an admin login in FastAPI: a bcrypt password hash, a secret with no default, JWT checks, brute-force limits and /docs turned off."
---

# FastAPI Admin Login: JWT, bcrypt and Attempt Limits

**In short.** For a single admin a bcrypt password hash and a JWT secret in environment variables are enough. Do not give the secret a default value: without it login must be off. A wrong name and a wrong password must give the same answer, and the number of attempts should be limited both by address and by name.

> Step 8 · chapter 1 of 4. Code: [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/security.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/middleware.py).
> Examples: [`examples/security_step/plain_auth_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/plain_auth_demo.py), [`examples/security_step/admin_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/admin_demo.py).
> Theory: [Part VIII. API Security](../../08_security/README.md): [passwords](../../08_security/passwords.md), [authentication](../../08_security/authentication.md); secrets in the environment: [Settings from the environment](../../02_typing_and_pydantic/settings.md).

!!! tip "Interactive diagram"
    [Admin login: bcrypt → JWT → protected endpoint](../../interactive/jwt_admin_flow.html){ target=_blank }

> **What you will take away from this chapter.** You will move the admin login from the starter template into `news_hub` and fix everything in it that breaks or lets an attack through: the password hash, the default secret, the token check, the same answer for a foreign name and a foreign password, two limits against brute force, bcrypt outside the event loop, security headers. Every change comes with the output "before" and "after".

## The task { #task }

Dmytro is the only admin of `news_hub`. Anyone can read the news: mum, Taras, friends. Only he may change, scrape, analyze and add sources. Dmytro logs in with a password and gets a token, and every writing endpoint checks the token and answers:

- `401`: we do not know who this is: there is no token, it is forged or expired;
- `403`: we know who this is, but they have no rights;
- `503`: admin access is not configured (there are no secrets in the environment).

Let us recall the idea from the [start of the step](index.md#idea): the **reception** checks your passport (password) and issues a **pass with a seal** (JWT), and the **doorman** at every door (`require_admin`) checks the seal and the expiry date without calling anywhere. The reception is slow on purpose (bcrypt), while a second is plenty for the doorman (HMAC).

The base is a backend starter template: the password hash, `create_access_token`, `decode_token`, the `get_current_admin` dependency and `POST /admin/auth/token`. We move it into `news_hub/security.py` and fix what breaks or lets an attack through.

| From (starter template) | What is there | Where in `news_hub` |
|---|---|---|
| `backend/core/security.py` | the password hash, `create_access_token`, `decode_token` | `news_hub/security.py` |
| `backend/api/deps.py`, `api/admin/auth.py` | `get_current_admin` (401 / 403), `POST /admin/auth/token` | `require_admin`, `POST /api/admin/token` |
| `backend/core/config.py` | `JWT_SECRET`, `ADMIN_PASSWORD` from environment variables | `load_admin_settings` |

## First in plain Python { #plain }

It is easier to understand what a "token" is without libraries. In the [example](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/plain_auth_demo.py) a token has two parts: the data in base64 and an HMAC-SHA256 signature with the server's secret:

```python title="examples/security_step/plain_auth_demo.py (fragment)"
SECRET = secrets.token_bytes(32)

def make_token(payload: dict[str, str]) -> str:
    body = b64(json.dumps(payload).encode())
    return body + "." + b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())

def check_token(token: str) -> dict[str, str] | None:
    body, _, signature = token.partition(".")
    expected = b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
```

??? question "Think: an attacker took a real token, changed `sub` in the data to `hacker` and left the old signature. What will `check_token` return?"
    ```text
    --- 3. Токен з підписом: дані + HMAC секретом сервера
    справжній токен: eyJzdWIiOiAiYWRtaW4iLCAi… → {'sub': 'admin', 'role': 'admin'}
    змінене тіло, старий підпис → None
    payload читає будь-хто: {"sub": "admin", "role": "admin"}
    ```

    `None` (the third line of the output: changed body, old signature): the signature is computed from the bytes of the data, so different data means a different signature, and you cannot compute a new one without the secret. But the last line matters just as much: the data is **not encrypted**. Anyone who sees the token can read `sub` and `role`. Never put into a token anything you may not show to its owner.

This home-made token lacks everything you will need in real life: an expiry time, the name of the algorithm, required fields. A ready standard with all of this is **JWT** (JSON Web Token, RFC 7519): `header.payload.signature`. The PyJWT library does exactly what our `make_token` does, plus the checks that are easy to forget.

## Change 1: the password hash, bcrypt without passlib { #bcrypt }

The template hashes the password through `passlib`, and on top of that **when the module is imported**:

```python title="backend/api/admin/auth.py (стартовий шаблон)"
_ADMIN_PASSWORD_HASH = hash_password(settings.ADMIN_PASSWORD)
```

(The title of the block says "starter template".) `passlib` has not been updated since 2020, and `bcrypt` 5 changed its behavior. A clean install of `passlib 1.7.4` + `bcrypt 5.0.0`, hashing the short password `"change-me"`:

```text
(trapped) error reading bcrypt version
AttributeError: module 'bcrypt' has no attribute '__about__'
...
ValueError: password cannot be longer than 72 bytes, truncate manually if necessary (e.g. my_password[:72])
```

The password is short, yet the error is about 72 bytes: on its first call `passlib` itself checks bcrypt with a long test password, and `bcrypt` 5 rejects that password. The error happens at import, so the application does not start at all.

??? question "Think: why not store the password as `sha256(password)`? A hash cannot be reversed, after all."
    You cannot reverse it, but you can easily **brute-force** it. The output of the example:

    ```text
    --- 4. Як зберігати пароль: sha256 проти bcrypt
    sha256: 100 000 спроб за 0.03 с
    bcrypt (12 раундів): 1 спроба за 0.17 с
    ```

    That is 100,000 sha256 attempts in 0.03 s against one bcrypt attempt (12 rounds) in 0.17 s. sha256 was made to be fast: millions of attempts per second on an ordinary laptop, billions on a graphics card. Whoever stole the hash will go through a dictionary of popular passwords in minutes. bcrypt is **slow** on purpose (and salted): one attempt takes tenths of a second. Dmytro will not notice the difference when he logs in, but trying a million passwords now takes days instead of seconds.

Now we use `bcrypt` directly:

```python title="news_hub/security.py"
BCRYPT_MAX_BYTES = 72


def hash_password(password: str, rounds: int = 12) -> str:
    """bcrypt: the salt is inside the hash, 2^rounds iterations — slow on purpose (~0.2 s at 12)."""
    data = password.encode()
    if len(data) > BCRYPT_MAX_BYTES:
        raise ValueError(f"пароль довший за {BCRYPT_MAX_BYTES} байти: bcrypt його не прийме")
    return bcrypt.hashpw(data, bcrypt.gensalt(rounds)).decode()


def verify_password(password: str, password_hash: str) -> bool:
    data = password.encode()
    if len(data) > BCRYPT_MAX_BYTES:        # bcrypt ≥ 5 raises ValueError — for us it is just "wrong password"
        return False
    return bcrypt.checkpw(data, password_hash.encode())
```

How it behaves:

```python title="examples/security_step/admin_demo.py (fragment)"
h = hash_password("пароль", rounds=12)
print(h[:7], len(h))                                   # the prefix: algorithm and number of rounds
t = time.perf_counter(); verify_password("пароль", h); print(f"verify rounds=12: {time.perf_counter() - t:.3f} s")
h4 = hash_password("пароль", rounds=4)
t = time.perf_counter(); verify_password("пароль", h4); print(f"verify rounds=4: {time.perf_counter() - t:.4f} s")
print("same password, different hashes:", hash_password("пароль", rounds=4) != h4)
print("100 × 'я':", verify_password("я" * 100, h4))   # 200 bytes of UTF-8
hash_password("я" * 37)                                # 74 bytes
```

```text
--- bcrypt
$2b$12$ 60
verify rounds=12: 0.172 s
verify rounds=4: 0.0007 s
same password, different hashes: True
100 × 'я': False
ValueError: пароль довший за 72 байти: bcrypt його не прийме
```

The last line says "the password is longer than 72 bytes: bcrypt will not accept it".

- **The salt is inside the hash.** The same password gives different hashes twice, so ready-made "password → hash" tables will not help.
- **Slow on purpose.** 12 rounds take 0.17–0.23 s per check (depending on the machine). You do not notice it at login, but trying millions of passwords becomes expensive. The tests use 4 rounds (less than a millisecond) so as not to wait.
- **72 bytes** is the limit of the bcrypt algorithm itself. Old versions silently cut a longer password off, while `bcrypt` 5 raises `ValueError` in `checkpw` too. Without the length check, a login with a long password would end in `500`. A Cyrillic letter takes 2 bytes, so 37 letters "я" are already 74 bytes.

??? question "Think: for a password longer than 72 bytes, `verify_password` returns `False`, but `hash_password` raises `ValueError`. Why not the same?"
    Because different people call them at different times. `hash_password` is called by the **admin** when creating a password (`python -m news_hub.security`): the admin needs to be told honestly "bcrypt will not accept such a password, choose a shorter one". `verify_password` is called by **anyone on the internet** at `POST /api/admin/token`: for them a long password is simply a wrong password, `401`, like any other. If a `ValueError` escaped here, any anonymous visitor could get `500` and fill the log with tracebacks.

The environment holds the **hash**, not the password. `python -m news_hub.security` asks for the password (through `getpass`, so it is not shown on the screen) and prints two lines for `.env`:

```text
ADMIN_PASSWORD_HASH='$2b$12$…'
JWT_SECRET='…'                    # secrets.token_urlsafe(48) — 64 випадкові символи
```

The comment in the output says "64 random characters". The hash contains `$`, so use single quotes both in the shell and in `.env`. Why `$` in `.env` is a trap is explained in [Settings from the environment](../../02_typing_and_pydantic/settings.md#dollar).

## Change 2: settings without "change-me" { #settings }

```python title="backend/core/config.py (стартовий шаблон)"
JWT_SECRET: str = os.getenv("JWT_SECRET", "change-me-in-production")
ADMIN_PASSWORD: str = os.getenv("ADMIN_PASSWORD", "change-me")
```

The template's `validate()` only checks "not empty", so the default value passes.

??? question "Think: the code is public, and it says `change-me-in-production`. What can a person who read it do if the admin forgot to set `JWT_SECRET`?"
    Sign an admin token **themselves**, without any password:

    ```text
    --- секрет за замовчуванням зі шаблону
    validate() пропускає: True
    підроблений токен приймається: {'sub': 'admin', 'role': 'admin'}
    InsecureKeyLengthWarning: The HMAC key is 23 bytes long, which is below the minimum recommended length of 32 bytes for SHA256. See RFC 7518 Section 3.2.
    InsecureKeyLengthWarning: The HMAC key is 23 bytes long, which is below the minimum recommended length of 32 bytes for SHA256. See RFC 7518 Section 3.2.
    ```

    The output says: with the default secret from the template, `validate()` passes and the forged token is accepted. The JWT secret is the very "seal of the reception". Whoever knows the secret prints passes. PyJWT warns twice (when signing and when checking) about the short key, but nobody reads warnings: the server works and everything is "fine".

Now the settings are `AdminSettings` from the environment, with **no** default values for secrets:

```python title="news_hub/security.py"
JWT_ALGORITHM = "HS256"          # in the code, not from env: the algorithm is not a setting
MIN_SECRET_LENGTH = 32


@dataclass(frozen=True)
class AdminSettings:
    jwt_secret: str
    username: str
    password_hash: str
    expire_minutes: int = 30


def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    """None — the admin part is not configured (writing endpoints → 503). Configured badly — RuntimeError at startup."""
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    if not secret and not password_hash:
        return None
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET має бути не коротшим за {MIN_SECRET_LENGTH} символи; "
                           "згенеруй: python -m news_hub.security")
    if not password_hash.startswith("$2"):
        raise RuntimeError("ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль; "
                           "згенеруй: python -m news_hub.security")
    return AdminSettings(jwt_secret=secret, username=env.get("ADMIN_USERNAME", "admin"),
                         password_hash=password_hash,
                         expire_minutes=int(env.get("JWT_EXPIRE_MINUTES", "30")))
```

`env` is a parameter whose default value is `os.environ`: in a test or an example you can pass an ordinary dictionary and leave the real environment alone. Four cases from the example:

```text
--- load_admin_settings: три стани
нічого не задано       → None
секрет зі шаблону      → RuntimeError: JWT_SECRET має бути не коротшим за 32 символи; згенеруй: python -m news_hub.security
пароль замість хешу    → RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль; згенеруй: python -m news_hub.security
усе добре              → AdminSettings
```

The four lines are: nothing is set; the secret from the template (`JWT_SECRET` must be at least 32 characters); a password instead of the hash (`ADMIN_PASSWORD_HASH` is a bcrypt hash, not a password); everything is fine.

`lifespan` calls this function at startup and puts the result into `app.state.admin` (why `app.state` is explained [at the start of the step](index.md#app-state)). There are three states, and in none of them does the application "work with the default secret":

| State | What happens |
|---|---|
| nothing is set | `None`: reading works, writing answers `503 адмін-доступ не налаштовано` (admin access is not configured) |
| set badly | `RuntimeError`, the application does not start |
| set well | it works |

A start with the secret from the starter template:

```text
$ JWT_SECRET=change-me-in-production ADMIN_PASSWORD_HASH='$2b$04$…' uvicorn news_hub.api:app
INFO:     Waiting for application startup.
ERROR:    Traceback (most recent call last):
RuntimeError: JWT_SECRET має бути не коротшим за 32 символи; згенеруй: python -m news_hub.security

ERROR:    Application startup failed. Exiting.
```

An error at startup is better than an error at three in the morning: a server with a bad secret does not start at all, instead of running "almost safely".

??? question "Think: why does “nothing is set” give `None` and `503`, and not a `RuntimeError` too?"
    Because there are legitimate situations where no admin part is needed: a reader clones the repository and wants to look at the news, the tests of steps 2–7, a demo without writing. An application without secrets is **safe**: you can read, but nobody can write, not even with a "correct" token. "Set, but badly", on the other hand, is almost always a human mistake (you pasted a password instead of a hash, or took the secret from the template). Working silently with such a setting is dangerous, so it is better not to start and to say right away what to fix.

## Change 3: the token and its check { #token }

```python title="news_hub/security.py"
# Machine clocks differ: a token signed just now (a bot in another container, a process on another core, WSL,
# which moves time back by a fraction of a second) may have an iat "from the future" — and PyJWT would reject it as
# ImmatureSignatureError → 401. A 10 s tolerance on iat/nbf/exp is not a hole: the token lives for minutes anyway.
CLOCK_SKEW_SECONDS = 10


def create_access_token(settings: AdminSettings, subject: str, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    payload = {"sub": subject, "role": "admin", "iat": now,
               "exp": now + timedelta(minutes=settings.expire_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


def decode_token(settings: AdminSettings, token: str) -> dict[str, Any]:
    """Signature, expiry time and required fields. Errors: jwt.ExpiredSignatureError / jwt.InvalidTokenError."""
    payload: dict[str, Any] = jwt.decode(token, settings.jwt_secret, algorithms=[JWT_ALGORITHM],
                                         options={"require": ["exp", "sub", "role"]}, leeway=CLOCK_SKEW_SECONDS)
    return payload
```

A JWT is `header.payload.signature`, each part in base64url. Let us take apart a token returned by `create_access_token`:

```text
--- анатомія токена
header : {'alg': 'HS256', 'typ': 'JWT'}
payload keys: ['sub', 'role', 'iat', 'exp'] exp-iat = 1800
signature length: 43
```

The signature is an HMAC-SHA256 of `header.payload` with the `JWT_SECRET` key, just as in our home-made token. The payload is **not encrypted**: anyone can read it, but nobody can change it without the secret. The server stores nothing, so anyone who knows the secret can issue a token. That is why the secret is long, random and lives only in the environment.

??? question "Think: a bot in a neighboring container signed a token just now, but its clock is 3 seconds ahead. Will the server accept such a token? And if the clock is 5 minutes ahead?"
    ```text
    --- годинники розходяться: leeway 10 с
    токен «з майбутнього» +0:00:03: прийнято, sub = admin
    токен «з майбутнього» +0:05:00: ImmatureSignatureError: The token is not yet valid (iat)
    ```

    The token "from the future" by 3 seconds is accepted, the one by 5 minutes is not. PyJWT (since 2.6) rejects a token whose `iat` is "from the future". In practice the clocks of different machines and containers differ by fractions of a second or a few seconds, and without a tolerance a real token would sometimes get `401`. `leeway=CLOCK_SKEW_SECONDS` (10 s) forgives such a small difference for `iat`, `nbf` and `exp`. A token 5 minutes "from the future" is no longer clock skew but something strange, and it is rejected. The test is `test_clock_skew_is_tolerated_but_limited`.

What changed compared with the template:

| Before (starter template) | After (`news_hub/security.py`) | Why |
|---|---|---|
| `JWT_ALGORITHM` from an environment variable | `JWT_ALGORITHM = "HS256"` in the code | the algorithm is not a setting; `decode` accepts only it |
| `jwt.decode(token, secret, algorithms=[...])` | + `options={"require": ["exp", "sub", "role"]}` | a token without `exp` would live forever |
| no tolerance for clocks | `leeway=CLOCK_SKEW_SECONDS` (10 s) | a token "just from another machine" does not get a random `401` |
| `if body.username != settings.ADMIN_USERNAME: raise 401`: the password is not checked at all | `hmac.compare_digest` for the name, bcrypt **always** | otherwise a foreign name is answered in a millisecond and the real one in 0.2 s: the time shows that the name was guessed |
| `HTTPBearer()` raises the error itself | `HTTPBearer(auto_error=False)` + our own `401` with `WWW-Authenticate: Bearer` | clear reasons: "a token is required", "expired", "invalid" |
| no limit on attempts | 5 login attempts per 300 s from one address → `429`; 20 failures for one name from all addresses per 900 s → `429` | bcrypt slows down every attempt, the limits restrict their number ([below](#login-lockout)) |
| `verify_password` right inside `async def` | bcrypt runs in a thread pool (`run_in_threadpool`) | otherwise 0.2 s of bcrypt stops the event loop for all requests ([below](#threadpool)) |

Both the name and the password are always checked:

```python title="news_hub/security.py"
def authenticate(settings: AdminSettings, username: str, password: str) -> bool:
    name_ok = hmac.compare_digest(username.encode(), settings.username.encode())
    password_ok = verify_password(password, settings.password_hash)     # always — the same time
    return name_ok and password_ok
```

??? question "Think: why compute bcrypt if the name is already wrong? That is 0.2 s of wasted work."
    Exactly so that the work **cannot** be seen from outside. If the server answered at once for a foreign name, and after 0.2 s of bcrypt for the real one, an attacker would learn from the response time that the name `admin` is real and from then on would try only passwords. The same time means the same answer, and the name stays unknown. The same goes for `hmac.compare_digest` instead of `==`: `==` stops at the first difference, and by the time you can guess one character after another.

And here is the dependency that every writing endpoint gets:

```python title="news_hub/security.py"
bearer_scheme = HTTPBearer(auto_error=False, description="POST /api/admin/token → access_token")


def get_admin_settings(request: Request) -> AdminSettings:
    settings: AdminSettings | None = request.app.state.admin
    if settings is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH")
    return settings


AdminSettingsDep = Annotated[AdminSettings, Depends(get_admin_settings)]


def require_admin(settings: AdminSettingsDep,
                  credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]) -> str:
    """401 — no token, forged or expired; 403 — the token is real but not an admin's."""
    if credentials is None:
        raise _unauthorized("потрібен токен: Authorization: Bearer <access_token>")
    try:
        payload = decode_token(settings, credentials.credentials)
    except jwt.ExpiredSignatureError as error:
        raise _unauthorized("токен прострочений") from error
    except jwt.InvalidTokenError as error:
        raise _unauthorized("недійсний токен") from error
    if payload["role"] != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="потрібні права адміністратора")
    subject: str = payload["sub"]
    return subject


AdminDep = Depends(require_admin)
```

`AdminSettingsDep` is the usual alias `Annotated[..., Depends(...)]`: if `app.state.admin is None`, the dependency answers `503` even before the token is checked. `AdminDep` is the `Depends(require_admin)` object itself: you put it into `dependencies=[AdminDep]` of the decorator, and when the admin's name is needed as a value, into `Annotated[str, AdminDep]` (this is how it is done in the [worked example](checkpoint.md#worked-example)).

The path of the request `DELETE /api/news` through `require_admin`, step by step, for three requests:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph A ["request 1: no Authorization header"]
        direction LR
        a0{"is app.state.admin<br>configured?"} -- "yes" --> a1{"is there<br>Authorization?"} -- "no" --> a2["401 token required<br>WWW-Authenticate: Bearer"]
    end
    subgraph B ["request 2: a token with alg none"]
        direction LR
        b1{"is there<br>Authorization?"} -- "yes" --> b2{"HS256 and the<br>signature matches?"} -- "no" --> b3["401 invalid token"]
    end
    subgraph C ["request 3: a token from POST /api/admin/token"]
        direction LR
        c1{"HS256 signature?"} -- "yes" --> c2{"exp in the future?"} -- "yes" --> c3{"role = admin?"} -- "yes" --> c4["delete_all_news()<br>200 deleted: 168"]
    end
    A --> B --> C

    class a0,a1,b1,b2,c1,c2,c3 decision
    class a2,b3 error
    class c4 success
```

## Change 4: who can write { #admin-dep }

The protection is `dependencies=[AdminDep]` in the decorator. The endpoint function does not need to know who the admin is: it simply does not run without a token. As with the doorman: the typesetter behind the door does not check passes, that was already done at the entrance.

```python title="news_hub/api.py (fragment)"
@app.delete("/api/news", tags=["news"], summary="Видалити всі новини", description=DELETE_ALL_NEWS_DOC,
            dependencies=[AdminDep], responses=ADMIN_ONLY)
async def delete_all_news(repo: RepoDep) -> dict[str, int]:
    return {"deleted": await repo.clear()}
```

`AdminDep` is on 10 existing endpoints (writing, scraping, analysis, job statuses) and on 4 new `/api/sources` ones: 14 operations in total. You can see them in `/openapi.json`, because `HTTPBearer` describes a security scheme:

```text
--- закриті операції в /openapi.json
{'HTTPBearer': {'type': 'http', 'description': 'POST /api/admin/token → access_token', 'scheme': 'bearer'}}
закритих операцій: 14
   DELETE /api/news
   DELETE /api/news/{news_id}
   DELETE /api/sources/{source_id}
   GET /api/analyze/jobs/{job_id}
   GET /api/scrape/jobs/{job_id}
   GET /api/sources
   PATCH /api/news/{news_id}
   POST /api/analyze/jobs
   POST /api/news
   POST /api/news/{news_id}/analyze
   POST /api/scrape
   POST /api/scrape/jobs
   POST /api/sources
   POST /api/sources/{source_id}/fetch
```

The output lists the closed operations: 14 of them. In Swagger (`/docs`) an **Authorize** button has appeared, and the closed endpoints are marked with a lock: paste the `access_token`, and requests from `/docs` go with the header. What stays public is `GET /health`, reading the news (`/api/news`, `/search`, `/count`, `/stats`, `/{news_id}`), the login itself and the webhook (it has its own protection, a [signature](webhooks.md)).

??? question "Think: why is `GET /api/scrape/jobs/{job_id}` closed although it only reads?"
    Because it reads **internal** information: the status of a scrape or analysis job that the admin started: how many news items were saved, how many failed, the error text. The public rule "you may read" is about the news, not about the inner workings. Besides, only a closed endpoint gives out a `job_id`, so an honest reader never needs it. The border "open / closed" does not run between `GET` and `POST`, but between "data for everyone" and "the admin's data".

The login is an ordinary endpoint with one answer for "no such name" and "wrong password":

```python title="news_hub/api.py (fragment)"
class TokenRequest(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1000)


@app.post("/api/admin/token", response_model=TokenResponse, tags=["admin"], summary="Вхід адміна → JWT",
          description=ADMIN_TOKEN_DOC,
          responses={401: error_doc("Неправильне ім'я або пароль.", "неправильне ім'я або пароль"),
                     413: BODY_TOO_LARGE,
                     429: error_doc("Забагато спроб входу: з цієї адреси або під цим іменем. "
                                    "Скільки чекати — у `Retry-After`.",
                                    "забагато невдалих входів під цим іменем; спробуй через 600 с"),
                     503: error_doc("Адмін-доступ не налаштовано: не задано `JWT_SECRET` і `ADMIN_PASSWORD_HASH`.",
                                    "адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH")})
async def admin_token(body: TokenRequest, settings: AdminSettingsDep, redis: RedisDep,
                      response: Response) -> TokenResponse:
    """One answer for "no such name" and "wrong password" — we do not hint what exactly is wrong.

    Two limits: the middleware — attempts from one address, LoginGuard — failures for one name from all addresses.
    bcrypt (~0.2 s) runs in a thread pool: otherwise every login attempt would stop the event loop for all requests.
    """
    guard = LoginGuard(redis)
    wait = await guard.retry_after(body.username)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)},
                            detail=f"забагато невдалих входів під цим іменем; спробуй через {wait} с")
    if not await run_in_threadpool(authenticate, settings, body.username, body.password):
        await guard.failed(body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильне ім'я або пароль")
    await guard.succeeded(body.username)
    response.headers["Cache-Control"] = "no-store"           # neither the browser nor a proxy caches the token
    return TokenResponse(access_token=create_access_token(settings, body.username),
                         expires_in=settings.expire_minutes * 60)
```

`LoginGuard` and `run_in_threadpool` are explained [below](#login-lockout). `Cache-Control: no-store` is there because a response with a token must not settle in the browser cache or in the cache of a proxy between the client and the server: the next person who got the same page from the cache would read it. The test is the line `assert response.headers["Cache-Control"] == "no-store"` in `test_login_and_use_token`. Without the header this test fails with `KeyError`: in a copy of the step without this line, `1 failed, 321 passed`.

`Field(max_length=...)` on the name and password is not about password security but about resources: a one-megabyte password never reaches bcrypt (and the whole request body is limited even earlier: [`max_body_size`](security_tests.md#body-limit)).

## The result: from an anonymous request to the admin { #result }

Through `TestClient`; a one-time password and `JWT_SECRET` are generated in the script:

```python title="examples/security_step/admin_demo.py (fragment)"
r = api.delete("/api/news")                                                             # 1
print(r.status_code, r.headers.get("www-authenticate"), r.json())
for u, p in (("admin", "guess"), ("root", PASSWORD)):                                   # 2
    r = api.post("/api/admin/token", json={"username": u, "password": p})
    print(r.status_code, r.json())
r = api.post("/api/admin/token", json={"username": "admin", "password": PASSWORD})     # 3
H = {"Authorization": f"Bearer {r.json()['access_token']}"}
r = api.post("/api/scrape", json={"source": "snapshot"}, headers=H)                     # 4
print(r.status_code, {k: r.json()[k] for k in ("news_saved", "news_total")})
r = api.delete("/api/news", headers=H)
print(r.status_code, r.json())
```

```text
--- 1. без токена
401 Bearer {'detail': 'потрібен токен: Authorization: Bearer <access_token>'}
--- 2. неправильний пароль / чуже ім'я
401 {'detail': "неправильне ім'я або пароль"}
401 {'detail': "неправильне ім'я або пароль"}
--- 3. вхід
200 {'access_token': 'eyJhbGciOiJIUzI1…', 'token_type': 'bearer', 'expires_in': 1800} Cache-Control: no-store
--- 4. з токеном
200 {'news_saved': 168, 'news_total': 168}
200 {'deleted': 168}
```

The four parts are: without a token (a token is required); a wrong password and a foreign name (the same "wrong name or password"); the login; with the token.

Forgeries and foreign roles on the same `DELETE /api/news`:

```text
--- підробки й чужі ролі на DELETE /api/news
alg none: 401 {'detail': 'недійсний токен'}
expired: 401 {'detail': 'токен прострочений'}
changed payload: 401 {'detail': 'недійсний токен'}
role user: 403 {'detail': 'потрібні права адміністратора'}
no exp: 401 {'detail': 'недійсний токен'}
```

- **`alg: none`** is a token "without a signature". `algorithms=["HS256"]` in `decode` does not accept it.
- **A changed payload** (`sub: hacker` with someone else's signature): the signature does not match.
- **Without `exp`**: the signature is real, but `require` demands the field: such a token would live forever.
- **`role: user`**: the signature is real and the token is alive, but there are no rights: `403`, not `401`.

??? question "Think: what is a token with `alg: none` at all? Who would accept such a thing?"
    The JWT standard really does describe an "unsecured" token with `"alg": "none"` and an empty signature, for cases where something else guarantees integrity. Old libraries read the algorithm **from the token itself** and, seeing `none`, honestly "checked" the empty signature and let it through. All an attacker had to do was write the payload they wanted and `alg: none`. That is why the algorithm is a constant in the code, and `jwt.decode(..., algorithms=["HS256"])` accepts only it: the token does not choose how it is checked.

Without settings:

```text
--- без налаштувань адміна
503 {'detail': 'адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH'}
GET /api/news: 200
```

## The limit of login attempts { #login-limit }

bcrypt slows down every attempt, and a limit restricts their number. The login is one more "expensive" action in the rate limit of step 4, with a window of its own:

```python title="news_hub/middleware.py (fragment)"
LOGIN_RATE_LIMIT = int(os.getenv("LOGIN_RATE_LIMIT", "5"))         # step 8: login attempts per window
LOGIN_RATE_WINDOW = int(os.getenv("LOGIN_RATE_WINDOW", "300"))     # seconds


def limited_action(request: Request) -> str | None:
    path = request.url.path
    if request.method != "POST":
        return None
    if path == "/api/admin/token":
        return "login"
    ...

# action → (requests, per how many seconds); the counter key is rate:<action>:<client>
LIMITS = {"scrape": (RATE_LIMIT_REQUESTS, RATE_LIMIT_WINDOW), "analyze": (ANALYZE_RATE_LIMIT, RATE_LIMIT_WINDOW),
          "login": (LOGIN_RATE_LIMIT, LOGIN_RATE_WINDOW)}
```

`LIMITS` is one table at module level, not a dictionary inside `rate_limit`: from step 9 the Telegram bot also takes the scrape limit from here, and tests can replace one value.

??? question "Think: seven wrong passwords in a row from one address. What are the response codes? And what does the eighth attempt get, now with the right password?"
    ```text
    --- ліміт входу: одна адреса
    [401, 401, 401, 401, 401, 429, 429]
    429 {'detail': 'забагато запитів: 5 за 300 с; спробуй через 300 с'} Retry-After: 300 X-RateLimit-Limit: 5
    ```

    Five `401`, then `429` (too many requests: 5 per 300 s). The eighth attempt with the right password also gets `429`: the middleware counter counts **all** login attempts, successful ones too, and the check happens before the endpoint looks at the password at all. The test `test_login_brute_force_is_rate_limited` checks exactly this: `[401] * 5 + [429, 429]`, then the right password gives `429`.

The key of the limit is the client's address (`request.client.host`). Behind a proxy all requests come from the proxy's address, and the client can forge the `X-Forwarded-For` header. How nginx passes the real address is in [step 11](../11_compose_deploy/index.md).

### Redis is unavailable: login is fail-closed { #login-redis-down }

In [step 4](../04_middleware_redis/rate_limit.md#redis-down) a limit without Redis lets the request through (fail-open): scraping and analysis matter more than the counter. For login this trade is bad: without a counter of attempts, passwords get brute-forced exactly when Redis is down. So the policy for login is different, and it is written explicitly in the code:

```python title="news_hub/middleware.py (fragment)"
# Redis is unavailable: do not let these actions through without a limit (503), let the rest through (fail-open), see rate_limit
FAIL_CLOSED_ACTIONS = {"login"}
...
    try:
        allowed, count, ttl = await limiter.hit(client, action)
    except RedisError as error:
        if action in FAIL_CLOSED_ACTIONS:
            logger.warning("rate limit %s: Redis недоступний (%s) — 503", action, error)
            return JSONResponse(status_code=503, headers={"Retry-After": "60"},
                                content={"detail": "вхід тимчасово недоступний: спробуй за хвилину"})
        logger.warning("rate limit %s: Redis недоступний (%s) — запит пропущено без ліміту", action, error)
        return await call_next(request)                     # fail-open
```

`TestClient`, `REDIS_URL` is a port where nothing is listening, the password is correct:

```text
WARNING news_hub: rate limit login: Redis недоступний (Error 111 connecting to 127.0.0.1:6399. Connect call failed ('127.0.0.1', 6399).) — 503
INFO news_hub: 5cca8a6c POST /api/admin/token → 503 2.5 ms
503 {'detail': 'вхід тимчасово недоступний: спробуй за хвилину'} Retry-After: 60
```

The answer says "login is temporarily unavailable: try again in a minute". It is `503` + `Retry-After`, not `500`: the client knows this is temporary. Tokens issued earlier keep working, because a signature checks them, not Redis. The test is `test_redis_down_login_fails_closed` in `tests/integration/test_redis.py`.

## Failed logins for one name { #login-lockout }

**The task.** The limit above counts attempts from **one address**. `news_hub` has one admin, and the default name is `admin`. An attacker with a thousand addresses (a botnet, a proxy pool) has 5 attempts from each per 5 minutes, that is 5000 passwords in 5 minutes, and the per-address limit does not see it. The first version of the step had only that limit; a security review found this, not a test: the tests checked one address.

??? question "Think: how do you count the attempts of a thousand different addresses if each has its own counter?"
    Count not by address but by **what** is being attacked: the user name. A thousand addresses hit one name `admin`, so a counter per name sees all the attempts together. The analogy is a cash machine: the card is blocked after three wrong PINs, no matter at which machines they were entered.

**The change.** A second counter, per **name**, across all addresses. Only failed logins are counted; a successful one resets the counter:

```python title="news_hub/security.py (fragment)"
LOGIN_FAIL_LIMIT = int(os.getenv("LOGIN_FAIL_LIMIT", "20"))       # failed logins for one name per window
LOGIN_FAIL_WINDOW = int(os.getenv("LOGIN_FAIL_WINDOW", "900"))    # seconds


class LoginGuard:
    def __init__(self, redis: Redis, limit: int = LOGIN_FAIL_LIMIT, window: int = LOGIN_FAIL_WINDOW) -> None:
        self._redis, self.limit, self.window = redis, limit, window

    @staticmethod
    def key(username: str) -> str:
        return "login:fail:" + hashlib.sha256(username.casefold().encode()).hexdigest()[:32]

    async def retry_after(self, username: str) -> int:
        """0 — you may try; otherwise, for how many seconds login under this name is closed."""
        key = self.key(username)
        count = await self._redis.get(key)
        if count is None or int(count) < self.limit:
            return 0
        return max(int(await self._redis.ttl(key)), 1)

    async def failed(self, username: str) -> None:
        async with self._redis.pipeline(transaction=True) as pipe:      # INCR + EXPIRE NX — together, as in RateLimiter
            pipe.incr(self.key(username))
            pipe.expire(self.key(username), self.window, nx=True)
            await pipe.execute()

    async def succeeded(self, username: str) -> None:
        await self._redis.delete(self.key(username))
```

- **The check comes before bcrypt.** A closed name answers `429` at once: brute force does not even spend the server's CPU time.
- **The name goes into the key as a hash, after `casefold()`.** No arbitrary string from the client gets into Redis, and `ADMIN` and `admin` share one counter: you cannot get around the limit by changing the case.
- **A foreign name is counted the same way.** The answer for `editor` and for `admin` is the same, so you cannot use the limit to guess which name is real.
- **`INCR` + `EXPIRE NX` in one transaction** is the same technique as in the rate limit of [step 4](../04_middleware_redis/rate_limit.md#two-commands): the counter is atomic, and the window is counted from the first failure.

**The result.** `TestClient`; in the second part the per-address limit is raised to 1000 (`middleware.LIMITS["login"] = (1000, 300)`), so one address in the example imitates a thousand:

```text
--- «тисяча адрес»: ліміт на адресу знято, лишається лічильник на ім'я
20 невдалих: [401] × 20
429 {'detail': 'забагато невдалих входів під цим іменем; спробуй через 900 с'} Retry-After: 900
ADMIN: 429
editor: 401 {'detail': "неправильне ім'я або пароль"}
ключі в Redis: ['login:fail:1553cc62ff246044c683a61e203e6554', 'login:fail:8c6976e5b5410415bde908bd4dee15df']
```

The output reads: the per-address limit is removed, only the per-name counter is left; 20 failures give `401`; then too many failed logins under this name, try again in 900 s. The twenty-first attempt uses the **right** password and still gets `429`: otherwise brute force would simply wait for the guessed password. `ADMIN` is the same counter, `editor` has its own, still open. The tests are `test_login_lockout_counts_failures_per_name_from_any_address` (API: 20 × `401`, then `429` with `Retry-After`, another name is not closed) and `test_login_guard_counts_per_name_and_resets_on_success` (unit: case, reset, a hash in the key). If you remove `await guard.failed(...)` in a copy of the step, the first one fails: `1 failed, 321 passed`.

**The price.** An attacker can deliberately close the login for the real admin too, for 15 minutes, as long as the key lives. For a single admin this is better than unlimited brute force; `LOGIN_FAIL_LIMIT` and `LOGIN_FAIL_WINDOW` are environment variables.

| Limit | Key | What it counts | Default |
|---|---|---|---|
| middleware `login` | `rate:login:<адреса>` | all attempts from one address | 5 per 300 s |
| `LoginGuard` | `login:fail:<sha256(ім'я)[:32]>` | failed logins under one name from all addresses | 20 per 900 s |

## bcrypt in a thread pool { #threadpool }

**The task.** `admin_token` is `async def`, and `bcrypt.checkpw` is an ordinary function that computes on the CPU for 0.2 s. Called directly, it stops the **event loop**: while the password is being checked, uvicorn serves no other request. Five simultaneous login attempts make a second during which the application does not answer even `GET /health`.

??? question "Think: why would `await` not help here? The endpoint is asynchronous."
    `await` gives control back to the event loop only where something is being **waited** for: the network, the disk, `asyncio.sleep`. bcrypt waits for nothing: it computes, and all that time it occupies the only thread in which the event loop runs. An `async def` without a single `await` inside blocks just like an ordinary function. So slow computation is moved into a separate thread: `run_in_threadpool` starts the function in a thread pool, and meanwhile the event loop serves other requests.

**The change.** `await run_in_threadpool(authenticate, settings, body.username, body.password)`: bcrypt goes into the thread pool, and the event loop is free (an experiment with bcrypt in the event loop is in [Why the Server Freezes](../../04_async/blocking_code.md#bcrypt)).

**The result.** uvicorn, a hash with 12 rounds, 5 simultaneous logins and `GET /health` 50 ms after them; 5 runs each (measured on a copy of the step):

```text
до (bcrypt у циклі подій):
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 1.091 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.158 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 1.051 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.159 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.978 с
після (run_in_threadpool):
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.003 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.003 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.003 с
входи: [401, 401, 401, 401, 401]; GET /health → 200 за 0.004 с
входи: [429, 429, 429, 429, 429]; GET /health → 200 за 0.002 с
```

"Before" (bcrypt in the event loop) the wait was from 0.16 to 1.09 s (depending on how many password checks managed to queue up before `/health`), "after" it is 2–4 ms. The last line is the twenty-first failure for the name `admin`: `LoginGuard` kicked in.

A test does not show this: if you put the direct call of `authenticate` back in a copy of the step, `pytest` gives `322 passed, 2 deselected`. Like `compare_digest`, this is a matter of time, not of the result, so the rule is written down in the step's `CLAUDE.md`.

## Security headers and /docs { #security-headers }

**The task.** The API returns JSON, but the response is read by a browser (theory: [Security headers](../../08_security/secrets_and_headers.md#security-headers)). Without hints it may "guess" that the JSON is HTML (and run a script from a news field), embed an API page into a foreign frame or send the address in `Referer` to third-party sites. And `/docs` and `/openapi.json` on a public server are a map of all endpoints for anyone.

??? question "Think: the security headers must be added to every response, including `401` and `429`. Where should this be done: in the endpoints or elsewhere?"
    Not in the endpoints: there are dozens of them, and a `429` from the rate limit never even reaches an endpoint. We need a place that **every** response passes through: middleware. And it must be **outside** `rate_limit`, to wrap its responses too. The order of middleware in FastAPI is "the last registered one is the outermost".

**Change 1: headers on every response.** A separate middleware between `request_context` (outer) and `rate_limit`, so both `429` and `401` get the headers:

```python title="news_hub/middleware.py (fragment)"
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",        # JSON is JSON, not "maybe HTML"
    "X-Frame-Options": "DENY",                  # do not embed in foreign pages (clickjacking)
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
}
API_CSP = "default-src 'none'; frame-ancestors 'none'"   # the API serves data, not pages: load nothing
DOCS_PATHS = ("/docs", "/redoc")


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_docs = str(scope["path"]).startswith(DOCS_PATHS)

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if not is_docs:
                    headers.setdefault("Content-Security-Policy", API_CSP)
            await send(message)

        await self.app(scope, receive, send_with_headers)
```

```python title="news_hub/api.py (fragment)"
# Middleware: the last registered one is the outermost. A request goes request_context → SecurityHeaders → rate_limit
# → invalidate_cache → endpoint, the response goes in reverse order (so a 429 gets the security headers too).
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.add_middleware(SecurityHeadersMiddleware)
app.middleware("http")(request_context)
```

`/docs` and `/redoc` go without CSP: Swagger UI loads scripts and styles from a CDN, and `default-src 'none'` would make the page empty. They do get the other headers.

**Why pure ASGI and not one more `@app.middleware("http")`.** The first version of this middleware was a third layer of `app.middleware("http")`. Every such layer (`BaseHTTPMiddleware`) changes **when** background tasks finish relative to the response, and the background analysis tests sometimes started to fail with `KeyError: 'job_id'`. Measured on step 8, `pytest -m integration`: the old code had 0 failures in 8 runs, with a third `BaseHTTPMiddleware` layer 3 in 20, with pure ASGI 0 in 25. It is a race: on the full `pytest` of step 12, even with `BaseHTTPMiddleware` it happened 0 times in 6, so one green run proves nothing. This layer needs neither the request body nor the response body: it only adds headers to the first ASGI message `http.response.start` and changes nothing in how the response is sent. The flaky test here was not "noise" but a signal: the change touched the order of execution, even if every single run could pass.

**The result.** `TestClient`, four responses:

```text
--- заголовки безпеки
GET /api/news → 200
    x-content-type-options: nosniff
    x-frame-options: DENY
    referrer-policy: no-referrer
    cross-origin-opener-policy: same-origin
    content-security-policy: default-src 'none'; frame-ancestors 'none'
GET /api/news/999999 → 404
    x-content-type-options: nosniff
    x-frame-options: DENY
    referrer-policy: no-referrer
    cross-origin-opener-policy: same-origin
    content-security-policy: default-src 'none'; frame-ancestors 'none'
DELETE /api/news → 401
    x-content-type-options: nosniff
    x-frame-options: DENY
    referrer-policy: no-referrer
    cross-origin-opener-policy: same-origin
    content-security-policy: default-src 'none'; frame-ancestors 'none'
GET /docs → 200
    x-content-type-options: nosniff
    x-frame-options: DENY
    referrer-policy: no-referrer
    cross-origin-opener-policy: same-origin
    content-security-policy: —
```

The test is `test_security_headers_on_every_answer`: the same three API responses and `/docs` without CSP. Without `app.add_middleware(SecurityHeadersMiddleware)` it fails: `1 failed, 321 passed`.

The application does not set HSTS (`Strict-Transport-Security`): that is the job of whoever terminates TLS (nginx, step 11), and only on `https`.

**Change 2: `/docs` is switched off with an environment variable.**

```python title="news_hub/api.py (fragment)"
def docs_enabled(value: str | None = None) -> bool:
    """/docs, /redoc and /openapi.json: locally yes; on a public server DOCS_ENABLED=false (Compose)."""
    value = os.getenv("DOCS_ENABLED", "true") if value is None else value
    return value.strip().lower() not in {"0", "false", "no", "off"}


DOCS = docs_enabled()

app = FastAPI(
    title="news_hub API",
    docs_url="/docs" if DOCS else None,
    redoc_url="/redoc" if DOCS else None,
    openapi_url="/openapi.json" if DOCS else None,
    ...
)
```

```text
DOCS_ENABLED не задано:
/docs           → 200
/redoc          → 200
/openapi.json   → 200
/api/news/count → 200
DOCS_ENABLED=false:
/docs           → 404
/redoc          → 404
/openapi.json   → 404
/api/news/count → 200
```

(The first line of the output means "`DOCS_ENABLED` is not set".) Locally the documentation stays on: you use it throughout this step. On a server Compose switches it off ([step 11](../11_compose_deploy/env_secrets.md)). A switched-off `/docs` is not protection in itself: the closed endpoints require a token anyway. But the map of the API is not lying in the open. The test is `test_docs_enabled` (7 values: `true`, `1`, empty, `false`, `0`, ` Off `, `no`).

## Limits of this solution { #limits }

- **A token cannot be revoked.** The server stores nothing, so a stolen token works until `exp` (30 min). The protection is a short lifetime and replacing `JWT_SECRET`, which cancels **all** tokens at once. Revoking individual tokens, refresh tokens and sessions are covered in the theory: [Authentication](../../08_security/authentication.md).
- **The login lockout hits the real admin too.** 20 failures under the name `admin` from any addresses close the login for 15 minutes. This is a deliberate trade: 15 minutes without login is better than unlimited brute force.
- **One admin.** The name and hash are in the environment, there are no other roles. Several users need a users table; the `role` in the token is already ready for that.
- **The secret is in the process memory.** Whoever has read the server's environment variables can sign a token. Secrets live only in the environment and in the secret stores of CI, not in the image and not in git (steps 10–12).

## The rule { #rule }

!!! tip "Rule"
    The password is only a bcrypt hash in the environment; the JWT secret is long, random, with no default value; bad settings stop the startup. The algorithm is in the code, `decode` requires `exp` and forgives only a few seconds of clock skew. The check is a dependency `dependencies=[AdminDep]`: `401` means we do not know who this is, `403` means we know, but they may not. One answer for a foreign name and a foreign password; two limits, per address and per name; bcrypt in a thread pool, a response with a token is `no-store`. Security headers are set by a pure ASGI middleware on every response, and `/docs` is switched off on the server.

**Next:** [SSRF Prevention in Python: Check the IP and Redirects](ssrf.md).

**Official documentation:** [Security](https://fastapi.tiangolo.com/tutorial/security/): OAuth2, Bearer, `/docs`; [OAuth2 with Password, Bearer with JWT](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/): the password hash and the token.
