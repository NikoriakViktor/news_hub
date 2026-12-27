---
title: "FastAPI Depends Example: Shared Checks, Chains and yield"
description: "A FastAPI Depends example: one function finds an item or returns 404 for three endpoints, plus a dependency chain, yield, the cache and test overrides."
---

# FastAPI Depends Example: Shared Checks, Chains and yield { #dependencies }

**In short.** When the same check repeats in several endpoints, move it into a function and connect it with `Depends`. FastAPI calls it before the endpoint and passes the ready result, for example a note that has already been found. If the function has `yield`, the code after it closes the resource.

> The [“Zero to Hero: Notes”](index.md) route · chapter 6 of 24 · [← 5. Validation: Field and Query](05_rules_docs.md) · [7. A Project of Several Files →](07_project.md)
> Code: [`api_10_depends/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_10_depends/main.py), [`api_11_depends_chain/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/main.py), [the tests of step 11](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/tests/test_main.py).
> Theory: [FastAPI Depends: Dependency Injection with Examples](../03_fastapi_core/dependencies.md), [sub-dependencies](../03_fastapi_core/dependencies.md#sub-dependencies), [`yield`](../03_fastapi_core/dependencies.md#yield), [the lifetime of dependencies](../03_fastapi_core/dependencies_lifecycle.md).

> **What you will take away from this chapter.** You will learn to move the shared work “before the endpoint” into a **dependency**: FastAPI itself will call the `get_note_or_404` function and hand the endpoint a note that is already found. You will tell apart two similar tools: a dependency (to **do** something) and a parameter model (to **collect** something). Then you will build the chain “endpoint ← note ← storage”, see the order of calls in the console, understand `yield` as “open → hand over → close”, the cache within one request, and how to replace a dependency in tests.

## Where we are { #where }

After [chapter 5](05_rules_docs.md) the notes API has rules for its data and clear documentation at `/docs`. The code of step 9 has a helper function:

```python
def find_note(note_id: int) -> dict:
    """The note by id, or 404."""
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

and three endpoints that call it: `get_note`, `update_note`, `delete_note`.

## Story: the forgotten check { #story }

Taras asks for a new endpoint: “Give me a separate list of the done notes, `GET /done`, also with pages through `skip` and `limit`.” He also wants `GET /notes/{id}/share`, to share a note.

Dmytro copies an endpoint, changes a few lines… and forgets to call `find_note`. On `/notes/99/share`, instead of a neat `404`, a `KeyError` flies out, and Taras gets `500 Internal Server Error`.

And the `skip`/`limit` parameters with the rules `ge=0`, `ge=1, le=100` he has already copied twice from `list_notes`. If he changes the limit to 50 in one place, the other one will still say 100.

??? question "Think: what do these two problems have in common? And how are they different?"
    In common: **the same code is repeated** in several endpoints, and you have to remember about every repetition.

    The difference matters:

    - `find_note` **does** work: it searches the storage and may raise a `404`. It is an action before the endpoint.
    - `skip` and `limit` do nothing: they are only a **set of parameters with rules** that has to be collected from the query string.

    For two different problems FastAPI has two different tools: a **dependency** and a **parameter model**.

## Idea: the surgeon's assistant { #idea }

A surgeon does not run around the hospital looking for instruments. Before the operation an assistant prepares the table: finds what is needed, checks it, sterilizes it. The surgeon simply holds out a hand and gets a ready instrument. If a needed instrument is missing, the assistant cancels the operation before the surgeon has even walked in.

??? question "Think: in this comparison, who is the endpoint, who is the dependency, and who is FastAPI?"
    The **endpoint** is the surgeon: it does the main work and gets everything ready-made. The **dependency** (`get_note_or_404`) is the assistant: it finds the note or cancels everything with a `404`. **FastAPI** is the hospital routine that guarantees the assistant always works **before** the surgeon. It is impossible to forget to call the assistant: it is written into the “operation card”, which is the signature of the function.

## Theory: a dependency { #dependency }

### A dependency is an ordinary function { #plain-function }

```python
def get_note_or_404(note_id: int) -> dict:
    """The note by the `note_id` from the path. None: 404, and the endpoint is not even called."""
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

Nothing special: a function, a parameter, a `return`. The special part is **how it is connected**:

```python
NoteDep = Annotated[dict, Depends(get_note_or_404)]

@app.get("/notes/{note_id}")
def get_note(note: NoteDep):
    return note
```

Let's read the line:

```text
NoteDep = Annotated[ dict,  Depends(get_note_or_404) ]
                     ^ тип результату  ^ «перед ендпоінтом виклич цю функцію, її результат — сюди»
```

The first note under the line says “the type of the result”. The second says: “before the endpoint, call this function, and put its result here”.

`NoteDep` is just a short name (an alias), so that you do not write `Annotated[...]` in every endpoint. The official FastAPI documentation recommends this.

What happens on the request `GET /notes/2`:

1. FastAPI sees that `get_note` has a parameter `note` with `Depends(get_note_or_404)`.
2. It looks at the parameters of **the dependency itself**: `note_id: int`. The path has `{note_id}`, so it takes the value from there and checks the type.
3. It calls `get_note_or_404(note_id=2)`.
4. It passes the result, the note's dictionary, into `get_note(note=...)`.
5. If the dependency raised `HTTPException(404)`, the endpoint is **not called**, and the client gets `404` right away.

An important observation: FastAPI fills the parameters of a dependency by **the same rules** as the parameters of an endpoint: from the path, from the query string, from the body, from other dependencies.

### A parameter model is not a dependency { #query-model }

For `skip` and `limit` nothing has to be done: you only need to collect them, with their rules, in one place:

```python
class Pagination(BaseModel):
    """A page of the list: ?skip=&limit=. The rules are written ONCE."""
    skip: int = Field(0, ge=0, description="скільки нотаток пропустити")
    limit: int = Field(10, ge=1, le=100, description="скільки нотаток віддати (1–100)")


PageParams = Annotated[Pagination, Query()]
```

The two descriptions mean “how many notes to skip” and “how many notes to return (1–100)”.

`Query()` here says: “the fields of this model are taken from the **query string**”. Without `Query()` FastAPI would look for a Pydantic model in the request body, as with `NoteCreate` in `POST`.

| | Dependency | Parameter model |
|---|---|---|
| what it is | a function | a Pydantic class |
| when | you need to **do something**: find, check, open a connection | you need to **collect** several parameters with rules |
| can raise a `404`, go to the storage | yes | no, only the field rules are checked (`422`) |
| how it is written | `Annotated[dict, Depends(get_note_or_404)]` | `Annotated[Pagination, Query()]` |
| in step 10 | `NoteDep` | `PageParams` |

??? question "Think: you could make `Pagination` a dependency too, with a function `def get_page(skip: int = 0, limit: int = 10)`. Why is a model better?"
    It would work, but it is a function that does nothing except `return`. A model is shorter, the rules are written in `Field` next to the fields, and in the endpoint you get an object with editor hints: `page.skip`, `page.limit`. The official FastAPI documentation says exactly this: a group of query parameters goes into a model, and a dependency is for an action.

## Code change: step 10 { #change-10 }

[`api_10_depends/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_10_depends/main.py):

```python
def get_note_or_404(note_id: int) -> dict:
    """The note by the `note_id` from the path. None: 404, and the endpoint is not even called."""
    log_step("залежність get_note_or_404", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]


@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(page: PageParams, search: str = ""):
    result = [n for n in NOTES.values() if search.lower() in n["title"].lower()]
    return result[page.skip:page.skip + page.limit]


@app.get("/done", response_model=list[Note], tags=["notes"], summary="Виконані нотатки")
def list_done(page: PageParams):
    result = [n for n in NOTES.values() if n["done"]]
    return result[page.skip:page.skip + page.limit]


@app.get("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Одна нотатка")
def get_note(note: NoteDep):
    return note


@app.patch("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep):
    note.update(changes.model_dump(exclude_unset=True))
    return note
```

The endpoints became shorter: not a single `find_note(...)` and not a single `if`. `update_note` gets two parameters from **different** sources: `changes` from the body (a model), `note` from the dependency.

Where each thing comes from:

```text
GET    /notes          ← page: Pagination          ← ?skip=&limit= (модель параметрів)
GET    /done           ← page: Pagination          ← ?skip=&limit= (модель параметрів)
GET    /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)
PATCH  /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)   + тіло NoteUpdate
DELETE /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)
```

In this scheme `модель параметрів` means “parameter model”, `зі шляху` means “from the path”, and `тіло` means “body”.

## Result: step 10 { #result-10 }

The responses (`fastapi dev` from the `api_10_depends` folder, 2026-12-18). The note titles are `Купити молоко` (“Buy milk”) and `Вивчити FastAPI` (“Learn FastAPI”), and the error `Нотатку 99 не знайдено` means “Note 99 not found”:

```text
GET /notes?limit=2        -> [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
GET /notes?skip=1&limit=1 -> [{"id":2,"title":"Вивчити FastAPI","done":false}]
GET /done?limit=0         -> {"detail":[{"type":"greater_than_equal","loc":["query","limit"],"msg":"Input should be greater than or equal to 1","input":"0","ctx":{"ge":1}}]}
GET /notes/99             -> {"detail":"Нотатку 99 не знайдено"}
GET /notes/2              -> {"id":2,"title":"Вивчити FastAPI","done":false}
PATCH /notes/99           -> {"detail":"Нотатку 99 не знайдено"}
```

The server console (`залежність` means “dependency”, `ендпоінт` is “endpoint”):

```text
──► GET /notes?skip=1&limit=1
    ендпоінт list_notes(page=Pagination(skip=1, limit=1), search='')
◄── 200 GET /notes?skip=1&limit=1 · 0.9 мс

──► GET /done?limit=0
◄── 422 GET /done?limit=0 · 1.4 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes/99
    залежність get_note_or_404(note_id=99)
◄── 404 GET /notes/99 · 1.4 мс

──► GET /notes/2
    залежність get_note_or_404(note_id=2)
    ендпоінт get_note(note={'id': 2, 'title': 'Вивчити FastAPI', 'done': False})
◄── 200 GET /notes/2 · 1.0 мс

──► PATCH /notes/99   тіло: {"done": true}
    залежність get_note_or_404(note_id=99)
◄── 404 PATCH /notes/99 · 1.9 мс
```

The note next to the `422` line says: “FastAPI answered by itself, our code was not called”.

Three things you can see here:

1. `page=Pagination(skip=1, limit=1)`: the endpoint got a **ready object**, collected from `?skip=1&limit=1`.
2. The rule `limit ≥ 1` worked for `/done` too, although nobody wrote it there: it lives in the model.
3. On `/notes/99` only the dependency works; there is no `ендпоінт get_note` line. The assistant cancelled the operation.

In `/docs` the `GET /notes` endpoint shows separate parameters `skip`, `limit`, `search`: FastAPI “unfolded” the `Pagination` model (a fragment of `/openapi.json`):

```text
('skip',   'query', {'type': 'integer', 'minimum': 0, 'default': 0, …})
('limit',  'query', {'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, …})
('search', 'query', {'type': 'string', 'default': '', …})
```

## The story goes on: where does the storage come from? { #story-chain }

Dmytro is pleased, but he sees a new problem. `get_note_or_404` takes the notes from the global variable `NOTES`. One day there will be a database instead of the dictionary. Dmytro also wants tests with a different storage, a test one, so that the real data is not spoiled.

??? question "Think: how can you make `get_note_or_404` not know where the notes come from?"
    Let the storage be **given** to it, instead of it looking for the storage. That means the storage is a dependency too: `get_storage`. And `get_note_or_404` itself **depends** on `get_storage`. The result is a chain: endpoint ← note ← storage. Replace `get_storage` (with a database, with test data), and the rest of the chain does not change.

## Theory: the chain, `yield`, the cache, replacement { #chain-theory }

### A dependency of a dependency { #sub-dependencies }

A dependency can have its own dependencies, just like an endpoint:

```python
def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]
```

FastAPI builds a tree and solves it from the bottom up: first the deepest dependencies, then those that depend on them, and the endpoint last of all. In the scheme below `ендпоінт` means “endpoint”, `шлях` means “the path”, and `відкрити → yield → закрити` means “open → yield → close”:

```text
get_note (ендпоінт)
└── note    ← get_note_or_404
              ├── note_id   ← шлях /notes/{note_id}
              └── storage   ← get_storage   (відкрити → yield → закрити)
```

### `yield`: open → hand over → close { #yield }

Some resources have to be not only **handed out** but also **closed** after the work: a database connection, a file, a session. For this, a dependency is written with `yield` instead of `return`:

```python
def get_storage() -> Iterator[dict[int, dict]]:
    log("get_storage: відкрили")
    try:
        yield NOTES                      # ← the value for the endpoint; here the function "falls asleep"
    finally:
        log("get_storage: закрили")      # ← runs when the endpoint has finished
```

| Part | When it runs |
|---|---|
| the code **before** `yield` | before the endpoint: “open” |
| the value after `yield` | is passed to the endpoint (and to other dependencies) |
| the code **after** `yield` | when the request is handled: “close” |
| `try/finally` around `yield` | “close” happens even after an error (for example, a `404`) |

You have already seen this kind of thing in Python: `with open(...) as f:` also “opens, hands over, closes”. A dependency with `yield` is the same, except that FastAPI manages the “with”.

### The cache within one request { #cache }

`delete_note` needs both the note and the storage:

```python
@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note: NoteDep, storage: StorageDep):
    del storage[note["id"]]
```

`get_storage` is needed twice: for `get_note_or_404` and for the endpoint itself. FastAPI calls it **once** and gives both of them the same result. This matters: otherwise one request would open two database connections, and the note would be found in one and deleted in the other.

### Replacement in tests: `dependency_overrides` { #overrides }

Because a dependency hands out the storage, a test can tell FastAPI: “instead of `get_storage`, call this”:

```python
module.app.dependency_overrides[module.get_storage] = lambda: {7: {"id": 7, "title": "Тестова", "done": False}}
c = TestClient(module.app)
assert c.get("/notes").json() == [{"id": 7, "title": "Тестова", "done": False}]
assert c.get("/notes/1").status_code == 404               # the test does not see the real notes
```

(The title `Тестова` means “Test note”.)

`get_note_or_404` does not even know that the storage was replaced: it gets what it was given. This is how tests put a test database in place of the real one.

## Code change: step 11 { #change-11 }

[`api_11_depends_chain/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/main.py). To show the order of calls, this step has a learning log, `EVENTS`, and an endpoint `GET /events` that shows the log of the previous request.

```python
def get_storage() -> Iterator[dict[int, dict]]:
    """Hand out the storage for the time of one request."""
    EVENTS.clear()                       # a new request: a new log
    log("get_storage: відкрили")
    try:
        yield NOTES
    finally:                             # without finally, "closed" would not run after an error (404)
        log("get_storage: закрили")


StorageDep = Annotated[dict[int, dict], Depends(get_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    """The note by the `note_id` from the path. Gets the storage from get_storage, does not look for it itself."""
    log("get_note_or_404")
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]
```

The trace of `GET /notes/1`, in the same order as in the code:

```mermaid
flowchart TD
    subgraph s1["1. Request GET /notes/1"]
        direction LR
        r["FastAPI builds a tree:<br>get_note ← note ← storage"]
    end
    subgraph s2["2. The deepest dependency"]
        direction LR
        st["get_storage:<br>code before yield: opened"] --> y["yield NOTES"]
    end
    subgraph s3["3. A dependency of a dependency"]
        direction LR
        g["get_note_or_404(note_id=1,<br>storage=NOTES)"] --> f{"1 in storage?"}
    end
    subgraph s4["4. The endpoint"]
        direction LR
        e["get_note(note=…)<br>returns the note"]
    end
    subgraph s5["5. After the endpoint"]
        direction LR
        cl["get_storage: code after yield<br>(finally): closed"]
    end
    err["404 Note not found"]
    s1 --> s2 --> s3
    f -- yes --> s4
    f -- no --> err
    s4 --> s5
    err --> s5
    class r,st,y,g,e step;
    class f decision;
    class cl success;
    class err error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Result: step 11 { #result-11 }

A real log (`fastapi dev` from the `api_11_depends_chain` folder, 2026-12-18). In it `відкрили` means “opened” and `закрили` means “closed”:

```text
GET /notes/1  -> {"id":1,"title":"Купити молоко","done":false}
GET /events   -> ["get_storage: відкрили","get_note_or_404","ендпоінт get_note","get_storage: закрили"]

GET /notes/99 -> {"detail":"Нотатку 99 не знайдено"}
GET /events   -> ["get_storage: відкрили","get_note_or_404","get_storage: закрили"]

DELETE /notes/1 -> 204
GET /events   -> ["get_storage: відкрили","get_note_or_404","ендпоінт delete_note","get_storage: закрили"]
```

The server console for the same requests:

```text
──► GET /notes/1
    get_storage: відкрили
    get_note_or_404
    ендпоінт get_note
◄── 200 GET /notes/1 · 7.6 мс
    get_storage: закрили

──► GET /notes/99
    get_storage: відкрили
    get_note_or_404
    get_storage: закрили
◄── 404 GET /notes/99 · 1.4 мс

──► DELETE /notes/1
    get_storage: відкрили
    get_note_or_404
    ендпоінт delete_note
◄── 204 DELETE /notes/1 · 2.5 мс
    get_storage: закрили
```

What you can see here:

1. **The order**: from the deepest dependency to the endpoint, and “closed” last.
2. **`finally` works**: on a `404` there is no endpoint, but “closed” is there. Without `try/finally` the resource would stay open.
3. **The cache**: in `DELETE` the storage is needed twice, but “opened” appears once.
4. **When exactly it was “closed”**: on success, **after** `◄──`, that is, when the response has already gone to the client. This is the default behaviour (`scope="request"`). On a `404` error, before the response, because the exception passes through `yield`. For the details of `scope`, see the [theory](../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

The tests of step 11 check all of this (`pytest -q` in the step's folder → `4 passed`): the order, “closed” after a `404`, one call of `get_storage` on `DELETE`, and the replacement through `dependency_overrides`.

## The rule { #rule }

> **If something has to be done before the endpoint, it is a dependency. If parameters have to be collected, it is a parameter model.** Write a dependency as an ordinary function and connect it through an alias `XDep = Annotated[T, Depends(get_x)]`. A resource that has to be closed is handed out with `yield` inside `try/finally`. The chain “endpoint ← note ← storage” gives you one place where the source of data is changed, and one place for replacing it in tests.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| “find it or 404” | `get_object_or_404(Note, pk=pk)`: **you call it yourself** in every view | `note: NoteDep` in the signature: FastAPI calls it itself |
| shared page parameters | `Paginator`, `?page=`: you read it from `request.GET` in the view; in DRF, `pagination_class` | the `Pagination` model + `Annotated[..., Query()]` |
| an action before all views | middleware, `@login_required` decorators | a dependency on an endpoint, a router or the whole application |
| access check | `permission_classes = [IsAuthenticated]` (DRF) | a dependency that raises `401`/`403` |
| a database connection per request | Django opens and closes it itself | a dependency with `yield` (you will see it in [chapter 8](08_raw_sql.md)) |
| replacement in tests | `override_settings`, `mock.patch` | `app.dependency_overrides[get_x] = ...` |

`get_object_or_404` in Django is the closest relative of `get_note_or_404`. The difference is in who calls it: in Django you do, in every view; in FastAPI the framework does, based on the signature of the function. You cannot forget it. For how this looks in the Django book, see [views](https://nikoriak.dev/notes_chat_app/en/02_django_core/views_full/) and [permissions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/permissions_full/).

## Compare with the previous step { #diff }

```bash
git diff --no-index examples/notes_api/api_09_validation_docs/main.py examples/notes_api/api_10_depends/main.py
git diff --no-index examples/notes_api/api_10_depends/main.py examples/notes_api/api_11_depends_chain/main.py
```

- **9 → 10:** `find_note` → the `get_note_or_404` dependency + `NoteDep`; the `limit` parameters in the function → the `Pagination` model + `PageParams`; a new endpoint `GET /done`; endpoints without `find_note(...)`.
- **10 → 11:** a new `get_storage` dependency with `yield`; `get_note_or_404` receives `storage: StorageDep` instead of the global `NOTES`; the `EVENTS` log and `GET /events`; tests with `dependency_overrides`.

## Check yourself { #check }

??? question "1. In `update_note(changes: NoteUpdate, note: NoteDep)`, where does each parameter come from?"
    `changes` is a Pydantic model without `Depends` and without `Query()` → from the **body** of the request. `note` comes from the `get_note_or_404` dependency, which in turn takes `note_id` from the **path**.

??? question "2. What happens if you remove `try/finally` in `get_storage` and request `/notes/99`?"
    The client will get the `404` just the same, but there will be no `get_storage: закрили` line (“closed”): the exception from `get_note_or_404` passes through `yield`, and without `finally` the code after it does not run. With a real database connection this would mean that it stayed open.

??? question "3. Why does `Pagination` need `Query()`, and `NoteUpdate` does not?"
    By default FastAPI looks for a Pydantic model in an endpoint parameter in the **body**. For `NoteUpdate` that is what we want. But the fields of `Pagination` must come from the query string, and `Query()` changes the source.

??? question "4. A test replaced `get_storage`. Does `get_note_or_404` have to be replaced too?"
    No. `get_note_or_404` receives the storage from `get_storage`. You replaced the bottom level of the chain, so the whole chain above sees the test data.

## What's next { #next }

**Growth point.** The dependency chain is ready, but `main.py` is already about a hundred and fifty lines long: models, storage, dependencies, endpoints, the log, all together. And `get_storage` is opened for **every** request, although there is one dictionary for the whole server. In [chapter 7](07_project.md) Dmytro will split the code into files, as in a real project, and make one storage for the whole time the server runs.

**Official FastAPI documentation:**

- [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/): `Depends`, the `Annotated` alias.
- [Sub-dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/sub-dependencies/): the chain and the cache.
- [Dependencies with `yield`](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/): `try/finally`.
- [Query parameter models](https://fastapi.tiangolo.com/tutorial/query-param-models/): `Annotated[Model, Query()]`.
- [Testing dependencies with overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/): `dependency_overrides`.
