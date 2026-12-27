---
title: "API Security Exercises: Break the Protection, Find SSRF"
description: "FastAPI security practice: checking the project, a checklist, common errors, your own protected endpoint, protection broken on purpose and an SSRF bug hunt."
---

# API Security Exercises: Break the Protection, Find SSRF

**In short.** To practise API protection, add your own admin-only endpoint, then remove one check on purpose and see which test fails. If none does, tests are missing. At the end find a classic SSRF bug in ready code.

> **What you will take away from this page.** You will check that the step works, go through the checklist, analyze typical mistakes, and in the practice you will add a closed endpoint yourself, break the protection on purpose and find a classic SSRF mistake.

## Check that the step works { #check }

From the folder `steps/08_security`:

```text
$ pytest -q
322 passed, 2 deselected in 8.76s
$ pytest -q -m unit
192 passed, 132 deselected in 4.29s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

Compared with step 7 (193 tests), 129 security tests were added: 68 unit (password, tokens and clock tolerance, the login counter, addresses, signatures and delivery ids) and 61 integration (who can write, the login lockout, security headers and `/docs`, SSRF on local servers, the webhook through the API, the request body limit, login without Redis → `503`). The list is in [API Security Testing in Python: Attacks as pytest Tests](security_tests.md#files).

The examples of the step (from the repository folder, without the network and without real secrets):

```bash
cd examples/security_step
python admin_demo.py          # login, tokens, limits, headers, 413
python ssrf_step_demo.py      # check_url, resolver, redirects, /api/sources
python webhook_step_demo.py   # signature, repeats, 401/422/503
```

## Checklist { #checklist }

- [ ] `python -m news_hub.security` prints `ADMIN_PASSWORD_HASH='$2b$12$…'` and `JWT_SECRET='…'`; both are in the environment, in single quotes.
- [ ] Without these variables `DELETE /api/news` → `503`, while `GET /api/news` → `200`.
- [ ] With `JWT_SECRET=change-me-in-production` the application does not start: `RuntimeError: JWT_SECRET має бути не коротшим за 32 символи` (at least 32 characters).
- [ ] `DELETE /api/news` without a token → `401` and the header `WWW-Authenticate: Bearer`; with the admin's token → `200`.
- [ ] The sixth login attempt from one address within 5 minutes → `429` with `Retry-After`; the twenty-first failure under the same name from any addresses → `429 … під цим іменем` (under this name), even with the right password.
- [ ] The response of `POST /api/admin/token` has `Cache-Control: no-store`; every API response has `X-Content-Type-Options: nosniff` and the CSP `default-src 'none'`, `/docs` has no CSP.
- [ ] With `DOCS_ENABLED=false`, `/docs`, `/redoc` and `/openapi.json` → `404`, while `GET /api/news` → `200`.
- [ ] `/docs` has an **Authorize** button and 14 operations with a lock.
- [ ] `POST /api/sources` with `http://169.254.169.254/latest/meta-data/` → `400`; with `http://localhost/admin` → `201`, but `/fetch` → `400 … loopback`.
- [ ] A signed webhook → `202`; the same delivery (`X-Webhook-Delivery`) a second time, even signed anew, → `200` with the same `job_id`; a changed body or id → `401`.
- [ ] You can explain why replacing `hmac.compare_digest` with `!=` and removing `run_in_threadpool` do not fail a single test.

## Typical mistakes { #mistakes }

| Symptom | Cause | What to do |
|---|---|---|
| `RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль` (a bcrypt hash, not a password) at startup | the variable holds a password, not a hash; or the hash is in **double** quotes: the shell substituted `$2`, `$12`, and `b2…` is what was left of `"$2b$12$…"` | `python -m news_hub.security`, the hash in single quotes: `export ADMIN_PASSWORD_HASH='$2b$12$…'` |
| `RuntimeError: JWT_SECRET має бути не коротшим за 32 символи` (at least 32 characters) | a short secret, or only the hash is set without the secret | a secret from `python -m news_hub.security` (64 characters) |
| `503 адмін-доступ не налаштовано` (admin access is not configured) | the variables are set in another terminal or after `fastapi dev` was started | `export …` in the same shell, then restart |
| `429 забагато запитів: 5 за 300 с` (too many requests) with the right password | the limit counts **all** login attempts, successful ones too | wait `Retry-After` seconds; for development, a larger `LOGIN_RATE_LIMIT` |
| `429 забагато невдалих входів під цим іменем` (too many failed logins under this name) with the right password | there were 20 failures under this name in 15 min, from any addresses (maybe someone else's brute force) | wait `Retry-After`; in development, `redis-cli DEL` of the `login:fail:…` key or a smaller `LOGIN_FAIL_WINDOW`; on a server, look at the log: who was trying |
| `401 недійсний токен` (invalid token) for a token just issued on another machine | that machine's clock is more than 10 s ahead (`CLOCK_SKEW_SECONDS`): `ImmatureSignatureError` | synchronize the time (NTP); do not raise the tolerance to minutes |
| Swagger on a server → `404` | Compose sets `DOCS_ENABLED=false` (step 11) | this is intended; locally `DOCS_ENABLED` is not set and `/docs` works |
| `401 токен прострочений` (the token is expired) in Postman or Swagger | a token lives `JWT_EXPIRE_MINUTES` (30) minutes | log in again: the request "Вхід адміна → token" or Authorize once more |
| `422 … name … Field required` on `POST /api/sources` | the body has only `url` | the body `{"url": "…", "name": "…"}` |
| a local RSS feed `http://localhost:8080/rss` → `400 … порт 8080` or `… loopback` | by default `safe_fetch` goes only to the public internet on 80/443 | in tests, an explicit `FetchPolicy` through `dependency_overrides[get_fetch_policy]`, not a weakening of `DEFAULT_POLICY` |
| webhook → `401 підпис не збігається` (the signature does not match), although the secret is right | the sender signed one set of bytes and sent another (`json.dumps` with different spaces, `curl -d @file` with a line break) | sign exactly the bytes you send |
| webhook → `401 запит старший за 300 с` (the request is older than 300 s) | the sender's clock is more than 5 min slow or fast, or the request was signed in advance | synchronize the time (NTP); sign right before sending |
| webhook → `401 X-Webhook-Delivery: 8–64 символи …` | the sender did not send a delivery id (an old sender: the signature only over time and body) | an id for every event (`uuid4().hex`), a signature over `"<час>.<id>." + тіло` |
| a webhook repeat after a network failure started a second scrape | the sender generates a **new** delivery id when repeating | one id per event: when repeating, a new time and signature but the same `X-Webhook-Delivery` |
| webhook → `409 ця доставка ще обробляється` (this delivery is still being processed) | two identical deliveries came at once, and the first had not yet created the job | repeat later: you will get `200` with the `job_id` of the first one |

## Practice { #practice }

### Worked example: "who am I?" { #worked-example }

The task: the admin panel needs to know whose token it is and when it expires, to warn "the session is ending". The endpoint is `GET /api/admin/me`.

??? question "Think: `require_admin` already returns the admin's name. How do you get this name in the endpoint function if `dependencies=[AdminDep]` does not pass a value?"
    Declare the dependency as a **parameter**: `username: Annotated[str, AdminDep]`. Then FastAPI calls `require_admin` (the same check) and passes its result into the function. `dependencies=[...]` is for dependencies whose result is not needed; a parameter is for when it is.

1. **Who has access.** Only the admin → `AdminDep`, as the parameter `username: Annotated[str, AdminDep]`.
2. **Where `exp` comes from.** `require_admin` returns only the name, so we take the token once more from `bearer_scheme` and take it apart with `decode_token`. FastAPI caches dependencies within a request, so `bearer_scheme` does not run twice.
3. **What we return.** An `AdminMe` model: the name and the expiry time in UTC.

```python title="news_hub/api.py (solution)"
from datetime import datetime, timezone

from fastapi.security import HTTPAuthorizationCredentials

from .security import (AdminDep, AdminSettingsDep, LoginGuard, authenticate, bearer_scheme, create_access_token,
                       decode_token, load_admin_settings)


class AdminMe(BaseModel):
    username: str
    expires_at: datetime


@app.get("/api/admin/me", response_model=AdminMe, tags=["admin"], summary="Хто я і до коли діє токен")
async def admin_me(settings: AdminSettingsDep,
                   credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
                   username: Annotated[str, AdminDep]) -> AdminMe:
    """Who am I and until when the token is valid — for a "Log out" button and the "session is ending" warning."""
    assert credentials is not None                      # require_admin has already checked
    payload = decode_token(settings, credentials.credentials)
    return AdminMe(username=username, expires_at=datetime.fromtimestamp(payload["exp"], timezone.utc))
```

```python title="tests/integration/test_admin_api.py (solution)"
def test_admin_me(anon: TestClient) -> None:
    token = create_access_token(_settings(), "admin")
    me = anon.get("/api/admin/me", headers=_token_headers(token)).json()
    assert me["username"] == "admin"
    assert anon.get("/api/admin/me").status_code == 401
```

A run in a copy of the step (with a `print` in the test to make it visible):

```text
{'username': 'admin', 'expires_at': '2026-12-16T12:02:24Z'}
401 {'detail': 'потрібен токен: Authorization: Bearer <access_token>'}
$ pytest -q tests/integration/test_admin_api.py
38 passed in 0.78s
$ pytest -q tests/integration/test_api.py
1 failed, 17 passed in 0.71s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

- **The protection test needs nothing added.** `test_every_other_endpoint_requires_admin` finds `require_admin` in the dependencies of the new route, and `test_anonymous_gets_401` adds a case for it by itself: there were 36 tests in the file, now there are 38 (`test_admin_me` + `[GET-/api/admin/me]`). Had `AdminDep` been forgotten, the first test would have shown `('GET', '/api/admin/me')` in the difference of the sets.
- **A red `test_openapi_lists_endpoints`** is as it should be: it lists all the paths of the API, and the new path `/api/admin/me` has to be added to its set. This is a second safety catch: a new endpoint does not appear in the API unnoticed.

### Change the example { #modify }

1. In the `local_policy` fixture (`tests/integration/test_sources_ssrf.py`) add `max_redirects=0` and run `pytest tests/integration/test_sources_ssrf.py`. Which test failed and with what message? Why are the tests of redirects to the internal service still green?
2. In `verify_signature` replace `hmac.compare_digest(...)` with `signature != sign(...)`. How many tests failed?
3. In `claim_delivery` remove `nx=True`. Which tests failed, and what would happen to a repeated delivery in real life?

??? success "What the run will show"

    1. One is red, `test_fetch_rss_source`:

        ```text
        E       AssertionError: {'detail': 'джерело недоступне: більше 0 перенаправлень'}
        E       assert 502 == 200
        FAILED tests/integration/test_sources_ssrf.py::test_fetch_rss_source - Assert...
        1 failed, 13 passed in 0.50s
        ```

        The message says "the source is unavailable: more than 0 redirects". The feed is reachable only through `/moved → /rss`. The other 13 are green. Redirects to the internal service, the metadata and `file://` are stopped by `check_url` **even before** the loop reaches the limit: the address from `Location` is checked first.

    2. None: `322 passed, 2 deselected`. The result of the comparison is the same, only the **time** differs: `!=` stops at the first mismatch. A functional test does not see this. That is why the rule is written in the step's `CLAUDE.md` and is checked in review, not by a test.

    3. Three, `3 failed, 319 passed, 2 deselected`: `test_same_delivery_is_claimed_once` (unit) and both repeat tests in the API, `test_exact_replay_returns_same_job` and `test_resent_delivery_with_new_signature_does_not_scrape_twice`. Without `NX`, `SET` simply overwrites the key: every repeat is "new", and the scrape starts as many times as the sender repeated the delivery.

### Try it yourself: the scraper through `FetchPolicy` { #try-yourself }

`scraper.py` (step 2) downloads rbc.ua pages through `aiohttp.ClientSession()` without the resolver check and with automatic redirects. `ScrapeRequest.pages` accepts only `is_rbc_host`, but if rbc.ua redirects to an internal address, aiohttp will go there.

Make `scrape_all_async` and `scrape_sequential` accept `policy: FetchPolicy = DEFAULT_POLICY`, connect through `PolicyResolver` and check redirects the same way as `safe_fetch`.

**Acceptance criteria:**

- the tests in `tests/integration/test_scraper_server.py` pass with an explicit local policy;
- a new test: a page `302 → http://169.254.169.254/` gives `PageResult.error`, not news;
- 0 requests reach the "internal" server (like `HITS` in `test_sources_ssrf.py`);
- `mypy --strict news_hub` is clean.

### Find the mistake { #find-bug }

A function with protection against SSRF and a test for it (an example from OWASP Top 10, A10; the test is green):

```python
ALLOWED_HOSTS_FOR_FETCH = ['i.imgur.com', 'avatars.githubusercontent.com']

def is_safe_url(url):
    parsed = urlparse(url)
    return parsed.hostname in ALLOWED_HOSTS_FOR_FETCH

def upload_avatar(request):
    url = request.POST.get('avatar_url')
    if not is_safe_url(url):
        raise PermissionDenied
    response = requests.get(url)
    ...


def test_internal_url_rejected():
    assert not is_safe_url("http://169.254.169.254/latest/meta-data/")
    assert not is_safe_url("http://localhost:6379/")
    assert is_safe_url("https://i.imgur.com/cat.png")
```

How do you get the response of an internal service through `upload_avatar`? The output of the attack on two local servers ([how it is done](ssrf.md#old)):

```text
is_safe_url: True
фінальна адреса: http://localhost:45827/latest/meta-data/
відповідь: INTERNAL: aws_secret_access_key=...
```

??? success "Answer"

    `is_safe_url` checks the **first** address, while `requests.get` (like `urllib` in the example) follows redirects by default: a `302` from an allowed host leads anywhere. One "open redirect" on an allowed site (pages like `/redirect?to=…`) is enough, and the protection is bypassed. The test checked the function itself on strings, not the path of the request, so it was green.

    The fix is in `safe_fetch`: `allow_redirects=False` and every `Location` goes through `check_url` and the resolver again, which checks the IP of the **connection**. The test for this is `test_redirect_is_checked_again`: a real aiohttp against a local server that redirects, and a counter of requests of the "internal" service, which must stay at zero.

    The second problem is `requests.get(url)` without a `timeout`: a slow server will hold the worker forever.

## Summary { #summary }

| Concept | What to remember |
|---|---|
| Admin JWT | HS256 in the code, `require: exp, sub, role`, a 10 s tolerance for clocks; `401` is not authenticated, `403` is no rights |
| Password | a bcrypt hash in the environment, checked in a thread pool; > 72 bytes is "wrong password"; one answer for a foreign name and a foreign password; 5 attempts per 300 s per address and 20 failures per 900 s per name |
| Settings | no default values: not set → `503`, set badly → does not start; in `app.state`, because middleware and background tasks see them |
| Who can write | `dependencies=[AdminDep]` + a test that walks all routes and compares with `PUBLIC` |
| SSRF | check the IP of the **connection** (resolver), not the URL string; every redirect; ports, size, type; do not pass the response on |
| Webhook | HMAC-SHA256("<time>.<delivery id>." + raw bytes of the body), a 300 s window, `SET NX` on the delivery id (a repeat → `200`, the same job), `compare_digest`, the secret not in the URL |
| Headers and `/docs` | `nosniff`, `DENY`, `no-referrer`, CSP on JSON, set by a pure ASGI middleware; the token is `no-store`; `DOCS_ENABLED=false` on a server |
| Request body | `max_body_size` 1 MiB: `413` even before JSON and the token check |
| What the tests catch | attacks, yes (forged tokens, addresses, repeats, brute force under one name); time, no (a comparison timing leak, blocking the event loop): that is review |

## Self-check { #self-check }

1. How does `401` differ from `403` in `require_admin`? Give a request for each.
2. Why check the password when the name is already wrong?
3. Why is `JWT_ALGORITHM` a constant in the code and not an environment variable?
4. Why did `http://localhost/admin` pass `POST /api/sources` but not `/fetch`? Would it not be better to check DNS when adding?
5. Why does a webhook signature need the time if there is `SET NX`? And the other way round?
6. Why is the signature computed over the raw bytes and not over `json.loads(body)`?
7. Which protection of the step does no test check, and why?
8. Why is the webhook replay key the delivery id and not the signature? And why does a repeat answer `200` and not `409`?
9. There is already a limit per address. Why also a counter per name, and what is its price?
10. Why is `SecurityHeadersMiddleware` pure ASGI and not `@app.middleware("http")` like the others?

??? success "Answers"

    1. `401`: we do not know who this is: there is no token, the signature does not match, the time is up (`DELETE /api/news` without a header). `403`: we know who, but there are no rights: a real token with `role: user`.
    2. Otherwise a foreign name is answered instantly and the real one after bcrypt (~0.2 s). The difference in time tells that the name was guessed, and from then on only passwords need to be tried.
    3. The algorithm determines **how** the signature is checked. If it can be changed from outside (or taken from the token header), an attacker will choose a convenient one: `none` without a signature, or another one where the secret is used differently. `algorithms=["HS256"]` in `decode` accepts only one.
    4. A name cannot be checked without DNS, and DNS can be changed at any time after adding. A check at adding time would give false confidence, so the resolver checks the IP at **every** connection.
    5. `SET NX` without the time would have to remember delivery ids forever. The time without `SET NX` allows you to repeat a request many times within 5 minutes. Together: the time rejects the old, Redis rejects a fresh repeat, and the keys live only 600 s.
    6. The sender signs the bytes it sends. `json.loads` + `json.dumps` gives other bytes (spaces, key order), and the signatures would not match even for a real request. Besides, parsing JSON before the check means processing data from who knows whom.
    7. The constant-time comparison of the secret (`compare_digest`): the result is the same as with `!=`, the difference is only in time (`322 passed` with `!=`). And bcrypt in a thread pool: with a direct call it is also `322 passed`, because a test does not make simultaneous requests. Both are rules in the step's `CLAUDE.md` and review items.
    8. A sender that did not get an answer in time repeats the delivery with a new time, hence a new signature. A "signature" key treated such a repeat as a new delivery, and the scrape ran a second time (the old version of the step: two `202` with different `job_id`). The delivery id is the same for all repeats of one event and is part of the signature, so it cannot be swapped. `200` with the same job is the truth ("the event is accepted"), and the sender stops repeating; `409` would look like an error to it.
    9. The per-address limit does not see an attack from a thousand addresses: each has its own 5 attempts. The per-name counter counts failures from all addresses together and after 20 closes the login under this name for 15 min, without running bcrypt. The price: the same mechanism lets an attacker close the login for the real admin for 15 min.
    10. Every `BaseHTTPMiddleware` layer changes when background tasks finish relative to the response. With a third such layer the background analysis tests sometimes failed (`KeyError: 'job_id'`): `pytest -m integration` on step 8 gave 3 failures in 20 runs, with pure ASGI 0 in 25. Headers need no body: it is enough to add them in `http.response.start`.

## What next { #next }

**Growth point.** The API is protected, but it is silent until someone asks. Dmytro's mum Olena will not open `/api/news` every hour: she needs the news to come to her, in the place she visits every day anyway.

[Step 9. Telegram Bot](../09_telegram_bot/index.md): a bot on the same API. The Telegram webhook comes to `news_hub` and is checked with `verify_secret_token`; the secrets (`JWT_SECRET`, `ADMIN_PASSWORD_HASH`, `WEBHOOK_SECRET`) still live only in environment variables, and in steps 10–12 in the container environment and CI secrets, not in the image and not in git.

**Official documentation:** [Security](https://fastapi.tiangolo.com/tutorial/security/): OAuth2, Bearer, `/docs`; [Using the Request Directly](https://fastapi.tiangolo.com/advanced/using-request-directly/): the raw bytes of the body.
