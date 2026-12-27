---
title: "FastAPI Refactoring: Move to APIRouter with a Snapshot"
description: "How to split a 2289-line api.py into routers and prove the API did not change: an OpenAPI snapshot, include_router, import cycles, dependency_overrides."
---

# FastAPI Refactoring: Move to APIRouter with a Snapshot { #lab-08 }

**In short.** Before refactoring save an OpenAPI snapshot and write a test that compares the current schema with it. Then move the endpoints into separate modules with `APIRouter`, one tag at a time, and put shared dependencies into `deps.py`. Check the tests too: those that walk through the routes must see as many of them as before.

| | |
|---|---|
| Starting point | [step 12](../tutorials/12_ci_cd/index.md) — `steps/12_ci_cd` |
| What it trains | refactoring without a change in behavior, `APIRouter` and `include_router`, a characterization test (an OpenAPI snapshot), import cycles and matching module names, `dependency_overrides` after moving code, paths from `__file__` |
| Difficulty | ★★★ |
| Estimated time | 4–6 hours |

## Story { #story }

Two people work on News Hub in parallel. Taras is adding an endpoint for the Mini App, Dmytro is fixing the description
of the bot's subscriptions. Both changes are small, both are in `news_hub/api.py`, and both PRs get a conflict in the same file.
To find the right endpoint, Taras scrolls through two thousand lines every time: lifespan, middleware, models, dependencies,
descriptions for `/docs`, the endpoints of all tags mixed together.

"Let's split it into routers," Dmytro suggests. "And how will we know that we broke nothing?" Taras asks. "For
the API clients, for the bot, for the Mini App?"

In this lab you will answer both questions. First you will record the current behavior in a test, then move the code. And you
will learn how a refactoring can quietly switch off security tests, and how to prevent it.

## Goal { #goal }

**Problem.** In step 12 [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py)
takes 2289 lines. It holds the lifespan with the bot and the schedule, middleware, the `/docs` switch, 15 dependency aliases
(`RepoDep`, `RedisDep`…), 39 model classes and 49 endpoints of eleven tags, plus the WebSocket `/ws/news`. To find
one endpoint you have to scroll the whole file, and two changes in different tags give a conflict in the same file.

**Change.** Split the endpoints into `news_hub/routers/<tag>.py`: one module per OpenAPI tag, each with
`router = APIRouter()`. Move shared dependencies and helper functions into `deps.py`, shared models into `schemas.py`.
Only the assembly of the app stays in `api.py`.

**Result.** Nothing has changed for an API client. Paths, methods, parameters, responses and `operationId` match a
snapshot taken **before** the refactoring. The step 12 tests are green, `mypy --strict` is clean.

**Rule.** A refactoring does not change behavior, and tests prove it, not a feeling. That is why you first write a test that
records the current behavior (an OpenAPI snapshot), and only then move the code. It is also worth checking that the tests that
walk over endpoints see as many of them after the move as before it.

## Where we start { #start }

```bash
cp -r steps/12_ci_cd lab_08 && cd lab_08
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
```

```text
609 passed, 8 deselected in 42.24s
```

**The first step, before any code change:** take an OpenAPI snapshot.

```bash
python -c "import json; from news_hub.api import app; s = app.openapi(); print(json.dumps({'paths': s['paths'], \
'schemas': sorted(s['components']['schemas'])}, ensure_ascii=False, indent=1, sort_keys=True))" > tests/openapi_snapshot.json
```

The snapshot has 38 paths with 47 operations and the names of 57 schemas. The contents of the schemas do not go into the snapshot: they depend slightly on the versions
of FastAPI and Pydantic, and a full snapshot could fail on the minimum versions (the `min-versions` job) without any change in the code.
But `paths` and the list of schema names are the same: a snapshot taken on FastAPI 0.168.1 also passes on Python 3.11 with FastAPI 0.166.0
(`625 passed, 8 deselected, 1 warning`).

## Requirements { #requirements }

1. **Routers.** A package `news_hub/routers/` with the modules `system`, `news`, `scrape`, `analyze`, `admin`, `webhooks`,
   `telegram`, `assist`, `bot`, `events`, `webapp` — one for each tag from `openapi_tags`. Each has
   `router = APIRouter()` with the endpoints of **its own** tag only. `GET /` (a redirect to the Mini App, without a tag and outside
   the schema) lives in `webapp`, the WebSocket `/ws/news` in `news`.
2. **Shared.** `news_hub/deps.py` — dependencies and helper functions needed by several routers (`SessionDep`,
   `get_repo` and `RepoDep`, `get_scrapers`, `get_session_factory`, `collect`, `error_doc`, …).
   `news_hub/schemas.py` — models used by several routers. What only one router uses
   (its models, descriptions for `/docs`, dependencies) may live in it. Routers do **not** import `api.py`.
3. **`api.py`:** the docstring, the lifespan and the bot registration, `docs_enabled()` and `app = FastAPI(...)`, the middleware **in the
   same order**, the `LLMError` handler, `include_router` for every router. Not a single `@app.get/post/...`, fewer than 350
   lines.
4. **The tests do not change** (except the two places below). They import thirteen names from `news_hub.api`: `app`,
   `docs_enabled`, `get_repo`, `get_scrapers`, `get_session_factory`, `get_llm_client`, `get_fetch_policy`,
   `fanout_for`, `NewsFanout`, `MAX_BODY_SIZE`, `NUMBERS_FAILED`, `NOT_READY`, `ONE_SOURCE`. `get_repo` is easy
   to miss: only `tests/integration/test_redis.py` imports it (the test of the 500 response replaces it through
   `dependency_overrides`), and without a re-export this file fails already during test collection with `ImportError`. These imports
   must keep working: `api.py` re-exports them through `__all__`.
   `monkeypatch.setattr("news_hub.api.TELEGRAM_RETRY_DELAYS", …)` must also work, so `register_bot` stays
   in `api.py`.
5. The paths `/api/news/search`, `/count`, `/stats` are registered **before** `/api/news/{news_id}`.
6. The OpenAPI snapshot matches. `pytest -q` and `mypy --strict news_hub` are green.

## Acceptance criteria { #acceptance }

```python title="tests/integration/test_routers.py"
"""Lab 8: api.py is split into APIRouter — and nothing has changed for the client.

tests/openapi_snapshot.json is taken BEFORE the refactoring (paths and schema names: the FastAPI or Pydantic version
does not change them, but it does change the contents of schemas a little, and the min-versions job would compare the wrong thing):
    python -c "import json; from news_hub.api import app; s = app.openapi(); print(json.dumps({'paths': s['paths'], \
    'schemas': sorted(s['components']['schemas'])}, ensure_ascii=False, indent=1, sort_keys=True))" > tests/openapi_snapshot.json
"""
import ast
import importlib
import json
from pathlib import Path

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute

from news_hub.api import app

from .test_admin_api import api_routes, endpoints

PACKAGE = Path(__file__).resolve().parents[2] / "news_hub"
SNAPSHOT = Path(__file__).resolve().parents[1] / "openapi_snapshot.json"
TAGS = ["system", "news", "scrape", "analyze", "admin", "webhooks", "telegram", "assist", "bot", "events", "webapp"]


def test_openapi_is_the_same_as_before() -> None:
    before = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    schema = app.openapi()
    assert schema["paths"] == before["paths"]                       # paths, methods, parameters, responses, operationId
    assert sorted(schema["components"]["schemas"]) == before["schemas"]


def test_every_tag_of_the_app_has_a_router() -> None:
    """A new tag in openapi_tags without its own module in routers/ is also an error."""
    assert sorted(tag["name"] for tag in app.openapi_tags or []) == sorted(TAGS)


@pytest.mark.parametrize("tag", TAGS)
def test_each_tag_lives_in_its_own_router(tag: str) -> None:
    router = getattr(importlib.import_module(f"news_hub.routers.{tag}"), "router", None)
    assert isinstance(router, APIRouter), f"news_hub/routers/{tag}.py: немає router = APIRouter(...)"
    routes = [route for route in router.routes if isinstance(route, APIRoute)]
    assert routes, f"router у {tag}.py порожній"
    assert {tag} == {t for route in routes for t in route.tags}, f"у {tag}.py — ендпоінти з чужим тегом"


def test_api_py_only_assembles_the_app() -> None:
    tree = ast.parse((PACKAGE / "api.py").read_text(encoding="utf-8"))
    routes = [node.name for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              for deco in node.decorator_list
              if isinstance(deco, ast.Call) and isinstance(deco.func, ast.Attribute)
              and deco.func.attr in {"get", "post", "put", "patch", "delete"}]
    assert routes == [], f"ендпоінти досі в api.py: {routes}"
    assert len((PACKAGE / "api.py").read_text(encoding="utf-8").splitlines()) < 350


def test_static_news_paths_come_before_news_id() -> None:
    paths = [route.path for route in api_routes(app.routes)]
    first_param = paths.index("/api/news/{news_id}")
    for path in ("/api/news/search", "/api/news/count", "/api/news/stats"):
        assert paths.index(path) < first_param, f"{path} після /api/news/{{news_id}}: потрапить у news_id"


def test_security_test_still_sees_every_endpoint() -> None:
    """An empty endpoint list would make the access tests (test_admin_api.py) green and useless."""
    operations = {(method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item}
    in_schema = {(method, path) for method, path, route in endpoints() if route.include_in_schema}   # GET / is not
    assert in_schema == operations
```

The limit "fewer than 350 lines" is not about beauty. Of the 2289 lines, about three hundred honestly stay in `api.py`: the module
docstring (52 lines), the API description for `/docs` (`API_DESCRIPTION`, 47 lines), the lifespan with the bot and the collection schedule,
`app = FastAPI(...)` with `openapi_tags`, middleware, the `LLMError` handler and imports. If the file is longer, something
is left in it that should not be there.

The test takes `api_routes` and `endpoints` from `tests/integration/test_admin_api.py`. The walk over routes there has to be changed
**together** with the test: why is explained in the section ["The trap: an access test that stopped checking anything"](#trap). This is the first of the two
allowed changes to the existing tests; the second is the new file `tests/openapi_snapshot.json`.

```diff title="tests/integration/test_admin_api.py"
+from collections.abc import Iterator, Sequence
 from datetime import datetime, timedelta, timezone
 ...
 from fastapi.testclient import TestClient
+from starlette.routing import BaseRoute
 ...
+def api_routes(routes: Sequence[BaseRoute]) -> Iterator[APIRoute]:
+    """All APIRoutes of the app, including those of the included routers (news_hub has no prefixes).
+
+    Older FastAPI versions copy the router's routes into app.routes; newer ones (0.16x) put there a wrapper with
+    original_router — without walking the nested routers this test would not see a single endpoint.
+    """
+    for route in routes:
+        if isinstance(route, APIRoute):
+            yield route
+        elif (router := getattr(route, "original_router", None)) is not None:
+            yield from api_routes(router.routes)
+
+
 def endpoints() -> list[tuple[str, str, APIRoute]]:
-    return [(method, route.path, route) for route in app.routes if isinstance(route, APIRoute)
-            for method in sorted(route.methods)]
+    return [(method, route.path, route) for route in api_routes(app.routes) for method in sorted(route.methods)]
```

**Before the refactoring** (the snapshot is taken, the route walk is updated, `api.py` is not touched yet):

```text
$ pytest -q
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[system]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[news]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[scrape]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[analyze]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[admin]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[webhooks]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[telegram]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[assist]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[bot]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[events]
FAILED tests/integration/test_routers.py::test_each_tag_lives_in_its_own_router[webapp]
FAILED tests/integration/test_routers.py::test_api_py_only_assembles_the_app
12 failed, 613 passed, 8 deselected
```

Eleven tests fail with `ModuleNotFoundError: No module named 'news_hub.routers'`, the twelfth with
`AssertionError: ендпоінти досі в api.py: ['health', 'ready', 'list_news', 'search_news', 'news_count', …]` (48 names; the message means "endpoints are still in api.py"). The snapshot,
the list of tags, the order of paths and the completeness of `endpoints()` are green already, and that is how it should be: they record the behavior that
the refactoring must not change.

**After the refactoring:**

```text
$ pytest -q
625 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 57 source files
```

The same tests with the minimum versions of the dependencies, as in the `min-versions` job (Python 3.11.17, FastAPI 0.166.0):

```text
625 passed, 8 deselected, 1 warning
```

**The lab is done when:**

- [ ] `tests/integration/test_routers.py` and the OpenAPI snapshot are in the project, and all 625 tests are green;
- [ ] in the existing tests only the route walk in `test_admin_api.py` is changed, and there it is `49 passed` again, without `skipped`;
- [ ] `mypy --strict news_hub` is clean, `python -c "import news_hub.api"` does not fail with an import cycle;
- [ ] `git diff tests/openapi_snapshot.json` is empty after the refactoring.

### The trap: an access test that stopped checking anything { #trap }

Do the refactoring, but do **not** change `endpoints()` in `test_admin_api.py`:

```text
$ pytest -q tests/integration/test_admin_api.py -rs
E       AssertionError: assert set() == {('GET', '/')...nt_id}'), ...}
SKIPPED [1] tests/integration/test_admin_api.py:59: got empty parameter set for (method, path)
1 failed, 21 passed, 1 skipped in 1.01s
```

Before the refactoring this file had `49 passed`. Now 27 checks "an anonymous user gets `401` on every protected
endpoint" did not fail, they **disappeared**: `parametrize` got an empty list and turned into one `SKIPPED`. The reason is
in FastAPI 0.16x. `include_router` no longer copies the router's routes into `app.routes`, it adds a wrapper
(`_IncludedRouter` with the field `original_router`). `isinstance(route, APIRoute)` over `app.routes` now finds not
a single endpoint. Both FastAPI 0.168.1 and 0.166.0 from the `min-versions` job behave this way.

Here the neighboring test `test_every_other_endpoint_requires_admin` helped: it compares the set with `PUBLIC`, so it failed.
Without it you would have seen a green run with one `skipped`, a sign that is easy to miss.
`test_security_test_still_sees_every_endpoint` closes this hole explicitly. It checks `endpoints()` against OpenAPI, and an empty
list will no longer pass unnoticed.

## Think before you write code { #think }

??? question "Think: why take an OpenAPI snapshot before the refactoring if there are 609 tests?"
    Tests check what somebody once decided to check: statuses, response bodies, access. But none of them
    checks that `/docs` has the same `operationId`, the same parameter descriptions and the same response codes. It is exactly from these that
    clients generate code. A snapshot taken **before** the changes records everything the client sees, without a single line of manual
    checks. If you take it afterwards, it records what is already broken.

??? question "Think: the router `events.py` is imported in api.py as `from .routers import events`. What can go wrong?"
    The `news_hub` package already has modules `events.py` and `assist.py`, and the step 12 `api.py` imports them (`from . import
    analytics, events`, `from . import assist, live`). While part of the code has not moved yet, both imports live in
    one file, and a router with the same name quietly replaces the domain module. `mypy --strict` on such an intermediate
    state:

    ```text
    news_hub/api.py:80: error: Name "assist" already defined (by an import)  [no-redef]
    news_hub/api.py:80: error: Name "events" already defined (by an import)  [no-redef]
    Found 2 errors in 1 file (checked 57 source files)
    ```

    The simple way out is for `api.py` not to import the router modules by name at all: `routers/__init__.py` collects a ready
    `ROUTERS` tuple, and `api.py` does `from .routers import ROUTERS`.

??? question "Think: the Mini App page is found as `FilePath(__file__).parent / "webapp" / "index.html"`. What happens when this line moves into `routers/webapp.py`?"
    `__file__` is now `news_hub/routers/webapp.py`, and `parent` is the `routers` folder. A run with the line moved as it is:

    ```text
    E       FileNotFoundError: [Errno 2] No such file or directory: '…/news_hub/routers/webapp/index.html'
    FAILED tests/integration/test_bot_api.py::test_webapp_page_and_auth - FileNot...
    ```

    The import passed, `mypy` was silent, only the test that really opens the page failed. Paths from `__file__` have to be
    checked separately when you move code: `FilePath(__file__).parent.parent / "webapp" / "index.html"`.

??? question "Think: a test replaces `get_scrapers` through `app.dependency_overrides`. Does the replacement work if the function moved to `deps.py`?"
    It works if it is **the same object**. The key in `dependency_overrides` is the function itself, not its name. The test does
    `from news_hub.api import get_scrapers`, the router does `from ..deps import get_scrapers`. When `api.py` re-exports
    the function from `deps.py`, it is one function, and the replacement works. But if you copy the function instead of moving it, you get two
    different objects: the test replaces the copy in `api.py`, and the router keeps calling the real `get_scrapers` from `deps.py`.

## Hints { #hints }

??? tip "Where to start so as not to get an import cycle"
    Routers need dependencies (`RepoDep`, `AdminDep`), and `api.py` needs routers. If the dependencies stay in
    `api.py`, then `api → routers.news → api`, and the import fails with `ImportError: cannot import name … (most likely due to a
    circular import)`. That is why `schemas.py` (imports nothing from the API) and `deps.py` (domain modules and
    `schemas`, but neither `api.py` nor routers) move first. Then the routers, one by one. Run `pytest -q` after each.

??? tip "What goes where: the one-owner rule"
    For every name in `api.py` ask: who uses it? Only the endpoints of one tag — the name moves into their
    router (this way `TokenRequest` and `ADMIN_TOKEN_DOC` end up in `routers/admin.py`). Several routers — into `deps.py` or
    `schemas.py` (this is why `collect` is needed by both `scrape` and `webhooks`). Only the lifespan and the app assembly — it stays in
    `api.py`.

??? tip "`__all__` and `mypy --strict`"
    `__all__` in `api.py` records what exactly is imported from it from outside. Without it `mypy --strict`, on tests that do
    `from news_hub.api import get_scrapers`, complains: `Module "news_hub.api" does not explicitly export attribute
    "get_scrapers"`.

??? tip "Tags: in the decorator or in `APIRouter(tags=[...])`?"
    It is simplest to keep `tags=["news"]` in every decorator, as it was: then the OpenAPI snapshot matches byte for byte. If
    you also set `APIRouter(tags=["news"])`, FastAPI adds the tag a second time, `"tags": ["news", "news"]`, and the snapshot
    will show it.

??? tip "Middleware does not move into routers"
    Middleware belongs to the app, not to a router: `APIRouter` has none. The registration lines stay in `api.py` unchanged and
    in the same order. `SecurityHeadersMiddleware` is a pure ASGI class (`app.add_middleware`), not one more
    `@app.middleware("http")`. The order and the headers are checked by `test_security_headers_on_every_answer` and
    `test_docs_enabled` in `test_admin_api.py`.

??? tip "What stays in `api.py`"
    The lifespan, `start_bot`, `register_bot` together with `TELEGRAM_RETRY_DELAYS` (a test replaces it exactly in
    `news_hub.api`), `scheduled_tasks`, `docs_enabled()` (a test imports it from `news_hub.api`) and `app = FastAPI(...)` with
    `openapi_tags` and `docs_url`/`redoc_url`/`openapi_url`, three `app.middleware("http")` and
    `app.add_middleware(SecurityHeadersMiddleware)` in the same order, `@app.exception_handler(LLMError)` and the
    `include_router` loop. `uvicorn news_hub.api:app` in the `Dockerfile` and Compose does not change.

## Approach to the solution { #solution }

??? success "Approach to the solution"

    The structure after the refactoring (lines per file, the reference run):

    ```text
    news_hub/api.py                 312   застосунок: lifespan, бот, розклад, docs_enabled, middleware, LLMError, include_router
    news_hub/deps.py                334   спільні Depends і аліаси, error_doc і відповіді для /docs, collect, NewsFanout
    news_hub/schemas.py             119   спільні моделі: NewsOut, ScrapeRequest, Stats, …
    news_hub/routers/__init__.py     11   ROUTERS — у порядку тегів
    news_hub/routers/system.py       61   /health, /health/ready
    news_hub/routers/news.py        360   /api/news… (список, пошук, count, stats, CRUD), /api/search, /ws/news
    news_hub/routers/scrape.py      144   /api/scrape, /api/scrape/jobs…
    news_hub/routers/analyze.py     163   /api/news/{news_id}/analyze, /api/analyze/jobs…
    news_hub/routers/admin.py       248   /api/admin/token (LoginGuard, bcrypt у пулі потоків), /api/sources…
    news_hub/routers/webhooks.py     86   /api/webhooks/scrape
    news_hub/routers/telegram.py     54   /api/telegram/webhook
    news_hub/routers/assist.py      224   /api/features, /api/digest, /api/ask, «поясни простіше», аналіз події
    news_hub/routers/bot.py         192   /api/subscriptions…, /api/chats/{chat_id}/settings
    news_hub/routers/events.py      180   /api/events…, /api/news/{news_id}/event, /api/analytics
    news_hub/routers/webapp.py       74   /app, /, /api/webapp/auth
    ```

    The notes in the listing say what each file holds: `api.py` is the app itself (lifespan, bot, schedule, `docs_enabled`, middleware, `LLMError`, `include_router`); `deps.py` the shared `Depends` and aliases, `error_doc` and the responses for `/docs`, `collect`, `NewsFanout`; `schemas.py` the shared models; `routers/__init__.py` the `ROUTERS` in tag order; each router file is listed with its paths.

    A router is the same code that was in `api.py`, only `@app.` is replaced with `@router.`. The models and descriptions needed only
    by this tag moved together with the endpoints:

    ```python title="news_hub/routers/scrape.py (beginning)"
    """Endpoints with the "scrape" tag."""
    import logging
    from typing import Annotated

    from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, status
    from pydantic import BaseModel, Field

    from ..deps import (ADMIN_ONLY, BODY_TOO_LARGE, NotifierDep, RedisDep, RepoDep, ScrapersDep, SessionFactoryDep,
                        collect, error_doc)
    from ..jobs import JobStatus, JobStore, run_scrape_job
    from ..models import validate_news
    from ..schemas import ScrapeRequest
    from ..scraper import PageResult
    from ..security import AdminDep

    logger = logging.getLogger("news_hub")
    router = APIRouter()


    class ScrapeReport(BaseModel):
        source: str = Field(description="live — сайт; snapshot — знімок")
        ...


    @router.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", ...)
    async def scrape(...) -> ScrapeReport:
        ...
    ```

    `routers/__init__.py` is one list for the whole app. This way `api.py` does not import the router modules by name, and
    `routers/events.py` does not clash with `news_hub/events.py`:

    ```python title="news_hub/routers/__init__.py"
    """API routers: one module per OpenAPI tag. ROUTERS is in the order of the tags in /docs."""
    from fastapi import APIRouter

    from . import admin, analyze, assist, bot, events, news, scrape, system, telegram, webapp, webhooks

    ROUTERS: tuple[APIRouter, ...] = tuple(module.router for module in (
        system, news, scrape, analyze, admin, webhooks, telegram, assist, bot, events, webapp))
    ```

    `api.py`: the imports for the re-export and the end of the file:

    ```python title="news_hub/api.py (fragments)"
    from .deps import MAX_BODY_SIZE, ONE_SOURCE, NewsFanout, fanout_for, get_repo, get_scrapers, get_session_factory
    from .routers import ROUTERS
    from .routers.admin import get_fetch_policy
    from .routers.analyze import get_llm_client
    from .routers.assist import NUMBERS_FAILED
    from .routers.events import NOT_READY

    # The tests import these names from news_hub.api (dependency_overrides, constants) — a re-export.
    __all__ = ["MAX_BODY_SIZE", "NOT_READY", "NUMBERS_FAILED", "NewsFanout", "ONE_SOURCE", "TELEGRAM_RETRY_DELAYS",
               "app", "docs_enabled", "fanout_for", "get_fetch_policy", "get_llm_client", "get_repo",
               "get_scrapers", "get_session_factory"]
    ...

    # Middleware: the last registered one is the outermost. A request goes request_context → SecurityHeaders → rate_limit
    # → invalidate_cache → endpoint, the response goes in reverse order (so a 429 also gets the security headers).
    app.middleware("http")(invalidate_cache)
    app.middleware("http")(rate_limit)
    app.add_middleware(SecurityHeadersMiddleware)
    app.middleware("http")(request_context)
    ...

    # Routers in the order of the tags. The order of paths INSIDE a router matters too (news: /search before /{news_id}).
    for router in ROUTERS:
        app.include_router(router)
    ```

    In the reference solution `get_fetch_policy` and `get_llm_client` live in the routers, because only one tag uses them. The tests
    still import them from `news_hub.api`: the re-export gives the same object.

    Inside `routers/news.py` the order is the same as it was in `api.py`: the list, `/search`, `/count`, `/stats`,
    `DELETE /api/news`, `POST /api/news`, then `/{news_id}`. Between routers the order is not critical: no other tag has static
    `/api/news/<word>` paths, and `/api/news/{news_id}/analyze` or `/event` have one segment
    more than `/api/news/{news_id}`.

## Check it yourself { #self-check }

- [ ] The OpenAPI snapshot was taken **before** the first change in `api.py`, and `git diff tests/openapi_snapshot.json` is empty
      after the refactoring.
- [ ] `pytest -q` → `625 passed`, `test_admin_api.py` again has `49 passed` and no `skipped`.
- [ ] You swapped `/api/news/search` and `/api/news/{news_id}` in `routers/news.py` and saw what fails: the order
      test or the existing search tests. Then you put it back.
- [ ] You can explain why a characterization test (the snapshot) is written **before** the refactoring and why it holds only `paths` and
      schema names.
- [ ] You can explain why `get_scrapers` has to be **the same** object in `deps.py` and in `news_hub.api`.
- [ ] You found every `__file__` in your solution and checked from which folder the paths are now counted.
- [ ] You opened `/docs`: the tags and endpoints are the same, with the tags in the same order.

**Official documentation:** [Bigger Applications](https://fastapi.tiangolo.com/tutorial/bigger-applications/) — `APIRouter` and several files.
