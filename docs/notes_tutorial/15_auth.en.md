---
title: "FastAPI JWT Authentication Tutorial: Login and Passwords"
description: "A FastAPI JWT authentication tutorial: registration, Argon2 password hashing, OAuth2 login with POST /token, get_current_user and the 401 answer."
---

# FastAPI JWT Authentication Tutorial: Login and Passwords { #auth }

**In short.** The user sends a login and password to `POST /token` once, and the server checks the password hash and issues a signed JWT with an expiry time. After that the client adds the token to the `Authorization: Bearer` header, and the `get_current_user` dependency checks it and finds the user.

> Route ["Zero to Hero: Notes"](index.md) · chapter 15 of 24 · [← 14. Rate Limiting: Error 429](14_rate_limit.md) · [16. Permissions: Only Your Own Data →](16_owner.md)
> Code: [`auth_01_users`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_01_users) — users and passwords, [`auth_02_token`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_02_token) — login and JWT; the main files: [`security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/security.py), [`routers/auth.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/routers/auth.py), [`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/dependencies.py).
> Theory: [Passwords](../08_security/passwords.md), [Authentication](../08_security/authentication.md), [Secrets and headers](../08_security/secrets_and_headers.md#secrets).

> **What you will take away from this chapter.** You will understand how "who you are" (authentication) differs from "what you are allowed to do" (authorization). You will store a password so that it cannot be read even with a copy of the database: an Argon2 hash with a salt. You will build login by the OAuth2 standard — `POST /token` with a **form** — issue a JWT and take it apart by hand. You will write the `get_current_user` dependency, which turns the `Authorization: Bearer …` header into a user, and see how FastAPI answers `401` by itself. And all the way, Django is next to you, where half of this is already built in.

## Where we are { #where }

After [chapter 14](14_rate_limit.md) the notes API can do a lot: a database with migrations, middleware with a request number and timing, a cache in Redis, a limit on changes. But it does not know **who** is making a request. Anyone who knows the address sees and changes everything.

## Story: "anyone can see my notes" { #story }

Taras shows the app to a friend. The friend opens `GET /notes` in a browser and sees Taras's note "Купити корм коту" ("Buy cat food"), and all of Dmytro's notes too. As a joke, the friend sends `DELETE /notes/2`. The note is gone.

"I need a login," says Taras. "Like in Django: a username, a password, and after that I see only my own things."

Dmytro splits the task in two:

1. **Who are you?** Prove that it really is Taras making the request. This is **authentication**. This chapter.
2. **What are you allowed to do?** Taras sees and changes only his own notes. This is **authorization**. [Chapter 16](16_owner.md).

??? question "Think: Taras suggests simply sending `?user=taras` with every request. Why is that not authentication?"
    Because it is a **claim**, not a **proof**. Anyone can write `?user=taras`. Authentication means checking that the client knows something only Taras knows (a password), or has something the server gave only to Taras (a signed token).

## Idea: a pass at the factory gate { #idea }

Picture a big factory. At the gate a guard checks your passport — **once** — and gives you a plastic pass with a photo, your surname and the date it is valid until. From then on you walk through the workshops with the pass: every foreman looks at it and never asks for the passport again.

- **The passport** is the username and password. You show them once: `POST /token`.
- **The pass** is the token (JWT). You carry it in every request: `Authorization: Bearer <token>`.
- **The hologram on the pass** is the token's signature. A pass can be faked, but without the hologram it will not be accepted.
- **The date on the pass** is `exp`: after it the pass is not valid, and you have to go to the gate again.
- **The guard does not keep your passport in a drawer**: the server does not store the password, only its fingerprint (a hash).

## Part 1. Passwords: we store a fingerprint, not the password { #passwords }

### Why not the password { #why-hash }

Some day somebody will read the `users` table: a bug in the code, a stolen backup, an admin with too much access. If there are passwords in it, the attacker gets the keys not only to the notes but to email too, because people reuse passwords.

So we store a **hash**: the result of a function that is easy to compute from a password but impossible to reverse. At login the server hashes the entered password and compares the hashes.

Two additions make a hash really safe:

- **Salt**: random bytes, different for every password. The same password of two people gives **different** hashes, so tables of hashes computed in advance do not help.
- **Slowness**: a password hash is deliberately slow to compute (tens of milliseconds) and eats memory. For one login you do not notice it, but trying millions of passwords becomes very expensive. That is why we use not SHA-256 (it is fast) but special algorithms: Argon2, bcrypt, PBKDF2.

In detail: [Passwords: why not SHA-256](../08_security/passwords.md#why-not-sha256), [salt](../08_security/passwords.md#salt).

### Real hashes: Argon2 and Django side by side { #hash-formats }

The official FastAPI tutorial recommends [`pwdlib`](https://frankie567.github.io/pwdlib/) with Argon2. Django has its own built-in `make_password` with PBKDF2. Here is the same password `Sup3r-secret!` hashed twice in each:

```text
django A: pbkdf2_sha256$1500000$smWoHr75DMS3JwREpQ3TvF$fCNicRMWWcvefcYcMMn7Tk3qOieHcaEFyswwSqsPKvI=
django B: pbkdf2_sha256$1500000$i7yGofcPAPDwiOPe64ofmh$BTUIUvJn9KCg5P1cM8AyHpOlOGtsuU81pkGaGYrwQDY=
same? False True False
argon A: $argon2id$v=19$m=65536,t=3,p=4$6R/c0W7pjAgQVHW4/6x6xw$a+SdE0wbJstcK+kF8R7EQ1YDcQmZUhw8TjcosTikI6g
argon B: $argon2id$v=19$m=65536,t=3,p=4$N4F7zjKZYK6O/1LgcmRFAg$mAivzvANTCKo/sdbupGH4MC5i90Emoz6B1i6IJ0Gj98
same? False True False
verify ms: 49.8
```

`same? False True False` means three checks: hashes A and B are different; the right password matches; `sup3r-secret!` with a small letter does not.

| Part of the string | Django | Argon2 (`pwdlib`) |
|---|---|---|
| algorithm | `pbkdf2_sha256` | `argon2id`, version `v=19` |
| "cost" | `1500000` iterations | `m=65536` (64 MB of memory), `t=3` passes, `p=4` threads |
| salt | `smWoHr75DMS3JwREpQ3TvF` | `6R/c0W7pjAgQVHW4/6x6xw` |
| the hash itself | the last piece | the last piece |

The hash string holds **everything** needed for the check: the algorithm, its settings, the salt. So `verify` needs nothing but the password and this string. And so you can change the algorithm later: old hashes are checked with the old one, new ones are written with the new one ([rehashing](../08_security/passwords.md#rehash)).

??? question "Think: `verify` takes 50 ms. Is that not too slow for an API?"
    For **login** it is fine: a person logs in once an hour and will not notice 50 ms. For **every** request it would be too much. That is exactly why the password is checked once, at login, and after that you go around with a token, which takes microseconds to check (part 2).

### Code change: `security.py` and the `users` table { #change-users }

```python title="auth_01_users/notes_app/security.py"
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()       # Argon2id with the recommended settings


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)
```

A new table means a new migration `0003`: `users(id, username UNIQUE, password_hash)` and the first two users, `olena` (Olena is Dmytro's mum, she also keeps notes in his app) and `taras`, with the password `Sup3r-secret!`. The table holds only the hash:

```python title="auth_01_users/notes_app/tables.py (fragment)"
class UserRow(Base):
    """NEW in auth step 1. There is no password here, only its hash."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)     # UNIQUE: the database will not accept two "olena"
    password_hash: Mapped[str] = mapped_column(String(200))
```

Two Pydantic models, input and output, like `NoteCreate` and `Note` from [chapter 3](03_writing.md):

```python title="auth_01_users/notes_app/schemas.py (fragment)"
class UserCreate(BaseModel):
    """Input for POST /users: registration."""
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)


class User(BaseModel):
    """Output: the user as the client sees them. No password and no hash here: we NEVER send them out."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
```

The registration endpoint `POST /users` checks that the name is free and saves the hash (`UserStorage.create`):

```text
$ curl -s -X POST localhost:8000/users -H 'Content-Type: application/json' \
       -d '{"username":"marta","password":"Marta-pass-2026"}'
{"id":3,"username":"marta"}

$ curl -s -X POST localhost:8000/users -H 'Content-Type: application/json' \
       -d '{"username":"olena","password":"Sup3r-secret!"}'
{"detail":"Ім'я olena вже зайняте"}
```

The second answer, `Ім'я olena вже зайняте`, means "The name olena is already taken".

### A password in the log is a leak too { #log-masking }

Ever since [chapter 1](01_first_api.md), `request_log` has been printing the body of every request. Now there are passwords in the body, and the server console (and with it log files and log collection systems) would become a store of plain-text passwords. So in step `auth_01_users` the log replaces the values of fields with `password` in their name with `***`, both in JSON and in a form. A real console (`тіло` means "body"):

```text
──► POST /users   тіло: {"username": "marta", "password": "***"}
    ендпоінт register(username='marta')
──► POST /token   тіло: username=olena&password=***
    ендпоінт login(username='olena')
```

And the endpoint itself writes only `username` to the log, not the whole `UserCreate` model. More in [what not to write to logs](../08_security/secrets_and_headers.md#logging).

## Part 2. Login: a token instead of a password in every request { #token }

### The OAuth2 "password" standard: a form, not JSON { #password-flow }

FastAPI gives you ready-made pieces of the OAuth2 standard (the "password" flow): the client sends `username` and `password` to `POST /token` as a **form** (`application/x-www-form-urlencoded`) and gets back `{"access_token": "...", "token_type": "bearer"}`. This is exactly how the **Authorize** button in `/docs` works.

```python title="auth_02_token/notes_app/routers/auth.py (fragment)"
@router.post("/token", summary="Увійти: отримати токен",
             responses={401: {"description": "Невірне ім'я або пароль"}})
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], users: UserStorageDep) -> Token:
    """Checks the password against the hash and issues an access token for ACCESS_TOKEN_MINUTES minutes."""
    log_step("ендпоінт login", username=form.username)
    row = users.get_by_username(form.username)
    # No such user: we still compute a hash (DUMMY_HASH), so the response time does not reveal that the name is missing
    password_ok = verify_password(form.password, row.password_hash if row else DUMMY_HASH)
    if row is None or not password_ok:
        raise HTTPException(status_code=401, detail="Невірне ім'я або пароль",
                            headers={"WWW-Authenticate": "Bearer"})
    return Token(access_token=create_access_token(row.username))
```

`OAuth2PasswordRequestForm` is a dependency class with the form fields `username`, `password` (and the optional `scope`, `client_id`). Forms need the `python-multipart` package; it is in `requirements.txt`.

The responses:

```text
$ curl -s -X POST localhost:8000/token -H 'Content-Type: application/json' \
       -d '{"username":"olena","password":"Sup3r-secret!"}'
{"detail":[{"type":"missing","loc":["body","username"],"msg":"Field required","input":null},{"type":"missing","loc":["body","password"],"msg":"Field required","input":null}]}

$ curl -s -X POST localhost:8000/token -d username=olena -d 'password=Sup3r-secret!'
{"access_token":"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJvbGVuYSIsImV4cCI6MTc5NzU5Mjk1MX0.6zY-TDv20zmiw5vE7iVVFXPV_GcuT9tJuaYDIWu0V5c","token_type":"bearer"}
```

JSON gives `422`: FastAPI did not find the form fields. `curl -d` sends a form. In `requests` the difference is the same as in [chapter 3](03_writing.md): `data={...}` is a form, `json={...}` is JSON.

??? question "Think: why `POST /token` and not `GET /token?username=olena&password=...`?"
    An address with a query string ends up in the logs of servers and proxies, in the browser history, in the `Referer` header. A password in it is a password in dozens of places you do not control. The body of a `POST` is not written there (and we have just taught our own log to hide `password`).

### A wrong password and an unknown name: the same answer { #same-answer }

```text
$ curl -s -X POST localhost:8000/token -d username=olena -d 'password=sup3r-secret!'
{"detail":"Невірне ім'я або пароль"}
$ curl -s -X POST localhost:8000/token -d username=nobody -d 'password=Sup3r-secret!'
{"detail":"Невірне ім'я або пароль"}
```

Both answers say `Невірне ім'я або пароль` ("Wrong username or password"). If the answers differed ("no such user" / "wrong password"), an attacker would first collect a list of real names and only then try passwords for those.

But the difference can be not only in the text but also in the **time**. That is why there is `DUMMY_HASH`: if there is no such user, the server computes a hash anyway. Real measurements (`curl -w %{time_total}`, seconds, three tries each of "olena with a wrong password" and "nobody"; the headings say "without `DUMMY_HASH` (the server answers 401 at once if there is no such name)" and "with `DUMMY_HASH` (step auth_02_token)"):

```text
без DUMMY_HASH (сервер одразу відповідає 401, якщо імені немає):
0.096038 0.004098
0.051749 0.003681
0.051756 0.004314

з DUMMY_HASH (крок auth_02_token):
0.115123 0.046369
0.046054 0.043460
0.045606 0.047085
```

Without `DUMMY_HASH`, "nobody" answers in 4 ms and a real name in 50 ms: with a stopwatch you can see whether a name exists. With `DUMMY_HASH` both take about 45 ms. In detail: [username enumeration](../08_security/passwords.md#enumeration), [constant-time comparison](../08_security/passwords.md#constant-time).

### JWT: what is inside the token { #jwt }

A token is three parts separated by dots: `header.payload.signature`. The first two are just JSON encoded with base64url. Let us decode the real token from the output above:

```text
$ echo "$TOKEN" | tr '.' '\n' | head -2 | while read p; do python3 -c "import base64,sys; p=sys.argv[1]; print(base64.urlsafe_b64decode(p+'='*(-len(p)%4)).decode())" "$p"; done
{"alg":"HS256","typ":"JWT"}
{"sub":"olena","exp":1797592951}
```

- `sub` (subject) is **who**: the username.
- `exp` (expiration) is **until when**: seconds since 1970; `1797592951` is 2026-12-18 11:22:31 UTC, exactly 30 minutes after login (`ACCESS_TOKEN_MINUTES`).
- the third part is the **signature**: HMAC-SHA256 of the first two parts with the key `SECRET_KEY`.

**Anyone can read** the payload, so nothing secret goes into a token. But **changing** it without the key does not work. Let us try to replace `"sub":"olena"` with `"sub":"taras"` and keep Olena's signature:

```text
$ curl -s -i -H "Authorization: Bearer $HEADER.$FORGED_PAYLOAD.$SIGNATURE" localhost:8000/users/me
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Потрібен дійсний токен: POST /token"}
```

The server computed the signature again for the new payload, it did not match, so `401` (`Потрібен дійсний токен` means "A valid token is required"). This is the "hologram" from our comparison.

```python title="auth_02_token/notes_app/security.py (fragment)"
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-not-for-production-change-me")   # ≥ 32 bytes for HS256
ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.environ.get("ACCESS_TOKEN_MINUTES", "30"))


def create_access_token(username: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": username, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def read_token(token: str) -> str | None:
    """The name from the token if the signature is right and the time is not up; otherwise None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])   # checks both the signature and exp
    except jwt.InvalidTokenError:
        return None
    return payload.get("sub")
```

Three details that are easy to miss:

- `algorithms=[ALGORITHM]` is the **list of allowed** algorithms. Without it the library could trust the `alg` field of the token, which the client writes ([JWT checks](../08_security/authentication.md#jwt-checks)).
- `jwt.decode` checks `exp` by itself: an expired token raises `ExpiredSignatureError`, a subclass of `InvalidTokenError`.
- **The key** comes only from an environment variable, and it is long. With a short one PyJWT warns you itself (the output for the key `short-key`):

    ```text
    InsecureKeyLengthWarning: The HMAC key is 9 bytes long, which is below the minimum recommended length of 32 bytes for SHA256. See RFC 7518 Section 3.2.
    ```

    Your own key: `python -c "import secrets; print(secrets.token_hex(32))"`. Whoever knows the key can issue any token on behalf of anyone. More in [secrets](../08_security/secrets_and_headers.md#secrets), [weak secret](../08_security/secrets_and_headers.md#weak-secret).

### The "current user" dependency { #current-user }

Now every endpoint has to know who has come. You already know the tool from [chapter 6](06_dependencies.md): a **dependency**.

```python title="auth_02_token/notes_app/dependencies.py (fragment)"
# OAuth2PasswordBearer reads the "Authorization: Bearer <token>" header.
# No header → 401 at once. tokenUrl is where /docs sends the login and password (the Authorize button).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], users: UserStorageDep) -> User:
    """The user from the token. Wrong signature, time is up, user no longer exists → 401."""
    username = read_token(token)
    row = users.get_by_username(username) if username else None
    if row is None:
        raise HTTPException(
            status_code=401,
            detail="Потрібен дійсний токен: POST /token",
            headers={"WWW-Authenticate": "Bearer"},          # the standard: tells the client HOW to log in
        )
    log_step("залежність get_current_user", username=row.username)
    return User.model_validate(row)


CurrentUser = Annotated[User, Depends(get_current_user)]
```

The chain for `GET /users/me`:

```mermaid
flowchart LR
    req["GET /users/me<br>Authorization: Bearer eyJ…"] --> scheme{"oauth2_scheme:<br>is there a header?"}
    scheme -->|no| e401a["401 Not authenticated<br>FastAPI answered by itself"]
    scheme -->|yes| read{"read_token:<br>signature and exp?"}
    read -->|no| e401b["401 A valid token is required"]
    read -->|yes| user{"users.get_by_username:<br>does the user exist?"}
    user -->|no| e401b
    user -->|yes| ok["read_me(user) → 200"]
    class req,ok step;
    class scheme,read,user decision;
    class e401a,e401b error;
    class ok success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

A real console, with a token and without one:

```text
──► GET /users/me
  middleware add_request_id: ДО — номер запиту 908c277a
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    SQL  SELECT users.id, users.username, users.password_hash FROM users WHERE users.username = ?   параметри: ('olena',)
    залежність get_current_user(username='olena')
    ендпоінт read_me(user=User(id=1, username='olena'))
  middleware add_process_time: ПІСЛЯ — 11.1 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /users/me · 11.4 мс

──► GET /users/me
  middleware add_request_id: ДО — номер запиту d81bf66f
  middleware add_process_time: ДО — запускаємо секундомір
  middleware add_process_time: ПІСЛЯ — 0.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 401 GET /users/me · 0.6 мс   ← FastAPI відповів сам, наш код не викликався
```

Without the header, `oauth2_scheme` answered `401` before our code: no SQL, no session. The note on the last line says "FastAPI answered by itself, our code was not called". Note: checking a token is **not** a password hash but an HMAC signature; the 11 ms here are mostly the first SQL query, not cryptography.

### Notes only with a token, the router unchanged { #protect-notes }

In `main.py` the dependency is added to the notes router, just like `limit_writes` in [chapter 14](14_rate_limit.md#change-main):

```python title="auth_02_token/notes_app/main.py (фрагмент)"
app.include_router(
    notes.router,
    dependencies=[Depends(get_current_user), Depends(limit_writes)],     # спершу «хто ти», потім ліміт
    responses={401: {"description": "Немає токена або він недійсний"},
               429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)
app.include_router(users.router, dependencies=[Depends(limit_writes)])    # реєстрація — теж зміна, теж ліміт
app.include_router(auth.router)
```

```text
$ curl -si localhost:8000/notes
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Not authenticated"}

$ curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/users/me
{"id":1,"username":"olena"}
$ curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $TOKEN" localhost:8000/notes
200
```

The `WWW-Authenticate: Bearer` header is a requirement of the standard ([RFC 6750, section 3](https://datatracker.ietf.org/doc/html/rfc6750#section-3)): a `401` has to tell the client **how** to log in.

`/docs` now has an **Authorize** button with a padlock: enter `olena` / `Sup3r-secret!`, and Swagger itself sends the form to `tokenUrl="token"` and adds the token to every request.

??? question "Think: the notes are still shared, and Taras with a token sees Dmytro's notes. So what did this chapter give?"
    Now the server **knows** who is making the request: `CurrentUser` is available in every notes endpoint. Taras's anonymous friend can no longer delete anything: `401`. And "everyone sees only their own" is already **authorization**, a rule about data, and it needs an owner on every note: [chapter 16](16_owner.md).

## Result { #result }

| Request | Response |
|---|---|
| `GET /notes` without the header | `401 Not authenticated`, `WWW-Authenticate: Bearer` |
| `POST /users` with a new name | `201 {"id": 3, "username": "marta"}` — no password, no hash |
| `POST /users` with a taken name | `409` |
| `POST /token` with JSON | `422`: the form fields are missing |
| `POST /token` with a form, right password | `200 {"access_token": "eyJ…", "token_type": "bearer"}` |
| `POST /token` wrong password / unknown name | the same `401` and the same time |
| `GET /users/me` with a token | `200 {"id": 1, "username": "olena"}` |
| a token with a changed payload, expired, or with someone else's key | `401 Потрібен дійсний токен` ("A valid token is required") |

## Rule { #rule }

> A password exists only as a salted hash made by a slow algorithm; it is not in the database, not in the log, not in a response. The password is checked **once**, and a signed token with an expiry time is issued. Every later request proves "who I am" with the token, and the `get_current_user` dependency checks the signature, `exp` and that the user still exists.

## How Django does it { #django }

| What | FastAPI (this chapter) | Django |
|---|---|---|
| the users table | your own `UserRow`, migration `0003` | the built-in `auth_user` from `django.contrib.auth` |
| password hash | `pwdlib`, Argon2 | `make_password` / `check_password`, PBKDF2 by default ([how Django stores passwords](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/#how-django-stores-passwords)) |
| registration | `POST /users`, `UserCreate` | `UserCreationForm` or `User.objects.create_user(...)` |
| login for the site | — | a session: `login(request, user)`, the `sessionid` cookie |
| login for the API | `POST /token` → JWT (PyJWT) | DRF + `djangorestframework-simplejwt`: `POST /api/token/` → `{"access", "refresh"}` |
| "who has come" | the `CurrentUser` dependency | `request.user` (filled in by `AuthenticationMiddleware` or a DRF authentication class) |
| not logged in | `401` + `WWW-Authenticate: Bearer` | DRF: `401` if the first authentication class is JWT; otherwise `403` |

**Session or token.** A Django site keeps "who you are" on the **server**: the cookie holds only a random `sessionid`, and the session data is in the database. To log out, you delete the session, and that is it. A JWT keeps "who you are" in the **token itself**: the server stores nothing, so a token is easy to check on any server, but hard to "revoke" before `exp`. Hence the short `exp` of an access token.

**Refresh token.** simplejwt issues two tokens: a short **access** token (5 minutes by default) for requests, and a long **refresh** token (1 day) only for getting a new access token without the password. A stolen access token "burns out" quickly, and the refresh token does not travel with every request. Step `auth_02_token` has only an access token for 30 minutes: that way the idea itself is easier to see. How to add refresh: [Authentication: refresh tokens](../08_security/authentication.md#refresh), [revocation](../08_security/authentication.md#revocation).

The Django book: [login and users](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/auth_basics_full/), [JWT](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/jwt_tokens_full/).

## Compared with the previous step { #diff }

`без README` in the commands below means "without README".

```text
$ git diff --no-index --stat mw_04_rate_limit auth_01_users       (без README)
.../migrations/versions/0003_create_users_table.py | 39 ++++++++++++++++++++++
.../notes_app/dependencies.py                      | 10 +++++-
.../notes_app/main.py                              | 29 ++++++++--------
.../notes_app/request_log.py                       | 17 ++++++++--
.../notes_app/routers/users.py                     | 25 ++++++++++++++
.../notes_app/schemas.py                           | 15 +++++++++
/dev/null => auth_01_users/notes_app/security.py   | 23 +++++++++++++
.../notes_app/storage.py                           | 23 +++++++++++--
.../notes_app/tables.py                            | 19 +++++++++--
.../requirements.txt                               |  1 +
.../tests/test_main.py                             | 36 ++++++++++++++++++++
12 files changed, 218 insertions(+), 23 deletions(-)

$ git diff --no-index --stat auth_01_users auth_02_token          (без README)
.../notes_app/dependencies.py                      |  27 ++-
{auth_01_users => auth_02_token}/notes_app/main.py |  33 ++--
.../notes_app/routers/auth.py                      |  35 ++++
.../notes_app/routers/users.py                     |  11 +-
.../notes_app/schemas.py                           |   6 +
.../notes_app/security.py                          |  35 ++++
{auth_01_users => auth_02_token}/requirements.txt  |   2 +
{auth_01_users => auth_02_token}/tests/conftest.py |  14 +-
.../tests/test_main.py                             | 206 ++++++---------------
10 files changed, 200 insertions(+), 171 deletions(-)
```

`routers/notes.py` is in neither of the two lists: the notes endpoints have not changed.

## Try it { #try }

1. Register yourself through `/docs`, click **Authorize**, log in, and run `GET /users/me`.
2. Decode the payload of your token with the command from the [JWT](#jwt) section. What is in it, and what is not?
3. Start the server with `ACCESS_TOKEN_MINUTES=1`, get a token and run `GET /users/me` two minutes later.
4. Restart the server with a different `SECRET_KEY` and try the old token. Why `401`?
5. Look into the database: `sqlite3 notes.db "SELECT username, password_hash FROM users"`.

## Check yourself { #questions }

??? question "How does authentication differ from authorization? Which of them did this chapter give?"
    Authentication is "who you are" (password, token). Authorization is "what you are allowed to do" (your own notes, permissions). This chapter gave authentication: the server knows the user. Authorization is in chapter 16.

??? question "Why does the same password of Olena and Taras give different hashes in the table?"
    Salt: every password gets its own random bytes. They are written in the hash string, so the check is possible, while equal passwords cannot be spotted in the database.

??? question "Someone has read the payload of Olena's token. What is dangerous about that and what is not?"
    They learned the name `olena` and the `exp` time: nothing secret. They cannot change the payload and pass for someone else without `SECRET_KEY`: the signature will not match. It is dangerous if they have **the token itself**: then until `exp` they act as Olena. That is why a token is sent only over HTTPS and `exp` is made short.

??? question "Why `DUMMY_HASH` if the error text is the same?"
    Because the **time** would differ: without it the answer for a name that does not exist came in 4 ms instead of 50 ms, and by trying names one could collect a list of real ones.

??? question "Why does `POST /token` accept a form and not JSON?"
    The OAuth2 "password" standard says so; tools are built for it, including the Authorize button in `/docs`. In `requests` it is `data={...}`, in `curl` it is `-d`.

??? question "Why is there no SQL at all in the console when the `Authorization` header is missing?"
    `OAuth2PasswordBearer` is the first link of the chain. No header, and it raises `401` at once, so `get_current_user`, the session and the storage are never called.

## What's next { #next }

**Growth point.** The server knows who has come, but the notes are still shared. In [chapter 16](16_owner.md) every note gets an owner, someone else's note becomes `404`, the cache learns not to mix users up, and `/token` stops allowing password guessing.

Documentation: [Security in FastAPI](https://fastapi.tiangolo.com/tutorial/security/), [first steps](https://fastapi.tiangolo.com/tutorial/security/first-steps/), [current user](https://fastapi.tiangolo.com/tutorial/security/get-current-user/), [OAuth2 with a password](https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/), [hashing and JWT](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/#password-hashing); [pwdlib](https://frankie567.github.io/pwdlib/), [PyJWT: `exp`](https://pyjwt.readthedocs.io/en/stable/usage.html#expiration-time-claim-exp), [JWT — RFC 7519](https://datatracker.ietf.org/doc/html/rfc7519), [OWASP: password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html); Django: [authentication](https://docs.djangoproject.com/en/5.2/topics/auth/default/), [simplejwt](https://django-rest-framework-simplejwt.readthedocs.io/en/latest/).
