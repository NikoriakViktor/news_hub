---
title: "How to Split a FastAPI main.py into Files: Project Example"
description: "How to turn one main.py into a FastAPI project: separate files for the router, models, storage and dependencies, APIRouter with a prefix, one shared storage."
---

# How to Split a FastAPI main.py into Files: Project Example { #project }

**In short.** Split `main.py` by role: `main.py` creates the application, the router holds the endpoints, `schemas.py` holds the models, the storage works with data, and the dependencies connect it all. `APIRouter(prefix="/notes")` collects the endpoints, and `include_router` connects it.

> The [“Zero to Hero: Notes”](index.md) route · chapter 7 of 24 · [← 6. Depends: Shared Checks](06_dependencies.md) · [7+. uv and pyproject.toml →](07b_uv_project.md)
> Code: [`examples/notes_api/api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project) — [`notes_app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project/notes_app), [tests](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/tests/test_main.py).
> Theory: [Routers](../03_fastapi_core/routers.md), [Lifespan dependencies](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps), [The response model](../03_fastapi_core/responses_and_errors.md#response-model).

> **What you will take away from this chapter.** You will split one big `main.py` into a `notes_app` package where each file is responsible for one thing: the application, the endpoints, the models, the storage, the dependencies. You will learn to group endpoints in `APIRouter(prefix="/notes", tags=["notes"])`, to create the storage **once for the whole time the server runs** with `Depends(get_storage, scope="lifespan")`, and to write the response type right in the function annotation: `def get_note(...) -> Note`. And at the end you will see why this is still not enough.

## Where we are { #where }

After [chapter 6](06_dependencies.md) Dmytro has:

- rules for the data (`Field`, `Query`) and documentation at `/docs`;
- the `get_note_or_404` dependency and the `Pagination` parameter model;
- the chain “endpoint ← note ← storage” with `yield`;
- replacement of the storage in tests through `dependency_overrides`.

And all of it is in one file, `main.py`.

## Story: a file with a bit of everything { #story }

Taras asks: “Can I have access to the repository? I want to see what fields a note has, so that I don't have to ask you every time.” Dmytro opens `main.py` and sees it through Taras's eyes: imports, the request log, the `NOTES` dictionary, four models, the storage, two dependencies, seven endpoints. To find the `Note` model you have to scroll through half of the file.

Dmytro also remembers the log of step 11: `get_storage: відкрили` (“opened”) and `закрили` (“closed”) on **every** request. For a dictionary that is a small thing. But there is one storage for the whole server, so why “open” it every time?

??? question "Think: how is the notes code laid out in Dmytro's Django project? What files are there, and why?"
    In the Django application `notes/` every file has its role: `models.py` is the data, `forms.py` the input rules, `views.py` the request handling, `urls.py` the addresses, `admin.py` the admin. It is a **convention**: any Django developer opens a stranger's project and knows where to look.

    FastAPI imposes no such convention, you can keep everything in one file. But that does not mean you should. Dmytro chooses the structure himself, and the best structure is the one with “one responsibility, one file”.

## Idea: a restaurant kitchen { #idea }

In a small café one person takes the orders, makes the coffee and washes the dishes. While there are few guests, it works. In a restaurant the roles are separate: the waiter takes the order, the cook cooks, the storekeeper gives out food from the storeroom. And the storeroom is opened **once in the morning**, not before every dish.

??? question "Think: in this comparison, who is `main.py`, who is the router, who is the storage? And what does “open the storeroom in the morning” mean?"
    **`main.py`** is the dining room manager: opens the place (`app`) and puts the roles in position (`include_router`). The **router `routers/notes.py`** is a waiter for one topic: takes the orders for `/notes`. **`storage.py`** is the storeroom with the food. **`dependencies.py`** is the storekeeper: gives out from the storeroom what the waiter has ordered. “**Open the storeroom in the morning**” is `scope="lifespan"`: the storage is created when the server starts, not for every request.

## Theory { #theory }

### The `notes_app` package: one file, one responsibility { #layout }

```text
api_12_project/
├── pyproject.toml            ← [tool.fastapi] entrypoint = "notes_app.main:app"
├── notes_app/
│   ├── __init__.py
│   ├── main.py               ← застосунок: app, /health, include_router
│   ├── routers/
│   │   ├── __init__.py
│   │   └── notes.py          ← ендпоінти /notes: APIRouter(prefix="/notes", tags=["notes"])
│   ├── schemas.py            ← моделі: NoteCreate, NoteUpdate, Note, Pagination
│   ├── storage.py            ← зберігання: клас NoteStorage + get_storage
│   ├── dependencies.py       ← StorageDep (scope="lifespan"), get_note_or_404, NoteDep
│   └── request_log.py        ← журнал запитів у консоль
└── tests/
    └── test_main.py
```

The notes in the tree mean: `main.py` is the application, `notes.py` holds the endpoints, `schemas.py` the models, `storage.py` the storing of data, `request_log.py` the request log in the console.

| File | Answers the question | What it knows about |
|---|---|---|
| `main.py` | “what is this application and what is it made of?” | the routers |
| `routers/notes.py` | “what addresses are there and what do they do?” | the dependencies, the models |
| `schemas.py` | “what must the input and output look like?” | nothing from the project |
| `storage.py` | “where and how are the notes kept?” | the models |
| `dependencies.py` | “what must be done before the endpoint?” | the storage, the models |

Who imports whom: the arrows go one way, with no circles:

```text
main.py ──► routers/notes.py ──► dependencies.py ──► storage.py
                   │                    │               │
                   └──────────────► schemas.py ◄────────┘
```

`schemas.py` imports nothing from the project: it is the “dictionary” of data that all the others rely on. Notice the imports with a dot: `from .schemas import Note` means “from the file `schemas.py` in this same package”, and `from ..dependencies import NoteDep` means “one level up”.

### `APIRouter`: a mini-application for one topic { #router }

`APIRouter` is the same as `FastAPI()`, only you do not run it: it is a set of endpoints that is later connected to the application.

```python
router = APIRouter(prefix="/notes", tags=["notes"])

@router.get("", summary="Список нотаток")             # → GET /notes
@router.get("/{note_id}", summary="Одна нотатка")     # → GET /notes/{note_id}
```

The two `summary` strings mean “List of notes” and “One note”.

| Parameter | What it does | Instead of |
|---|---|---|
| `prefix="/notes"` | adds `/notes` to the start of every path | writing `/notes` in every decorator |
| `tags=["notes"]` | a group in `/docs` for all the endpoints of the router | `tags=["notes"]` in every decorator |

In `main.py` the router is connected with one line:

```python
app.include_router(notes.router)     # all the /notes endpoints from routers/notes.py
```

If Dmytro wants categories, he creates `routers/categories.py` with its own `APIRouter(prefix="/categories")` and adds one more `include_router`. `notes.py` will not change.

### The storage is a class, not a dictionary { #storage-class }

In steps 9–11 the endpoints worked with the dictionary themselves: `NOTES[note_id]`, `del NOTES[...]`, `max(NOTES) + 1`. Now all the work with data is in one class:

```python
class NoteStorage:
    def list(self, search="", done=None, skip=0, limit=10) -> list[Note]: ...
    def get(self, note_id: int) -> Note | None: ...
    def create(self, data: NoteCreate) -> Note: ...
    def update(self, note_id: int, changes: dict) -> Note: ...
    def delete(self, note_id: int) -> None: ...
```

The endpoints call `storage.create(note)` and do not know that there is a dictionary inside. Next time there will be a database “inside”, and the router will not even notice.

### `scope="lifespan"`: one storage for the whole time the server runs { #lifespan }

In step 11 `get_storage` was called on every request: `scope="request"` is the default behaviour. For a database connection that is right. But there is one storage in memory, and it has to be created **once**:

```python
StorageDep = Annotated[NoteStorage, Depends(get_storage, scope="lifespan")]
```

| `scope` | When the code before `yield` runs | When the code after `yield` runs | Example |
|---|---|---|---|
| `"request"` (the default) | before every request | after the response to the request | a database connection, a session |
| `"lifespan"` | once, when the server starts | when the server stops | a storage in memory, a connection pool, a loaded ML model |

The `get_storage` function itself is the same dependency with `yield` as in step 11. The only difference is the `scope` at the place where it is connected.

??? question "Think: a lifespan dependency is created when the server starts. But what if there is no server, as in a test with `TestClient`?"
    Then you have to “start” the application by hand: `with TestClient(app) as c:`. Entering the `with` is the startup (the code before `yield` runs), leaving it is the shutdown (the code after `yield`). Without `with`, FastAPI has no chance to create the storage. The result of such a call (FastAPI 0.168):

    ```text
    DependencyScopeError Lifespan dependency <function get_storage at 0x…> was not initialized.
    Register it before startup and run the application's lifespan.
    In tests, use TestClient as a context manager.
    ```

### The response type in the annotation: `-> Note` { #return-type }

In steps 9–11 the response model stood in the decorator: `@app.get(..., response_model=Note)`. Now it is in the function annotation:

```python
@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note
```

FastAPI reads `-> Note` the same way as `response_model=Note`: it checks the response, drops extra fields and shows the schema in `/docs`. And now the editor and `mypy` also know what the function returns.

| Way of writing | When |
|---|---|
| `def f() -> Note:` | the function returns exactly what the client sees: the usual case |
| `@app.get(..., response_model=Note)` | the function returns something else (for example, a dictionary with an internal field `secret` that has to be filtered out), as in [chapter 3](03_writing.md) |

## Code change { #change }

[`routers/notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/routers/notes.py): all the `/notes` endpoints:

```python
router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("", summary="Список нотаток")
def list_notes(storage: StorageDep, page: PageParams, search: str = "", done: bool | None = None) -> list[Note]:
    """Notes with search, filter and page. Depends on: get_storage. skip/limit come from the Pagination model."""
    return storage.list(search=search, done=done, skip=page.skip, limit=page.limit)


@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note


@router.post("", status_code=201, summary="Створити нотатку")
def create_note(note: NoteCreate, storage: StorageDep) -> Note:
    return storage.create(note)


@router.patch("/{note_id}", summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep, storage: StorageDep) -> Note:
    return storage.update(note.id, changes.model_dump(exclude_unset=True))


@router.delete("/{note_id}", status_code=204, summary="Видалити нотатку")
def delete_note(note: NoteDep, storage: StorageDep) -> None:
    storage.delete(note.id)
```

(The file also has `log_step(...)` calls for the console; they are removed here. The other three `summary` strings mean “Create a note”, “Change a note” and “Delete a note”.)

[`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/dependencies.py):

```python
# The storage: one for the whole time the server runs (scope="lifespan"), not a new one for every request
StorageDep = Annotated[NoteStorage, Depends(get_storage, scope="lifespan")]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    """The note by the `note_id` from the path, or 404. Depends on get_storage."""
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
```

[`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/storage.py): `get_storage` sits next to the storage. Its two log messages mean “dependency get_storage: created the storage (server startup)” and “closed the storage (server shutdown)”:

```python
def get_storage() -> Iterator[NoteStorage]:
    log_step("залежність get_storage: створили сховище (старт сервера)")
    storage = NoteStorage()
    try:
        yield storage
    finally:
        log_step("залежність get_storage: закрили сховище (зупинка сервера)")
```

[`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/main.py) is very short (the title means “Notes”, and the summary of `/health` means “The server is working”):

```python
app = FastAPI(title="Нотатки", description="...", version="1.0.0")
log_requests(app)

app.include_router(notes.router)     # all the /notes endpoints from routers/notes.py


@app.get("/health", tags=["system"], summary="Сервер працює")
def health() -> dict[str, str]:
    return {"status": "ok"}
```

Now `fastapi dev` has to know where the application is: `notes_app/main.py`, the variable `app`. This is written in `pyproject.toml`:

```toml
[tool.fastapi]
# `fastapi dev` / `fastapi run` take the application from here
entrypoint = "notes_app.main:app"
```

## Result { #result }

Run from the `api_12_project` folder: `fastapi dev`. The real console of the server from start to stop (2026-12-18). Here `залежність` means “dependency”, `ендпоінт` is “endpoint”, `тіло` is “body”, `створили сховище` is “created the storage”, `закрили сховище` is “closed the storage”, and `Купити хліб` is “Buy bread”:

```text
INFO:     Waiting for application startup.
    залежність get_storage: створили сховище (старт сервера)
INFO:     Application startup complete.

──► POST /notes   тіло: {"title": "Купити хліб"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
◄── 201 POST /notes · 21.7 мс

──► GET /notes?skip=1&limit=2
    ендпоінт list_notes(page=Pagination(skip=1, limit=2), search='', done=None)
◄── 200 GET /notes?skip=1&limit=2 · 6.1 мс

──► PATCH /notes/4   тіло: {"done": true}
    залежність get_note_or_404(note_id=4)
    ендпоінт update_note(changes=NoteUpdate(title=None, done=True), note=Note(id=4, title='Купити хліб', done=False))
◄── 200 PATCH /notes/4 · 6.4 мс

──► DELETE /notes/99
    залежність get_note_or_404(note_id=99)
◄── 404 DELETE /notes/99 · 5.6 мс
INFO:     Shutting down
INFO:     Waiting for application shutdown.
    залежність get_storage: закрили сховище (зупинка сервера)
INFO:     Application shutdown complete.
```

The responses to the client:

```text
POST  /notes {"title":"Купити хліб"}  -> {"id":4,"title":"Купити хліб","done":false}
GET   /notes?skip=1&limit=2          -> [{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
PATCH /notes/4 {"done":true}          -> {"id":4,"title":"Купити хліб","done":true}
DELETE /notes/99                      -> 404
```

(`Вивчити FastAPI` is “Learn FastAPI”, `Подзвонити мамі` is “Call mum”.)

Compare with step 11:

| | Step 11 | Step 12 |
|---|---|---|
| the storage was “created / opened” | in every request | **once**, between `startup` and `startup complete` |
| “closed” | after every request | **once**, at `Shutting down` |
| `get_storage` lines between `──►` and `◄──` | there are some | there are none |

`/openapi.json` (shortened): `prefix` and `tags` come from the router, the response schemas from `-> Note`:

```text
GET    /notes            ['notes']  Список нотаток     {'type': 'array', 'items': {'$ref': '#/components/schemas/Note'}, …}
POST   /notes            ['notes']  Створити нотатку
GET    /notes/{note_id}  ['notes']  Одна нотатка       {'$ref': '#/components/schemas/Note'}
PATCH  /notes/{note_id}  ['notes']  Змінити нотатку    {'$ref': '#/components/schemas/Note'}
DELETE /notes/{note_id}  ['notes']  Видалити нотатку
GET    /health           ['system'] Сервер працює      {'additionalProperties': {'type': 'string'}, 'type': 'object', …}
```

For Taras nothing has changed: the same addresses, the same responses. The rebuilding happened inside.

The tests (`pytest -q` in the step's folder → `3 passed`) check the three promises of the step: full CRUD through `with TestClient(app)`, **one** storage for several requests (a counter in a replaced `get_storage`), and that `prefix`, `tags` and `-> Note` got into `/openapi.json`.

## The rule { #rule }

> **One file, one responsibility.** The endpoints of a topic go into `APIRouter(prefix=..., tags=...)`, the models into `schemas.py`, the data into a storage class, the wiring into `dependencies.py`, and `main.py` only puts the application together. A resource that is one for the whole server: `Depends(..., scope="lifespan")`; a resource per request: an ordinary dependency with `yield`. Write the response type in the annotation `-> Note`, and use `response_model=` when the function returns something else.

## How Django does it { #django }

| What | Django | FastAPI (`notes_app`) |
|---|---|---|
| structure | `startproject` + `startapp` create the files by convention | you choose the structure yourself; here: `main`, `routers`, `schemas`, `storage`, `dependencies` |
| the addresses of a topic | `notes/urls.py` + `include("notes.urls")` with a prefix in `path("notes/", ...)` | `APIRouter(prefix="/notes")` + `app.include_router(...)` |
| a group in the documentation | in DRF, `ViewSet` and `router.register("notes", ...)` | `tags=["notes"]` in the router |
| data models | `models.py`: both the database and the rules | `schemas.py`: only the shape of input/output data; the database is separate ([chapter 10](10_orm.md)) |
| access to data | `Note.objects.filter(...)`: the ORM is built in | the `NoteStorage` class: you write it yourself |
| “something once at startup” | `AppConfig.ready()` | `Depends(..., scope="lifespan")` |
| entry point | `manage.py`, `settings.py`, `wsgi.py`/`asgi.py` | `pyproject.toml` → `entrypoint = "notes_app.main:app"` |

Django gives you a ready frame and conventions, FastAPI gives you freedom and the responsibility for the structure. `APIRouter` is the closest relative of `urls.py` with `include()`. For how a Django project is built, see [project structure](https://nikoriak.dev/notes_chat_app/en/02_django_core/project_structure_full/) and [URL routing](https://nikoriak.dev/notes_chat_app/en/02_django_core/url_routing_full/) in the Django book.

## Compare with the previous step { #diff }

```bash
git diff --no-index examples/notes_api/api_11_depends_chain/main.py examples/notes_api/api_12_project/notes_app/dependencies.py
git diff --no-index examples/notes_api/api_09_validation_docs/main.py examples/notes_api/api_12_project/notes_app/routers/notes.py
```

- one `main.py` → a `notes_app/` package of six modules + `pyproject.toml` with `entrypoint`;
- `@app.get("/notes/{note_id}", tags=["notes"])` → `@router.get("/{note_id}")` in `APIRouter(prefix="/notes", tags=["notes"])`;
- the `NOTES` dictionary → the `NoteStorage` class; the dependencies return a `Note` model, not a `dict`;
- `Depends(get_storage)` → `Depends(get_storage, scope="lifespan")`;
- `response_model=Note` → `-> Note`;
- the learning log `EVENTS` and `GET /events` from step 11 are removed.

## Check yourself { #check }

??? question "1. Dmytro adds a router for categories. Which files will he change, and which not?"
    He will create `routers/categories.py` with `APIRouter(prefix="/categories", tags=["categories"])`, add models to `schemas.py` and the line `app.include_router(categories.router)` to `main.py`. `routers/notes.py` will not change.

??? question "2. What happens if you remove `scope="lifespan"` in `dependencies.py`?"
    `get_storage` becomes a per-request dependency: **every** request creates a new `NoteStorage()` with the three starting notes. `POST` will create a note, and the next `GET` will no longer see it: a different request, a different storage.

??? question "3. `@router.get("")` has an empty path. What is the full address?"
    `/notes`: `prefix="/notes"` + `""`. And `@router.get("/{note_id}")` → `/notes/{note_id}`.

??? question "4. `get_note` has `-> Note`, and `delete_note` has `-> None`. What will `/docs` show for `DELETE`?"
    A `204` response without a body schema: `None` means “there is no body”. In the `/openapi.json` output above, `DELETE` has no response schema.

## What's next: restart the server { #next }

**Growth point.** Taras writes at ten in the evening: “I added five notes in the app today, and now they are gone. I didn't do anything, honestly.” Dmytro looks at the console: at 21:58 he saved a file, and `fastapi dev` restarted the server.

Let's check for ourselves. We have just created note 4, `Купити хліб` (“Buy bread”), and marked it as done. **Now restart the server** and ask again:

```text
GET /notes/4 -> {"detail":"Нотатку 4 не знайдено"}
GET /notes   -> [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
```

The notes are gone (`Нотатку 4 не знайдено` means “Note 4 not found”). Only the three starting ones from `NoteStorage.__init__` are left. `scope="lifespan"` means “one storage for the time the server runs”, not “forever”. The server stopped, and `NoteStorage` with all its notes disappeared from memory.

??? question "Think: what has to change for the notes to survive a restart? And why will the router not change?"
    They have to be stored not in the memory of the process but in a **database file** on disk. Only `storage.py` (and `get_storage`) changes: where there was a dictionary, there will be SQL. The router works with `StorageDep` and does not know what is inside, and that is exactly why Dmytro separated the storage.

Dmytro's Django site had nothing like this: there, `models.py` and a database were there from the first day. In FastAPI you connect the database yourself. In [chapter 8](08_raw_sql.md) Dmytro will start with the simplest thing: SQLite and raw SQL.

But before that a shorter story is waiting for him: Taras cloned the project, and it does not start on his machine. How to make it the same on both computers is in [chapter 7+ about `uv` and `pyproject.toml`](07b_uv_project.md).

**Official FastAPI documentation:**

- [Bigger applications: multiple files](https://fastapi.tiangolo.com/tutorial/bigger-applications/): `APIRouter`, `prefix`, `tags`, `include_router`.
- [Response model: return type](https://fastapi.tiangolo.com/tutorial/response-model/): `-> Note` and when `response_model=` is needed.
- [Dependencies with `yield`](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/): `scope`.
- [Lifespan events](https://fastapi.tiangolo.com/advanced/events/): what happens at startup and shutdown.
- [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/): `fastapi dev` and `entrypoint` in `pyproject.toml`.
