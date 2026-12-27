---
title: "FastAPI Project Structure: APIRouter in a Bigger App"
description: "How to split a bigger FastAPI app into files: APIRouter with prefix and tags, one access check for a whole router, include_router and a sample layout."
---

# FastAPI Project Structure: APIRouter in a Bigger App

**In short.** When there are many endpoints, make a separate module for each topic: notes, users, admin. In each one create an `APIRouter` with its own `prefix` and `tags`, and connect them in `main.py` with `app.include_router()`. Put the access check for the whole topic on the router too, once.

> **What you will take away from this chapter.** While there are five endpoints, they live in one file. When there are thirty, the file turns into a feed you scroll for a minute to find what you need. You will split the application into modules by topic: notes, users, admin. Each module is its own `APIRouter` with its prefix, tag and access check, and `main.py` only puts them together. Code: [`examples/fastapi_core/bigger_app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_core/bigger_app), versions: FastAPI 0.168.4.

## Story: a file of a thousand lines { #story }

The notes API is growing. `main.py` already holds notes, users, login, admin, statistics. Dmytro edits "notes" in one git branch and "admin" in another, and at merge time gets a conflict with himself: both changes are in the same file. On top of that, in each of the ten admin endpoints he must not forget to write `dependencies=[Depends(require_admin)]`.

??? question "Think: how would you split such a file in an ordinary Python project?"
    By topic: a module per topic, and the main file only imports and assembles. It is the same in FastAPI. The only problem is that the `@app.get` decorator is tied to the `app` object from `main.py`, and importing `app` into every module and back is a road to circular imports. You need a "small `app`" for each module, which is then attached to the big one. That is `APIRouter`.

## Idea: a mini application for one topic { #idea }

`APIRouter` has the same decorators as `FastAPI`: `@router.get`, `@router.post`… It collects routes but is not a server itself. Then the main application attaches it: `app.include_router(router)`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    M["app/main.py<br>FastAPI()"]
    B["routers/notes.py<br>prefix=/notes"] --> M
    U["routers/users.py<br>prefix=/users"] --> M
    A["routers/admin.py<br>prefix=/admin + require_admin"] --> M
    D["dependencies.py<br>get_current_user, require_admin"] --> U
    D --> A

    class M success
    class B,U,A step
    class D warning
```

The structure of the example:

```text
bigger_app/
├── pyproject.toml          # [tool.fastapi] entrypoint = "app.main:app"
└── app/
    ├── __init__.py
    ├── main.py             # лише збирає застосунок
    ├── dependencies.py     # спільні залежності
    └── routers/
        ├── __init__.py
        ├── notes.py
        ├── users.py
        └── admin.py
```

`__init__.py` makes a folder a **package**: then imports like `from ..dependencies import UserDep` work.

(The comments in the tree mean: `main.py` "only assembles the application", `dependencies.py` "shared dependencies".)

## Step 1. A topic router { #router }

```python title="app/routers/notes.py"
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/notes", tags=["notes"])

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


@router.get("")
def list_notes() -> list[dict]:
    return list(NOTES.values())


@router.get("/{note_id}")
def get_note(note_id: int) -> dict:
    if note_id not in NOTES:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

- `prefix="/notes"` is added to every path of the router: `@router.get("/{note_id}")` becomes `/notes/{note_id}`. The prefix is written once, not in every route.
- `tags=["notes"]` is a group in `/docs`. Also once per router.
- Inside are ordinary endpoints: parameters, body, responses, `HTTPException`, everything as in the previous chapters. The full version of such a router, with models and storage, is in [chapter 7 of the notes](../notes_tutorial/07_project.md).

## Step 2. An access check for the whole router { #router-dependencies }

Dependencies shared by several routers live in a separate module. It is imported by the routers, not by `main.py`:

```python title="app/dependencies.py"
TOKENS = {"secret": "olena", "admin-secret": "admin"}    # in a real application: JWT (Part VIII)


def get_current_user(x_token: Annotated[str, Header()]) -> str:
    if x_token not in TOKENS:
        raise HTTPException(401, "невірний токен")
    return TOKENS[x_token]


def require_admin(user: Annotated[str, Depends(get_current_user)]) -> str:
    if user != "admin":
        raise HTTPException(403, "лише для адміна")
    return user


UserDep = Annotated[str, Depends(get_current_user)]
```

(The error messages mean "invalid token" and "admins only".)

The admin module puts the check **on the router**, not on every route:

```python title="app/routers/admin.py"
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def stats() -> dict:
    return {"notes": 2}


@router.post("/reindex")
def reindex() -> dict:
    return {"ok": True}
```

??? question "Think: someone adds a new route to `admin.py` and forgets about the check. What happens?"
    Nothing bad: the check sits on the router, so it applies to **every** one of its routes, the new one included. You can only forget it by creating the route in a different router. That is why it is better to tie access to a router than to separate routes.

## Step 3. Assembling in `main.py` { #main }

```python title="app/main.py"
from fastapi import FastAPI

from .routers import admin, notes, users

app = FastAPI(title="Нотатки")
app.include_router(notes.router)
app.include_router(users.router)
app.include_router(admin.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}
```

`main.py` is now the table of contents of the book: what is in the application, without details. Run `fastapi dev` from the `bigger_app` folder: the command takes the address `app.main:app` from `pyproject.toml`.

```text
 ⚡️ Starting FastAPI in development mode

 🐍 Using import string: app.main:app

 🌐 Server started at http://127.0.0.1:8000
```

## Result { #result }

The routes OpenAPI sees after assembling:

```text
1. маршрути застосунку (з OpenAPI)
   GET   /notes             tags=['notes'] params=[]
   GET   /notes/{note_id}   tags=['notes'] params=['path:note_id']
   GET   /users/me          tags=['users'] params=['header:x-token']
   GET   /admin/stats       tags=['admin'] params=['header:x-token']
   POST  /admin/reindex     tags=['admin'] params=['header:x-token']
   GET   /health            tags=['system'] params=[]
```

(The heading line of the output means "application routes (from OpenAPI)".)

The prefixes are added, the tags are in place. Also look at `header:x-token` on the admin routes: the functions `stats` and `reindex` have no parameters at all, but the router's dependency requires a header, and FastAPI added it to the documentation by itself ([integration with OpenAPI](dependencies.md#openapi)).

Requests:

```text
2. запити
   GET  /notes/1        {}                           → 200 {'id': 1, 'title': 'Купити молоко', 'done': False}
   GET  /notes/9        {}                           → 404 {'detail': 'Нотатку 9 не знайдено'}
   GET  /users/me       {'X-Token': 'secret'}        → 200 {'user': 'olena'}
   GET  /admin/stats    {}                           → 422 [(['header', 'x-token'], 'Field required')]
   GET  /admin/stats    {'X-Token': 'secret'}        → 403 {'detail': 'лише для адміна'}
   GET  /admin/stats    {'X-Token': 'admin-secret'}  → 200 {'notes': 2}
   POST /admin/reindex  {'X-Token': 'admin-secret'}  → 200 {'ok': True}
```

(`запити` means "requests", `Нотатку 9 не знайдено` "Note 9 not found", `лише для адміна` "admins only".)

??? question "Think: `olena` with a correct token gets `403`, and a request without a token gets `422`. Why not `401` in both cases?"
    Without the `X-Token` header FastAPI does not even call the dependency: a required parameter is missing, hence `422`. With the token `secret` the user is recognized (not `401`), but it is not an admin: `403 Forbidden`, "I know who you are, and you may not go in here". It would be `401` if the token were unknown. The difference between `401` and `403` is in [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

## What else `include_router` can do { #include-options }

| What | How | Why |
|---|---|---|
| a prefix at attach time | `app.include_router(router, prefix="/v2")` | the same router at another address, for example a second version of the API |
| a router inside a router | `parent.include_router(child)` | nested topics: `/admin/users`, `/admin/notes` |
| shared responses in the documentation | `APIRouter(responses={404: {...}})` | describe `404` once for all the router's routes |
| a dependency for the whole application | `FastAPI(dependencies=[...])` | audit, an API key for the whole service: [Dependencies → levels](dependencies.md#levels) |

The FastAPI documentation advises declaring the prefix, tags and dependencies that are common to **all** inclusions of a router on the `APIRouter` itself. The parameters of `include_router()` are for what concerns only this particular inclusion.

## Later, in the news project { #news-hub }

The notes in [step 12](../notes_tutorial/07_project.md) are already split into routers. The News Hub news aggregator deliberately keeps all endpoints in one `news_hub/api.py`: this way every step of the book shows its changes in one file. By step 12 the file had grown to hundreds of lines, and splitting it into routers is the topic of [Lab 8](../labs/lab_08_api_routers.md). It also shows how to prove that the refactoring did not change behaviour: an OpenAPI snapshot before and after.

News Hub already uses a dependency at the level of a group of routes: `dependencies=[AdminDep]` sits on every admin route ([step 8](../tutorials/08_security/admin_jwt.md)). With a router it is written once.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `from .main import app` in a router module | an import cycle: `ImportError: cannot import name 'app' from partially initialized module 'app.main' (most likely due to a circular import)` | the module has only `router = APIRouter()`; only `main.py` knows `app` |
| forgot `app.include_router(router)` | the router's routes give `404`, they are not in `/docs` | attach every router in `main.py` |
| `prefix="/notes/"` with a trailing slash | the application does not start: `AssertionError: A path prefix must not end with '/', as the routes will start with '/'` | a prefix without `/` at the end |
| an access check on each route separately | a new route without a check | `APIRouter(dependencies=[...])` |
| a folder without `__init__.py` | `ImportError` on relative imports | `__init__.py` in every folder of the package |

## Check yourself { #questions }

1. How does `APIRouter` differ from `FastAPI`?
2. A route `@router.get("/{note_id}")` in a router with `prefix="/notes"`. What is the full address?
3. How do you make all routes under `/admin` require admin rights without adding the check to each one?
4. Why should a router module not import `app` from `main.py`?
5. What is `[tool.fastapi] entrypoint` in `pyproject.toml` for?

??? success "Answers"

    1. `APIRouter` only collects routes; it is not a server. `FastAPI` is the application that you run; routers are attached to it through `include_router`.
    2. `/notes/{note_id}`.
    3. `APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])`.
    4. Because `main.py` imports the router, and an import in the opposite direction makes a cycle: depending on the order of the lines, an `ImportError` or fragile code that breaks when imports are reordered. A router should not know about the application.
    5. So that `fastapi dev` and `fastapi run` know where the application is (`app.main:app`) without looking for `main.py` in the current folder.

## What's next { #next }

[FastAPI vs Django vs Flask: Which Should You Use?](fastapi_flask_django.md): the same API on three frameworks: what of the things seen in this part exists only in FastAPI. Practice: [Lab 8. Refactoring to APIRouter](../labs/lab_08_api_routers.md).

**Sources:** FastAPI — [Bigger Applications — Multiple Files](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/).
