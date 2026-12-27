---
title: "FastAPI Authentication: OAuth2, JWT vs Session Cookies"
description: "FastAPI authentication: OAuth2PasswordBearer, form login, JWT checks, access and refresh tokens, logout, session cookies, CSRF and where to keep a token."
---

# FastAPI Authentication: OAuth2, JWT vs Session Cookies

**In short.** Authentication answers the question who you are. After login the server gives either a JWT, which the client sends in the `Authorization` header, or a session in a cookie. A JWT is convenient for mobile apps, but it is hard to revoke before it expires. For a site in a browser a session in an `HttpOnly` cookie is simpler.

> **What you will take away from this chapter.** You will understand how a server "remembers" who has logged in, although HTTP remembers nothing. First you will build a login token in plain Python, with `base64`, `json` and `hmac`, and see that this is exactly what a JWT is. Then you will walk the path of the official FastAPI tutorial: token in a header (`OAuth2PasswordBearer`) → current user → form login → JWT and password hash. After that comes what the tutorial only mentions: what exactly to check in a JWT, access and refresh, logout and revocation, a session in a cookie, CSRF, where to keep a token in the browser, password reset. Code: [`token_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/token_plain_demo.py), [`auth_steps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_steps_demo.py), [`auth_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_app.py) with [`auth_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_demo.py); versions: FastAPI 0.168.1, PyJWT 2.15, pwdlib 0.4.

## Story: a Hundred Requests After Login { #story }

Taras is writing a mobile app for Dmytro's notes. Olena opens the app and types her name and password. The server checks the password; you saw how in the chapter [Passwords](passwords.md). Then Olena scrolls the list, opens a note, edits another one: a hundred requests in five minutes.

??? question "Think: how will the server know that these hundred requests are from Olena? Maybe just send the password with every request?"
    You can do that (it is *HTTP Basic*: the name and password in a header of every request), but it is bad:

    - a hundred requests are a hundred chances to intercept the password, and Olena's password most likely also opens her mail;
    - every check is a slow bcrypt or Argon2 (~0.2 s). A hundred requests are 20 seconds of processor time only to make sure again and again that this is Olena;
    - the app has to keep the password on the phone.

    So the password is checked **once**, and something else is issued instead: something short-lived that is not a disaster to lose.

HTTP does not remember earlier requests: for the server every request is new. After login the client gets a **credential**: a session identifier in a cookie or a token in a header. This chapter is about how these credentials work.

If you came with the question "JWT or REST API", start with [the short page about the difference](jwt_vs_rest_api.md). Authentication answers the question **"who are you"**. What this person is allowed to do is authorization, [the next page](authorization.md).

## The Idea in Simple Words { #idea }

Two everyday pictures:

- **A cloakroom tag** is a *session*. The tag has only a number, which means nothing by itself. The coat hangs in the cloakroom, and the attendant finds it by the number. Lose the tag, and the attendant simply "forgets" that number, so nothing can be got with it any more.
- **A pass with a stamp** is a *token* (JWT). Everything is written on the pass: the name, the date it is valid until. The guard asks nobody, they look at the stamp. You cannot forge the stamp, but anyone can read the pass. And "revoking" a pass that is already in somebody's hands is not easy: the guard needs a list of the stolen ones.

Both are *bearer* credentials: whoever holds the tag or the pass is treated as its owner.

## First, Plain Python { #plain-python }

Let us make a "pass" ourselves, with only the standard library. We start with the most naive one: the token is the user's name.

```python title="token_plain_demo.py (fragment)"
sessions = {"olena": "olena"}                     # the server gave Olena the token "olena"


def who_naive(token: str) -> str | None:
    return sessions.get(token)
```

```text
--- 1. «токен» = ім'я користувача
   токен Олени 'olena'  → olena
   зловмисник пише 'olena' сам → olena
```

??? question "Think: what broke?"
    A token that anyone can **guess or write themselves** proves nothing. An attacker does not need Olena's password, knowing her name is enough. We need a "stamp" that only the server can put.

The stamp is **HMAC**: a signature computed from the data and the server's secret key (`hmac.new(key, data, sha256)`). Without the key you cannot compute a correct signature. Let us put a token together from three parts: a header, data (the *payload*) and a signature, each in `base64url` (base64 without the characters that break URLs):

```python title="token_plain_demo.py (fragment)"
def sign(payload: dict) -> str:
    header = b64(to_json({"alg": "HS256", "typ": "JWT"}))
    body = b64(to_json(payload))
    signature = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{b64(signature)}"


def verify(token: str) -> dict | None:
    header, body, signature = token.split(".")
    expected = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(unb64(signature), expected):
        return None                                # the signature did not match: the token is forged
    return json.loads(unb64(body))
```

```text
--- 2. підписаний токен: header.payload.signature
   токен: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ… | частин: 3
   verify(токен) → {'sub': 'olena', 'role': 'user'}
--- 3. payload читає будь-хто, а змінити не може
   base64 без ключа → {'sub': 'olena', 'role': 'user'}
   role=admin, старий підпис → None
```

??? question "Think: the attacker read the payload without the key. So can they change `role` to `admin`?"
    Change it, yes, but pass the check, no: the signature was computed from the old payload, and `verify` returns `None`. Base64 is not encryption, only a way of writing bytes with letters. So nothing secret is put into a token, and what protects it is the **signature**.

Two more things that you only see after running the code:

```text
--- 4. без строку дії токен живе вічно
   токен річної давнини → True
--- 5. це і є JWT: PyJWT читає наш саморобний токен
   jwt.decode(наш токен) → {'sub': 'olena', 'role': 'user'}
   jwt.encode(той самий payload) == наш: True
```

Our home-made token matched, byte for byte, the one the PyJWT library produces. A **JWT** (JSON Web Token, RFC 7519) is exactly that: `base64url(header).base64url(payload).base64url(HMAC)`.

??? question "Think: what hurts in the home-made version, if it already matches a JWT?"
    - **No expiry time.** A year-old token is still valid; a stolen token will work forever. We need an `exp` field and a check of it.
    - **We write the checks ourselves.** The algorithm from the header, required fields, clock tolerance: each of them is easy to forget.
    - **No link with HTTP.** Somebody has to take the token out of the header, answer `401` with a correct `WWW-Authenticate`, describe this in `/docs`.

    PyJWT takes care of the first and second problems, FastAPI of the third.

## The Problem { #problem }

Sending the password with every request (HTTP Basic) means a hundred chances to intercept it and a hundred slow bcrypt checks. So after login the client gets **something else**: a session identifier in a cookie or a token in a header. Both ways work, but they answer the hard questions differently:

- how to log out and how to revoke a stolen token;
- where to keep the credential in the browser;
- what CSRF protection defends against;
- and why `OAuth2PasswordBearer` in FastAPI checks nothing by itself.

## Mental Model { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    L["login:<br>name + password"] --> Q{"what to issue?"}
    Q -- "a session" --> S["cookie sid=<random string><br>data is on the server"]
    Q -- "a token" --> T["JWT header.payload.signature<br>data is in the token itself"]
    S --> SR["every request: the browser<br>adds the cookie itself"]
    T --> TR["every request: the client<br>sets Authorization itself"]
    SR --> SC["server looks up sid<br>in the storage"]
    TR --> TC["server checks<br>signature and exp"]

    class L,SR,TR step
    class Q decision
    class S,T,SC,TC success
```

| | Session (cookie) | JWT (Bearer) |
|---|---|---|
| Where "I am logged in" lives | a random identifier in a cookie, the data is on the server | everything is in the token itself, signed with a secret |
| Who sends it | the browser itself, with every request to its site | the client explicitly, in the header `Authorization: Bearer …` |
| CSRF | **protection needed**: the browser adds the cookie to a request from another site too | not needed: the browser does not add the header by itself |
| Log out, revoke | delete the record on the server: instant | the token works until `exp`; revocation is state on the server again |
| The server stores | every session | nothing (as long as revocation is not needed) |
| For whom | a site in the browser on the same domain | a mobile app, a script, a bot, another service, an SPA on another domain |

Both ways are "the bearer gets access": whoever has the cookie or the token is the user. That is why both are guarded against theft in the same way.

Taras is writing a mobile app, so next comes the token path, in the same order as the [FastAPI tutorial](https://fastapi.tiangolo.com/tutorial/security/). The session in a cookie is [below](#session).

## Step 1. A Token in a Header: `OAuth2PasswordBearer` { #oauth2-password-bearer }

The smallest possible protected endpoint. [`auth_steps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_steps_demo.py):

```python title="auth_steps_demo.py, step 1"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


@step1.get("/items")
def read_items(token: Annotated[str, Depends(oauth2_scheme)]) -> dict[str, str]:
    return {"token": token}
```

`oauth2_scheme` is a dependency (as in the chapter [Dependencies](../03_fastapi_core/dependencies.md)). FastAPI calls it before the endpoint and passes the result into `token`.

??? question "Think: what will `GET /items` with the header `Authorization: Bearer not-a-token-at-all` return?"
    `200`, and the string itself:

    ```text
    --- крок 1. OAuth2PasswordBearer лише читає заголовок
       GET /items без заголовка               → 401 {'detail': 'Not authenticated'} | WWW-Authenticate: Bearer
       GET /items, Bearer abc                 → 200 {'token': 'abc'}
       GET /items, Bearer not-a-token-at-all  → 200 {'token': 'not-a-token-at-all'}
    ```

    `OAuth2PasswordBearer` checks only one thing: whether the header `Authorization: Bearer …` **is there**. What is inside, a real token or rubbish, it does not know.

(In the output, `крок 1` means "step 1", `лише читає заголовок` "only reads the header" and `без заголовка` "without a header".)

The same result in the bigger example [`auth_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_app.py); there `/docs` shows that FastAPI described the scheme in OpenAPI:

```text
--- 1. OAuth2PasswordBearer в OpenAPI
   {'OAuth2PasswordBearer': {'type': 'oauth2', 'flows': {'password': {'scopes': {}, 'tokenUrl': 'token'}}}}
--- 2. без токена і вхід формою
   GET /me без токена                 → 401 {'detail': 'Not authenticated'} WWW-Authenticate: Bearer
```

- **`OAuth2PasswordBearer` only reads the header.** No `Authorization: Bearer …`: `401 Not authenticated` with `WWW-Authenticate: Bearer`. If it is there, it returns the token string **as it is**: forged, expired, anything. Your code checks it (`decode` below).
- **It describes the scheme for OpenAPI.** An **Authorize** button with a login form appears in `/docs`, and it sends `POST tokenUrl`.
- **The name is misleading.** It is not an "OAuth2 server" and not login with Google: of all of OAuth2 (the RFC 6749 standard about granting access) there is only the format of the token request and the `Bearer` header here.

The alternative is `HTTPBearer`: the same reading of the header, without a login form. The login endpoint is then an ordinary one, with JSON, and in `/docs` you paste a ready token into **Authorize**. News Hub does it this way ([below](#news-hub)).

| | `OAuth2PasswordBearer(tokenUrl=...)` | `HTTPBearer()` | `APIKeyHeader(name=...)` |
|---|---|---|---|
| reads | `Authorization: Bearer <t>` | `Authorization: Bearer <t>` | any header, `X-API-Key` |
| no header | `401` + `WWW-Authenticate: Bearer` | `401` (`auto_error=False`: `None`) | `401` (`auto_error=False`: `None`) |
| **Authorize** in `/docs` | login form → `tokenUrl` | a field for the token | a field for the key |
| scopes in OpenAPI | yes | no | no |

## Step 2. The Current User { #current-user }

The endpoints need not a token string but a **user**. Let us add one more dependency, which itself depends on `oauth2_scheme`:

```python title="auth_steps_demo.py, step 2"
class User(BaseModel):
    username: str
    full_name: str | None = None
    disabled: bool = False


def fake_decode_token(token: str) -> User:
    return User(username=token + "fakedecoded", full_name="Олена Коваль")


def get_current_user_step2(token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    return fake_decode_token(token)


@step2.get("/users/me")
def read_me_step2(current_user: Annotated[User, Depends(get_current_user_step2)]) -> User:
    return current_user
```

```text
--- крок 2. get_current_user: з токена — користувач
   GET /users/me, Bearer olena            → 200 {'username': 'olenafakedecoded', 'full_name': 'Олена Коваль', 'disabled': False}
```

??? question "Think: what is already good here, although the "decoding" is fake?"
    The structure. The chain "header → token → user" lives in one place, and the endpoint just asks for a `User`. When the fake decoding is replaced by a real one (step 4), no endpoint will change. To avoid repeating `Annotated[User, Depends(...)]` in every endpoint, people make an alias: `CurrentUserDep = Annotated[User, Depends(get_current_user)]`.

## Step 3. Form Login: `OAuth2PasswordRequestForm` { #password-form }

Now, where does the client get the token? FastAPI gives a ready-made model of the login form:

```python title="auth_steps_demo.py, step 3 (fragment)"
@step3.post("/token")
def login_step3(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> dict[str, str]:
    user = fake_users_db.get(form_data.username)
    if user is None or fake_hash_password(form_data.password) != user.hashed_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Incorrect username or password")
    return {"access_token": user.username, "token_type": "bearer"}


def get_current_active_user_step3(current_user: Annotated[User, Depends(get_current_user_step3)]) -> User:
    if current_user.disabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Inactive user")
    return current_user
```

```text
--- крок 3. вхід формою; токен = ім'я
   POST /token olena + пароль             → 200 {'access_token': 'olena', 'token_type': 'bearer'}
   POST /token olena + чужий пароль       → 400 {'detail': 'Incorrect username or password'}
   GET /users/me, Bearer olena            → 200 {'username': 'olena', 'full_name': 'Олена Коваль', 'disabled': False}
   GET /users/me, Bearer taras (вимкнений) → 400 {'detail': 'Inactive user'}
   у базі лежить: fakehashedtaras-pw
```

(In the output: `вхід формою; токен = ім'я` is "form login; token = name", `пароль` "password", `чужий пароль` "wrong password", `вимкнений` "disabled", `у базі лежить` "what is in the database".)

Three new things here:

- **`OAuth2PasswordRequestForm` is a form, not JSON.** The "password" flow of OAuth2 (RFC 6749) requires it: `application/x-www-form-urlencoded` with the fields `username`, `password`, `scope`. You need the `python-multipart` package. JSON gives `422`:

    ```text
       POST /token, JSON замість форми    → 422 {'detail': [{'type': 'missing', 'loc': ['body', 'username'], 'msg': 'Field required', 'input': None}, {'type': 'missing', 'loc': ['body', 'password'], 'msg': 'Field required', 'input': None}]}
       POST /token, чужий пароль          → 401 {'detail': "неправильне ім'я або пароль"}
    ```

- **The response `{"access_token": ..., "token_type": "bearer"}`** is exactly the shape the **Authorize** button in `/docs` expects.
- **A dependency on a dependency.** `get_current_active_user_step3` takes the user from `get_current_user_step3` and adds its own rule: a disabled account gets `400 Inactive user`.

??? question "Think: this code repeats the FastAPI tutorial, and it works. What in it must not be carried over into a real application?"
    Two places, and you have seen both already:

    1. **Token = name.** The line `GET /users/me, Bearer olena → 200` did not require a login: anyone can write `Bearer olena` themselves. This is the first problem from the [plain Python](#plain-python) section.
    2. **The "hash" `fakehashed + password`.** The database holds `fakehashedtaras-pw`: the password can be read with no effort. Correct storage is in the chapter [Passwords](passwords.md).

    The FastAPI tutorial itself says that this step is only there to show the structure; the next one fixes it.

!!! tip "Interactive diagram"
    [Admin login: bcrypt → JWT → protected endpoint](../interactive/jwt_admin_flow.html){ target=_blank }

## Step 4. JWT and Password Hash { #step-jwt }

Let us replace both "stubs": the token with a signed JWT, `fakehashed` with Argon2id through `pwdlib` (this is how the FastAPI tutorial does it now; why not passlib: [Passwords: libraries](passwords.md#pwdlib)).

```python title="auth_steps_demo.py, step 4 (fragment)"
password_hash = PasswordHash.recommended()                          # Argon2id
DUMMY_HASH = password_hash.hash("dummypassword")                    # the same time for unknown names


def authenticate_user(username: str, password: str) -> UserInDB | None:
    user = users_db.get(username)
    if user is None:
        password_hash.verify(password, DUMMY_HASH)                  # the hash is always computed
        return None
    if not password_hash.verify(password, user.hashed_password):
        return None
    return user


def create_access_token(data: dict, expires_delta: timedelta) -> str:
    to_encode = data | {"exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]) -> UserInDB:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        raise credentials_exception from None
    user = users_db.get(payload.get("sub", ""))
    if user is None:
        raise credentials_exception
    return user


CurrentUserDep = Annotated[UserInDB, Depends(get_current_user)]


@step4.post("/token")
def login(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    user = authenticate_user(form_data.username, form_data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password",
                            headers={"WWW-Authenticate": "Bearer"})
    access_token = create_access_token({"sub": user.username}, timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    return Token(access_token=access_token, token_type="bearer")


@step4.get("/users/me", response_model=User)
def read_me(current_user: CurrentUserDep) -> UserInDB:
    return current_user
```

- **`sub`** (subject, "whom the token is about") is the standard JWT field for the user identifier; **`exp`** (expiration) is the time after which the token is invalid. PyJWT checks `exp` itself.
- **`DUMMY_HASH`** is the same technique as in [Passwords](passwords.md#enumeration): a hash is computed for an unknown name too, so the time does not show who is registered.
- **`response_model=User`** with `-> UserInDB` is a filter on the way out: `hashed_password` will not get into the response ([Response model](../03_fastapi_core/responses_and_errors.md#response-model)).

??? question "Think: which of these requests will get through: `Bearer olena`, a token signed with another key, a token that expired a minute ago?"
    None:

    ```text
    --- крок 4. JWT і хеш пароля
       хеш у базі: $argon2id$v=19$m=65536,t=3,p=4$…
       POST /token olena + пароль             → 200 token_type=bearer, токен eyJhbGciOiJIUzI1NiIs…
       GET /users/me з JWT                    → 200 {'username': 'olena', 'full_name': 'Олена Коваль', 'disabled': False}
       GET /users/me, Bearer olena            → 401 {'detail': 'Could not validate credentials'}
       GET /users/me, чужий ключ підпису      → 401 {'detail': 'Could not validate credentials'}
       GET /users/me, прострочений            → 401 {'detail': 'Could not validate credentials'}
       POST /token nobody                     → 401 {'detail': 'Incorrect username or password'}
    ```

    `Bearer olena` is not a JWT at all; with another key the signature did not match; the expired one has `exp` in the past. PyJWT rejected all three with an `InvalidTokenError` exception (the expired one with its subclass `ExpiredSignatureError`), and `get_current_user` turned the exception into a `401`.

This is where the FastAPI tutorial ends its main part (after it come scopes, covered in [Authorization](authorization.md#scopes)). A real application needs more: what else to check in the token, how to log out, what to do with long sessions. That is what comes next, on the bigger example `auth_app.py`.

## What to Check in a JWT { #jwt-checks }

A JWT is `header.payload.signature`, each part in base64url. **The payload is not encrypted**; you saw this in the [plain Python](#plain-python) section:

```text
   header  без ключа: {'alg': 'HS256', 'typ': 'JWT'}
   payload без ключа: {'sub': 'olena', 'type': 'access', 'ver': 0} | живе 300 с
   GET /me з access                   → 200 {'user': 'olena', 'jti': '0872192a'}
   GET /me з refresh замість access   → 401 {'detail': 'потрібен access-токен'}
```

Anyone can read the payload, without a key, it is just base64. So nothing secret is put into a token: no password, and no email if it must not be shown. The **signature** protects the token: it is impossible to change the payload and get a correct signature without the secret.

The `decode` function from `auth_app.py` checks more than step 4 of the tutorial:

```python title="auth_app.py (fragment)"
def decode(token: str, expected_type: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM],
                            options={"require": ["exp", "sub", "jti", "type"]})
    except jwt.ExpiredSignatureError as error:
        raise unauthorized("токен прострочений") from error
    except jwt.InvalidTokenError as error:
        raise unauthorized("недійсний токен") from error
    if claims["type"] != expected_type:
        raise unauthorized(f"потрібен {expected_type}-токен")
    ...
```

The fields of the payload are called *claims*: `sub`, `exp`, `jti` (the unique id of the token), `iat` (when it was issued) and your own.

| What | Why | If you forget |
|---|---|---|
| `algorithms=["HS256"]`, a list from the code | accept only your own algorithm | `alg: none` or algorithm substitution ([step 8](../tutorials/08_security/admin_jwt.md#result)) |
| `require: ["exp", ...]` | a token without `exp` never expires | a stolen token works forever |
| `type` (your own claim) | refresh, reset and access are signed with the same key | a refresh token (7 days) works as an access token |
| `aud`, `iss` (`audience=`, `issuer=`) | a token of one service is not accepted by another | with a shared key, a token of the "admin panel" fits the API |
| `leeway` | clock differences between servers | see below |

??? question "Think: step 4 of the tutorial did not require `exp` through `require`. But `create_access_token` always sets it. Why `require`?"
    PyJWT checks `exp` **if it is there**. A token without `exp` passes as one that never expires. Your own code always sets `exp`, but the token may have been issued by another service with the same key, by old code, a test or a debugging script. `require` turns "we always set it" into "we always demand it".

```text
--- 5. строк дії і leeway
   прострочений на 10 с, leeway= 0 → ExpiredSignatureError
   прострочений на 10 с, leeway=30 → прийнято
```

`leeway=30` is a tolerance for clocks that differ by a few seconds. A large `leeway` extends the life of every token by the same amount.

### Step by Step: `current_claims` on One Request { #trace }

`GET /me` with `Authorization: Bearer <access>` in the example:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. OAuth2PasswordBearer"]
        direction LR
        a1{"Authorization:<br>Bearer there?"} -- "no" --> a2["401 Not authenticated"]
        a1 -- "yes" --> a3["token string"]
    end
    subgraph S2 ["2. jwt.decode"]
        direction LR
        b1{"HS256 and signature<br>match?"} -- "no" --> b2["401 invalid token"]
        b1 -- "yes" --> b3{"exp in the future?<br>exp, sub, jti, type there?"}
        b3 -- "no" --> b4["401 expired<br>or invalid"]
    end
    subgraph S3 ["3. your own rules"]
        direction LR
        c1{"type = access?"} -- "no" --> c2["401 an access token<br>is required"]
        c1 -- "yes" --> c3{"ver = token_version?<br>fam not revoked?"}
        c3 -- "no" --> c4["401 revoked"]
        c3 -- "yes" --> c5["claims → endpoint<br>200 user: olena"]
    end
    S1 --> S2 --> S3

    class a3 step
    class a1,b1,b3,c1,c3 decision
    class a2,b2,b4,c2,c4 error
    class c5 success
```

Steps 1–2 are the libraries'; step 3 is what a JWT does not know by itself. As soon as step 3 appears, the server has state again, and that is fine.

## Access and Refresh { #refresh }

??? question "Think: a 30-minute token means that Olena logs in with her password every half hour. And a token for a week?"
    Then a stolen token works for the attacker for a week, and there is nothing to stop it with (the stamped pass is already in their hands). Short is inconvenient, long is dangerous. The solution is two tokens with different roles.

A short **access** token (5 minutes here) limits the damage from theft: it "burns out" by itself. But you cannot ask for the password every 5 minutes. So login issues a pair: **access** for every request, **refresh**, a long one (7 days here), only for `POST /refresh`, to get a new pair without the password.

**Rotation**: each refresh token is used once and replaced with a new one. If the same refresh token arrives a second time, two parties have used it, which means it was stolen. It is unknown which of the two is the real one, so the whole **family**, all tokens of this login, is revoked:

```python title="auth_app.py (fragment)"
@app.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshIn) -> TokenPair:
    claims = decode(body.refresh_token, "refresh")
    record = store.refresh.get(claims["jti"])
    if record is None:
        raise unauthorized("невідомий refresh-токен")
    if record["used"]:                                     # stolen and already used by someone else
        store.revoked_families.add(record["family"])
        raise unauthorized("повторне використання refresh-токена: усю сесію відкликано")
    record["used"] = True
    return issue(claims["sub"], family=record["family"])
```

```text
--- 3. ротація refresh і повторне використання
   POST /refresh                      → нова пара, refresh змінився: True
   той самий старий refresh ще раз    → 401 {'detail': 'повторне використання refresh-токена: усю сесію відкликано'}
   новий refresh після цього          → 401 {'detail': 'сесію відкликано'}
   новий access після цього           → 401 {'detail': 'сесію відкликано'}
```

The thief and the real user have both lost access: the user will log in with the password again, and the thief will not. Without rotation a stolen refresh token would give new access tokens for a week.

## Revocation { #revocation }

A JWT "needs no state" until you need to log out. Logout is a server that **remembers** that certain tokens no longer work:

```text
--- 4. вихід: сервер пам'ятає відкликане
   access після /logout               → 401 {'detail': 'сесію відкликано'}
   refresh після /logout              → 401 {'detail': 'сесію відкликано'}
   другий пристрій                    → 200 {'user': 'olena', 'jti': 'c182c2bb'}
   відкликаних родин на сервері: 2
   другий пристрій після /logout-all  → 401 {'detail': 'токен відкликано (вихід на всіх пристроях)'}
```

(In the output: `вихід` is "logout", `сесію відкликано` "the session is revoked", `другий пристрій` "the second device", `відкликаних родин на сервері` "revoked families on the server".)

??? question "Think: why are there "2 revoked families on the server", although `/logout` was called only once?"
    The first family was revoked by rotation in the previous section (reuse of a refresh token). The second by `/logout`. Every revocation is a record that the server has to keep until the `exp` of that family's tokens passes.

| Method | What to store | What it revokes | Price |
|---|---|---|---|
| short `exp` | nothing | nothing, it only limits the time | the token is alive until `exp` |
| blocklist of `jti` / families | ids until their `exp` (Redis with TTL) | one login | a storage query on every request |
| `token_version` on the user | one number | **all** tokens of the user ("log out everywhere", password change) | reading the user on every request |
| a new signing secret | nothing | **all** tokens of **everyone** | everyone logs in again |

A blocklist record is needed only until the `exp` of the revoked token; after that the token is invalid anyway. That is why such keys are put into Redis with a TTL equal to the rest of the token's lifetime.

## A Session in a Cookie { #session }

A session is the opposite approach, the "cloakroom tag": the cookie holds only a random string, and everything else is on the server. A **cookie** is a small string that the server asks the browser to keep (`Set-Cookie`), and the browser itself sends it back with every request to the same site.

```python title="auth_app.py (fragment)"
sid = secrets.token_urlsafe(32)                     # a random identifier with nothing inside
store.sessions[sid] = form.username
response.set_cookie("sid", sid, httponly=True, secure=True, samesite="lax", max_age=3600)
```

```text
--- 6. сесія в cookie
   Set-Cookie: sid …; HttpOnly; Max-Age=3600; Path=/; SameSite=lax; Secure
   GET /session/me (cookie сам)       → 200 {'user': 'olena'}
   по http: cookie є в клієнті: True | надіслано з запитом → GET /session/me 401
   після DELETE /session              → 401 {'detail': 'немає сесії'}
```

??? question "Think: the third line: the client **has** the cookie, but the server says `401`. Why?"
    Because of the `Secure` attribute: the browser (and `TestClient`) sends such a cookie only over HTTPS. The second client went to `http://testserver`: it received the cookie but did not send it back.

| Attribute | What it does |
|---|---|
| `HttpOnly` | the page's JavaScript cannot read the cookie: XSS will not steal the login (but it can make requests on behalf of the user while the page is open) |
| `Secure` | only over HTTPS. A client on `http://` has the cookie but **does not send** it: `401` in the example |
| `SameSite=Lax` | the cookie is not sent from other sites in `POST`, `fetch`, `<iframe>`; it is sent only when following a link (top-level `GET`) |
| `SameSite=Strict` | not sent from other sites at all: even following a link from an email arrives "not logged in" |
| `SameSite=None` | always sent; browsers require `Secure` together with it |
| `Max-Age` / `Expires` | without them the cookie lives until the browser is closed |

**XSS** (cross-site scripting) is somebody else's JavaScript that got onto your page (for example, through an unescaped comment). It runs with the rights of your page.

Logout is instant: the record is deleted, and the cookie means nothing. The price is a query to the session storage on every request, and a shared storage (Redis, a database) for several server processes.

## CSRF: the Browser Sends the Cookie, Not Your Script { #csrf }

**CSRF** (cross-site request forgery) is when another site makes the user's browser send a request to your site.

The browser adds the cookie **by itself**, also to a request started by another site. The page `evil.example` with a hidden form `<form action="https://app.example.com/session/transfer" method="post">` will make a transfer on behalf of a user who is logged in to `app.example.com`. CORS does not help here: it hides the **response**, but the request is executed ([FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#demo)).

```python title="auth_app.py (fragment)"
@app.post("/session/transfer-safe")
def transfer_safe(user: SessionUser, request: Request) -> dict[str, str]:
    origin = request.headers.get("origin")
    if origin not in ALLOWED_ORIGINS:                    # no Origin or a foreign one: refuse
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"чуже джерело: {origin}")
    return {"done": f"переказ від {user}"}
```

```text
--- 7. CSRF: дія з cookie і чужий сайт
   transfer, Origin https://evil.example → 200 {'done': 'переказ від olena'}
   transfer-safe, Origin https://evil.example → 403 {'detail': 'чуже джерело: https://evil.example'}
   transfer, Origin https://app.example.com → 200 {'done': 'переказ від olena'}
   transfer-safe, Origin https://app.example.com → 200 {'done': 'переказ від olena'}
   transfer-safe без Origin           → 403 {'detail': 'чуже джерело: None'}
   Bearer-ендпоінт без заголовка      → 401 {'detail': 'Not authenticated'}
```

(In the output: `чуже джерело` is "foreign origin", `переказ від` "transfer from", `без` "without".)

`TestClient` sends the cookie with every request, like a browser. Protection against CSRF for an API with cookies has several layers:

1. **`SameSite=Lax` or `Strict`**: the browser will not send the cookie with a cross-site `POST`. But a "site" for `SameSite` is a domain together with its subdomains: `evil.example.com` and `app.example.com` are one site.
2. **Checking `Origin`** (or `Sec-Fetch-Site: same-origin`) for every method that changes data. The browser sets `Origin` in cross-site `POST`s itself, and a script cannot forge it. No `Origin` means refusal (old clients are rare, and a script without a browser does not have the user's cookie).
3. **A CSRF token** (synchronizer or double-submit), when `Origin` is not available or one more layer is needed. Django does this ([Sessions in the Django book](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/sessions_flow_full/)).

??? question "Think: why is the last line, the Bearer endpoint, not vulnerable to the same attack?"
    The other page does not know the token, and the browser does not add the `Authorization` header by itself. No token means `401`. CSRF is a problem of exactly what the browser sends **automatically**: cookies.

## Where to Keep a Token in the Browser { #browser-storage }

| Where | XSS (a foreign script on the page) | CSRF | After a reload |
|---|---|---|---|
| `localStorage` / `sessionStorage` | **reads the token** and sends it to itself: the thief uses it from anywhere until `exp` | does not apply | still there |
| a variable in JS memory | reads it while the page is open | does not apply | must be obtained again (silent refresh) |
| cookie `HttpOnly; Secure; SameSite` | cannot read it; can only make requests while the page is open | **protection needed** (above) | still there |
| BFF: a session cookie to your own backend, tokens only on the server | cannot read it | protection as for cookies | still there |

No option protects against XSS: a malicious script on the page acts on behalf of the user. But with `HttpOnly` it cannot **carry the token away**, and the attack ends as soon as the user closes the tab. So for the browser: access in memory, refresh in a cookie `HttpOnly; Secure; SameSite=Strict` with `Path=/refresh`, or the whole token exchange on the server (Backend for Frontend). For a mobile app or a script the question does not arise: the token goes into the OS secure storage or an environment variable, and there is no CSRF.

## Password Reset { #password-reset }

It is a separate entrance "without a password", which is why it is most often the vulnerable one. Two requirements: do not reveal who is registered, and make the link single-use.

```mermaid
sequenceDiagram
    participant U as User
    participant A as API
    participant M as Mail

    U->>A: POST /password-reset email
    A->>A: is there a user with this email?
    A->>M: yes: an email with /reset?token=…
    A-->>U: 202 "if such an email exists, a message was sent"<br>(the same whether it exists or not)
    U->>A: POST /password-reset/confirm token + new password
    A->>A: signature, exp, type = reset,<br>pwd = fingerprint of the current hash?
    A->>A: new hash, token_version += 1
    A-->>U: 204
    Note over A: the old hash has changed: the same link<br>will not pass the pwd check again
```

```text
--- 8. скидання пароля
   POST /password-reset olena@example.com → 202 {'detail': 'якщо такий email є, лист надіслано'}
   POST /password-reset nobody@example.com → 202 {'detail': 'якщо такий email є, лист надіслано'}
   листів: 1 | кому: ['olena@example.com']
   посилання: https://app.example.com/reset?token=… | type: reset
   reset-токен як access              → 401 {'detail': 'потрібен access-токен'}
   confirm                            → 204
   те саме посилання вдруге           → 401 {'detail': 'посилання вже використано'}
   access, виданий до зміни пароля    → 401 {'detail': 'токен відкликано (вихід на всіх пристроях)'}
   вхід зі старим паролем             → 401 {'detail': "неправильне ім'я або пароль"}
   вхід з новим паролем               → 200
```

(In the output: `якщо такий email є, лист надіслано` is "if such an email exists, a message was sent", `листів` "emails", `посилання` "link", `те саме посилання вдруге` "the same link a second time", `посилання вже використано` "the link has already been used", `вхід зі старим паролем` "login with the old password".)

??? question "Think: the reset token is a JWT with no record on the server at all. How then did "the same link a second time" get `401`?"
    The token contains `pwd`, a fingerprint of the current password hash. After `confirm` the hash changed, so did the fingerprint, and the old token no longer matches. The server remembered nothing: "single use" follows from the change of the password itself.

- **The same response** for a known and an unknown email, otherwise the reset form becomes a way to check who is registered. The response time must be the same too: the email is sent in the background, not inside the request.
- **Single use without a table**: the token contains a fingerprint of the current password hash (`pwd`). The password changes, the fingerprint is different. Django uses the same idea: its reset token depends on the password hash and the time of the last login.
- **A password change revokes everything** (`token_version += 1`): if the password was reset because of a theft, the thief's token stops working.
- **The link is built from the settings, not from the `Host` of the request**, otherwise the attacker gets an email with their own domain in it ([Host header](secrets_and_headers.md#trusted-host)).

## In News Hub { #news-hub }

News Hub has one administrator and authenticates only them. The code and all the checks are in [Step 8. Admin and JWT](../tutorials/08_security/admin_jwt.md); what from this page is there and what is not:

| Idea | News Hub |
|---|---|
| scheme | `HTTPBearer(auto_error=False)`: its own `401`s with a reason and `WWW-Authenticate: Bearer` |
| login | `POST /api/admin/token` with JSON (`TokenRequest`), not an OAuth2 form; in `/docs` **Authorize** accepts a ready token (on the server `/docs` is off: `DOCS_ENABLED=false`) |
| the response with the token | `Cache-Control: no-store`: the token does not settle in proxy and browser caches |
| password guessing | per IP: 5 attempts in 300 s; per name: 20 failures in 900 s from all addresses → `429` with `Retry-After` ([before → after](secrets_and_headers.md#news-hub-fixes)) |
| password hash | bcrypt directly, without passlib and pwdlib ([Passwords: News Hub](passwords.md#news-hub)) |
| `decode` checks | `algorithms=["HS256"]` from the code, `require: ["exp", "sub", "role"]` |
| lifetime | 30 minutes (`JWT_EXPIRE_MINUTES`) |
| refresh, rotation | none: the admin logs in with the password again |
| revocation | none; only changing `JWT_SECRET`, which revokes everything ([limits of the solution](../tutorials/08_security/admin_jwt.md#limits)) |
| `type`, `aud`, `iss` | none: one type of token, one service, `JWT_SECRET` is not used for anything else |
| cookie, CSRF | no cookie, so no CSRF; that is also why CORS does not need `allow_credentials` ([FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#news-hub)) |

The bot and the webhook authenticate differently: Telegram with a secret header, an external scheduler with an HMAC signature ([Webhook Signature Verification in Python with HMAC](webhooks_and_signatures.md)).

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| assuming that `OAuth2PasswordBearer` checks the token | any string in `Bearer` gets through | `jwt.decode` in your own dependency |
| token = user name or id (step 3 of the tutorial in production) | anyone writes someone else's token themselves | a signed JWT or a random session id |
| `jwt.decode(token, key)` without `algorithms` | PyJWT ≥ 2 raises `DecodeError`; old code could accept any algorithm | `algorithms=["HS256"]` from the code |
| `algorithms` from the settings or from the token header | the attacker chooses the algorithm | a constant in the code |
| a token without `exp` or with `exp` a week ahead | a stolen token works forever or for a week | access for minutes, refresh separately |
| refresh and access without `type` | refresh works as access | your own claim `type` and a check |
| the same refresh token can be used many times | a stolen refresh token is a week of access | rotation + revoking the family on reuse |
| a secret in the payload | anyone will read it | the payload holds only ids and roles |
| `localStorage` for the token in an SPA | XSS carries the token away | memory + an `HttpOnly` cookie for refresh, or a BFF |
| a cookie without `Secure` / `HttpOnly` / `SameSite` | interception over HTTP, theft through XSS, CSRF | all three |
| cookie authentication without an `Origin` check / CSRF token | actions from other sites | `SameSite` + `Origin` or a CSRF token |
| JSON in `POST /token` with `OAuth2PasswordRequestForm` | `422` | a form; or your own endpoint with JSON and `HTTPBearer` |
| "no such email" in password reset | enumeration of registered users | the same response and time |
| a reset link from `request.url_for` without TrustedHost | an email with the attacker's domain | the address from the settings |

## Debugging { #debugging }

- **What is in the token?** `jwt.decode(token, options={"verify_signature": False})` or take the base64 apart by hand, as in the [plain Python](#plain-python) section. For debugging only: such a call in server code is a hole.
- **`401 Not authenticated` with a correct token.** The header must be exactly `Authorization: Bearer <token>`; a proxy (nginx) sometimes does not pass `Authorization` on.
- **`ExpiredSignatureError` right after login.** The clock of the server that issues the tokens and of the one that checks them differ: run `date -u` on both; a `leeway` of a few seconds.
- **The cookie does not arrive.** DevTools → Application → Cookies: is there `Secure` with `http://localhost` (Chrome allows `Secure` on `localhost`, other clients do not); `SameSite` for a request from another port or domain; `Path`.
- **Authorize does not work in `/docs`.** `tokenUrl` is the path of the login endpoint relative to the root; it accepts a form, not JSON.
- **`UnicodeEncodeError` in a client with a token.** HTTP header values are ASCII: the `httpx` client will not even send `Bearer будь-що` ("anything" in Cyrillic). A real JWT consists only of ASCII base64url characters.

## Security and Limits { #security }

- **Every token and cookie is a bearer credential.** HTTPS only, a short lifetime, not in the URL (addresses get into logs: [logs without secrets](secrets_and_headers.md#logging)).
- **The signing secret is the most valuable thing.** Whoever knows it issues "real" tokens for anyone ([weak secret](secrets_and_headers.md#weak-secret)).
- **HS256 is one secret for signing and checking.** If several services check tokens, each of them can also issue them. Then use the asymmetric RS256/ES256/EdDSA: only the login server signs, the others have just the public key.
- **Login is the most attractive target.** A limit on attempts per IP **and** per name ([login limit](secrets_and_headers.md#login-rate-limit)), a slow hash ([Passwords](passwords.md)), identical responses.
- **Your own login is not always needed.** Login through OpenID Connect (Google, a corporate IdP) takes password storage, reset and the second factor off your hands; the server then only checks the provider's tokens.

## Check Yourself { #questions }

1. What does `OAuth2PasswordBearer` do and what does it not do?
2. Why does `POST /token` with JSON give `422`?
3. What can be read from a JWT without the key? What is impossible to do without the key?
4. Why put your own `type` claim into a token?
5. What does reuse of a refresh token mean, and what does the server do?
6. Name three ways to revoke a JWT and what each one revokes.
7. Why does cookie authentication need CSRF protection, while `Authorization: Bearer` does not?
8. Why is `localStorage` dangerous for a token, and what to use instead?
9. How do you make a password reset link single-use without a table of tokens?
10. Why must the "user name" token from step 3 of the FastAPI tutorial not stay in a real application?

??? success "Answers"

    1. It reads `Authorization: Bearer …` and returns the token string (or `401` if there is no header) and describes the scheme for OpenAPI. It checks neither the signature nor the lifetime: your code does that.
    2. `OAuth2PasswordRequestForm` is an `application/x-www-form-urlencoded` form, as the OAuth2 "password" flow requires.
    3. The header and the payload: they are base64. It is impossible to change them and get a correct signature without the secret.
    4. Different tokens (access, refresh, reset) are signed with the same key; without `type` a long refresh or reset token would pass as access.
    5. Two parties used the token, so it was stolen. The server revokes the whole family of tokens of that login; the real user logs in with the password again.
    6. A blocklist of `jti`/families until `exp`: one login; the user's `token_version`: all of that user's tokens; a new secret: all tokens of everyone.
    7. The browser adds the cookie by itself, also to a request from another site; the browser does not add the `Authorization` header by itself, and the other site does not know the token.
    8. Any XSS reads `localStorage` and carries the token away. Instead: access in memory, refresh in a cookie `HttpOnly; Secure; SameSite`, or tokens only on the backend (BFF).
    9. Put a fingerprint of the current password hash into the token: after a password change the fingerprint is different, and the old link does not pass.
    10. It does not need to be stolen, knowing the name is enough: `Bearer olena` gets through without a login. A token must contain a signature that only the server can put.

## What's Next { #next }

[FastAPI Authorization: Roles, Scopes and Object Access](authorization.md): we know who it is; now, what they are allowed to do.

**Sources:** FastAPI — [Security: First Steps](https://fastapi.tiangolo.com/tutorial/security/first-steps/), [Get Current User](https://fastapi.tiangolo.com/tutorial/security/get-current-user/), [Simple OAuth2 with Password and Bearer](https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/), [OAuth2 with Password (and hashing), Bearer with JWT tokens](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/); [RFC 7519 — JSON Web Token](https://datatracker.ietf.org/doc/html/rfc7519), [RFC 8725 — JWT Best Current Practices](https://datatracker.ietf.org/doc/html/rfc8725), [RFC 6749 — OAuth 2.0](https://datatracker.ietf.org/doc/html/rfc6749); [PyJWT — Usage](https://pyjwt.readthedocs.io/en/stable/usage.html); [pwdlib](https://frankie567.github.io/pwdlib/); OWASP — [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [Cross-Site Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), [Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html), [JSON Web Token Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_Cheat_Sheet.html); [MDN — Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Set-Cookie); the Django book — [Authentication](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/auth_basics_full/), [Sessions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/sessions_flow_full/).
