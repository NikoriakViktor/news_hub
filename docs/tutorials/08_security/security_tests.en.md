---
title: "API Security Testing in Python: Attacks as pytest Tests"
description: "How to check API security with tests: every attack as a pytest case, a test for unprotected routes, an oversized request body and what tests cannot see."
---

# API Security Testing in Python: Attacks as pytest Tests

**In short.** Write every way around the protection as a separate test: someone else's token, an expired signature, an internal address. The most useful test walks through all routes of the application and compares them with the list of public ones: it finds a new unprotected endpoint by itself. Tests do not see timing differences in secret comparison; a person checks that.

> Step 8 · chapter 4 of 4. Code: [`tests/unit/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security/tests/unit), [`tests/integration/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security/tests/integration), [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/conftest.py).
> Theory: [Part VIII. API Security](../../08_security/README.md); test layers: [step 5](../05_api_testing/test_layers.md).

> **What you will take away from this chapter.** You will see how to turn every known attack into a separate test, how to guarantee with one test that a new endpoint will not be left unprotected, and how to check the tests themselves by breaking the code on purpose. And also an honest list of what the tests do **not** see.

## The task { #task }

Taras asks: "You wrote protection. And how do you know that it works, and that it will still work a month from now, when someone adds a new endpoint?" Protection that has not been tested with an attack is only hope. The tests of the step have to prove three things:

1. every check (token, address, signature) rejects a forgery: every known way around it is a separate test;
2. every endpoint really calls the check, and a **new** endpoint will not forget it;
3. the old tests of steps 2–7 check the same things as before, although writing is now closed.

And they have to say honestly what the tests do **not** see.

The analogy is a fire inspection. The inspector does not ask "do you have extinguishers?", but sets a wastebasket on fire and watches whether the alarm goes off. And walks through **all** the rooms on the building plan, not only those shown.

## Files and number of tests { #files }

| File | What it checks | Tests |
|---|---|---:|
| [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_security.py) | hash and salt, 72 bytes, login (4 cases), expiry, clock tolerance (`leeway`); 7 forged tokens (another secret, `alg: none`, HS512 with the same secret, a changed payload, without `role`, without `exp`, not a JWT); settings from the environment; `LoginGuard`: a counter per name, case, reset after success | 18 |
| [`tests/unit/test_safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_safe_fetch.py) | 16 addresses of `is_public_ip`; 14 forbidden URLs; 3 allowed; an explicit policy; IPv4 inside IPv6 | 35 |
| [`tests/unit/test_webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_webhooks.py) | the signature returns the delivery id; 11 ways to forge (a changed body, another byte order, a foreign secret, an old and a future time, a changed time, a changed id, no id, an id with `../`, no headers, a time that is not a number); an id is taken once; a repeat with a new time has the same id; the Telegram secret | 15 |
| [`tests/integration/test_admin_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_admin_api.py) | `PUBLIC` = all unprotected routes; every closed one without a token → 401 (14 cases); login, 4 bad logins, brute force → 429, expired, `alg: none`, role → 403, not configured → 503, Swagger; the token is `no-store`; 20 failures for one name → 429; security headers; `DOCS_ENABLED` (7 values) | 36 |
| [`tests/integration/test_sources_ssrf.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_sources_ssrf.py) | a real aiohttp against two local servers: a feed through a redirect; a redirect to an internal service, metadata, `file://` → 400 (the internal server gets 0 requests); HTML, ~2.6 MB without `Content-Length`, a loop → 502; `localhost` behind DNS → 400; 5 dangerous sources are not saved; CRUD of sources | 14 |
| [`tests/integration/test_webhooks_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_webhooks_api.py) | 202 without a JWT; 4 × 401; an exact repeat → 200 and the same job; a repeat with a new signature does not scrape twice; unsigned garbage is 401, not 422; without a secret, 503 | 9 |
| [`tests/integration/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_api.py) (new test) | a body that is too large → 413 both for the admin and for an anonymous client; a chunked body without `Content-Length` → 413; nothing is saved | 1 |
| [`tests/integration/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_redis.py) (new test) | Redis is unavailable: the admin login gives `503` with `Retry-After: 60`, not a login without a limit ([fail-closed](admin_jwt.md#login-redis-down)) | 1 |
| **total** | 68 unit + 61 integration | **129** |

Together with the tests of steps 2–7 (193) this makes 322: `pytest -q` → `322 passed, 2 deselected`, `pytest -q -m unit` → `192 passed, 132 deselected`.

No network and no real DNS server: the SSRF tests work against local aiohttp servers, and `localhost` resolves without the network.

## Fixtures: `client` is the admin, `anon` is anyone { #fixtures }

??? question "Think: after step 8 writing is closed. What happens to the hundred old tests that do `client.post("/api/news", ...)` without a token?"
    They would all get `401` and fail. Rewriting each one is long and risky. It is simpler to change the **fixture**: `client` now sends the admin's token, and the old tests check the same things as before. And for the security checks a second fixture appears, `anon`, a client without a token, like anyone on the internet.

The secrets for tests are explicit test values in `conftest.py`, set **before** the application is imported, not from `.env`:

```python title="tests/integration/conftest.py (fragment)"
ADMIN_PASSWORD = "test-admin-password"
os.environ.update({
    "JWT_SECRET": "test-jwt-secret-" + "x" * 32,
    "ADMIN_USERNAME": "admin",
    "ADMIN_PASSWORD_HASH": hash_password(ADMIN_PASSWORD, rounds=4),    # 4 rounds — fast; 12 in production
    "WEBHOOK_SECRET": "test-webhook-secret-" + "y" * 32,
})


@pytest.fixture
def anon() -> Iterator[TestClient]:
    """Step 8: a client without a token — like anyone on the internet."""
    ...


@pytest.fixture
def client(anon: TestClient) -> TestClient:
    """A synchronous admin client: the application runs in its own thread and event loop (portal)."""
    anon.headers.update(admin_headers())
    return anon
```

Only two old tests changed: `test_openapi_lists_endpoints`, with new paths in the list; `test_failed_commit_is_500_not_200`, whose own `TestClient` now has a token (`headers=client.headers`).

## The "nothing was forgotten" test { #public }

The danger of `dependencies=[AdminDep]` is to **forget** it on a new endpoint.

??? question "Think: how do you write a test that fails when someone adds an endpoint without `AdminDep` a year from now, although the test knows nothing about this endpoint?"
    The test must take the list of endpoints **from the application itself**, not from a list of its own. FastAPI knows all the routes (`app.routes`) and the dependency tree of each (`route.dependant`). The test walks all the routes, looks for `require_admin` in the dependencies and compares the set of unprotected ones with the explicit list `PUBLIC`. A new endpoint without protection will show up in the difference of the sets, and the test will fail and name it.

```python title="tests/integration/test_admin_api.py"
# The only endpoints without an admin token. A new endpoint will not get here by itself: either AdminDep or a decision here.
PUBLIC = {
    ("GET", "/health"), ("GET", "/api/news"), ("GET", "/api/news/search"), ("GET", "/api/news/count"),
    ("GET", "/api/news/stats"), ("GET", "/api/news/{news_id}"),
    ("POST", "/api/admin/token"),                   # login — a password
    ("POST", "/api/webhooks/scrape"),               # its own protection — an HMAC signature (test_webhooks_api.py)
}


def admin_protected(route: APIRoute) -> bool:
    stack = list(route.dependant.dependencies)
    while stack:
        dependency = stack.pop()
        if dependency.call is require_admin:
            return True
        stack.extend(dependency.dependencies)
    return False


def test_every_other_endpoint_requires_admin() -> None:
    unprotected = {(method, path) for method, path, route in endpoints() if not admin_protected(route)}
    assert unprotected == PUBLIC


@pytest.mark.parametrize(("method", "path"), sorted({(m, p) for m, p, _ in endpoints()} - PUBLIC))
def test_anonymous_gets_401(anon: TestClient, method: str, path: str) -> None:
    url = path.replace("{news_id}", "1").replace("{job_id}", "abc").replace("{source_id}", "1")
    response = anon.request(method, url, json={})
    assert response.status_code == 401, response.text
    assert response.headers["WWW-Authenticate"] == "Bearer"
```

The first test checks the **structure** (the dependency is there), the second the **behavior** (without a token it really is `401`). The parameters of the second are built from the application's routes, so a new closed endpoint gets its own case automatically.

Let us check that the test catches a forgotten protection: in a copy of the step we remove `dependencies=[AdminDep]` from `DELETE /api/news` and run the file:

```text
FAILED tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin
FAILED tests/integration/test_admin_api.py::test_anonymous_gets_401[DELETE-/api/news]
FAILED tests/integration/test_admin_api.py::test_anonymous_cannot_wipe_the_database
FAILED tests/integration/test_admin_api.py::test_expired_token_is_401 - KeyEr...
FAILED tests/integration/test_admin_api.py::test_unsigned_token_is_401 - KeyE...
FAILED tests/integration/test_admin_api.py::test_valid_token_without_admin_role_is_403
FAILED tests/integration/test_admin_api.py::test_not_configured_is_503 - Asse...
FAILED tests/integration/test_admin_api.py::test_swagger_has_authorize_button
8 failed, 28 passed in 0.86s
```

The message of the first test shows exactly which route stayed open:

```text
E         Extra items in the left set:
E         ('DELETE', '/api/news')
```

If a route **should** be public, you add it to `PUBLIC`: this decision is visible in code review, unlike an open endpoint that nobody knows about.

## Attacks as tests { #attacks }

Every known way around a check is a separate `parametrize` case. Forged tokens:

```python title="tests/unit/test_security.py (fragment)"
def forged_tokens() -> dict[str, str]:
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())
    claims = {"sub": "admin", "role": "admin", "exp": exp}
    good = create_access_token(SETTINGS, "admin")
    header, _, signature = good.split(".")
    return {
        "інший секрет": jwt.encode(claims, "x" * 64, algorithm="HS256"),
        "alg none": f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}.",
        "HS512 тим самим секретом": jwt.encode(claims, SECRET, algorithm="HS512"),
        "змінений payload": f"{header}.{_b64({**claims, 'sub': 'hacker'})}.{signature}",
        "без role": jwt.encode({"sub": "admin", "exp": exp}, SECRET, algorithm="HS256"),
        "без exp": jwt.encode({"sub": "admin", "role": "admin"}, SECRET, algorithm="HS256"),
        "не JWT": "abc.def",
    }


@pytest.mark.parametrize("case", list(forged_tokens()))
def test_forged_tokens_are_rejected(case: str) -> None:
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(SETTINGS, forged_tokens()[case])
```

The case names mean: another secret, alg none, HS512 with the same secret, a changed payload, without role, without exp, not a JWT. "HS512 with the same secret" is a real signature but a different algorithm. It does not pass because of `algorithms=[JWT_ALGORITHM]`: the server does not let the token choose how it is checked.

??? question "Think: an SSRF test got `400 заборонена адреса` (forbidden address). Does it prove that the server did not contact the internal service?"
    No. The response code tells you what the endpoint **answered**, not what the server **did** before that. You can imagine a bug where the server first goes to the address and only then decides "not allowed" and answers `400`. That is why the "internal" server in the tests counts the requests to itself, and the main check is `assert internal.app[HITS] == []`. An empty counter proves that the request did not go out.

```python title="tests/integration/test_sources_ssrf.py (fragment)"
@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "reason"), [
    ("/to-internal", "порт"),                 # an allowed site redirects to an internal service
    ("/to-metadata", "169.254.169.254"),
    ("/to-file", "схема file"),
])
async def test_redirect_is_checked_again(aclient: httpx.AsyncClient, feed: TestServer, internal: TestServer,
                                         local_policy: FetchPolicy, path: str, reason: str) -> None:
    response = await add_and_fetch(aclient, str(feed.make_url(path)))
    assert response.status_code == 400 and reason in response.json()["detail"], response.text
    assert internal.app[HITS] == []
```

For the webhook there are cases of forgery and repetition, and a separate test of the order of checks: unsigned garbage is `401`, signed garbage is `422`. A repeat is checked with two API tests: an exact copy of the request, and the same delivery signed again with a new time. The second is exactly the case that the first version of the step missed:

```python title="tests/integration/test_webhooks_api.py (fragment)"
def test_resent_delivery_with_new_signature_does_not_scrape_twice(anon: TestClient) -> None:
    """Earlier the replay key was the signature: a repeat with a new time had a new signature and scraped again."""
    delivery = uuid.uuid4().hex
    first = anon.post("/api/webhooks/scrape", content=BODY,
                      headers=signed(delivery=delivery, timestamp=int(time.time()) - 30))
    again = anon.post("/api/webhooks/scrape", content=BODY, headers=signed(delivery=delivery))
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["job_id"] == first.json()["job_id"]
    other = anon.post("/api/webhooks/scrape", content=BODY, headers=signed())       # a new delivery — a new job
    assert other.status_code == 202 and other.json()["job_id"] != first.json()["job_id"]
```

For the login there is `test_login_lockout_counts_failures_per_name_from_any_address`. The test imitates "a thousand addresses" by removing the per-address limit: `monkeypatch.setitem(LIMITS, "login", (1000, 300))`. This is why `LIMITS` was moved to module level.

## A request body that is too large: `max_body_size` { #body-limit }

**The task.** `POST /api/news` accepts JSON with two short strings. `max_length` in `NewsCreate` limits the fields, but the check comes **after** the body has been read and parsed: the server first reads a 500 MB request into memory, then parses the JSON and only then answers `422`. Every such request takes memory and CPU, and anyone can send it: the body is read before the token is checked.

??? question "Think: will `require_admin` not stop an anonymous client with a 500 MB body even before the body is read?"
    No. FastAPI resolves **all** the parameters of an endpoint, both the body and the dependencies, before calling the function, and the body for a model is read completely. So the size limit must stand before all the checks: it does not depend on who sent the request, and it costs nothing. The output below confirms this: a large request without a token gets `413`, not `503`.

nginx with `client_max_body_size 1m` ([step 11](../11_compose_deploy/nginx_real_ip.md)) stops such a request, but only when it goes through nginx. In tests, when you run `fastapi dev` or `uvicorn` directly, or behind another proxy, there is no limit.

**The change.** Since FastAPI 0.164 the body limit is set with the `max_body_size` parameter (in bytes) on the application, an `APIRouter`, `include_router()` or a single endpoint ([FastAPI: Request Body Limits](https://fastapi.tiangolo.com/advanced/request-body-limits/)). News Hub accepts only JSON, so one limit for the whole application is enough:

```python title="news_hub/api.py (fragment)"
# The request body is at most 1 MiB: the API accepts JSON, not files. FastAPI (since 0.164) counts the bytes read,
# even without Content-Length, and answers 413 even before parsing JSON and before the admin login check.
# nginx (step 11) has the same limit; this one works without a proxy too — in tests and when uvicorn runs directly.
MAX_BODY_SIZE = 1024 * 1024

app = FastAPI(
    ...
    lifespan=lifespan,
    max_body_size=MAX_BODY_SIZE,
)
```

How it works, according to the FastAPI documentation:

- **The whole body is counted**, not a single field: the entire JSON, and for a form, the files, the fields and the bytes of the `multipart` encoding. The URL and headers are not part of the body.
- **The bytes actually read are counted**, not the `Content-Length` header. A client that sends the body in chunks (`Transfer-Encoding: chunked`) without `Content-Length` is also stopped as soon as what has been read exceeds the limit.
- **The response is `413 Content Too Large`**, if the response has not started yet. The endpoint handler is not called, and Pydantic does not see the body.
- **Limits are inherited:** `None` (the default) on a router or endpoint means "the same as the container"; an endpoint can set its own, larger or smaller. If it is set nowhere, the body is unlimited. `0` allows only an empty body.
- **Middleware that reads the body** (`await request.body()`) reads it before the route is chosen, so the application's limit applies to it, not the endpoint's.

**The test.** The attack is done the same way as the real one: a large body from the admin and from an anonymous client, and a chunked body without `Content-Length`:

```python title="tests/integration/test_api.py (fragment)"
def test_body_over_limit_is_413(client: TestClient, anon: TestClient) -> None:
    """Step 8: max_body_size — a body that is too large is rejected before JSON, Pydantic and the JWT check."""
    big = {"title": "Гривня " + "x" * MAX_BODY_SIZE, "url": "https://www.rbc.ua/ukr/news/hryvnia-1.html"}
    for c in (client, anon):                      # both the admin and anonymous: the body is read before the login is checked
        response = c.post("/api/news", json=big)
        assert (response.status_code, response.text) == (413, "Content Too Large")

    def chunks() -> Iterator[bytes]:              # without Content-Length: the limit counts the bytes read
        yield b'{"title": "'
        yield b"y" * (MAX_BODY_SIZE + 1)
        yield b'", "url": "https://www.rbc.ua/ukr/news/hryvnia-2.html"}'

    assert client.post("/api/news", content=chunks(), headers={"Content-Type": "application/json"}).status_code == 413
    assert client.get("/api/news/count").json() == {"count": 0}
```

**The result.** Without a configured admin login (`JWT_SECRET` is not set) a small request reaches `require_admin` and gets `503`, while a large one is stopped earlier ([`admin_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/admin_demo.py)):

```text
POST /api/news, тіло > 1 МіБ, без токена -> 413 'Content Too Large'
POST /api/news, мале тіло, без токена    -> 503 {'detail': 'адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH'}
```

The first line is a body over 1 MiB without a token, the second a small body without a token ("admin access is not configured").

`max_body_size` is available since FastAPI 0.164, so `requirements.txt` has the bound `fastapi[standard]>=0.166` (since 0.166 there are also [lifespan dependencies](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)).

## What the tests catch and what they do not { #mutations }

A test that has never failed could just as well be empty. Let us check the tests themselves: we break the protection on purpose in a **copy** of the step (the step's own code does not change) and see whether anything turns red. This is called mutation testing.

??? question "Think: replace `hmac.compare_digest(...)` with `!=` in `verify_signature`. How many tests will fail?"
    None:

    ```text
    == compare_digest -> !=
    322 passed, 2 deselected in 9.17s
    ```

    `!=` and `compare_digest` give **the same result**, `True` or `False`. The difference is only in **time**: `!=` stops at the first difference. A functional test checks the result, so it does not see the difference. Only code review catches such a break.

All the breaks, each run with the full `pytest` (except those marked with files):

| Break | `pytest` result |
|---|---|
| remove `dependencies=[AdminDep]` from `DELETE /api/news` | `8 failed, 28 passed` in `test_admin_api.py` |
| remove `nx=True` in `claim_delivery` | `3 failed, 319 passed`: `test_same_delivery_is_claimed_once` (unit), `test_exact_replay_returns_same_job` and `test_resent_delivery_with_new_signature_does_not_scrape_twice` (API) |
| remove `await guard.failed(...)` in `admin_token` | `1 failed, 321 passed`: `test_login_lockout_counts_failures_per_name_from_any_address` |
| remove `app.add_middleware(SecurityHeadersMiddleware)` | `1 failed, 321 passed`: `test_security_headers_on_every_answer` |
| remove `Cache-Control: no-store` from the login response | `1 failed, 321 passed`: `test_login_and_use_token` (`KeyError`) |
| `max_redirects=0` in the `local_policy` fixture | `1 failed, 13 passed` in `test_sources_ssrf.py`; analyzed in the [checkpoint](checkpoint.md#modify) |
| `hmac.compare_digest(...)` → `signature != sign(...)` | **`322 passed`**: not one test failed |
| `await run_in_threadpool(authenticate, ...)` → `authenticate(...)` | **`322 passed`**: not one test failed |

The last two breaks are invisible to the tests: the code gives **the same result**, the difference is only in **time**. For `compare_digest` it is the time of the comparison. For `run_in_threadpool` it is whether other requests wait while bcrypt computes for 0.2 s ([measurement](admin_jwt.md#threadpool)): a test makes one request at a time and does not see this. That is why both rules are written into the step's `CLAUDE.md` for the AI assistant, "Secrets are compared with `hmac.compare_digest`, not `==`" and "bcrypt in `async def` only through `run_in_threadpool`", and they are items of code review.

## Running it { #run }

```text
$ pytest -q
322 passed, 2 deselected in 8.76s
$ pytest -q -m unit
192 passed, 132 deselected in 4.29s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

`2 deselected` are the real LLM calls from step 7 (`pytest -m llm`). The same tests on PostgreSQL and a real Redis: `TEST_DATABASE_URL=… TEST_REDIS_URL=… pytest` (the command is in the [README of the step](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/README.md)).

The new dependencies have minimum versions with a reason:

```text title="requirements.txt (new)"
PyJWT>=2.6             # крок 8: JWT адміна (2.4 — виправлено підміну алгоритму, CVE-2022-29217; 2.6 — відхиляє токен «з майбутнього»)
bcrypt>=4.0            # крок 8: хеш пароля адміна — напряму, без passlib (passlib 1.7.4 не працює з bcrypt 5)
```

The comments say: PyJWT 2.4 fixed an algorithm confusion (CVE-2022-29217) and 2.6 rejects a token "from the future"; bcrypt is used directly for the admin password hash, because passlib 1.7.4 does not work with bcrypt 5.

## The rule { #rule }

!!! tip "Rule"
    Every way around is a separate test case; for SSRF check that the request **did not arrive**, not only the response code. The list of public routes is explicit, and a test compares it with all the routes of the application. Check the tests themselves too, by breaking the code on purpose. What affects only time (comparing secrets, bcrypt in the event loop) the tests do not see: it is a project rule and a review item.

**Next:** [Checkpoint](checkpoint.md).
