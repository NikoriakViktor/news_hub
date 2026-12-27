---
title: "Secure a FastAPI App: Admin Login, SSRF and Webhooks"
description: "How to secure an existing FastAPI API: admin-only writes with JWT, address checks against SSRF, signed webhooks and attack tests. Step 8 of the project."
---

# Secure a FastAPI App: Admin Login, SSRF and Webhooks

**In short.** To protect an existing API do three things: allow changing data only after login, check the addresses the server goes to, and accept requests from other systems only with a signature. Then write a test that walks through all the routes and fails if a new one has no protection.

> **Code of this step:** [`steps/08_security`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security).
>
> **Prerequisites:** [Step 7. Analyzing News through an LLM API](../07_llm_api/index.md): you have full CRUD, background scraping and analysis of news with a paid model.
>
> **Examples for this step:** [`examples/security_step/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/security_step). Every output in this step was produced by running them or by running the tests of the step.

!!! tip "Interactive diagram"
    [Admin login: bcrypt → JWT → protected endpoint](../../interactive/jwt_admin_flow.html){ target=_blank }

    [SSRF and signed webhooks: an allowed and a private address, a correct and a foreign signature](../../interactive/ssrf_and_webhook_flow.html){ target=_blank }

> **What you will take away from this step.** You will close writing with a password and a token in such a way that forgetting the check on a new endpoint cannot go unnoticed. You will teach the server not to go where other people's URLs "ask" it to, and to accept requests from other systems only with a signature. You will also see which protections the tests catch and which they do not, and why.

## Story: a morning without news { #story }

Dmytro has been running `news_hub` for a week now: every morning he collects the news, looks at the model's analysis and edits titles. The filter is no longer his personal toy: his mum, Olena, and Taras already read the feed, and soon a bot for the whole family will be connected to it. Today Dmytro opens `GET /api/news/count` and sees `{"count": 0}`. Yesterday it was 168. The server log has one line, `DELETE /api/news → 200`, from a foreign address, at three in the morning. And the LLM provider's bill shows the analysis of two hundred news items that Dmytro never ordered.

When your family uses the filter, an empty feed in the morning is no longer a bug on a laptop. It is mum going back to reading channels with no sources.

Nobody broke anything. The server simply did what it was asked to do. Here is the application of step 7: three requests, not a single password:

```python title="examples/security_step/step7_open_demo.py (fragment)"
print(api.post("/api/scrape", json={"source": "snapshot"}).json()["news_saved"])
print(api.post("/api/analyze/jobs", json={"limit": 200}).status_code)
print(api.delete("/api/news").json())
```

```text
--- крок 7: будь-хто, без пароля
168
202
{'deleted': 168}
```

The first line of the output says "step 7: anyone, without a password". One request started the analysis of 200 news items at our expense, another one wiped the database.

??? question "Think: what if we simply do not tell anyone the address of `DELETE /api/news`?"
    That will not help. API paths are not a secret: you can see them in `/openapi.json`, in Swagger at `/docs`, in the code (it is public) and in proxy logs. Scanners try the typical paths (`/api/news`, `/admin`, `/api/users`) automatically. "Nobody knows the address" is not protection, it is hope. Protection is a check that the server performs on **every** request, no matter who knows the address.

## The idea: a doorman, a courier and a seal { #idea }

Picture a newspaper office. Anyone can read the fresh issue in the lobby. But only the **doorman** lets you into the layout room, and only with a pass. The pass is issued at the reception desk against your passport, and it is valid until the end of the shift. The doorman does not call the reception every time: there is a seal on the pass, and it cannot be forged.

The office also sends a **courier** of its own to pick up materials from addresses it is given. A courier who accepts any address from a note will sooner or later carry the keys of the safe to the person who wrote "bring the keys from the cupboard in the director's office". A sensible courier checks where exactly they are going, and checks again at every turn.

And finally, **letters** from partners arrive at the office: "collect the news now". A letter has the partner's seal, a date and a number. No seal: into the bin. Yesterday's date: into the bin. The same number that has already been seen: "already done".

In `news_hub` these are three separate mechanisms:

| In the story | In the code | Chapter |
|---|---|---|
| reception: passport → pass | `POST /api/admin/token`: password → JWT | [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](admin_jwt.md) |
| the doorman at the layout room door | `require_admin` on every writing endpoint | [Admin Login](admin_jwt.md#admin-dep) |
| the courier who checks the address at every turn | `safe_fetch`: the IP after DNS, every redirect | [SSRF](ssrf.md) |
| the letter with a seal, a date and a number | a webhook with an HMAC signature, a time and a delivery id | [FastAPI Webhook Example: HMAC Signature, Replay Protection](webhooks.md) |

## The problem { #problem }

The API lives on a network among other systems. This gives three separate threats:

1. **Who can write.** Anyone can read the news, but only the admin may change, scrape and analyze. You need a password login, a token and a check on **every** writing endpoint. And a test that will not let you forget the check on a new endpoint.
2. **Where the server goes (SSRF).** The admin adds an RSS source by URL, and the server downloads it. The server sits **inside** the network: it sees localhost, Redis, the database and the cloud metadata address `169.254.169.254`. A URL from a user is a request to the server to go there in its own name.
3. **Who writes to us (webhook).** An external scheduler starts a scrape by sending us a request. The address is public, so only a signature can tell a real request from a forged one.

??? question "Think: why are these three different tasks and not one “security”?"
    Because the directions are different. The first is **a human → us**: who are you and are you allowed. The second is **us → the world**: where we go ourselves at someone else's request. The third is **another system → us**: is this request really from it, and is it not a repeat. A password does not save you from SSRF (the attacker may be a real admin with a stolen password, or the admin may simply get an address wrong), and a webhook signature says nothing about who pressed the button in Swagger. So each threat has its own check, and the tests check each one separately.

## First in plain Python { #plain }

Before we reach for FastAPI, JWT and bcrypt, let us try to protect "delete everything" with ordinary functions. Three attempts, each better than the previous one, and each with a visible flaw:

```python title="examples/security_step/plain_auth_demo.py (fragment)"
PASSWORD = "change-me"

def login_v2(username: str, password: str) -> str | None:
    return username if password == PASSWORD else None       # the token = the name

def delete_all_v2(news: list[str], token: str | None) -> int:
    if token != "admin":
        raise PermissionError("потрібен вхід")
    return delete_all_v1(news)
```

```text
--- 1. Без перевірки: будь-хто стирає все
видалено: 3
--- 2. Пароль у коді, а «токен» — просто ім'я
вхід з неправильним паролем: None
а «токен» можна написати самому: 3
--- 3. Токен з підписом: дані + HMAC секретом сервера
справжній токен: eyJzdWIiOiAiYWRtaW4iLCAi… → {'sub': 'admin', 'role': 'admin'}
змінене тіло, старий підпис → None
payload читає будь-хто: {"sub": "admin", "role": "admin"}
--- 4. Як зберігати пароль: sha256 проти bcrypt
sha256: 100 000 спроб за 0.03 с
bcrypt (12 раундів): 1 спроба за 0.17 с
```

The output reads: 1. no check, anyone wipes everything, 3 deleted; 2. the password is in the code and the "token" is just a name, login with a wrong password gives `None`, but you can write the "token" yourself; 3. a signed token (data + HMAC with the server's secret): a changed body with the old signature gives `None`, yet anyone can read the payload; 4. storing a password: 100,000 sha256 attempts in 0.03 s against one bcrypt attempt (12 rounds) in 0.17 s.

- **Attempt 2** checks the password, but the "token" is just the string `"admin"`. Whoever knows it is the admin, and no password is needed.
- **Attempt 3** adds a **signature**: the token data + an HMAC with a secret that only the server knows. You cannot change the data without the secret, because the signature will not match. But anyone can **read** the data: a signature protects against changes, not against reading.
- A **password** must not be stored as `sha256`: brute force runs at millions of attempts per second. bcrypt is slow on purpose, thousands of times slower for every attempt.

Attempt 3 is essentially what a JWT is. In [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](admin_jwt.md) we will take the ready PyJWT library and bcrypt, because in a home-made token it is easy to forget the expiry time, the algorithm and a dozen other details.

## What we add { #what }

| What | Where | Chapter |
|---|---|---|
| the admin password (bcrypt in a thread pool), `POST /api/admin/token` → JWT (`no-store`), `require_admin` (401 / 403 / 503); a limit of attempts per address and a counter of failures per name; a 10 s tolerance for clock skew; security headers, `DOCS_ENABLED` | `news_hub/security.py`, `middleware.py`, `api.py` | [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](admin_jwt.md) |
| the admin's RSS sources `/api/sources`; downloading without SSRF: scheme, port, the IP after DNS, every redirect, size, type | `news_hub/safe_fetch.py`, `tables.py`, `repository.py`, migration `0003` | [SSRF Prevention in Python: Check the IP and Redirects](ssrf.md) |
| `POST /api/webhooks/scrape`: an HMAC-SHA256 signature of the time, delivery id and body, a 5 min window; a repeated delivery → `200` with the same job | `news_hub/webhooks.py`, `jobs.py`, `api.py` | [FastAPI Webhook Example: HMAC Signature, Replay Protection](webhooks.md) |
| a request body limit `max_body_size` (1 MiB, FastAPI 0.164+): `413` even before JSON and the login check | `api.py` | [Security Tests: a body that is too large](security_tests.md#body-limit) |
| a test that walks all the routes; attacks as tests; what the tests do not catch | 6 new files in `tests/`, a test in `test_api.py` | [API Security Testing in Python: Attacks as pytest Tests](security_tests.md) |

## Architecture: before → after { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 7: everything is open"]
        direction LR
        U0["anyone"] --> A0["api.py<br>writing, scraping, analysis"] --> D0["database, Redis, LLM"]
    end
    subgraph NEW ["step 8: three ways in, one way out"]
        direction LR
        U["anyone"] --> RD["GET /api/news*<br>public"]
        AD["admin<br>password → JWT"] --> RL["rate limit per address<br>+ LoginGuard per name"] --> WR["writing, scraping, analysis,<br>/api/sources — AdminDep"]
        CR["cron<br>HMAC secret"] --> WH["/api/webhooks/scrape<br>signature + SET NX on the delivery id"]
        WR --> SF{"safe_fetch:<br>is the IP public?"}
        SF -- "yes" --> NET["public internet<br>RSS"]
        SF -- "no" --> INT["internal network<br>400, 0 requests"]
    end
    OLD --> NEW

    class U0,A0,D0,U,AD,CR step
    class RD,NET success
    class RL,WR,WH warning
    class SF decision
    class INT error
```

| Module | Responsible for |
|---|---|
| `security.py` | the password (bcrypt), JWT, `require_admin`, `LoginGuard` (failures per name); settings from the environment with three states |
| `safe_fetch.py` | the only way out to the network for URLs from outside: `FetchPolicy`, `check_url`, `PolicyResolver`, `safe_fetch` |
| `webhooks.py` | the signature, the time window, the delivery id and repeats; `verify_secret_token` for Telegram (step 9) |
| `middleware.py` | + the limit of login attempts (`login`), the `LIMITS` table, `SecurityHeadersMiddleware` |
| `api.py` | only wires things up: `dependencies=[AdminDep]`, `Depends(get_fetch_policy)`, `Depends(get_webhook_secret)`, `LoginGuard`, `DOCS_ENABLED` |

Each check is a separate function without HTTP, so unit tests cover it. And the API tests check that every endpoint really calls it.

### Why the admin settings are in `app.state` and not in `Depends(scope="lifespan")` { #app-state }

In step 1 the news storage became a dependency with `scope="lifespan"` ([Dependencies with a lifespan](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)): FastAPI creates it once and hands it to the endpoints. So why does the `lifespan` of step 8 put the secrets into `app.state.admin` and `app.state.webhook_secret`, and Redis into `app.state.redis`?

```python title="news_hub/api.py (fragment)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.admin = load_admin_settings()      # step 8: None — the admin part is not configured (writing → 503)
    app.state.webhook_secret = load_webhook_secret()
    app.state.redis = make_redis()       # tables are created by the migration: alembic upgrade head
    app.state.llm = make_llm()           # None — no key: analysis will answer 503
    yield
    ...
```

??? question "Think: who else, besides the endpoints, uses Redis and these settings?"
    Middleware and background tasks. The limit of login attempts (`rate_limit`) counts in Redis **before** FastAPI even chooses an endpoint and starts resolving dependencies. The background scrape task after a webhook runs **after** the response. Neither middleware nor a background task gets `Depends`: they only see `request.app.state` (or what was passed to them). So the resources shared with middleware and background tasks deliberately stay in `app.state`, and the endpoints get them through thin dependencies (`get_admin_settings`, `get_webhook_secret`, `RedisDep`). There is only one `lifespan`, and a mistake in the settings stops the startup right away. We will use this in [Admin Login](admin_jwt.md#settings).

## Files of the step { #files }

| File | What is in it | New? |
|---|---|---|
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/security.py) | `AdminSettings`, `load_admin_settings`, bcrypt, `LoginGuard`, `create_access_token`, `decode_token` (tolerance `CLOCK_SKEW_SECONDS`), `require_admin`, `AdminDep`; `python -m news_hub.security` | new |
| [`news_hub/safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/safe_fetch.py) | `is_public_ip`, `FetchPolicy`, `check_url`, `PolicyResolver`, `safe_fetch`, `UnsafeURL` / `FetchError` | new |
| [`news_hub/webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/webhooks.py) | `sign`, `verify_signature`, `claim_delivery`, `verify_secret_token` | new |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py) | `AdminDep` on 10 existing endpoints; `/api/admin/token`, 4 `/api/sources` endpoints, `/api/webhooks/scrape`; `docs_enabled()`; `max_body_size` | changed |
| [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/middleware.py) | the `login` limit: `LOGIN_RATE_LIMIT` attempts per `LOGIN_RATE_WINDOW` s; `LIMITS`; `SecurityHeadersMiddleware`; scraping an RSS source clears the cache | changed |
| [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/tables.py), [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/repository.py) | `SourceRow` (table `sources`, unique `url`), `SourceRepository` | changed |
| [`migrations/versions/0003_sources_table.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/migrations/versions/0003_sources_table.py) | the `sources` table | new |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/requirements.txt) | `PyJWT>=2.6`, `bcrypt>=4.0` | changed |
| [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/conftest.py) | test secrets; `client` with the admin token, `anon` without a token | changed |
| [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/jobs.py) | `new_job_id()`, `JobStore.create(..., job_id=None)`, for the webhook | changed |
| 6 new test files in `tests/unit/` and `tests/integration/` | 127 security tests + 1 each in `test_api.py` and `test_redis.py`: [the list](security_tests.md#files) | new |
| [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/postman/news_hub.postman_collection.json) | + "Без токена стерти все — 401" (wipe everything without a token), "Вхід адміна → token" (admin login); Bearer authorization `{{token}}`; the `adminPassword` variable | changed |
| `parser.py`, `rss.py`, `models.py`, `scraper.py`, `db.py`, `cache.py`, `llm.py`, `analysis.py`, `snapshot.py` | from step 7 | unchanged |

## Reading order { #reading-order }

1. [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](admin_jwt.md): password → token → `require_admin`; three states of the settings; two login limits; security headers and `/docs`.
2. [SSRF Prevention in Python: Check the IP and Redirects](ssrf.md): why checking the URL string does not work and what `safe_fetch` checks.
3. [FastAPI Webhook Example: HMAC Signature, Replay Protection](webhooks.md): an HMAC of the time, delivery id and body, the window, a repeat.
4. [API Security Testing in Python: Attacks as pytest Tests](security_tests.md): attacks as tests, the "nothing was forgotten" test, the request body limit, what the tests do not catch.
5. [Checkpoint](checkpoint.md): checklist, practice, self-check.

Theory for this step: [Part VIII. API Security](../../08_security/README.md): [passwords](../../08_security/passwords.md), [authentication](../../08_security/authentication.md), [SSRF](../../08_security/ssrf_and_outbound.md), [webhook signatures](../../08_security/webhooks_and_signatures.md), [secrets and headers](../../08_security/secrets_and_headers.md). Secrets in the environment and `.env`: [Settings from the environment](../../02_typing_and_pydantic/settings.md).

## Running it { #run }

From the step folder `steps/08_security`:

```bash
pip install -r requirements.txt
pytest -q                           # 322 passed, 2 deselected
mypy --strict news_hub              # Success: no issues found in 18 source files

python -m news_hub.security         # asks for a password → ADMIN_PASSWORD_HASH='$2b$12$…' and JWT_SECRET='…'
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'      # single quotes: the hash contains $
export WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"   # if you need the webhook
alembic upgrade head                # + the sources table (0003)
fastapi dev                         # → http://127.0.0.1:8000/docs, the Authorize button
```

A check on this machine:

```text
$ pytest -q
322 passed, 2 deselected in 8.76s
$ pytest -q -m unit
192 passed, 132 deselected in 4.29s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

Without `JWT_SECRET` and `ADMIN_PASSWORD_HASH` the application starts and reading works, but writing answers `503`. The full list of variables (database, Redis, LLM) is in the [README of the step](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/README.md).

| Variable | Default | What it does |
|---|---|---|
| `JWT_SECRET` | — | the token signing key, ≥ 32 characters |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` | `admin` / — | the admin login; get the hash with `python -m news_hub.security` |
| `JWT_EXPIRE_MINUTES` | `30` | how long a token lives |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW` | `5` / `300` | login attempts from one address per window, s |
| `LOGIN_FAIL_LIMIT` / `LOGIN_FAIL_WINDOW` | `20` / `900` | failed logins under one name from all addresses per window, s; after that `429` until the window ends |
| `DOCS_ENABLED` | `true` | `false` / `0` / `no` / `off`: no `/docs`, `/redoc` and `/openapi.json` (on a server) |
| `WEBHOOK_SECRET` | — | the shared secret for `POST /api/webhooks/scrape`, ≥ 32 characters; without it `503` |

??? question "Think: why are the secrets not in `requirements.txt`, `README` or `alembic.ini`, but only in environment variables?"
    Everything that lies in the repository will sooner or later be seen by an outsider: a public GitHub, a copy of a laptop, a Docker image, a CI log. A secret that got into git stays in the history even after you "delete" it. Environment variables live only on the machine where the process runs, and you set them separately for development, tests and the server. That is why the code **reads** the secrets from the environment, and the tests set their own, clearly test-only ones (`conftest.py`), so none of them ends up in a commit.

## Comparison with step 7 { #diff }

```bash
git diff --no-index --stat steps/07_llm_api steps/08_security
git diff --no-index steps/07_llm_api/news_hub steps/08_security/news_hub
```

Without `__pycache__` files there are 22 changed files: three new modules (`security.py`, 202 lines, `safe_fetch.py`, 174, `webhooks.py`, 94), `api.py` (+431 / −33 lines), `middleware.py` (+61), `jobs.py` (+7), migration `0003`, 6 new test files. There were 193 tests, now there are 322: +129, of which 68 are unit and 60 integration.

## What next { #next }

Start with the chapter [FastAPI Admin Login: JWT, bcrypt and Attempt Limits](admin_jwt.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

[Step 9. Telegram Bot](../09_telegram_bot/index.md): a bot on the same API. Telegram does not sign the webhook body, it sends a secret header instead. For that this step already has `verify_secret_token`.

**Official documentation:** [Security](https://fastapi.tiangolo.com/tutorial/security/): OAuth2, Bearer, `/docs`.
