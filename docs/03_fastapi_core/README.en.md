---
title: "FastAPI Basics: Endpoints, Parameters, Pydantic, Depends"
description: "FastAPI basics in order: what it is, path and query parameters, the request body, responses and errors, automatic docs, Depends and APIRouter, with real output."
---

# FastAPI Basics: Endpoints, Parameters, Pydantic, Depends

**In short.** FastAPI reads the signature of your function and does the rest itself: takes parameters from the request, checks them by their types, turns the response into JSON and builds the `/docs` documentation. This part takes each of these actions one chapter at a time.

How FastAPI turns an ordinary function with type annotations into an HTTP endpoint: where each parameter comes from, who checks it and when, how an endpoint gets its resources, and where the documentation comes from.

## What hurts without a framework { #pains }

Imagine that Dmytro writes the notes API in plain Python, without a framework, as in [Part I](../01_http_and_rest/README.md). Taras already reads notes from it in his app. It works. But by the third endpoint three pains show up:

1. **Ten lines before the first line of real work.** Every endpoint starts the same way: take `limit` from the query string, turn it into an `int`, check the bounds, return `400` with a message on an error. The same for `note_id`, the same for the body. You copied it into five places, forgot the check in one, and `limit=-1` reached the database.
2. **The documentation lies.** You added a `done` parameter and forgot to update the README and the Postman collection. Taras will learn about `done` from the code or not at all.
3. **Every function fetches its resources by itself.** Every endpoint takes the database connection, the current user and the settings from a global variable. You cannot swap them in a test, and sooner or later someone forgets to close the connection.

This part removes them one by one. The first pain is chapters 2–4: types in the function signature instead of parsing by hand. The second is chapter 5: the API description is built from that very signature, so it cannot drift away from the code. The third is chapters 6–7: `Depends`. When the file grows to 800 lines, a fourth pain appears, and chapter 8 removes it.

## The mental model { #mental-model }

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

The diagram behind the link is drawn on the news aggregator, the bigger project of the book. For notes the path of a request is the same: replace "news item" with "note" in your head.

FastAPI reads the **function signature** and builds everything else from it. You write one thing (types, constraints, models) and get three at once: checking of the input data, turning the response into JSON, and a description of the API.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    SIG["function signature<br>types, Query, models, Depends"]
    SIG --> V["request check<br>422 with the error location"]
    SIG --> R["response<br>model → JSON"]
    SIG --> D["API description<br>/openapi.json, /docs"]
    SIG --> DI["dependencies<br>resources for the endpoint"]

    class SIG warning
    class V,R,DI step
    class D success
```

## How to read the chapters { #how-to-read }

The chapters go **from simple to complex**, in the same order as the official FastAPI tutorial. Each next one builds on the previous one:

1. **[What Is FastAPI Used For? Explained in Simple Words](what_is_fastapi.md)** — *what is it at all?* Starlette + Pydantic + uvicorn, `fastapi dev`, the path of a request from the network to the function.
2. **[FastAPI Path vs Query Parameters, with Examples](path_and_query.md)** — *how to read an address?* `/notes/{note_id}`, `?limit=5`, `Path`, `Query`, `Literal`, the order of routes, a model for filters.
3. **[FastAPI Request Body: Pydantic BaseModel and 422 Errors](request_body.md)** — *how to accept a document?* From `json.loads` by hand to a Pydantic model: all errors at once, nested models, `PATCH`.
4. **[Responses and Errors](responses_and_errors.md)** — *what to send back?* A response model as a filter, `201` and `204`, `HTTPException`, your own exception handler.
5. **[OpenAPI](openapi.md)** — *how does all this become documentation?* `/docs`, `/openapi.json`, `summary`, `tags`, `responses`.
6. **[FastAPI Depends: Dependency Injection with Examples](dependencies.md)** — *how does an endpoint get resources?* Shared parameters, classes, the dependency tree, `yield`, overrides in tests.
7. **[FastAPI Lifespan and Depends with yield: When Cleanup Runs](dependencies_lifecycle.md)** — *when exactly does a dependency live?* `scope`, `lifespan`, lifespan dependencies, `max_concurrency`.
8. **[FastAPI Project Structure: APIRouter in a Bigger App](routers.md)** — *how to split an application into files?* Routers, prefixes, tags, an access check on a whole router.

Chapters 1–6 are the basics you cannot do without in the [tutorial](../tutorials/README.md). You will need 7 and 8 as soon as the application goes into real use or grows.

All the examples in this part use the same notes API that Dmytro builds in the route ["Zero to Hero: Notes"](../notes_tutorial/index.md): a `Note` with the fields `id`, `title`, `done`, and the addresses `/notes` and `/notes/{note_id}`. The route shows *how* to put the application together step by step; this part shows *why* each detail works the way it does. News appears only at the end of chapters, in the subsection "Further on, in the news": the same idea on a bigger project. If you have not reached the news yet, you can skip it.

The first chapters follow the pattern "**plain Python first** → **the problem** → **how FastAPI solves it**": the same task without a framework, then what hurts in it, then what exactly the framework took over. Every chapter has "Think" questions: first answer yourself, even with a guess, and only then open the hint.

## Chapters { #chapters }

| Chapter | What's there | In the notes route | Further on, in the news |
|---|---|---|---|
| [What Is FastAPI Used For? Explained in Simple Words](what_is_fastapi.md) | Starlette + Pydantic + uvicorn; the path of a request from the socket to the function | [1. The First API: Running It](../notes_tutorial/01_first_api.md) | [step 1](../tutorials/01_fastapi_basics/index.md) |
| [FastAPI Path vs Query Parameters, with Examples](path_and_query.md) | `Path`, `Query`, `Annotated`, `Literal`, lists, the order of routes, a parameter model | [2. GET: One Item, 404 and Search](../notes_tutorial/02_reading.md) | `GET /api/news`, `GET /api/news/search` |
| [FastAPI Request Body: Pydantic BaseModel and 422 Errors](request_body.md) | a Pydantic model in the body, `422` with `loc`, nested models, `PATCH` with `exclude_unset` | [3. POST: Creating an Item](../notes_tutorial/03_writing.md), [4. CRUD: PATCH and DELETE](../notes_tutorial/04_crud.md) | `POST /api/scrape`, `PATCH /api/news/{news_id}` |
| [Responses and Errors](responses_and_errors.md) | `response_model`, `201`/`204`, `HTTPException`, `exception_handler` | [3. POST: Creating an Item](../notes_tutorial/03_writing.md#response-model), [4. CRUD: PATCH and DELETE](../notes_tutorial/04_crud.md) | `NewsOut`, `409` for a duplicate, the `LLMError` handler |
| [FastAPI Docs: Swagger UI at /docs and OpenAPI Explained](openapi.md) | where `/openapi.json` comes from; `summary`, `description`, `tags`, `responses`; `/docs` and `/redoc` | [5. Validation: Field and Query](../notes_tutorial/05_rules_docs.md) | the aggregator's `/docs` |
| [FastAPI Depends: Dependency Injection with Examples](dependencies.md) | shared parameters, integration with OpenAPI, classes, the tree and the per-request cache, `dependencies=[...]`, `yield`, `dependency_overrides` | [6. Depends: Shared Checks](../notes_tutorial/06_dependencies.md) | `StoreDep`, `RowDep`, `AdminDep`, tests |
| [FastAPI Lifespan and Depends with yield: When Cleanup Runs](dependencies_lifecycle.md) | `scope="function"`, `lifespan`, `Depends(scope="lifespan")`, `max_concurrency` | [7. A Project of Several Files](../notes_tutorial/07_project.md), [10. SQLAlchemy ORM: Models and Session](../notes_tutorial/10_orm.md) | `SessionDep` with `COMMIT` before the response |
| [FastAPI Project Structure: APIRouter in a Bigger App](routers.md) | routers, `prefix`, `tags`, router dependencies, `include_router` | [7. A Project of Several Files](../notes_tutorial/07_project.md) | [Lab 8](../labs/lab_08_api_routers.md) |
| [FastAPI vs Django vs Flask: Which Should You Use?](fastapi_flask_django.md) | the same API on three frameworks; ASGI and WSGI; how to choose; code in `examples/frameworks_compared` | — | — |
| [FastAPI vs Django REST Framework: One API Built Twice](fastapi_vs_drf.md) | the same notes API on both; what corresponds to what; how to choose; code in `examples/fastapi_vs_drf` | [23. Django or FastAPI](../notes_tutorial/django_or_fastapi.md) | — |

The versions the examples were checked on: FastAPI 0.166–0.168, Pydantic 2.14, uvicorn 0.56–0.57 (chapters 1–6 and 8: FastAPI 0.168.4, 2026-12-24). The lower bound in the `requirements.txt` of step 2 is `fastapi>=0.166` (Python 3.11+); for what is new in FastAPI 0.163–0.166, see the [reference](../reference/whats_new.md).

## What FastAPI will not solve { #limits }

FastAPI takes away the routine at the HTTP boundary. But you do the rest of the work yourself:

- **FastAPI has no database, migrations, admin or login.** Django gives you these right away, while here you choose and connect them yourself: [Part V](../05_databases/README.md), [Part VIII](../08_security/README.md).
- **It checks the shape of a request, not the rules between records.** FastAPI will check that a note title is no longer than 100 characters. Whether a note with that title is already in the database is known only to the database and your code (`409`).
- **`async def` does not make code non-blocking.** A `requests.get` call inside `async def` stops the whole server: [Part IV](../04_async/README.md).
- **OpenAPI describes only what you wrote.** If an endpoint returns `404` and you did not specify `responses={404: ...}`, the documentation will not have that `404`.
- **FastAPI cannot check data that did not come over HTTP:** a database row, another service's response, an LLM's output. For those you need Pydantic directly: [Part III](../02_typing_and_pydantic/README.md).

## In practice — Zero to Hero { #practice }

- The notes route, [chapters 1–7](../notes_tutorial/01_first_api.md): from the first endpoint to a project of files with `APIRouter`; the conclusions are in [chapter 23](../notes_tutorial/django_or_fastapi.md).

Later, when the notes are behind you, the same ideas in the news aggregator:

- [Step 1. The First API with FastAPI](../tutorials/01_fastapi_basics/index.md) — `steps/01_fastapi_basics`
- [Step 3. The Database: SQLAlchemy and Alembic](../tutorials/03_sqlalchemy_alembic/index.md) — the `get_store` dependency gives way to a database session
- [Step 8. Security: JWT, SSRF, Webhooks](../tutorials/08_security/index.md) — the `AdminDep` dependency checks the JWT

Next: [What Is FastAPI Used For? Explained in Simple Words](what_is_fastapi.md) — how an ordinary function becomes an endpoint; all the following chapters stand on this.

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics; [Reference](https://fastapi.tiangolo.com/reference/) — all the classes and parameters.
