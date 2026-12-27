---
title: "FastAPI Path vs Query Parameters, with Examples"
description: "Path vs query parameters in FastAPI: how it tells them apart, Path and Query rules, optional parameters, lists, route order and a filter model, with real output."
---

# FastAPI Path vs Query Parameters, with Examples

**In short.** A path parameter stands in the address itself and says **what** to open: `/notes/2`. A query parameter comes after `?` and says **how** to show it: `?max_chars=7`. FastAPI tells them apart by name: if the route has `{note_id}`, it is a path parameter, otherwise a query one. A default value makes a query parameter optional.

> **What you will take away from this chapter.** You will learn to read a request's address the way FastAPI reads it: which part of it is the path, which is the query string after `?`, and how FastAPI decides where to put each value. First we will call an ordinary Python function by hand, then pass the same arguments through a URL and add rules with `Path` and `Query`. Further down there are separate lab examples, including a filter model. The code for the lab part: [`examples/fastapi_core/path_query_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/path_query_demo.py). Run it with `python path_query_demo.py`, versions: FastAPI 0.168.4.

## 1. What exactly does the client send?

Taras's widget shows note #2 and wants to see only the first 7 characters of the title: the small screen cannot fit more. For this the notes API receives:

```http
GET /notes/2?max_chars=7 HTTP/1.1
```

Find the `?` sign in the address. On the left is the **path** `/notes/2`: it says which note we are opening. On the right is the **query parameter** `max_chars=7`: it specifies how to return the result. Change `2` to `3`, and you are asking for another note. Change only `7` to `15`, and you are asking for another view of the same note.

These are the roles in **this** API. The `?` sign by itself does not mean that the parameter can be left out. Whether it is required is decided by the endpoint's contract.

## 2. Let's start with an ordinary function

In Python we could pass both arguments by hand:

```python
def get_note(note_id: int, max_chars: int = 20) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}


print(get_note(note_id=2, max_chars=7))
print(get_note(note_id=2))
```

The first call gives `{'note_id': 2, 'max_chars': 7}`, the second `{'note_id': 2, 'max_chars': 20}`. This function does not look for notes yet: it returns the arguments, so that you can see what it received. In Python the source of the arguments is clear: we passed them ourselves.

## 3. How does FastAPI fill in the same arguments?

In a web application, FastAPI will make the call. Let's add a route to the same function:

```python title="params_app.py"
from fastapi import FastAPI

app = FastAPI()


@app.get("/notes/{note_id}")
def get_note(note_id: int, max_chars: int = 20) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}
```

First FastAPI compares the path `/notes/2` with the template `/notes/{note_id}`. The name `note_id` is in curly braces, so the argument is taken **from the path**. The name `max_chars` is not in the template; for a simple parameter like this, FastAPI looks for the value **after `?`**. Both values arrive as text, but the `int` annotations tell how to convert them.

When the preparation succeeds, you can picture the call as `get_note(note_id=2, max_chars=7)`. You do not have to split the URL into parts yourself.

### Make a request yourself

Save the application to `params_app.py`. Next to it, create `try_params.py` and run `python try_params.py` in an environment with FastAPI and HTTPX:

```python title="try_params.py"
from fastapi.testclient import TestClient

from params_app import app

with TestClient(app) as client:
    response = client.get("/notes/2", params={"max_chars": 7})
    print(response.status_code, response.json())
```

You will see `200 {'note_id': 2, 'max_chars': 7}`. Replace the line with the call with `client.get("/notes/2")`, and you get `max_chars=20`. And without a number, at `/notes`, this little application returns `404`: the template `/notes/{note_id}` requires one more path segment.

## 4. Then why `Path()` and `Query()`?

In the first version `/notes/0?max_chars=5000` goes through. For Python both numbers are fine, but for our API they are not acceptable. So now let's describe the rules: the number must be positive, the title length from 1 to 100. **Replace the previous contents of `params_app.py`** with:

```python title="params_app.py · with limits"
from typing import Annotated

from fastapi import FastAPI, Path, Query

app = FastAPI()


@app.get("/notes/{note_id}")
def get_note(
    note_id: Annotated[int, Path(ge=1)],
    max_chars: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict:
    return {"note_id": note_id, "max_chars": max_chars}
```

In these examples FastAPI already knows where to look for both values. `Path(ge=1)` and `Query(ge=1, le=100)` add **constraints**, and `= 20` remains an ordinary default value.

| Call through `client` | What happens |
|---|---|
| `client.get("/notes/2", params={"max_chars": 7})` | `200`, both arguments are passed. |
| `client.get("/notes/2")` | `200`, FastAPI filled in `20`. |
| `client.get("/notes/0")` | `422`, `loc` will be `["path", "note_id"]`. |
| `client.get("/notes/2", params={"max_chars": 5000})` | `422`, `loc` will be `["query", "max_chars"]`. |

Now one field is enough to diagnose the error: `path` means the check failed in the path itself; `query` means the value after `?` did not fit. `422` speaks about invalid input. In a real API, a valid number that is not among the notes gives `404` ([chapter 2 of the notes](../notes_tutorial/02_reading.md#not-found)); our teaching route does not read notes.

## 5. Who provides the value, and how not to confuse it with `Depends`

In the [notes API](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_12_project/notes_app/routers/notes.py) `GET /notes/2` has the path parameter `note_id`. And `GET /notes?limit=5&done=false` takes `limit` and `done` from the query string. Both of them are **optional** there: they have default values in the signature. Without one, a parameter after `?` would become **required**; there is such an example below, in [step 2](#required).

Ask yourself about each argument: **who provides it?** `note_id` and `limit` are sent by the client. The `storage` that holds the notes is prepared by the server through [`Depends`](dependencies.md). You do not need to explain how the storage works to answer where `limit` is in the URL.

## Lab examples: a screen with a list of notes { #story }

The widget works. Now Taras is making the app's main screen. He needs to show one note by its number and the list of notes in pages: Olena already has a few dozen of them.

Taras asks: "How do I ask for note number 2? And how for the second page of the list, 10 notes per page?"

??? question "Think: in the address `https://notes.example/notes/2?max_chars=7`, where is the note number and where is the client's wish?"
    `/notes/2` is the **path**: the address of the note itself, like a flat number. `2` here is part of the address, without it this is a different address.

    `?max_chars=7` is the **query string**: a wish added to the same address, like "the title, please, in short". It may be absent, and the address stays the same.

This distinction is the main thing in the chapter. Everything else is the details of how FastAPI works with it.

## Step 1. A path parameter { #path }

The simplest endpoint: the note number is part of the address.

```python
@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    return {"note_id": note_id, "type": type(note_id).__name__}
```

`{note_id}` in the path means "a variable part goes here". The function argument with the **same name** gets its value.

??? question "Think: text comes from the address. What will the function get for `/notes/2`: the string `"2"` or the number `2`? And what happens at `/notes/abc`?"
    ```text
       GET /notes/2                           → 200 {'note_id': 2, 'type': 'int'}
       GET /notes/abc                         → 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    At `/notes/2` the function got a **number**: the annotation `note_id: int` tells FastAPI to convert the text to `int`. At `/notes/abc` the conversion failed, and the client got `422` before the function was even called. `loc: ['path', 'note_id']` says **where** the error is: in the path, in the `note_id` parameter.

Remember the shape of `loc`: the first word is **where** FastAPI expected the value from (`path`, `query`, `body`, `header`). Further on in the chapter you will see all the options.

### Constraints for the path: `Path` { #path-validation }

A note number of `0` or `-5` is also a number, but there are no notes with such numbers. The rule "from 1" is written next to the type:

```python
from typing import Annotated
from fastapi import Path


@app.get("/v2/notes/{note_id}")
def get_note_v2(note_id: Annotated[int, Path(ge=1, description="номер нотатки, від 1")]) -> dict:
    return {"note_id": note_id}
```

```text
   GET /v2/notes/0                        → 422 [(['path', 'note_id'], 'Input should be greater than or equal to 1')]
   GET /v2/notes/2                        → 200 {'note_id': 2}
```

`Annotated[int, Path(ge=1)]` reads as "type `int`, plus a note for FastAPI: this is a path, and the number is at least 1". `ge` means greater or equal, "not less than". Its pair is `le`, less or equal, "not more than"; there are also `gt` and `lt`, strictly greater and strictly less. (The `description` in the code means "note number, from 1".)

!!! note "Why `Annotated`"
    The FastAPI documentation recommends writing rules exactly this way: the type and the rules in `Annotated[...]`, the default value as an ordinary Python value after `=`. The old form `note_id: int = Path(ge=1)` also works, but it puts the rule where the default value belongs. In detail: [Type annotations → `Annotated`](../02_typing_and_pydantic/type_hints.md).

## Step 2. Query string parameters { #query }

Now the list in pages. The page number is not part of the list's address, it is a wish. So it goes into the query string:

```python
@app.get("/notes")
def list_notes(skip: int = 0, limit: int = 10) -> list[dict]:
    return NOTES[skip: skip + limit]
```

There is no `{skip}` or `{limit}` in the path `/notes`. So FastAPI looks for them after `?`.

??? question "Think: what will the server answer to each of the four requests? Especially to the last one, with the typo `limti`."
    ```text
       GET /notes                             → 200 [{'id': 1, 'title': 'Купити молоко', ...}, {'id': 2, 'title': 'Вивчити FastAPI', ...}, {'id': 3, 'title': 'Подзвонити мамі', ...}]
       GET /notes?skip=1&limit=1              → 200 [{'id': 2, 'title': 'Вивчити FastAPI', 'done': False}]
       GET /notes?limit=abc                   → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
       GET /notes?limti=1                     → 200 [{'id': 1, ...}, {'id': 2, ...}, {'id': 3, ...}]
    ```

    - Without parameters the default values applied: `skip=0`, `limit=10`.
    - `limit=abc` gives `422`, and now `loc` starts with `query`.
    - `limti=1` gives **no error at all**. FastAPI simply ignores unknown parameters, so the typo silently meant "no limit". How to fix this is in [step 6](#query-model).

(The note titles in the output are "Купити молоко" ("Buy milk"), "Вивчити FastAPI" ("Learn FastAPI") and "Подзвонити мамі" ("Call mum").)

### Required, optional, yes/no { #required }

The default value decides whether a parameter is required:

```python
@app.get("/search")
def search(q: str, done: bool | None = None, exact: bool = False) -> dict:
    return {"q": q, "done": done, "exact": exact}
```

| Form | What it means |
|---|---|
| `q: str` | no default value → **required** |
| <code>done: bool &#124; None = None</code> | optional; not passed means `None`, that is "don't care", not "not done" |
| `exact: bool = False` | optional; FastAPI understands `true`/`false`, `1`/`0`, `yes`/`no`, `on`/`off` |

```text
   GET /search?q=молоко                   → 200 {'q': 'молоко', 'done': None, 'exact': False}
   GET /search                            → 422 [(['query', 'q'], 'Field required')]
   GET /search?q=молоко&done=false&exact=yes → 200 {'q': 'молоко', 'done': False, 'exact': True}
   GET /search?q=молоко&exact=maybe       → 422 [(['query', 'exact'], 'Input should be a valid boolean, unable to interpret input')]
```

??? question "Think: why is it not enough to write `done: bool | None` for `done`, without `= None`?"
    Because it is the **default value** that decides whether a parameter is required, not the type. `bool | None` only says "the value may be `None`". Without `= None` the parameter stays required: the client must pass it. The same rule applies in Pydantic models: [Pydantic BaseModel: Field, model_validate and model_dump](../02_typing_and_pydantic/pydantic_models.md).

## Step 3. Rules for the query string: `Query` { #query-validation }

Taras accidentally asked for `?limit=500`, and the server returned all the notes at once. A search by one letter, `?search=м`, also finds almost everything. We need limits. They are written the same way as for the path, only with `Query` instead of `Path`:

```python
@app.get("/v2/notes")
def list_notes_v2(
    search: Annotated[str | None, Query(min_length=2, max_length=50)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 10,
    sort: Literal["id", "title"] = "id",
) -> list[dict]:
    ...
```

- `limit: Annotated[int, Query(ge=1, le=100)] = 10`: three parts from left to right: the **type** `int`, the **rules** `Query(ge=1, le=100)`, the **default value** `10`.
- `Literal["id", "title"]` means "only one of these values": sort by number or by title. A list of options does not need a separate `Query`: the rule is already in the type.

```text
   GET /v2/notes?search=м                 → 422 [(['query', 'search'], 'String should have at least 2 characters')]
   GET /v2/notes?limit=500                → 422 [(['query', 'limit'], 'Input should be less than or equal to 100')]
   GET /v2/notes?sort=color               → 422 [(['query', 'sort'], "Input should be 'id' or 'title'")]
   GET /v2/notes?search=ити&sort=title    → 200 [{'id': 2, 'title': 'Вивчити FastAPI', 'done': False}, {'id': 1, 'title': 'Купити молоко', 'done': False}, {'id': 3, 'title': 'Подзвонити мамі', 'done': True}]
```

??? question "Think: we wrote the rules only in the code. How will Taras find out that `limit` cannot be greater than 100?"
    From the documentation, which FastAPI builds from those same rules. Here is how it described the parameters in `/openapi.json` (and therefore in `/docs`):

    ```text
       search in=query required=False schema={'anyOf': [{'type': 'string', 'minLength': 2, 'maxLength': 50}, {'type': 'null'}], 'title': 'Search'}
       limit  in=query required=False schema={'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, 'title': 'Limit'}
       sort   in=query required=False schema={'enum': ['id', 'title'], 'type': 'string', 'default': 'id', 'title': 'Sort'}
    ```

    `le=100` became `maximum: 100`, `Literal` became `enum`. The check and the documentation are one piece of code, so they cannot drift apart. In detail: [OpenAPI](openapi.md).

What else `Query` (and `Path`) can do: `pattern` is a regular expression for a string, `description` is a text in `/docs`, `alias` is another name in the address (`Query(alias="max-chars")`, if a name with a hyphen cannot be a Python variable name), `deprecated=True` marks the parameter as outdated.

## Step 4. Several values of one parameter { #list }

Olena marked two notes on the screen, and Taras wants to fetch them in one request: `?note_id=1&note_id=3`. For this the type is a list, and `Query()` is required: without it FastAPI would decide that the list is the request body.

```python
@app.get("/pick")
def pick_notes(note_id: Annotated[list[int], Query()] = []) -> dict:
    return {"note_id": note_id, "titles": [n["title"] for n in NOTES if n["id"] in note_id]}
```

```text
   GET /pick?note_id=1&note_id=3          → 200 {'note_id': [1, 3], 'titles': ['Купити молоко', 'Подзвонити мамі']}
   GET /pick                              → 200 {'note_id': [], 'titles': []}
```

FastAPI converted each list element to `int` separately, just like a single parameter.

`= []` is usually dangerous in Python: one list for all calls. FastAPI copies the default value for each request, so here it is safe.

## Step 5. The order of routes { #route-order }

Taras asks for a counter for the main screen: how many notes there are in total and how many are done. Dmytro added a `/notes/stats` endpoint next to the existing `/notes/{note_id}`:

```python
@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    return {"note_id": note_id, "type": type(note_id).__name__}


@app.get("/notes/stats")                   # declared AFTER
def notes_stats() -> dict:
    return {"total": len(NOTES), "done": sum(n["done"] for n in NOTES)}
```

??? question "Think: what will Taras get from `GET /notes/stats`?"
    ```text
       GET /notes/stats                       → 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer')]
    ```

    Routes are checked **in the order they are declared**, and the first match wins. `/notes/stats` matched the template `/notes/{note_id}` with `note_id="stats"`. Then FastAPI tried to convert `"stats"` to `int` and answered `422`. It never got to the `notes_stats` function.

The cure is to declare fixed paths **before** paths with parameters:

```python
@app.get("/notes/stats")                   # the fixed one goes first
def notes_stats() -> dict: ...


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict: ...
```

```text
   GET /notes/stats                       → 200 {'total': 3, 'done': 1}
   GET /notes/2                           → 200 {'note_id': 2}
```

## Step 6. Many parameters, one model { #query-model }

There are more and more filters: search, page, "done", sorting. Each one is a separate function parameter. And FastAPI still silently ignores the typo `limti`.

The FastAPI documentation recommends gathering related query parameters into a **Pydantic model** and marking it with `Query()`:

```python
class NoteFilter(BaseModel):
    model_config = {"extra": "forbid"}     # unknown parameter → 422, not silence

    search: str | None = Field(default=None, min_length=2)
    skip: int = Field(default=0, ge=0)
    limit: int = Field(default=10, ge=1, le=100)


@app.get("/v3/notes")
def list_notes_v3(f: Annotated[NoteFilter, Query()]) -> dict:
    return f.model_dump()
```

```text
   GET /v3/notes?search=мол&skip=1        → 200 {'search': 'мол', 'skip': 1, 'limit': 10}
   GET /v3/notes?limti=5                  → 422 [(['query', 'limti'], 'Extra inputs are not permitted')]
```

The address has not changed for the client: `?search=мол&skip=1`, without any `f.`. Something else changed: the rules live in one class, it can be used in several endpoints, and `extra="forbid"` finally catches typos. The same kind of model, `Pagination`, is in [chapter 6 of the notes](../notes_tutorial/06_dependencies.md#query-model).

??? question "Think: then why not always turn on `extra="forbid"`?"
    Because an unknown parameter is not always a mistake. Clients and proxies sometimes add their own: advertising tags (`?utm_source=...`), "cache busters" (`?_=1734...`). A strict model would answer them with `422`. Turn on `forbid` where the clients are yours and a typo costs more than compatibility.

## Headers and cookies work the same way { #headers }

A value can come from somewhere other than the address. A header and a cookie are declared the same way, only with a different note, `Header()` or `Cookie()`:

```python
@app.get("/h")
def h(x_api_key: Annotated[str, Header()], session: Annotated[str | None, Cookie()] = None) -> dict:
    return {"x_api_key": x_api_key, "session": session}
```

(The text in brackets in the output below, `без заголовка`, means "without the header".)

```text
GET /h  (X-API-Key: k1, cookie session=s9) → {'x_api_key': 'k1', 'session': 's9'}
GET /h  (без заголовка)                    → 422 [(['header', 'x-api-key'], 'Field required')]
```

A Python variable name cannot contain a hyphen, while headers are usually written with hyphens. So `Header()` turns underscores into hyphens by itself: `x_api_key` ↔ `X-API-Key`. Letter case does not matter in headers. Headers for access checks are more often read in dependencies: [Dependencies](dependencies.md#sub-dependencies).

## How FastAPI decides where to take a parameter from { #where-from }

Now we can put it all together. For each function parameter FastAPI asks the same questions in turn:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    P["function parameter"] --> A{"is the name<br>in the path {…}?"}
    A -->|yes| PATH["path<br>/notes/{note_id}"]
    A -->|no| M{"is there a note<br>Query, Header, Depends…?"}
    M -->|yes| EXPL["from where<br>the note says"]
    M -->|no| B{"is the type<br>a Pydantic model?"}
    B -->|yes| BODY["request body<br>next chapter"]
    B -->|no| QUERY["query string<br>?limit=5"]

    class P step
    class A,M,B decision
    class PATH,EXPL,BODY,QUERY success
```

Two consequences follow that are worth remembering:

- **a simple type without a note** (`int`, `str`, `bool`, `Literal`) is the query string;
- **a model without a note** is the request body. To make a model a query string, you need `Query()`, as in step 6.

## Later, in the news project { #news-hub }

When Dmytro takes on the news aggregator ([how to move on to it](../notes_tutorial/next.md)), he will read addresses the same way. In the [real `api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) `GET /api/news/42` has the path parameter `news_id`, and `GET /api/news?limit=5&lang=uk` takes `limit` and `lang` from the query string. The `q` parameter in `GET /api/news/search?q=гривн` is also query, but **required**: the signature gives it no default value. And the `repo` repository is prepared by the server through `Depends`, like the storage in the notes.

| Technique | Where |
|---|---|
| `Annotated[int, Query(ge=0)] = 0`, `Annotated[int, Query(ge=1, le=1000)] = 50` | `GET /api/news`: `skip`, `limit` ([step 1](../tutorials/01_fastapi_basics/fastapi_app.md)) |
| <code>Literal["uk", "ru"] &#124; None</code> | `lang` in `GET /api/news` |
| a required `q` with `min_length=2, max_length=60` | `GET /api/news/search` ([step 3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md#query)) |
| the path parameter `news_id: int` | `GET/PATCH/DELETE /api/news/{news_id}` ([step 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |
| a fixed path before a path with a parameter | `/api/news/search` before `/api/news/{news_id}`, with a comment in the code ([step 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `/notes/{note_id}` is declared before `/notes/stats` | `/notes/stats` → `422` | fixed paths first |
| <code>search: str &#124; None</code> without `= None` | the parameter is required, `422` without it | <code>search: str &#124; None = None</code> |
| `limit: int = 10` without bounds | `?limit=1000000` dumps the whole table | `Annotated[int, Query(ge=1, le=100)] = 10` |
| `note_id: list[int]` without `Query()` | FastAPI looks for the list in the request body | `Annotated[list[int], Query()] = []` |
| `if limit < 1: return {...}` checks in the function | the client gets `200` with an error in the body, `/docs` knows nothing | rules in the type and `Query` |
| a typo in a parameter name | silently ignored | a model with `extra="forbid"` where the clients are yours |

## Debugging { #debugging }

- Got `422`? Read `detail[i].loc`: the first element says **where** FastAPI expected the value from. Often the problem is that you are sending it to a different place.
- `/openapi.json` → `paths` → `parameters` shows how FastAPI understood each parameter: `"in": "path"` or `"in": "query"`, required or not.
- `type` in `detail` (`int_parsing`, `greater_than_equal`, `literal_error`, `missing`) is handy to check in tests: it does not depend on the language of the message.

## Security { #security }

- **Always set bounds.** Every `limit` should have `le`, every string `max_length`. Otherwise a single request will make the server return or process everything. This is item API4 of OWASP: [OWASP API Top 10](../08_security/owasp_api_top10.md).
- **A path parameter is not yet permission.** `/notes/{note_id}` with a correct number does not mean the client has the right to see that note: it may belong to someone else. Access checks are done with dependencies: [Dependencies](dependencies.md), [Authorization](../08_security/authorization.md).

## Check yourself { #questions }

1. How does a path parameter differ from a query string parameter? Give an example of each.
2. `def f(limit: int = 10)`: where does FastAPI take `limit` from? What will it answer to `?limit=abc`?
3. How do you make the parameter `q` required? And optional, but able to be `None`?
4. What does each of the three parts of `limit: Annotated[int, Query(ge=1, le=100)] = 10` mean?
5. Why does `/notes/stats` declared after `/notes/{note_id}` give `422` and not `404`?
6. Why gather query string parameters into a model?

??? success "Answers"

    1. The path is part of the resource's address: `note_id` in `/notes/2`. The query string is a wish after `?`: `limit` in `/notes?limit=5`.
    2. From the query string: the name is not mentioned in the path, the type is simple. For `?limit=abc` it is `422`, `loc: ['query', 'limit']`.
    3. Required: without a default value, `q: str`. Optional: `q: str | None = None`.
    4. The type `int`; the rules `Query(ge=1, le=100)`, "from the query string, from 1 to 100"; the default value `10`.
    5. The request matched the first declared template `/notes/{note_id}`, and `"stats"` did not convert to `int`. It never got to `/notes/stats`.
    6. So that the rules live in one class, the model can be used in several endpoints, and `extra="forbid"` catches typos in names.

## What's next { #next }

[FastAPI Request Body: Pydantic BaseModel and 422 Errors](request_body.md): what to do when the client sends not a couple of numbers in the address but a whole document: a new note with a shopping list.

**Sources:** FastAPI — [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/), [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/), [Path Parameters and Numeric Validations](https://fastapi.tiangolo.com/tutorial/path-params-numeric-validations/), [Query Parameter Models](https://fastapi.tiangolo.com/tutorial/query-param-models/).
