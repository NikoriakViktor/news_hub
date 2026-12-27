---
title: "FastAPI GET by ID: Return One Item, 404 and Search"
description: "A GET request in FastAPI: one item by id from the path, a 404 with HTTPException, search and filters in query parameters, and type checks that give 422."
---

# FastAPI GET by ID: Return One Item, 404 and Search { #reading }

**In short.** To return one item, put its number into the address: `/notes/{note_id}` and a function parameter `note_id: int`. If there is no such item, `raise HTTPException(status_code=404)`. Pass search and filters after the question mark: `/notes?done=true&limit=5`.

> Route ["Zero to Hero: Notes"](index.md) · chapter 2 of 24 · [← 1. The First API: Running It](01_first_api.md) · [3. POST: Creating an Item →](03_writing.md)
> Code: [`api_03_path_params`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_03_path_params), [`api_04_not_found`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_04_not_found), [`api_05_query_params`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_05_query_params).
> Theory: [Path and query string parameters](../03_fastapi_core/path_and_query.md), [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md), [An error is a `raise`](../03_fastapi_core/responses_and_errors.md#http-exception).

> **What you will take away from this chapter.** You will learn to take data from the address of a request in two ways: from the **path** (`/notes/2`) and from the **query string** (`/notes?search=мол&done=true`; `мол` is the start of the word `молоко`, "milk"). You will see how the type annotation `note_id: int` checks the input by itself and gives `422`, how to answer `404` correctly, and how FastAPI decides where to take each parameter of a function from.

## Where we are { #where-we-are }

After [chapter 1](01_first_api.md) Dmytro's server has `GET /`, `GET /about` and `GET /notes`, the whole list. The notes are in the `NOTES` dictionary.

## Story: the screen of a single note { #story }

Taras is drawing two screens in his app. The first one is the list. You tap a note, and the second screen opens: only that note.

"Do I have to load the whole list every time just to show one note?" he asks. "And what if there are a thousand of them?"

??? question "Think: how can a client tell the server "give me note number 2"? Where in an HTTP request is there a place for this number?"
    A `GET` request usually has no body, there is only the **address** (and the headers). So the number has to be in the address. There are two usual ways:

    - in the **path**: `/notes/2`, "the resource note number 2";
    - in the **query string** after `?`: `/notes?id=2`.

    For "a particular resource by its number" the first way is the accepted one: the address `/notes/2` by itself means one note. The second way is for settings: search, filter, amount. This chapter is about both.

## Idea: a flat's address and wishes for the courier { #idea }

A delivery address: "Notes Street, house **2**". This is the **path**, and without it the parcel cannot be delivered. "Call an hour before, leave it at the door" are **wishes**: there may be none, and they do not change where to bring the parcel.

| Delivery | HTTP | FastAPI |
|---|---|---|
| the house number: required, part of the address | the path `/notes/2` | the path parameter `{note_id}` |
| wishes: optional, "name=value" | the query string `?search=мол&limit=5` | a function parameter that is not in the path |
| there is no house with this number | `404 Not Found` | `raise HTTPException(404)` |
| the house number is "abc" | `422`: a wrong request | FastAPI checks the type by itself |

## Step 3. A path parameter { #path }

[`api_03_path_params/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_03_path_params/main.py):

```python title="api_03_path_params/main.py"
# {note_id} in the address and the parameter note_id in the function have the same name: this is how FastAPI links them.
@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """One note by its id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return NOTES.get(note_id)            # no such id → None → in JSON this is null
```

Two new things:

- **`{note_id}` in the path** is the variable part of the address. `/notes/1`, `/notes/2`, `/notes/abc` (anything after `/notes/`) fit under this sign.
- **`note_id: int` in the function**: FastAPI sees that the path has `{note_id}` and the function has a parameter with **the same name**, and connects them. The annotation `int` says: "I need a whole number".

What comes from the address is always **text**: `"2"`. The annotation `: int` makes FastAPI (more exactly, the Pydantic library underneath it) turn the text into a number before the function is called. If that fails, the function is not called at all.

### The result { #result-3 }

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
$ curl http://127.0.0.1:8000/notes/99
null
[HTTP 200]
```

The server console:

```text
──► GET /notes/2
    ендпоінт get_note(note_id=2)
◄── 200 GET /notes/2 · 7.9 мс

──► GET /notes/abc
◄── 422 GET /notes/abc · 0.6 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes/99
    ендпоінт get_note(note_id=99)
◄── 200 GET /notes/99 · 0.8 мс
```

In the console, `ендпоінт` means "endpoint", `мс` means "ms", and the note with the arrow says: "FastAPI answered by itself, our code was not called".

Three requests, three different stories:

1. `/notes/2`: `"2"` became the number `2` (in the console `note_id=2` has no quotes), and the function found the note.
2. `/notes/abc`: `"abc"` is not a number. FastAPI answered **`422 Unprocessable Entity`** by itself, and `get_note` was not called. We did not write the check: the annotation `: int` wrote it.
3. `/notes/99`: the number is fine, the function was called, but `NOTES.get(99)` returned `None`, and in JSON that is `null`. And the status is **`200 OK`**.

### How to read a `422` error { #read-422 }

| Field | Value | What it means |
|---|---|---|
| `type` | `int_parsing` | the kind of error: a whole number could not be read |
| `loc` | `["path", "note_id"]` | **where**: in the path, the parameter `note_id` |
| `msg` | `Input should be a valid integer...` | an explanation for a human |
| `input` | `"abc"` | what exactly arrived |

`loc` is the most useful field: the first word says **where** FastAPI took the value from (`path`, `query`, `body`). You will see it many more times.

??? question "Think: what is wrong with the answer `null` and status `200` on `/notes/99`?"
    The status `200` means "all is well, here is the data". Taras's app will receive `200`, try to show the note, and crash on `null.title`. The client has to check separately "what if it is `null`".

    HTTP has a separate code for this: **`404 Not Found`**, "there is no such resource". Then the app checks only the status: `200` means "draw the note", `404` means "write 'the note was deleted'".

## Step 4. `404`: "there is no such note" { #not-found }

[`api_04_not_found/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_04_not_found/main.py):

```python title="api_04_not_found/main.py"
from fastapi import FastAPI, HTTPException


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """One note by its id. No such note: 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    if note_id not in NOTES:
        # raise, not return: the function does not go on, the client gets status 404
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

The message `Нотатку {note_id} не знайдено` means "Note {note_id} not found".

**`HTTPException`** is an exception that FastAPI knows how to turn into an HTTP response: `status_code` becomes the status, and `detail` becomes the body `{"detail": ...}`.

Why **`raise`** and not `return`? `return` gives back **data** with a success status. `raise` **interrupts** the function: the line `return NOTES[note_id]` will not run. Later, when the check "does the note exist" is moved into a separate function ([chapter 4](04_crud.md)), a `raise` inside it will interrupt **the endpoint** that called it as well. `return` cannot do that.

### The result { #result-4 }

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes/99
{"detail":"Нотатку 99 не знайдено"}
[HTTP 404]
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
```

```text
──► GET /notes/99
    ендпоінт get_note(note_id=99)
◄── 404 GET /notes/99 · 1.0 мс

──► GET /notes/abc
◄── 422 GET /notes/abc · 0.4 мс   ← FastAPI відповів сам, наш код не викликався
```

Compare the two: for `99` our code **was called** and decided by itself that there is no such note. For `abc` it was not called at all. `404` is the decision of your code, `422` is the decision of FastAPI.

| Code | Who decides | When |
|---|---|---|
| `200 OK` | your code (`return`) | all is well |
| `404 Not Found` | FastAPI (no such address) or your code (`raise HTTPException(404)`) | there is no such resource |
| `422 Unprocessable Entity` | FastAPI | the request did not pass the type check |

## Step 5. Query string parameters { #query }

Taras adds a search field and a "done only" switch to the list screen. He also wants to get the notes in portions, not all at once.

??? question "Think: are search, filter and amount required? Can they be written into the path, like `note_id`?"
    No, all three are **optional**: without a search you get all notes, without a filter both done and not done. A path is the address of a resource, and every part of it is required: `/notes/мол/true/5` reads badly, and you cannot leave out the middle part.

    For optional settings there is the **query string**: `/notes?search=мол&done=true&limit=5`. These are "name=value" pairs, any of them may be missing, and the order does not matter.

[`api_05_query_params/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_05_query_params/main.py):

```python title="api_05_query_params/main.py"
@app.get("/notes")
def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
    """Notes with a text search, a "done" filter and a limit on the amount."""
    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
    result = list(NOTES.values())
    if search:                                            # an empty string → do not search
        result = [n for n in result if search.lower() in n["title"].lower()]
    if done is not None:                                  # None → the filter is not set
        result = [n for n in result if n["done"] == done]
    return result[:limit]
```

Not a single new import, only function parameters. FastAPI's rule is simple: **a parameter of a simple type that is not in the path is taken from the query string.** The path `/notes` has no `{search}`, so `search` comes from `?search=...`.

| Parameter | Default value | What it means |
|---|---|---|
| `search: str = ""` | empty string | not passed, so we do not search |
| `done: bool \| None = None` | `None` | **three** states: `True`, `False` or "the filter is not set" |
| `limit: int = 10` | `10` | not passed, so 10 notes |

A default value makes a parameter **optional**. Without it (`search: str`) FastAPI would require `?search=` in every request, and answer `422` otherwise.

Why `done: bool | None` and not `done: bool = False`? Because "show the ones not done" (`done=false`) and "I do not care" (no parameter) are different wishes. With `bool = False` you cannot tell them apart.

### How to build a query string { #query-string }

```text
/notes ? search=молоко & done=false & limit=2
       │ └ ім'я=значення └ & — наступна пара
       └ ? — початок рядка запиту, один раз
```

The labels in the picture say: `ім'я=значення` is "name=value"; `& — наступна пара` is "`&`: the next pair"; `? — початок рядка запиту, один раз` is "`?`: the start of the query string, once". `молоко` means "milk".

- `?` appears once and separates the path from the parameters.
- `&` goes between the pairs.
- Cyrillic letters and spaces in an address are **encoded**: `молоко` → `%D0%BC%D0%BE...`. The browser and client libraries (`curl --data-urlencode`, `requests`) do this by themselves.

### The result { #result-5 }

```text
$ curl http://127.0.0.1:8000/notes?limit=2
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
[HTTP 200]
$ curl -G http://127.0.0.1:8000/notes --data-urlencode search=молоко
[{"id":1,"title":"Купити молоко","done":false}]
[HTTP 200]
$ curl "http://127.0.0.1:8000/notes?done=true"
[{"id":3,"title":"Подзвонити мамі","done":true}]
[HTTP 200]
$ curl -G http://127.0.0.1:8000/notes --data-urlencode search=Купити --data-urlencode done=false --data-urlencode limit=1
[{"id":1,"title":"Купити молоко","done":false}]
[HTTP 200]
$ curl "http://127.0.0.1:8000/notes?limit=abc"
{"detail":[{"type":"int_parsing","loc":["query","limit"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
```

The server console shows what exactly the function received, with the values already **converted**:

```text
──► GET /notes
    ендпоінт list_notes(search='', done=None, limit=10)
◄── 200 GET /notes · 3.9 мс

──► GET /notes?done=true
    ендпоінт list_notes(search='', done=True, limit=10)
◄── 200 GET /notes?done=true · 0.6 мс

──► GET /notes?search=Купити&done=false&limit=1
    ендпоінт list_notes(search='Купити', done=False, limit=1)
◄── 200 GET /notes?search=Купити&done=false&limit=1 · 0.7 мс

──► GET /notes?limit=abc
◄── 422 GET /notes?limit=abc · 0.5 мс   ← FastAPI відповів сам, наш код не викликався
```

- Without parameters the function received the default values: `search=''`, `done=None`, `limit=10`.
- The text `"true"` from the address became the Python value `True`.
- In the error, `loc: ["query", "limit"]` means **from the query string**, the parameter `limit`. Compare it with `["path", "note_id"]` in step 3.

### What Pydantic treats as "yes" and "no" { #bool }

Responses to different values of `done` (through `TestClient`):

```text
done=1    -> 200 [{"id":3,"title":"Подзвонити мамі","done":true}]
done=yes  -> 200 [{"id":3,"title":"Подзвонити мамі","done":true}]
done=off  -> 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
done=так  -> 422 {"detail":[{"type":"bool_parsing","loc":["query","done"],...,"input":"так"}]}
done=     -> 422 {"detail":[{"type":"bool_parsing","loc":["query","done"],...,"input":""}]}
```

| `True` | `False` | `422` |
|---|---|---|
| `true`, `1`, `yes`, `on`, `t`, `y` | `false`, `0`, `no`, `off`, `f`, `n` | everything else: `так` ("yes" in Ukrainian), an empty value, `2` |

Letter case does not matter: `True` and `TRUE` work too. The full table is in [Part III](../02_typing_and_pydantic/pydantic_models.md).

### A trap: a negative `limit` { #negative-limit }

The type `int` only checks that this is a **number**. It does not check that the number makes sense:

```text
limit=-1 -> 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
```

In Python `result[:-1]` means "everything except the last one". The client asked for something that makes no sense and got a strange but "successful" answer. We will add the rule "from 1 to 100" in [chapter 5](05_rules_docs.md) with `Query(ge=1, le=100)`.

??? question "Think: will `/notes?search=МОЛ` find `Купити молоко` ("Buy milk")?"
    Yes: the output is `search=МОЛ -> 200 [{"id":1,"title":"Купити молоко","done":false}]`. The function compares `search.lower()` with `title.lower()`, so it is Python that makes the search ignore letter case.

    Remember this result. In [chapter 8](08_raw_sql.md), when the SQLite database does the search, `МОЛ` will **no longer** find `молоко`, and you will see that a database has its own rules.

### Where FastAPI takes each parameter from { #where-from }

```mermaid
flowchart TD
    subgraph s1["1. A function parameter"]
        direction LR
        p["note_id: int<br>search: str = ''"]
    end
    subgraph s2["2. Is this name in the path?"]
        direction LR
        q{"is {note_id}<br>in the path?"}
    end
    subgraph s3["3. Where the value comes from"]
        direction LR
        path["from the path<br>/notes/2"]
        query["from the query string<br>?search=мол"]
    end
    s1 --> s2
    q -->|yes| path
    q -->|no, a simple type| query
    class p step;
    class q decision;
    class path,query success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

The third source, the **request body**, will appear in [chapter 3](03_writing.md): FastAPI takes a parameter that is a Pydantic model from the body. The full table of sources is in [How FastAPI decides where to take a parameter from](../03_fastapi_core/path_and_query.md#where-from).

## The rule { #rule }

- A resource by its number is a **path parameter**: `@app.get("/notes/{note_id}")` + `note_id: int`. The names must match.
- Optional settings go into the **query string**: a parameter of a simple type that is not in the path. A default value makes it optional.
- A type annotation is a check: a wrong type → `422`, and your code is not called. `loc` shows where the error is.
- "Not found" is `raise HTTPException(status_code=404, detail=...)`, not `return None`.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| path parameter | `path("notes/<int:note_id>/", views.note_detail)` | `@app.get("/notes/{note_id}")` + `note_id: int` |
| type in the path | the converter `<int:...>`; not a number: **`404`** (the address did not match) | the annotation `: int`; not a number: **`422`** with an explanation |
| query string | `request.GET.get("search", "")`: always a string | `search: str = ""`: already of the type you need |
| bool from the query string | `request.GET.get("done") == "true"`: you write it yourself | `done: bool \| None = None`: Pydantic converts it |
| number from the query string | `int(request.GET.get("limit", 10))`: `ValueError` → `500` if `abc` arrived | `limit: int = 10`: `abc` → `422` |
| not found | `get_object_or_404(Note, pk=note_id)` or `raise Http404` | `raise HTTPException(status_code=404)` |

In Django you take the values out of `request.GET` **yourself** and convert the types yourself. In FastAPI you **describe** a parameter of the function, and FastAPI takes it and checks it. For how this works in Django, see [URL routing](https://nikoriak.dev/notes_chat_app/en/02_django_core/url_routing_full/) and [views](https://nikoriak.dev/notes_chat_app/en/02_django_core/views_full/) in the book Notes Chat App.

## Compare with the previous step { #diff }

Step 3 → 4 (`1 file changed, 17 insertions(+), 12 deletions(-)`), the main part:

```bash
git diff --no-index examples/notes_api/api_03_path_params/main.py examples/notes_api/api_04_not_found/main.py
```

```diff
-from fastapi import FastAPI
+from fastapi import FastAPI, HTTPException
-    return NOTES.get(note_id)            # no such id → None → in JSON this is null
+    if note_id not in NOTES:
+        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
+    return NOTES[note_id]
```

Step 4 → 5 (`1 file changed, 25 insertions(+), 16 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_04_not_found/main.py examples/notes_api/api_05_query_params/main.py
```

```diff
-def list_notes():
-    """All notes as a list."""
-    log_step("ендпоінт list_notes")
-    return list(NOTES.values())
+def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
+    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
+    result = list(NOTES.values())
+    if search:
+        result = [n for n in result if search.lower() in n["title"].lower()]
+    if done is not None:
+        result = [n for n in result if n["done"] == done]
+    return result[:limit]
```

## Check yourself { #check }

??? question "1. The function is `def get_note(id: int)`, and the decorator is `@app.get("/notes/{note_id}")`. What happens on `/notes/2`?"
    The names do not match. FastAPI will treat `id` as a **query string** parameter (it is not in the path) and a required one (it has no default value). The answer is `422` with `loc: ["query", "id"]`, `missing`.

??? question "2. Who answered in each case, FastAPI or your code: `/notes/abc`, `/notes/99`, `/nothing`?"
    `/notes/abc`: FastAPI (`422`, the type). `/notes/99`: your code (`raise HTTPException(404)`). `/nothing`: FastAPI (`404`, there is no such address). To check, look at the server console: is there an `ендпоінт ...` line between `──►` and `◄──`?

??? question "3. What is the difference between `/notes` and `/notes?done=false`?"
    The first is `done=None`, there is no filter: all notes. The second is `done=False`: only the ones not done. That is exactly why the type is `bool | None` and not `bool = False`.

??? question "4. Does the order of the parameters matter in `?search=и&limit=2` and `?limit=2&search=и`?"
    No. FastAPI looks up parameters by name. Both requests gave the same result: two notes.

??? question "5. Why `raise HTTPException` and not `return {"detail": "..."}`?"
    `return` would give `200` with this dictionary: the client would decide that all is well. `raise` gives status `404` and interrupts the function (even if it was raised by another function that the endpoint called).

## What's next { #next }

**Growth point.** Taras can read notes. Now he wants to **create** them from his app, and here an address is not enough any more. [Chapter 3. Writing: `POST` and the request body](03_writing.md).

Official FastAPI documentation: [Path Parameters](https://fastapi.tiangolo.com/tutorial/path-params/) — [with types](https://fastapi.tiangolo.com/tutorial/path-params/#path-parameters-with-types), [data validation](https://fastapi.tiangolo.com/tutorial/path-params/#data-validation); [Query Parameters](https://fastapi.tiangolo.com/tutorial/query-params/) — [optional ones](https://fastapi.tiangolo.com/tutorial/query-params/#optional-parameters), [type conversion](https://fastapi.tiangolo.com/tutorial/query-params/#query-parameter-type-conversion); [Handling Errors: `HTTPException`](https://fastapi.tiangolo.com/tutorial/handling-errors/#use-httpexception).
