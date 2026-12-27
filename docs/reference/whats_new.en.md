---
title: "What's New in FastAPI 0.166, Pydantic 2.14, SQLAlchemy 2.1"
description: "What changed in FastAPI 0.163–0.166, Pydantic 2.14 and SQLAlchemy 2.1.10: Python 3.11+, max_body_size, lifespan dependencies, max_concurrency."
---

# What's New in FastAPI 0.166, Pydantic 2.14, SQLAlchemy 2.1

**In short.** The main things of autumn 2026: FastAPI, uvicorn and SQLAlchemy 2.1 require Python 3.11 or newer. FastAPI got a request body limit `max_body_size`, a concurrency limit `max_concurrency` and dependencies that live as long as the application, `Depends(scope="lifespan")`.

What changed in the book's libraries in the autumn of 2026, what News Hub took from it and where it is covered. The changes go from simple
(raising a version bound) to complex (a new model of application resources). As of
2026-12-09; the sources are the official release notes and the documentation of the libraries.

| Library | Was (step 12) | Now | What it gave the book |
|---|---|---|---|
| Python | 3.10+ | **3.11+** | FastAPI, uvicorn and SQLAlchemy 2.1 no longer support 3.10 |
| FastAPI | 0.162 | **0.166** | `max_body_size` in step 8; lifespan dependencies, `max_concurrency`, `form_limits` in the sections |
| Pydantic | 2.13 | **2.14** | the same validation of JSON and Python; `MISSING` is stable |
| SQLAlchemy | 2.1.8 | **2.1.10** | security fixes; more precise asyncpg error classes |
| uvicorn | 0.54 | 0.56 | no code changes |
| google-genai | 2.x | 3.x | `api_version="v1beta"` explicitly; `httpx2` among the network exceptions |

## 1. Python 3.11+ and new lower bounds { #python }

**What happened.** FastAPI from 0.162.6, uvicorn from 0.55 and SQLAlchemy 2.1 require Python ≥ 3.11. While CI was checking 3.10,
older branches (SQLAlchemy 2.0) were installed on it without any notice, and the new features were not available.

**What changed in the steps** (the `requirements.txt` of all steps, the CI of step 12). The notes on the right are in Ukrainian: they say which feature or fix each bound is there for:

```text
pydantic>=2.14
fastapi>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
sqlalchemy[asyncio]>=2.1.10  # 2.1.10: закрито SQL-ін'єкцію через назви колонок і мітки
typing-extensions>=4.16  # Pydantic 2.14 вимагає 4.16
aiogram>=3.32           # крок 9: Telegram-бот; 3.32 — перша з підтримкою Pydantic 2.14
```

Two bounds (`typing-extensions`, `aiogram`) were found by a run on the minimum versions: with `pydantic>=2.14`, lower versions
simply cannot be installed, so the old bound in the file would have been untrue. The CI matrix is now `["3.11", "3.13"]`, the lock uses
`--python-version 3.11`. The result at both ends: [step 12: what to check](../tutorials/12_ci_cd/what_to_check.md#matrix).

## 2. Pydantic 2.14 { #pydantic }

The code: [`examples/versions/pydantic_214_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/versions/pydantic_214_demo.py).

**JSON and Python now treat extra keys the same way** (2.14.2). A model with `extra="forbid"` and an alias generator
(`newsId` in JSON) receives the key `news_id`, that is, the Python name and not the alias:

```text
Pydantic 2.13.5
1) JSON   {"news_id": 1} → [('missing', ('newsId',))]
1) Python {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]

Pydantic 2.14.4
1) JSON   {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]
1) Python {"news_id": 1} → [('missing', ('newsId',)), ('extra_forbidden', ('news_id',))]
```

FastAPI parses the request body from JSON, so now the client also sees the second error in the `422`, the same one as in tests with
`model_validate`. The News Hub code does not depend on this: the request models have no alias generator.

**`MISSING`: "not sent", separate from `null`.** The sentinel has left `pydantic.experimental`; the old import gives
a warning. A field with the value `MISSING` does not get into `model_dump()`. In the output below, `старий імпорт` means "old import":

```text
2) {}                   → model_dump() = {}
2) {"title": null}      → model_dump() = {'title': None}
2) {"title": "Новий"}   → model_dump() = {'title': 'Новий'}
   старий імпорт → PydanticDeprecatedSince214
```

For `PATCH`, News Hub uses `model_dump(exclude_unset=True)` ([Pydantic BaseModel: Field, model_validate and model_dump](../02_typing_and_pydantic/pydantic_models.md)):
it works with any 2.x version. `MISSING` is the alternative when you need "not sent" to be in the model itself.

**`multiple_of` must be positive.** `Field(multiple_of=0)` in 2.14 is a `SchemaError` already when the class is declared. In 2.13.5
the class was declared, and checking a value failed with `PanicException: attempt to calculate the remainder with a divisor of zero`.

Other 2.14 changes from the release notes that needed no changes in the book: `SecretStr` is compared in constant time;
Pydantic no longer changes the `model_config` dictionary set in the class; support for Python 3.9 was removed.

## 3. SQLAlchemy 2.1.10 { #sqlalchemy }

The code: [`examples/versions/sqlalchemy_2110_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/versions/sqlalchemy_2110_demo.py).

**Security (#13830).** SQLAlchemy inserts internal markers such as `__[POSTCOMPILE_name]` into the query text and replaces them
before execution. Before 2.1.10 the replacement happened **inside names too**: quoted labels, columns, tables. If a name
came from a user (for example, a sort field or a column title in a report), it was possible to put your own text into the SQL:

```text
SQLAlchemy 2.1.8
1) SELECT news.title AS "t %(title_1_1)s::VARCHAR, %(title_1_2)s::VARCHAR t" FROM news WHERE news.title IN (%(title_1_1)s::VARCHAR, %(title_1_2)s::VARCHAR)

SQLAlchemy 2.1.10
1) CompileError: Identifier 't __[POSTCOMPILE_title_1] t' contains '__[POSTCOMPILE_', which is reserved for SQLAlchemy placeholder tokens
```

Values passed as parameters (the default way) were not affected. News Hub does not build names from input, but the bound
`>=2.1.10` guarantees that future code will not have this hole either. The fix is also in the 2.0 branch (2.0.59).

**asyncpg: errors by SQLSTATE class (#13636).** Previously most PostgreSQL errors through asyncpg arrived as a
general `DBAPIError`. Now the SQLSTATE class determines the exception, as in psycopg: class 22 is `DataError`, class 40 (deadlock,
serialization failure) is `OperationalError`. PostgreSQL 16:

```text
SQLAlchemy 2.1.8
2) SELECT 'abc'::int  → DBAPIError (SQLSTATE 22P02)
2) SELECT 1/0         → DBAPIError (SQLSTATE 22012)

SQLAlchemy 2.1.10
2) SELECT 'abc'::int  → DataError (SQLSTATE 22P02)
2) SELECT 1/0         → DataError (SQLSTATE 22012)
```

`IntegrityError` (a `UNIQUE` violation → `409` in News Hub) was and remains `IntegrityError`, checked on both versions.
But code that catches `OperationalError` will now also get deadlocks and query timeouts there.

## 4. A request body limit: `max_body_size` (FastAPI 0.164) { #body-limit }

A limit on the size of the whole body, on the application, a router or an endpoint; `413` even before the JSON is parsed. Since 0.165 there is `form_limits` for
forms (`400`). News Hub: 1 MiB for the whole application since **step 8**.

Covered in: [Security tests: an oversized body](../tutorials/08_security/security_tests.md#body-limit) (News Hub),
[Middleware: a request body limit](../06_middleware_cache_jobs/middleware.md#body-limit) (inheritance, forms, a trap with middleware).

## 5. Lifespan dependencies: `Depends(scope="lifespan")` (FastAPI 0.166) { #lifespan-deps }

A dependency that FastAPI calls once at startup, with the code after `yield` run at shutdown. The FastAPI documentation now
recommends it instead of `app.state`; `@app.on_event` is deprecated and points to exactly this:
`DeprecationWarning: on_event is deprecated, use lifespan dependencies instead.`

News Hub stays on `lifespan` + `app.state` (step 1): that keeps working. Covered in
[Dependencies: lifespan dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

## 6. A concurrency limit: `Depends(max_concurrency=N)` (FastAPI 0.163) { #max-concurrency }

No more than N simultaneous calls of a dependency; the rest wait without occupying a thread. The limit belongs to the `Depends` object, not to the
function. Covered in [Dependencies: a concurrency limit](../03_fastapi_core/dependencies_lifecycle.md#max-concurrency).

## 7. HTTP and LLM clients { #clients }

- **`httpx2`.** Starlette 1.x wants the `httpx2` package (a fork of `httpx`) for `TestClient`, and with `httpx` alone it writes
  `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.`
  That is why `httpx2` is in the `requirements.txt` (from step 10, `requirements-dev.txt`) of steps 2–12 and of the examples.
- **google-genai 3.0** changed the default API version from `v1beta` to `v1` and works through `httpx2`. `GeminiClient` in steps 7–12
  sets `api_version="v1beta"` explicitly and catches `httpx2.TransportError` next to `httpx.TransportError`
  ([The Gemini model pool](../tutorials/07_llm_api/gemini_pool.md#network)).
- **anthropic 2.x** (API version 2026-10-21) rejects `temperature`/`top_p`/`top_k` with `400`. News Hub's `AnthropicClient` does not
  pass them, so it needed no changes.

**Official documentation:** [Release Notes](https://fastapi.tiangolo.com/release-notes/): changes by version.
