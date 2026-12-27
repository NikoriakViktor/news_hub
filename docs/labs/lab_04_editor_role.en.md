---
title: "FastAPI RBAC Example: Add an Editor Role, 401 vs 403"
description: "A role based access control example in FastAPI: a second role in JWT, a require_editor dependency, when to answer 401 or 403, and a test for new endpoints."
---

# FastAPI RBAC Example: Add an Editor Role, 401 vs 403 { #lab-04 }

**In short.** The role is written in the JWT and checked by a FastAPI dependency: `require_editor` lets the editor and the admin in, `require_admin` only the admin. No token or an invalid one: answer `401`. The token is right but the rights are missing: `403`. An unknown role also gets `403`, not access by default.

| | |
|---|---|
| Starting point | [step 8](../tutorials/08_security/index.md) — `steps/08_security` |
| What it trains | role-based authorization in a JWT, 401 against 403, a FastAPI dependency as an access rule, a guard test that forces a decision for every endpoint |
| Difficulty | ★★☆ |
| Estimated time | 2–3 hours |

## Story { #story }

Taras offered to help Dmytro with the News Hub feed: fix clumsy titles and run the LLM analysis for
important news. Dmytro, the only owner of the admin password, sends him this password in
a messenger twice a day, "so that he does not have to wait". A month later Taras, while tidying up, presses "Delete all news" instead of "Delete
news item". Nobody is to blame: the system simply has no role other than "can do everything".

In this lab you will add a second role, `editor`. Taras will get his own password and his own rights: edit and analyze, but not
delete, not collect and not add sources. And a guard test will make sure that no new endpoint ends up with the
editor by accident.

## Goal { #goal }

**Problem.** In [step 8](../tutorials/08_security/admin_jwt.md) there is one account, the admin. It does everything: edits titles, runs the LLM analysis, deletes news, adds RSS sources. Dmytro needs a helper who fixes titles and runs the analysis. This helper must not delete news, clear the database, start collections or add other people's URLs. Giving them the admin password is not allowed.

**Change.** A second role, `editor`, with a separate name and password hash in the environment. The role is written into the same JWT (the `role` field is already there). A new dependency `require_editor` lets `editor` and `admin` through, and `require_admin` stays for the admin only.

**Result.**

| Who | Reading | `POST /api/news`, `PATCH /api/news/{id}`, `POST /api/news/{id}/analyze` | Other writes (deleting, collecting, sources, tasks) |
|---|---|---|---|
| no token | yes | `401` | `401` |
| `editor` | yes | yes | `403` |
| `admin` | yes | yes | yes |
| a signed token with an unknown role | yes | `403` | `403` |
| a token without `role`, forged or expired | yes | `401` | `401` |

**Rule.** `401` means "I do not know who you are": there is no token or it is invalid. `403` means "I know who you are, but you are not allowed". An unknown role in a token with a correct signature is `403`, not access "by default". The list of what a role is allowed to do is written in a test, so a new endpoint will not get editor access by accident.

## Where we start { #start }

```bash
cp -r steps/08_security lab_04 && cd lab_04
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -q
```

```text
322 passed, 2 deselected in 8.76s
```

Reread [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/security.py) (`require_admin`, `decode_token` with `require: ["exp", "sub", "role"]`, `LoginGuard`), the `admin_token` login in [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py) (a failure counter per name, bcrypt in `run_in_threadpool`, `Cache-Control: no-store`) and [`tests/integration/test_admin_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_admin_api.py): there `test_every_other_endpoint_requires_admin` walks all routes and looks for `require_admin` in the dependencies.

## Requirements { #requirements }

1. **Settings.** `AdminSettings` gets `editor_username: str | None` and `editor_password_hash: str | None` from the variables `EDITOR_USERNAME` and `EDITOR_PASSWORD_HASH`. There may be no editor at all: without these variables everything works as before. `EDITOR_USERNAME` without a bcrypt hash gives `RuntimeError` at startup, with the variable name in the message, as for the admin.
2. **Login.** `POST /api/admin/token` determines whose "name + password" pair it is and issues a token with `role="admin"` or `role="editor"`. A wrong pair gives `401` with the same text as now. The editor password with the admin name does not work. The login protection of step 8 stays for both roles: a limit on attempts from one address (middleware), `LoginGuard` per name (after `LOGIN_FAIL_LIMIT` failures it is `429`, and the admin has a separate counter), password checking in `run_in_threadpool`, `Cache-Control: no-store` on the response with the token. A separate login endpoint for the editor without these protections is not a solution.
3. **Token.** `create_access_token(settings, subject, now=None, *, role="admin")`. Old calls from conftest work without changes.
4. **Dependencies.** `require_editor` gives `401` for the same things as `require_admin` (move the shared code into one function). A role that is not in `admin`/`editor` gives `403` «потрібні права редактора» ("editor rights required"). `EditorDep = Depends(require_editor)`.
5. **Endpoints.** Exactly three get `EditorDep`: `POST /api/news`, `PATCH /api/news/{news_id}`, `POST /api/news/{news_id}/analyze`. The other protected ones stay with `AdminDep`.
6. **The guard test.** After the change `test_every_other_endpoint_requires_admin` will fail: three endpoints no longer have `require_admin`. That is how it should be, the test forces you to make a decision. Update `admin_protected` in it so that it also accepts `require_editor`. This is the **only** allowed change to the existing tests.

## Acceptance criteria { #acceptance }

```python title="tests/integration/test_roles.py"
"""Lab 4: two roles. The editor edits and analyzes news; only the admin deletes, collects and manages sources."""
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from news_hub.api import app
from news_hub.llm import FakeLLM
from news_hub.middleware import LIMITS
from news_hub.security import (LOGIN_FAIL_LIMIT, create_access_token, hash_password, load_admin_settings,
                               require_admin, require_editor)

from .conftest import ADMIN_PASSWORD

EDITOR_PASSWORD = "test-editor-password"
NEWS = {"title": "Нацбанк знизив облікову ставку до 13%", "url": "https://www.rbc.ua/ukr/news/nbu-rate-1.html"}

# What the editor can do (besides reading). The other protected endpoints are for the admin only.
EDITOR = {("POST", "/api/news"), ("PATCH", "/api/news/{news_id}"), ("POST", "/api/news/{news_id}/analyze")}


@pytest.fixture(autouse=True)
def editor_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Before the app starts (autouse fixtures run first): the editor account in the environment."""
    monkeypatch.setenv("EDITOR_USERNAME", "olena")
    monkeypatch.setenv("EDITOR_PASSWORD_HASH", hash_password(EDITOR_PASSWORD, rounds=4))


def token(role: str, subject: str = "olena") -> dict[str, str]:
    settings = load_admin_settings()
    assert settings is not None
    now = datetime.now(timezone.utc)
    payload = {"sub": subject, "role": role, "iat": now, "exp": now + timedelta(minutes=5)}
    return {"Authorization": f"Bearer {jwt.encode(payload, settings.jwt_secret, algorithm='HS256')}"}


@pytest.fixture
def editor(anon: TestClient) -> Iterator[TestClient]:
    anon.headers.update(token("editor"))
    yield anon


@pytest.fixture
def admin_auth() -> dict[str, str]:
    return token("admin", subject="admin")


def news_id(client: TestClient) -> int:
    created: int = client.post("/api/news", json=NEWS).json()["id"]
    return created


def required_role(route: APIRoute) -> str | None:
    stack = list(route.dependant.dependencies)
    while stack:
        dependency = stack.pop()
        if dependency.call is require_admin:
            return "admin"
        if dependency.call is require_editor:
            return "editor"
        stack.extend(dependency.dependencies)
    return None


def test_editor_endpoints_are_exactly_the_agreed_ones() -> None:
    editor_routes = {(method, route.path) for route in app.routes if isinstance(route, APIRoute)
                     for method in route.methods if required_role(route) == "editor"}
    assert editor_routes == EDITOR


def test_editor_logs_in_and_gets_editor_token(anon: TestClient) -> None:
    response = anon.post("/api/admin/token", json={"username": "olena", "password": EDITOR_PASSWORD})
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"                 # just like the admin token
    settings = load_admin_settings()
    assert settings is not None
    payload = jwt.decode(response.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])
    assert (payload["sub"], payload["role"]) == ("olena", "editor")


def test_admin_login_still_gives_admin_role(anon: TestClient) -> None:
    response = anon.post("/api/admin/token", json={"username": "admin", "password": ADMIN_PASSWORD})
    settings = load_admin_settings()
    assert settings is not None
    assert jwt.decode(response.json()["access_token"], settings.jwt_secret, algorithms=["HS256"])["role"] == "admin"


@pytest.mark.parametrize(("username", "password"), [("olena", "wrong"), ("admin", EDITOR_PASSWORD)])
def test_wrong_pair_is_401(anon: TestClient, username: str, password: str) -> None:
    """The editor password does not fit the admin name — the roles do not mix."""
    response = anon.post("/api/admin/token", json={"username": username, "password": password})
    assert response.status_code == 401


def test_editor_login_is_locked_per_name_like_admin(anon: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """The editor logs in through the same endpoint, so the same LoginGuard applies: failures are counted per name."""
    monkeypatch.setitem(LIMITS, "login", (1000, 300))                     # lift the per-address limit, as in test_admin_api
    codes = [anon.post("/api/admin/token", json={"username": "olena", "password": f"guess-{i}"}).status_code
             for i in range(LOGIN_FAIL_LIMIT)]
    assert codes == [401] * LOGIN_FAIL_LIMIT
    locked = anon.post("/api/admin/token", json={"username": "olena", "password": EDITOR_PASSWORD})
    assert locked.status_code == 429 and "під цим іменем" in locked.json()["detail"]
    admin = anon.post("/api/admin/token", json={"username": "admin", "password": ADMIN_PASSWORD})
    assert admin.status_code == 200                                         # guessing the editor password did not lock out the admin


def test_editor_creates_patches_and_analyzes(editor: TestClient, fake_llm: FakeLLM) -> None:
    created = editor.post("/api/news", json=NEWS)
    assert created.status_code == 201
    nid = created.json()["id"]
    assert editor.patch(f"/api/news/{nid}", json={"title": "Нацбанк знизив облікову ставку"}).status_code == 200
    fake_llm.replies.append('{"summary": "НБУ знизив ставку.", "category": "Економіка", '
                            '"sentiment": "позитивна", "keywords": ["НБУ"]}')
    assert editor.post(f"/api/news/{nid}/analyze").status_code == 200


@pytest.mark.parametrize(("method", "path", "body"), [
    ("DELETE", "/api/news/{id}", None),
    ("DELETE", "/api/news", None),
    ("POST", "/api/scrape", {"source": "snapshot"}),
    ("POST", "/api/sources", {"url": "https://www.pravda.com.ua/rss/", "name": "УП"}),
    ("GET", "/api/sources", None),
])
def test_editor_cannot_do_admin_things(editor: TestClient, method: str, path: str, body: dict[str, str] | None) -> None:
    nid = news_id(editor)
    response = editor.request(method, path.format(id=nid), json=body)
    assert response.status_code == 403
    assert response.json()["detail"] == "потрібні права адміністратора"
    assert editor.get(f"/api/news/{nid}").status_code == 200              # the news item is still there


def test_admin_still_can_everything(anon: TestClient, admin_auth: dict[str, str]) -> None:
    anon.headers.update(admin_auth)
    nid = news_id(anon)
    assert anon.patch(f"/api/news/{nid}", json={"title": "Нацбанк знизив облікову ставку"}).status_code == 200
    assert anon.delete(f"/api/news/{nid}").status_code == 204


@pytest.mark.parametrize(("headers", "status"), [
    ({}, 401),                                                              # no token
    ({"Authorization": "Bearer not-a-jwt"}, 401),                           # garbage
    (None, 401),                                                            # no role field → invalid
    ("superuser", 403),                                                     # a genuine signature, an unknown role
    ("reader", 403),
])
def test_patch_without_editor_rights(anon: TestClient, admin_auth: dict[str, str],
                                     headers: dict[str, str] | str | None, status: int) -> None:
    created = anon.post("/api/news", json=NEWS, headers=admin_auth).json()["id"]
    if headers is None:
        settings = load_admin_settings()
        assert settings is not None
        no_role = jwt.encode({"sub": "olena", "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
                             settings.jwt_secret, algorithm="HS256")
        headers = {"Authorization": f"Bearer {no_role}"}
    elif isinstance(headers, str):
        headers = token(headers)
    response = anon.patch(f"/api/news/{created}", json={"title": "Чужа правка заголовка"}, headers=headers)
    assert response.status_code == status


def test_create_access_token_takes_role() -> None:
    settings = load_admin_settings()
    assert settings is not None
    encoded = create_access_token(settings, "olena", role="editor")
    assert jwt.decode(encoded, settings.jwt_secret, algorithms=["HS256"])["role"] == "editor"


def test_editor_is_optional_but_not_half_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EDITOR_USERNAME")
    monkeypatch.delenv("EDITOR_PASSWORD_HASH")
    settings = load_admin_settings()
    assert settings is not None and settings.editor_username is None
    monkeypatch.setenv("EDITOR_USERNAME", "olena")
    monkeypatch.setenv("EDITOR_PASSWORD_HASH", "plain-password")
    with pytest.raises(RuntimeError, match="EDITOR_PASSWORD_HASH"):
        load_admin_settings()
```

The `editor_env` fixture has `autouse=True` not for convenience. The settings are read in `lifespan` when `TestClient` starts, that is, in the `anon` fixture. Autouse fixtures run first, so the environment variables are already set when the app starts.

`test_editor_login_is_locked_per_name_like_admin` lifts the per-address limit the same way as `test_login_lockout_counts_failures_per_name_from_any_address` in the step: all attempts in the test come from one address, `testclient`, and what is being checked is the per-name counter.

**Before the change** there is no `require_editor`, so the tests cannot be collected:

```text
E   ImportError: cannot import name 'require_editor' from 'news_hub.security' (…/news_hub/security.py)
=========================== short test summary info ============================
ERROR tests/integration/test_roles.py
!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
2 deselected, 1 error in 1.96s
```

**After the code change, but before updating the guard** (requirement 6):

```text
E         Extra items in the left set:
E         ('POST', '/api/news')
E         ('POST', '/api/news/{news_id}/analyze')
E         ('PATCH', '/api/news/{news_id}')
FAILED tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin
1 failed, 341 passed, 2 deselected in 13.19s
```

**After** the reference solution:

```text
$ pytest -q
342 passed, 2 deselected in 12.74s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

**The lab is done when:**

- [ ] `tests/integration/test_roles.py` is in the project unchanged and green;
- [ ] in the existing tests only `admin_protected` (and the import of `require_editor`) is changed, and you can explain why
      the guard **had to** fail;
- [ ] without the `EDITOR_*` variables the app works as in step 8;
- [ ] `mypy --strict news_hub` is clean.

## Think before you write code { #think }

??? question "Think: a token with a correct signature but with `role=superuser`. Is it `401` or `403`?"
    The signature is genuine, the lifetime has not passed, the `role` field is there. So the server **knows** who came: this is not `401`. But News Hub has
    no such role, and the "unknown" must not be let through. So it is `403`. `401` is left for the case when the server cannot
    establish the identity: there is no token, it is forged, expired or without `role`. Both cases are in
    `test_patch_without_editor_rights`.

??? question "Think: why not make a separate `POST /api/editor/token` next to the admin login?"
    Because the admin login in step 8 is not just a password check. It has a limit on attempts from one address, `LoginGuard` per name,
    bcrypt in a thread pool and `Cache-Control: no-store`. A second endpoint would have to be protected the same way, and every future
    change would have to be made twice. One entry point that determines the role gets all the protection automatically. This is what
    `test_editor_login_is_locked_per_name_like_admin` checks.

??? question "Think: why write down in a test which endpoints exactly are available to the editor?"
    So that access does not appear "by itself". When you put `EditorDep` on three endpoints, the old step 8 test
    `test_every_other_endpoint_requires_admin` will fail and list them (the output above, in the [Criteria](#acceptance)). And
    `test_editor_endpoints_are_exactly_the_agreed_ones` will fail if somebody one day puts `EditorDep` on a fourth
    endpoint. The editor's rights can be widened only deliberately: by changing the `EDITOR` set in the test.

??? question "Think: what does one login cost if the name is not the admin's?"
    `authenticate` deliberately always checks the admin password, even for a foreign name: this way the response time does not hint
    whether a name exists. With an editor, one login may mean two bcrypt runs. That is why `authenticate_role` is called through
    `run_in_threadpool`: otherwise every login attempt would stop the event loop for all requests.

## Hints { #hints }

??? tip "One token check for two roles"

    Everything that gives `401` (no header, `ExpiredSignatureError`, `InvalidTokenError`, no `role`) goes into `_verified_payload(settings, credentials) -> dict[str, Any]`. Then `require_admin` and `require_editor` differ by one line: which set of roles `payload["role"]` is checked against.

??? tip "Why not `Depends(require_role("editor"))`"

    A dependency factory also works, but every call of it creates a **new** function. Then the guard test cannot find the rule through `dependency.call is …`. Two named functions are easier to find both in tests and in `/docs`.

??? tip "Response time at login"

    `authenticate` deliberately always checks the admin password, even for a foreign name. Keep this property: first `authenticate(...)` for the admin, then, if an editor is configured, `hmac.compare_digest` for the name and `verify_password` for the editor password.

    Now **two** bcrypt runs (the admin's and the editor's) can happen at login, so `authenticate_role` all the more has to go through `await run_in_threadpool(...)`, like `authenticate` in the step: otherwise every login attempt stops the event loop for all requests.

??? tip "`LoginGuard` already counts the editor too"

    Do not touch `LoginGuard`: it counts failures per **name**, not per role. It is enough that the editor login goes through the same `admin_token`: `guard.retry_after(...)` before the password check, `guard.failed(...)` on `401`, `guard.succeeded(...)` after success.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    `news_hub/security.py`, the key parts:

    ```python
    from typing import Annotated, Any, Literal      # Literal is a new import (step 8 has: Annotated, Any)

    Role = Literal["admin", "editor"]


    @dataclass(frozen=True)
    class AdminSettings:
        jwt_secret: str
        username: str
        password_hash: str
        expire_minutes: int = 30
        editor_username: str | None = None          # there may be no editor at all
        editor_password_hash: str | None = None

    # load_admin_settings — after the admin checks:
        editor_username = env.get("EDITOR_USERNAME") or None
        editor_hash = env.get("EDITOR_PASSWORD_HASH") or None
        if editor_username and not (editor_hash or "").startswith("$2"):
            raise RuntimeError("EDITOR_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль; "
                               "згенеруй: python -m news_hub.security")


    def authenticate_role(settings: AdminSettings, username: str, password: str) -> Role | None:
        if authenticate(settings, username, password):
            return "admin"
        if settings.editor_username and settings.editor_password_hash:
            name_ok = hmac.compare_digest(username.encode(), settings.editor_username.encode())
            password_ok = verify_password(password, settings.editor_password_hash)
            if name_ok and password_ok:
                return "editor"
        return None


    def create_access_token(settings: AdminSettings, subject: str, now: datetime | None = None,
                            *, role: Role = "admin") -> str:
        now = now or datetime.now(timezone.utc)
        payload = {"sub": subject, "role": role, "iat": now,
                   "exp": now + timedelta(minutes=settings.expire_minutes)}
        return jwt.encode(payload, settings.jwt_secret, algorithm=JWT_ALGORITHM)


    CredentialsDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)]


    def _verified_payload(settings: AdminSettings, credentials: HTTPAuthorizationCredentials | None) -> dict[str, Any]:
        """401 — no token, or a forged, expired one, or one without the required fields (sub, role, exp)."""
        if credentials is None:
            raise _unauthorized("потрібен токен: Authorization: Bearer <access_token>")
        try:
            payload = decode_token(settings, credentials.credentials)
        except jwt.ExpiredSignatureError as error:
            raise _unauthorized("токен прострочений") from error
        except jwt.InvalidTokenError as error:
            raise _unauthorized("недійсний токен") from error
        return payload


    def require_admin(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
        payload = _verified_payload(settings, credentials)
        if payload["role"] != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="потрібні права адміністратора")
        subject: str = payload["sub"]
        return subject


    def require_editor(settings: AdminSettingsDep, credentials: CredentialsDep) -> str:
        payload = _verified_payload(settings, credentials)
        if payload["role"] not in ("admin", "editor"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="потрібні права редактора")
        subject: str = payload["sub"]
        return subject


    AdminDep = Depends(require_admin)
    EditorDep = Depends(require_editor)
    ```

    `news_hub/api.py`: in three decorators `dependencies=[AdminDep]` → `dependencies=[EditorDep]`, import `authenticate_role` and `EditorDep` instead of `authenticate`, and in the login three lines change (`LoginGuard`, `no-store` stay as they were):

    ```python
        guard = LoginGuard(redis)
        wait = await guard.retry_after(body.username)
        if wait:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)},
                                detail=f"забагато невдалих входів під цим іменем; спробуй через {wait} с")
        role = await run_in_threadpool(authenticate_role, settings, body.username, body.password)
        if role is None:
            await guard.failed(body.username)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильне ім'я або пароль")
        await guard.succeeded(body.username)
        response.headers["Cache-Control"] = "no-store"           # neither the browser nor a proxy caches the token
        return TokenResponse(access_token=create_access_token(settings, body.username, role=role),
                             expires_in=settings.expire_minutes * 60)
    ```

    `tests/integration/test_admin_api.py`, one change in `admin_protected` (and `require_editor` in the import):

    ```python
            if dependency.call in (require_admin, require_editor):     # the editor also needs a token
                return True
    ```

## Check it yourself { #self-check }

- Replace the role check in `require_editor` with `if False:` (let any genuine token through). Which tests fail? In the reference run exactly two turn red: `test_patch_without_editor_rights[superuser-403]` and `[reader-403]`.
- 20 failed attempts under the editor name close the login **for the editor** for `LOGIN_FAIL_WINDOW` seconds, while the admin can still log in (this is what `test_editor_login_is_locked_per_name_like_admin` checks). Why is the counter per name and not per role? What can an attacker do to a real editor, knowing only their name?
- Issue the editor a token for 30 days and take the role away a week later. What happens with this token until it expires? What would have to change in News Hub to revoke a token at once (ideas: a short `exp` + refresh, a list of revoked `jti` in Redis)?
- The editor's `sub` is written in the token but is not used anywhere. How would you record in the database **who** changed a title (an `updated_by` column, a new migration), and why must `sub` be taken from the token and not from the request body?
- In `/docs` both dependencies are shown with the same `HTTPBearer` lock. How can one learn from the documentation which role an endpoint requires? Hint: `description` or `responses={403: …}` in the decorator.

**Official documentation:** [OAuth2 with Password, Bearer with JWT](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/) — password hashing and the token; [OAuth2 scopes](https://fastapi.tiangolo.com/advanced/security/oauth2-scopes/) — different rights in one token; [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) — `Depends` and `Annotated` aliases.
