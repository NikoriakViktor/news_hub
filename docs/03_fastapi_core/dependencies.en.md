---
title: "FastAPI Depends: Dependency Injection with Examples"
description: "How Depends works in FastAPI: dependency injection in simple words, dependencies with parameters, chains, yield and a database session, with examples."
---

# FastAPI Depends: Dependency Injection with Examples

**In short.** Dependency injection means that a function does not create what it needs but receives it from outside. In FastAPI `Depends` does this: you name a function, FastAPI calls it before the endpoint and passes the result. This is how endpoints get a database session or the current user, and in tests both are easy to replace.

> **What you will take away from this chapter.** On a single `hello()` you will see the difference between a manual call in Python and `Depends` in FastAPI. Then you will follow how a dependency can ask for another dependency, and you will read a real endpoint of the notes API with a database behind it. There are also separate lab examples of the syntax. Their code: [`examples/fastapi_core/deps_basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/deps_basics_demo.py), versions: FastAPI 0.168.4. The call log (`журнал: [...]`, "журнал" means "log") shows which functions FastAPI called and in what order.

## 1. What problem does `Depends` solve?

Let's start with ordinary Python. There is a function that prepares a message and a function that uses it.

```python
def get_message():
    return "Hello World"


def hello():
    message = get_message()
    return message


print(hello())
```

Read the call from the bottom up. You call `hello()` without arguments. Already inside, it decides by itself that for the message it has to turn to `get_message()`. If in a test you want to feed it another text, you cannot do it through an argument: the function does not accept one.

Now let's change one decision: let the one who calls `hello` choose the message.

```python
def get_message():
    return "Hello World"


def hello(message):
    return message


print(hello(get_message()))
print(hello("Текст для тесту"))
```

The first call returns the same `Hello World`. The second returns `Текст для тесту` ("Text for the test"), although the body of `hello` has not changed. Now `hello` knows **what to do with the message**, and the one who calls it decides **where to get it**.

This is already **dependency injection**: the needed value was handed to the function from outside. There is no FastAPI here and no database.

## 2. Who passes the argument in FastAPI?

In the script you wrote `hello(get_message())` yourself. In a web application the browser sends `GET /`, and it is FastAPI that calls the `hello` function. You have to tell it how to fill in `message`.

```python title="hello_app.py"
from typing import Annotated

from fastapi import Depends, FastAPI

app = FastAPI()


def get_message() -> str:
    return "Hello World"


@app.get("/")
def hello(message: Annotated[str, Depends(get_message)]) -> str:
    return message
```

Read `message: Annotated[str, Depends(get_message)]` like this: "The route needs an argument `message`, it is a string. To get its value, call `get_message`." `Annotated` here is the same as for `Query` and `Path`: the type, and next to it a note for FastAPI. We pass the **function** `get_message`, without parentheses, because it is FastAPI that has to run it while handling the request.

After `GET /` FastAPI sees `Depends(get_message)`, calls `get_message()` and gets `"Hello World"`. Then it calls `hello(message="Hello World")`, takes the returned value and builds the HTTP response. If you drop the HTTP details, you can picture the call like this:

```python
result = get_message()
hello(message=result)
```

FastAPI does not generate this code. It manages the calls of the functions we have already written.

### Make a request, then look at the response

Save the application as `hello_app.py`. In the same folder create `try_hello.py` and run `python try_hello.py` in an environment with FastAPI and HTTPX:

```python title="try_hello.py"
from fastapi.testclient import TestClient

from hello_app import app

with TestClient(app) as client:
    response = client.get("/")
    print(response.status_code, response.json())
```

You will see `200 Hello World`. In the call `client.get("/")` you do not pass `message`: the server provides the value. And if you import `hello` and call it as an ordinary Python function, pass `message` explicitly. The dependency mechanism works when FastAPI calls the route.

## 3. The same principle in the notes API

We have three routes: show all notes, show one, delete one. The notes lie in the `NOTES` dictionary, there is no database yet. The function `get_storage` hands the dictionary to the endpoints:

```python title="notes_deps.py · shared part"
from typing import Annotated

from fastapi import Depends, FastAPI

app = FastAPI()
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


def get_storage() -> dict[int, dict]:
    return NOTES
```

(The note titles mean "Buy milk", "Learn FastAPI" and "Call mum".)

A variant where the route calls `get_storage()` itself:

```python title="notes_deps.py · each on its own"
@app.get("/notes")
def list_notes() -> list[dict]:
    storage = get_storage()
    return list(storage.values())


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    storage = get_storage()
    return storage[note_id]


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int) -> None:
    storage = get_storage()
    del storage[note_id]
```

The shared function `get_storage` is already here. But **each endpoint decides for itself when to call it**. Now let's move getting `storage` into the signature:

```python title="notes_deps.py · through Depends"
StorageDep = Annotated[dict[int, dict], Depends(get_storage)]


@app.get("/notes")
def list_notes(storage: StorageDep) -> list[dict]:
    return list(storage.values())


@app.get("/notes/{note_id}")
def get_note(note_id: int, storage: StorageDep) -> dict:
    return storage[note_id]


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, storage: StorageDep) -> None:
    del storage[note_id]
```

`StorageDep` is just a short name for `Annotated[..., Depends(get_storage)]`, so as not to write it three times.

If a client makes `GET /notes/2`, the number `2` comes from the **URL**, while `storage` comes from the **result of `get_storage()`**. The client does not send the storage. For the endpoint these are two ready arguments, although they have different origins. This is exactly where the same principle works as in the `hello` example: instead of a message we now pass an object for working with data.

## 4. Dependencies can also need arguments

`GET /notes/99` in the example above crashes with `KeyError`: there is no such note. The check "find it or return `404`" is needed both in `get_note` and in `delete_note`. Let the route receive a ready note, and let the function that looks for it receive the storage itself:

```python title="notes_deps.py · a chain"
from fastapi import HTTPException


def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]


@app.get("/notes/{note_id}")
def get_note(note: NoteDep) -> dict:
    return note
```

(The `detail` message means "Note {note_id} not found".)

Read the signatures first: `get_note` asks for `note`, and `get_note_or_404` asks for `storage` (and the number `note_id` from the path). Execution starts with what has to be prepared first:

```text
GET /notes/2
  get_storage()                → готове сховище
  get_note_or_404(2, storage)  → готова нотатка або 404
  get_note(note)               → відповідь
```

(The steps in the diagram mean: "ready storage", "ready note or 404", "response".)

This is a **dependency graph**. Here it looks like a chain, but in another route there can be several branches. For example, a route can ask both for a note and for the current user. FastAPI prepares the arguments of each function before calling it. The order in this example follows from who needs what, not from where the functions are placed in the file. The same chain with a call log is in [chapter 6 of the notes](../notes_tutorial/06_dependencies.md#sub-dependencies).

## 5. How to explain it from the point of view of architecture

| The function gets the object itself | A ready object is passed to the function |
|---|---|
| It knows whom to call to get the data. | It is enough for it to know how to use the passed value. |
| The choice of the data source is hidden in the body. | The source is decided by whoever prepares the argument. |
| To substitute it in a test you have to interfere with an internal call. | In ordinary Python a test can simply pass another argument; in FastAPI you can override the provider function. |

Here you can see **inversion of control (IoC)**: in FastAPI the framework calls our endpoint and manages the preparation of its arguments. And **dependency injection** is passing those ready arguments. It is possible without a framework too, as in `hello(get_message())`.

## 6. What to remember

- A **dependency** is what a function needs to do its work. In the FastAPI documentation this word also names the function that prepares the value, for example `get_message`.
- **Dependency Injection** means passing the needed value to a function from outside.
- **`Depends`** is a way to tell FastAPI what my function needs for its work and how to get it.
- A **dependency graph** is a scheme of who needs a value from whom. If `get_note_or_404` needs the result of `get_storage`, then `storage` is prepared first.

If you can explain why, after `client.get("/")`, the route got `message`, you already understand `Depends`. Next we will look at how this mechanism works in the notes when the dictionary is replaced with a database.

## Practice: notes in a database { #practice }

### Who finds the note if there is no search in the endpoint?

Olena opens a note from the list. Taras's app asks for `GET /notes/2`. In the response it expects a ready note or a `404`. But in the real endpoint, where the notes already lie in a database ([chapter 10 of the notes](../notes_tutorial/10_orm.md)), there is no SQL, and not even a `note_id` argument:

```python title="notes_app/routers/notes.py · endpoint (no docstring, no logging)"
@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note
```

(`Одна нотатка` means "One note".)

Where did `note` come from? The client did not send a record from the database. It sent a **number**. The server prepared the note before calling `get_note`.

That is the whole point: **a dependency is what a function needs for its work. Injecting a dependency means that it is handed over from outside.** In ordinary Python you would pass a ready note into `get_note(note)` yourself. In an HTTP application FastAPI calls the function, so through `Depends` we tell it where to take the argument. The `note: NoteDep` notation is exactly that agreement.

In the FastAPI documentation the word *dependency* often names the function itself, for example `get_session`. To avoid confusion, tell them apart: the **session** (a workplace for talking to the database) is what the code needs, **`get_session`** is the function that provides it, **`Depends(get_session)`** is the instruction to FastAPI to use this function.

### Three different things in one HTTP request

| Thing | In our request | Who is responsible for it |
|---|---|---|
| Input from the client | `2` in the path `/notes/2` | FastAPI takes the number from the path and checks the type. |
| Work before the endpoint | The session, the storage and the search for the note | FastAPI runs the functions named in `Depends`. |
| The endpoint's work | `return note` | The endpoint decides what to return. FastAPI builds JSON according to `Note`. |

An ordinary `limit=5` or `note_id=2` is input from the request. A SQLAlchemy session is an internal object of the server. They can meet in one search function, but they come from different places. That is why `/docs` has a field for the note number and no field "pass a database session".

### Reading the dependencies from the endpoint down to the database

Here are the related lines from the [`db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm) project: the files `db.py`, `storage.py` and `dependencies.py`. These are excerpts from existing code, not a new application.

```python title="notes_app · dependencies"
# db.py
SessionDep = Annotated[Session, Depends(get_session)]


# storage.py
def get_storage(session: SessionDep) -> NoteStorage:
    return NoteStorage(session)


# dependencies.py
StorageDep = Annotated[NoteStorage, Depends(get_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
```

1. **`note: NoteDep`** says: "give me the result of `get_note_or_404`". `NoteDep` is just a short name for `Annotated[Note, Depends(get_note_or_404)]`.
2. **`storage: StorageDep`** says: "to look for a note, first give me the storage". The storage knows how to read and write notes. For example, its `get` calls `self.session.get(NoteRow, note_id)`.
3. **`session: SessionDep`** says: "to create the storage, give me a session". The session is prepared by `get_session`. In the code we pass the function to `Depends(get_session)` without parentheses, so that FastAPI calls it, not us at import time.

Compare with section 4: the names `StorageDep` and `NoteDep` are the same, only **where** the storage comes from has changed. The endpoint did not even notice.

We read from top to bottom: *what the endpoint needs, and then what its dependencies need*. The work goes in the opposite direction:

```text
get_session → сесія → get_storage → сховище → get_note_or_404 → нотатка → get_note
```

(In words: session → storage → note.)

If the number is valid but there is no note, `get_note_or_404` stops the request with `404`: `get_note` is not called. If the number is not an integer, FastAPI does not call the search function with an invalid value and returns `422`.

### Where the session is opened and closed

Here is [`get_session` from `db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py) (without the logging lines):

```python title="notes_app/db.py · session"
def get_session(engine: EngineDep) -> Iterator[Session]:
    """For every request: a new session; after the response, close it (anything unsaved is rolled back)."""
    with Session(engine) as session:
        yield session
```

`with Session(engine)` creates a session. `engine` is the application's connection to the database, one for the whole time the server runs; another dependency, `get_engine`, prepares it. At `yield session` the function stops and hands the session to FastAPI. While the search and the route are working, the session is open. Then the dependency continues, and on leaving `with` the session is closed; unsaved changes are rolled back.

This is especially visible with `PATCH`: the endpoint changes the note's fields, but neither opens nor closes the session. The changes are saved (`commit`) by the storage itself, in its `update` method. And if you move `commit` into the dependency, after `yield`, a new question appears: will it make it before the client gets the response? That is where the [next chapter](dependencies_lifecycle.md#story) begins.

### Call a real route

From the repository root go to the `examples/notes_api/db_03_orm` folder. Leave the `DATABASE_URL` variable unset: then the notes will lie in an SQLite file next to the code, and on the first start the three initial notes will appear there.

```bash
cd examples/notes_api/db_03_orm
python -m pip install -r requirements.txt
fastapi dev
```

In another terminal:

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
$ curl http://127.0.0.1:8000/notes/99
{"detail":"Нотатку 99 не знайдено"}
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
```

(`Вивчити FastAPI` means "Learn FastAPI", `Нотатку 99 не знайдено` "Note 99 not found".)

The server console shows the whole chain:

```text
──► GET /notes/2
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=2)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (2,)
    ендпоінт get_note(note=Note(id=2, title='Вивчити FastAPI', done=False))
◄── 200 GET /notes/2 · 260.3 мс
    залежність get_session: закриваємо сесію

──► GET /notes/99
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=99)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (99,)
    залежність get_session: закриваємо сесію
◄── 404 GET /notes/99 · 27.7 мс

──► GET /notes/abc
    залежність get_session: відкрили сесію
    залежність get_session: закриваємо сесію
◄── 422 GET /notes/abc · 7.2 мс
```

(In the log, `залежність` means "dependency", `відкрили сесію` "opened a session", `закриваємо сесію` "closing the session", `параметри` "parameters", `ендпоінт` "endpoint", `мс` "ms".)

Compare `404` with `422`. In the first case the search worked, but there is no record. In the second the server did not get a valid number to search for: it managed to open and close the session, but ran no SQL.

In the [tests of this project](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/tests/test_main.py) every test gets its own empty database file. The sequence stays the same: the real route, the real storage, but a **separate test database**, not the working one. How to override the dependency itself is in [step 6](#overrides) below.

### Other dependencies of the notes: the user and the limit

- **The user as a value.** In [chapter 15](../notes_tutorial/15_auth.md#current-user) the dependency `get_current_user` reads the token and gives the endpoint a user. The storage receives it too and [shows only that user's notes](../notes_tutorial/16_owner.md#owner-storage): Olena does not see Taras's notes.
- **A check as a condition.** In [chapter 14](../notes_tutorial/14_rate_limit.md) the dependency `limit_writes` sits on the whole router. The endpoint does not need to get a value from it, it is enough that the check passes. If it does not pass, the route is not run.

## Separately: lab examples of the syntax

Below are small examples on the same notes, without a database. They isolate individual FastAPI rules. Come back here when you need to: parameters, a class, nested dependencies, a check, `yield`, overriding in tests.

### Why pass dependencies at all

Imagine you are checking how the API shows the list of notes. You need just two checked notes for this. But the function that reads the list opens the working database by itself. You want to check the function's behaviour, and you are forced to prepare a database too. Let's make it possible to give it another data source for the same work.

Let's separate two decisions. **The function decides what to do with the connection. Whoever calls it decides which connection to give.** Here the connection is a dependency: without it the function cannot do its work. To pass it from outside means to *inject the dependency*. In ordinary Python it is simply passing an argument.

### First, plain Python { #plain-python }

A function needs a database connection. Who opens it: the function itself or whoever calls it?

```python title="plain_deps.py"
class Connection:
    def __init__(self, name: str) -> None:
        self.name = name
        print(f"  відкрили {name}")

    def close(self) -> None:
        print(f"  закрили {self.name}")


# 1. The function gets the resource itself
def list_notes() -> list[str]:
    conn = Connection("postgres://прод")     # tightly bound to the real database
    try:
        return [f"нотатки з {conn.name}"]
    finally:
        conn.close()


# 2. The resource is passed from outside
def list_notes_injected(conn: Connection) -> list[str]:
    return [f"нотатки з {conn.name}"]


print("1. сама:"); print(" ", list_notes())
print("2. ззовні, у тесті — своя заміна:")
test_conn = Connection("тестова база")
print(" ", list_notes_injected(test_conn))
test_conn.close()
```

To run this example, save the block above to a file `plain_deps.py` and execute:

```bash
python plain_deps.py
```

Pay separate attention to the call itself: `list_notes_injected(test_conn)`. Here you pass the connection yourself. Next we will make an HTTP request and see who passes the argument instead of you.

```text
1. сама:
  відкрили postgres://прод
  закрили postgres://прод
  ['нотатки з postgres://прод']
2. ззовні, у тесті — своя заміна:
  відкрили тестова база
  ['нотатки з тестова база']
  закрили тестова база
```

(In the output, `сама` means "by itself", `ззовні, у тесті — своя заміна` "from outside, in a test your own substitute", `відкрили` "opened", `закрили` "closed", `нотатки з` "notes from", `прод` "prod", `тестова база` "test database".)

In the example `Connection` only imitates a connection: it opens nothing on the network, it just prints messages. Look at the second call. First the outer code creates `test_conn`, then passes it to `list_notes_injected`, and at the end closes it. The search itself does not decide where the connection came from. In the first variant there is not even anywhere to pass another connection: the choice is made inside the function.

??? question "Think: in the second variant the connection is opened and closed by whoever calls the function. Who calls endpoints in FastAPI?"
    Not us, but FastAPI itself. So it is also the one that has to pass dependencies to the endpoint. That is what `Depends` is for.

### The problem { #problem }

In the script we wrote `list_notes_injected(test_conn)` ourselves. In a web application the browser sends an HTTP request, and FastAPI calls the route function. The client can send a page number or a token, but it does not send the server's database connection. So where should FastAPI take the argument the function needs?

From the name or type of a parameter the framework cannot guess which database to open or how to determine the current user. We point it to a function that will prepare the needed value. That is exactly why `Depends` appears here.

### How FastAPI solves it { #mental-model }

**The endpoint asks, FastAPI gives.** The parameter `x: Annotated[T, Depends(get_x)]` means: "before calling the endpoint, call `get_x` and pass the result as `x`". In this notation `x` is the route's argument, `T` is the expected type, and `get_x` is the value provider. `Depends` gives FastAPI an instruction: **first prepare the value, then call the route with the ready argument**. If you call the route directly, as an ordinary Python function, you have to pass the argument yourself: the annotation fills in nothing.

Next we will take not a database connection but a simpler case: two routes that need the same search and pagination parameters. They come from the request address, FastAPI passes them to `common_parameters`, and only the result of this function reaches the route. In this example it is easy to follow all three roles: **the client sends data, the dependency prepares a value, the route uses it**.

### Step 1. Shared parameters of two endpoints { #first }

Taras asks for two lists: all notes (`/notes`) and only the done ones (`/done`). Both accept the same parameters: the search `search`, `skip`, `limit`. Writing them twice means making mistakes twice. Let's move them into one function:

```python
def common_parameters(search: str | None = None, skip: int = 0, limit: int = 10) -> dict:
    return {"search": search, "skip": skip, "limit": limit}


CommonsDep = Annotated[dict, Depends(common_parameters)]


@app.get("/notes")
def list_notes(commons: CommonsDep) -> dict:
    return {"notes": commons}


@app.get("/done")
def list_done(commons: CommonsDep) -> dict:
    return {"done": commons}
```

- `common_parameters` is an ordinary function with parameters, like an endpoint's. FastAPI reads its signature the same way as an endpoint's signature.
- `Depends(common_parameters)` means "call this function yourself". Note: **no parentheses** after the name. We pass the function, not the result of calling it.
- `CommonsDep = Annotated[dict, Depends(common_parameters)]` is an alias, so as not to repeat the notation in every endpoint. Python and mypy see the `dict` type, and FastAPI sees `Depends(...)`.

#### How to call these routes yourself

A full example is already in the repository. From the root of `news_hub`, in an environment with FastAPI and HTTPX, run it with the command:

```bash
python examples/fastapi_core/deps_basics_demo.py
```

And if you want to make **one request yourself**, create a file `try_depends.py` in the repository root:

```python title="try_depends.py"
from fastapi.testclient import TestClient

from examples.fastapi_core.deps_basics_demo import LOG, app

with TestClient(app) as client:
    LOG.clear()
    response = client.get("/notes", params={"search": "мол", "limit": 5})
    print(response.status_code, response.json())
    print("журнал:", LOG)
```

Run `python try_depends.py`. `client.get(...)` makes an HTTP request to the application without starting a separate server. You pass only `search` and `limit`. FastAPI itself calls `common_parameters` and passes the result into `list_notes`, which is why your call has no `commons` argument. Replace this line with `client.get("/done", params={"limit": "abc"})` and see what changes in the response and in the log.

??? question "Think: what will `GET /done?limit=abc` answer? Will `common_parameters` get to run?"
    ```text
       GET /notes?search=мол&limit=5  → 200 {'notes': {'search': 'мол', 'skip': 0, 'limit': 5}}
                                        журнал: ['common_parameters']
       GET /done                      → 200 {'done': {'search': None, 'skip': 0, 'limit': 10}}
                                        журнал: ['common_parameters']
       GET /done?limit=abc            → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
                                        журнал: []
    ```

    No. FastAPI checks the parameters of a dependency the same way as the parameters of an endpoint, and **before** calling the function: for `limit=abc` it is `422`, and the log is empty. The dependency gets only checked data.

#### Integration with OpenAPI { #openapi }

The `list_notes` endpoint has no `search`, `skip` or `limit` parameter in its signature. Does the documentation know about them?

```text
   OpenAPI: параметри /notes і /done
   /notes [('search', 'query'), ('skip', 'query'), ('limit', 'query')]
   /done  [('search', 'query'), ('skip', 'query'), ('limit', 'query')]
```

(The first line of the output means "OpenAPI: parameters of /notes and /done".)

It does. FastAPI walks through all the dependencies of an endpoint and adds their parameters to the API description. So in `/docs` the client sees `search`, `skip`, `limit` in both endpoints, and you wrote them once. The same goes for headers, the body and nested dependencies: everything a dependency requires from the request gets into OpenAPI.

!!! tip "Only grouping parameters? Use a model."
    If a dependency only collects and checks request fields, like `common_parameters`, the FastAPI documentation recommends something simpler, a parameter model: `commons: Annotated[Commons, Query()]` ([Path and query parameters → model](path_and_query.md#query-model)). This is exactly what Dmytro does in [chapter 6 of the notes](../notes_tutorial/06_dependencies.md#query-model): there `Pagination` is a model, not a dependency. Dependencies are needed where there is **logic**: an access check, a resource that has to be opened and closed, a computation.

### Step 2. A class as a dependency { #class }

`Depends` accepts anything that can be called. A class can be called too: `Pagination(...)` creates an object. Then the parameters of `__init__` become request parameters, and the endpoint gets a ready object with hints in the editor:

```python
class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10) -> None:
        self.skip, self.limit = skip, limit


@app.get("/v2/notes")
def list_notes_v2(page: Annotated[Pagination, Depends()]) -> dict:  # Depends() = Depends(Pagination)
    return {"skip": page.skip, "limit": page.limit}
```

```text
   GET /v2/notes?skip=20          → 200 {'skip': 20, 'limit': 10}
```

When the type and the dependency are the same class, you can write `Depends()` without an argument: FastAPI takes the class from the type.

### Step 3. A dependency that itself depends { #sub-dependencies }

Checking a user takes two steps: get the token from the header and check it. Each step is its own dependency, and the second asks for the first:

```python
def get_token(x_token: Annotated[str, Header()]) -> str:
    return x_token


def get_current_user(token: Annotated[str, Depends(get_token)]) -> str:
    if token != "secret":
        raise HTTPException(401, "невірний токен")
    return "olena"


UserDep = Annotated[str, Depends(get_current_user)]


@app.get("/me")
def me(user: UserDep, token: Annotated[str, Depends(get_token)]) -> dict:
    return {"user": user, "token_len": len(token)}
```

The `/me` endpoint asks for `get_token` **twice**: directly and through `get_current_user`. In the same `with TestClient(app) as client` call `client.get("/me", headers={"X-Token": "secret"})`. The token goes in a header of the HTTP request, not as an argument of `me(...)`.

??? question "Think: how many times will FastAPI call `get_token` for one request?"
    ```text
       GET /me (X-Token: secret)      → 200 {'user': 'olena', 'token_len': 6}
                                        журнал: ['get_token', 'get_current_user', 'ендпоінт /me']
       GET /me (X-Token: wrong)       → 401 {'detail': 'невірний токен'}
                                        журнал: ['get_token', 'get_current_user']
       GET /me (без заголовка)        → 422 [(['header', 'x-token'], 'Field required'), (['header', 'x-token'], 'Field required')]
                                        журнал: []
    ```

    (`невірний токен` means "invalid token", `ендпоінт` "endpoint", `без заголовка` "without the header".)

    Once. Within one request FastAPI remembers the result of a dependency and gives it to everyone who asks. So an expensive operation (a database query for the user) can be asked for from several places without extra work.

    With `401`: `get_current_user` raised `HTTPException`, and it never got to the endpoint. Without the header it is `422` before the dependencies are even called. The error appears twice in `detail` because two places in the signature ask for the `X-Token` header.

Dependencies form a **tree**: the endpoint is the root, its dependencies are branches, their dependencies are lower branches. FastAPI walks the tree from the bottom up for every request.

### Step 4. A check without a value: `dependencies=[...]` { #decorator }

Only a user with the correct token may delete a note. But the endpoint itself does not need the user's name. Then the dependency is put in the decorator:

```python
@app.delete("/notes/{note_id}", dependencies=[Depends(get_current_user)])
def delete_note(note_id: int) -> dict:
    return {"deleted": note_id}
```

A call through the previous `client`: `client.delete("/notes/3", headers={"X-Token": "secret"})`.

```text
   DELETE /notes/3 (secret)       → 200 {'deleted': 3}
                                    журнал: ['get_token', 'get_current_user', 'ендпоінт delete']
```

The dependency ran before the endpoint, as before, but nobody receives its value. The check is visible right in the decorator, and it cannot be "forgotten" inside the function.

#### Four levels { #levels }

The same dependency function works at four levels:

| Level | Notation | What for |
|---|---|---|
| an endpoint parameter | `x: Annotated[T, Depends(get_x)]` | the endpoint needs the value |
| the operation decorator | `@app.get(..., dependencies=[Depends(check)])` | only a check, the value is not needed |
| a router | `APIRouter(prefix="/admin", dependencies=[Depends(router_check)])` | all routes of a module: for example, everything under `/admin` is for admins only |
| the application | `FastAPI(dependencies=[Depends(audit)])` | every endpoint: audit, an API key for the whole service |

An example where three levels work at once: the application, a router and a class dependency from [step 2](#class):

```python title="ex_levels.py"
app = FastAPI(dependencies=[Depends(audit)])                          # every request
router = APIRouter(prefix="/admin", dependencies=[Depends(router_check)])


class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10):
        self.skip, self.limit = skip, limit


@router.get("/stats")
def stats(p: Annotated[Pagination, Depends()]) -> dict:              # Depends() = Depends(Pagination)
    return {"skip": p.skip, "limit": p.limit, "log": LOG}


@app.get("/notes")
def list_notes() -> dict:
    return {"log": LOG}


app.include_router(router)
```

```text
GET /notes                → {'log': ['audit']}
GET /admin/stats?skip=5   → {'skip': 5, 'limit': 10, 'log': ['audit', 'router_check']}
GET /admin/stats?limit=x  → 422
```

The application dependency ran everywhere, the router dependency only under `/admin`, and FastAPI checked an error in a class parameter the same way as a function parameter.


### Step 5. Open, hand over, clean up: `yield` { #yield }

Some resources have to be not only created but also closed: a database connection, a file. A dependency with `yield` does this in one place:

```python
def get_db() -> Iterator[str]:
    LOG.append("відкрили з'єднання")
    try:
        yield "db-1"
    finally:
        LOG.append("закрили з'єднання")


@app.get("/count")
def count(db: Annotated[str, Depends(get_db)]) -> dict:
    ...
```

```text
   GET /count                     → 200 {'db': 'db-1', 'count': 3}
                                    журнал: ["відкрили з'єднання", 'ендпоінт працює з db-1', "закрили з'єднання"]
```

(`відкрили з'єднання` means "opened a connection", `ендпоінт працює з db-1` "the endpoint is working with db-1", `закрили з'єднання` "closed the connection".)

The code before `yield` is preparation, the endpoint gets the value after `yield`, and the code after `yield` is cleanup, when the endpoint has finished. `try/finally` guarantees the cleanup even when the endpoint failed with an exception.

??? question "Think: the cleanup runs after the endpoint. But before the client has got the response, or after?"
    By default, **after** the response. For closing a file this is good: the client does not wait. But for a database `COMMIT` it is dangerous: the client gets `201`, and the `COMMIT` may fail only afterwards. How this is controlled with the `scope` parameter is in the next chapter: [Dependencies: lifetime and limits](dependencies_lifecycle.md#yield-timing).

### Step 6. Overriding in tests { #overrides }

Testing `/me` with a real token check is inconvenient. A dependency can be overridden without touching a single endpoint:

```python
app.dependency_overrides[get_current_user] = lambda: "тестовий користувач"
```

```text
   GET /me (без перевірки токена) → 200 {'user': 'тестовий користувач', 'token_len': 8}
                                    журнал: ['get_token', 'ендпоінт /me']
```

(`тестовий користувач` means "test user", `без перевірки токена` "without the token check".)

`get_current_user` is not in the log: FastAPI called the substitute instead of it. And `get_token` stayed, because the endpoint also asks for it directly. After the test the override is removed: `app.dependency_overrides.clear()`. How to do this in fixtures is in [Testing FastAPI](../07_testing/testing_fastapi.md).

### All together: the log of one request { #all-together }

Now an example where everything works at once: four dependencies, namely a key check, a connection with `yield`, pagination and a note storage which itself depends on the connection and the pagination:

```python title="ex_deps.py"
from collections.abc import Iterator
from typing import Annotated
from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()
log: list[str] = []


def get_connection() -> Iterator[str]:
    log.append("відкрили з'єднання")
    try:
        yield "conn-1"
    finally:
        log.append("закрили з'єднання")


def pagination(skip: int = 0, limit: int = 10) -> dict[str, int]:
    log.append("pagination")
    return {"skip": skip, "limit": min(limit, 100)}


def verify_key(x_api_key: Annotated[str, Header()]) -> str:
    if x_api_key != "secret":
        raise HTTPException(401, "невірний ключ")
    return x_api_key


Conn = Annotated[str, Depends(get_connection)]
Page = Annotated[dict[str, int], Depends(pagination)]


def get_storage(conn: Conn, page: Page) -> str:   # a dependency that has dependencies of its own
    log.append(f"get_storage({conn})")
    return f"сховище на {conn}, {page}"


@app.get("/notes", dependencies=[Depends(verify_key)])
def list_notes(storage: Annotated[str, Depends(get_storage)], page: Page) -> dict:
    log.append("ендпоінт")
    return {"storage": storage, "page": page}
```

To reproduce this example separately, save the previous block as `ex_deps.py`. Under the imports add `from fastapi.testclient import TestClient`, and at the end of the file add the block with calls below. Run `python ex_deps.py`.

Four requests and the call log after each:

```python
c = TestClient(app)
r = c.get("/notes", params={"limit": 500}, headers={"X-API-Key": "secret"})
print(r.status_code, r.json()); print(log)
log.clear(); r = c.get("/notes", headers={"X-API-Key": "wrong"}); print(r.status_code, r.json(), log)
log.clear(); r = c.get("/notes"); print(r.status_code, r.json()["detail"][0]["loc"], log)
app.dependency_overrides[get_connection] = lambda: "fake-conn"
log.clear(); print(c.get("/notes", headers={"X-API-Key": "secret"}).json()["storage"], log)
```

```text
200 {'storage': "сховище на conn-1, {'skip': 0, 'limit': 100}", 'page': {'skip': 0, 'limit': 100}}
["відкрили з'єднання", 'pagination', 'get_storage(conn-1)', 'ендпоінт', "закрили з'єднання"]
401 {'detail': 'невірний ключ'} []
422 ['header', 'x-api-key'] ["відкрили з'єднання", 'pagination', 'get_storage(conn-1)', "закрили з'єднання"]
сховище на fake-conn, {'skip': 0, 'limit': 10} ['pagination', 'get_storage(fake-conn)', 'ендпоінт']
```

(`сховище на conn-1` means "storage on conn-1", `невірний ключ` "invalid key".)

The first request step by step:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1 ["1 · dependencies=[...] first"]
        direction LR
        a1["verify_key<br>X-API-Key=secret"] --> a2["ok"]
    end
    subgraph T2 ["2 · the tree for get_storage"]
        direction LR
        b1["get_connection<br>before yield"] --> b2["conn-1"]
        b3["pagination<br>limit=500 → 100"] --> b4["{'skip': 0, 'limit': 100}"]
        b2 --> b5["get_storage(conn-1, page)"]
        b4 --> b5
    end
    subgraph T3 ["3 · page for the endpoint"]
        direction LR
        c1["pagination is already<br>in the request cache"] --> c2["the same dict"]
    end
    subgraph T4 ["4 · endpoint and response"]
        direction LR
        d1["list_notes(storage, page)"] --> d2["200 JSON"] --> d3["get_connection<br>after yield: closed"]
    end
    T1 --> T2 --> T3 --> T4

    class a1,b1,b3,b5,c1,d1 step
    class a2,b2,b4,c2 decision
    class d2 success
    class d3 warning
```

What the log shows:

| Observation | Where it is visible |
|---|---|
| `pagination` is called **once**, although both `get_storage` and the endpoint ask for it | there is one `'pagination'` in the log: within a request the result of a dependency is cached |
| the code after `yield` runs **after** the endpoint | `"закрили з'єднання"` is the last entry |
| the decorator's `dependencies=[...]` run first | on `401` the log is empty: `verify_key` failed before the other dependencies |
| on `422` the other dependencies **have already run** | without the header: the connection was opened and closed, the endpoint was not called |
| the override removed the real dependency completely | with `dependency_overrides` the log has neither `відкрили` nor `закрили` |

The last two rows matter in practice. A validation error does not cancel the dependencies that have already run, so a `yield` dependency must clean up after itself in `finally` or in `with`. And an override works at the level of a function: you replaced `get_connection`, and `get_storage` receives the fake without even knowing it.

### A resource for the whole time the server runs { #lifespan }

A dependency lives for one request. A connection pool, an HTTP client, a machine learning model have to live while the server is running: created once at startup, closed at shutdown. For this there are `lifespan` and lifespan dependencies `Depends(..., scope="lifespan")`: [Dependencies: lifetime and limits](dependencies_lifecycle.md#lifespan).

### Later, in the news project { #news-hub }

The news aggregator is Dmytro's next, bigger project ([how to move on to it](../notes_tutorial/next.md)). The same chain is there, only with other names and with `async`. If you have not got to the news yet, you can skip this subsection.

!!! tip "Interactive diagram"
    [The path of one request in FastAPI: middleware, router, dependencies, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

The browser asks for `GET /api/news/42`, and in the endpoint of [step 3](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) there is again no SQL and no number:

```python title="news_hub/api.py · endpoint"
@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина за id",
         description=GET_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def get_news(row: RowDep) -> NewsRow:
    return row
```

(`Одна новина за id` means "One news item by id".)

The note became a news item, `NoteDep` became `RowDep`, the storage became a **repository** (an object with operations "find a news item", "return a list"):

```python title="news_hub/api.py · dependencies"
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]

def get_repo(session: SessionDep) -> NewsRepository:
    return NewsRepository(session)

RepoDep = Annotated[NewsRepository, Depends(get_repo)]

async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
```

```text
get_db → сесія → get_repo → репозиторій → get_news_or_404 → новина → get_news
```

(The chain reads: session → repository → news item. In the code above, `id новини в базі` means "the news item's id in the database" and `новини {news_id} немає` "there is no news item {news_id}".)

The main difference is in [`get_db` from `db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py):

```python title="news_hub/db.py · session"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: one session (and one transaction) per HTTP request.

    The endpoint finished without an exception → COMMIT; an exception → ROLLBACK; the session is closed in any case.
    """
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

In the notes the storage did the `commit`. Here the dependency itself does it: after success it saves the transaction with `commit`, after an exception it undoes it with `rollback`, and on leaving `async with` the session is closed. The `PATCH` endpoint changes the news item's fields, but does not close the session and does not commit the transaction itself. `scope="function"` makes the dependency finish **before the response is sent**. If saving fails, the client will not receive a message about a success that in fact did not happen. Details are in the [chapter on a session per request](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

**To call this route**, go from the repository root to `steps/03_sqlalchemy_alembic`. In a local learning environment leave `DATABASE_URL` unset, to use an SQLite file and not connect to another database.

```bash
cd steps/03_sqlalchemy_alembic
python -m pip install -r requirements.txt
python -m alembic upgrade head
fastapi dev
```

In the [local Swagger UI](http://127.0.0.1:8000/docs) run `POST /api/scrape` with the body `{"source": "snapshot"}`: this loads the saved news into the local database without going to the news site. Then make `GET /api/news?limit=1`, copy the `id` from the response and call `curl "http://127.0.0.1:8000/api/news/42"` with your number. `404` and `422` here are the same as in the notes.

Three more dependencies that the notes did not have, or had in a simpler form:

- **A scraper as a resource.** In the same step `get_scrapers` gives the collection route a dictionary of available scrapers. A test can substitute a function that returns prepared news without going to the site. The idea is the same as with the session: the route receives a tool from outside.
- **An access check as a condition.** In [step 8](../tutorials/08_security/admin_jwt.md) `Depends(require_admin)` is attached to a protected route through `dependencies=[AdminDep]`. Here the route does not need to get the admin's name, it is enough that the check passes. If it does not pass, the route is not run.
- **The session in tests.** In the [tests of this step](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py) `get_db` is overridden with a test session: the real route, the real repository, but a separate test database.

All the dependencies of the project, step by step:

| Dependency | Step | What it gives |
|---|---|---|
| `StoreDep` → `get_store` | [1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) | one `NewsStore` for the whole time of work: `Depends(get_store, scope="lifespan")` |
| `get_scrapers` | 1 | a dictionary of scrapers; in tests, a fake without the network |
| `SessionDep` → `get_db` with `yield` | [3](../tutorials/03_sqlalchemy_alembic/index.md) | a database session per request: `commit` after success, `rollback` on error ([lifetime](dependencies_lifecycle.md#yield-timing)) |
| `RowDep` → `get_news_or_404` | [3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md) | a news item by `news_id` or `404`, before the endpoint |
| `get_llm_client` | [7](../tutorials/07_llm_api/index.md) | an LLM client; in tests, `FakeLLM` |
| `AdminDep` in `dependencies=[AdminDep]` | [8](../tutorials/08_security/index.md) | a JWT check: `401` / `403` before the endpoint |

### Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `Depends(get_storage())` with parentheses | the function is called once at import, not for every request: `TypeError` if it needs arguments | `Depends(get_storage)` |
| `storage = Depends(get_storage)` without `Annotated` | it works, but the dependency sits where the default value belongs and cannot be moved into an alias | `storage: Annotated[NoteStorage, Depends(get_storage)]` or `StorageDep` |
| a global variable instead of a dependency | tests see each other's data, substitution only with `monkeypatch` | a dependency + `dependency_overrides` |
| cleanup after `yield` without `try/finally` | on an exception the resource is not closed | `try: yield x` / `finally: close()` or `with` |
| forgot `app.dependency_overrides.clear()` | an override from one test leaks into others | clear it in a fixture after `yield` |
| a dependency only groups request parameters | an extra layer | a parameter model with `Query()` |

### Debugging { #debugging }

- Add a temporary call log, like `log` above: it shows the order, the caching and whether the cleanup is called.
- `/openapi.json` shows the parameters of dependencies as parameters of the endpoint (`skip`, `limit`, the header `x-api-key`). From there you can see what the client has to send.
- `AttributeError: 'State' object has no attribute ...` in a test means that `lifespan` did not start: you need `with TestClient(app)`.

### Security { #security }

- Do access checks with dependencies: `dependencies=[Depends(verify_key)]` or on the whole router. They run before the endpoint, and you cannot "forget" them inside a function.
- Compare secrets with `hmac.compare_digest`, not `==`, so that the comparison time does not hint at how many characters matched. In the example above `!=` is used for simplicity; News Hub does not do that ([step 8](../tutorials/08_security/index.md)).
- `dependency_overrides` is only for tests. In production code, an override of an access check is a hole.

### Check yourself { #questions }

1. What does `x: Annotated[T, Depends(get_x)]` mean? Why is `get_x` written without parentheses?
2. The endpoint has no `limit` parameter, yet `/docs` shows it. Where does it come from?
3. A dependency is needed by two other dependencies in one request. How many times will it run?
4. How does `user: UserDep` in the parameters differ from `dependencies=[Depends(get_current_user)]`?
5. Why was the connection still opened on `422` in the "all together" example?
6. What should you override in a test so that the notes API does not touch the real database?
7. How do you apply a check to all routes under `/admin` without adding it to each one?

??? success "Answers"

    1. Before calling the endpoint, call `get_x` and pass the result as `x`; `T` is the type for mypy and `/docs`. No parentheses, because we pass the function itself: FastAPI will call it for every request.
    2. From a dependency: FastAPI adds the parameters of all the endpoint's dependencies to its description in OpenAPI.
    3. Once: within a request the result is cached.
    4. In the parameters the endpoint receives the value (the user's name). In `dependencies=[...]` the dependency is only run, as a check, and the value is passed to nobody.
    5. FastAPI first computes all dependencies and parameters, collects the errors and only then answers `422`. That is why a `yield` dependency has to clean up in `finally`.
    6. Whatever gives the database: `app.dependency_overrides[get_session]` (or `get_storage`), a function that returns a test session or a storage with a few notes. Likewise in the news project `app.dependency_overrides[get_scrapers]` is a dictionary with fake scrapers, so that the aggregator does not go to the network.
    7. `APIRouter(prefix="/admin", dependencies=[Depends(check)])`: in detail in the chapter [A Bigger Application](routers.md).

### What's next { #next }

[FastAPI Lifespan and Depends with yield: When Cleanup Runs](dependencies_lifecycle.md): when exactly the cleanup after `yield` runs, resources for the whole time the server runs, and a limit on simultaneous calls.

**Deeper.** In the book "Architecture and Patterns in Python": [Composition Root](https://nikoriak.dev/python-architecture-patterns/en/architecture/composition_root/), where to assemble dependencies when there is no framework.

**Sources:** FastAPI — [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) (the section "Integrated with OpenAPI"), [Classes as Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/classes-as-dependencies/), [Sub-dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/sub-dependencies/), [Dependencies in path operation decorators](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-in-path-operation-decorators/), [Global Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/global-dependencies/), [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/).
