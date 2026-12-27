---
title: "FastAPI CRUD Example: GET, POST, PATCH and DELETE"
description: "A FastAPI CRUD example: update an item with PATCH and exclude_unset, delete it with DELETE and 204, and see why null in a field breaks the server with 500."
---

# FastAPI CRUD Example: GET, POST, PATCH and DELETE { #crud }

**In short.** CRUD is four actions with data: create (`POST`), read (`GET`), update (`PATCH`) and delete (`DELETE`). `PATCH` needs a model in which every field is optional, and `model_dump(exclude_unset=True)` returns only what the client really sent.

> Route ["Zero to Hero: Notes"](index.md) · chapter 4 of 24 · [← 3. POST: Creating an Item](03_writing.md) · [5. Validation: Field and Query →](05_rules_docs.md)
> Code: [`api_08_crud`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_08_crud), [`client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/client).
> Theory: [Partial update with `PATCH`](../03_fastapi_core/request_body.md#patch), [HTTP methods](../01_http_and_rest/http_methods.md), [Status codes `201` and `204`](../03_fastapi_core/responses_and_errors.md#status-codes).

> **What you will take away from this chapter.** You will add the last two letters of **CRUD**: changing (`PATCH`) and deleting (`DELETE`). You will see why changing needs a third model, `NoteUpdate`, in which everything is optional, and what `model_dump(exclude_unset=True)` does. You will move the check "does the note exist" into one function, `find_note`. And you will catch a trap live: `{"title": null}` breaks the server with `500`.

## Where we are { #where-we-are }

After [chapter 3](03_writing.md) the API can **C**reate (`POST /notes`) and **R**ead (`GET /notes`, `GET /notes/{note_id}`). The input is described by `NoteCreate`, the output by `Note`.

| Letter | Action | Method | Status |
|---|---|---|---|
| **C** | create | `POST /notes` | ✅ chapter 3 |
| **R** | read | `GET /notes`, `GET /notes/{id}` | ✅ chapter 2 |
| **U** | update | `PATCH /notes/{id}` | this chapter |
| **D** | delete | `DELETE /notes/{id}` | this chapter |

## Story: the "done" checkbox { #story }

Taras's user has bought the milk and ticks the box. The app has to tell the server: "note 1 now has `done: true`". Nothing else has changed, the title is the same.

Taras asks Dmytro: "Do I have to send the whole note, `{"title": "Купити молоко", "done": true}`? (`Купити молоко` means "Buy milk".) Then I have to load it first to know the title. And if another phone changed the title in the meantime, I will overwrite it with the old one."

??? question "Think: what should be sent for a change: the whole note or only what has changed? Will the `NoteCreate` model do for this?"
    It is handier to send **only what has changed**: `{"done": true}`. The client does not need to know the other fields, and it will not overwrite other people's changes.

    `NoteCreate` will not do: in it `title` is **required**. `{"done": true}` would give `422 missing title`. And `done: bool = False` is even worse: if the client changes only the title, `done` quietly becomes `False`.

    What we need is a model where **every** field is optional, and a way to tell "the field was not sent" from "a value was sent".

    HTTP has two methods for this: **`PUT`** replaces the whole resource (send everything), **`PATCH`** changes a part of it (send only what changed). Dmytro picks `PATCH`.

## Idea: corrections in a questionnaire { #idea }

You have moved and want to change the address in a questionnaire. You do not fill in a new questionnaire from scratch (`PUT`): you take a change form and write only "address: ..." (`PATCH`). Empty lines on the form mean "do not touch", not "erase".

| Questionnaire | FastAPI |
|---|---|
| a change form where every line is optional | `NoteUpdate`: `title: str \| None = None` |
| the filled-in lines | the fields that **arrived** in the body |
| the empty lines, "do not touch" | `model_dump(exclude_unset=True)` |
| "there is no such questionnaire" | `404` from `find_note` |
| the questionnaire is destroyed, there is nothing to show | `204 No Content` |

## Step 8. `PATCH`, `DELETE` and one search function { #step-8 }

[`api_08_crud/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_08_crud/main.py), the new parts:

```python title="api_08_crud/main.py"
class NoteUpdate(BaseModel):
    """Input for PATCH: everything is optional, you send only what you change."""
    title: str | None = None
    done: bool | None = None


def find_note(note_id: int) -> dict:
    """A note by id, or 404. One check instead of three identical ifs."""
    log_step("функція find_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int):
    """One note by its id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return find_note(note_id)


@app.patch("/notes/{note_id}", response_model=Note)
def update_note(note_id: int, changes: NoteUpdate):
    """Change a note: only the fields that arrived in the body."""
    log_step("ендпоінт update_note", note_id=note_id, changes=changes)
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))   # {"done": true} → only done changes
    return note


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    """Delete a note. 204 No Content: success without a response body."""
    log_step("ендпоінт delete_note", note_id=note_id)
    find_note(note_id)                   # not there → 404
    del NOTES[note_id]
```

The message `Нотатку {note_id} не знайдено` means "Note {note_id} not found".

### Three models, three roles { #three-models }

| Model | Where | `title` | `done` | `id` |
|---|---|---|---|---|
| `NoteCreate` | the `POST` body | required | `False` if absent | — |
| `NoteUpdate` | the `PATCH` body | `None` if absent | `None` if absent | — |
| `Note` | the response | present | present | present |

One "thing", a note, and three models. This is not repetition: each one answers its own question. What **may the client send** to create? To change? What will it **get**?

### `exclude_unset`: "not sent" ≠ "sent `None`" { #exclude-unset }

The key line is `changes.model_dump(exclude_unset=True)`. What Pydantic prints for three bodies:

```text
{'done': True}  -> title=None done=True | model_dump(): {'title': None, 'done': True} | exclude_unset: {'done': True}
{}              -> title=None done=None | model_dump(): {'title': None, 'done': None} | exclude_unset: {}
{'title': None} -> title=None done=None | model_dump(): {'title': None, 'done': None} | exclude_unset: {'title': None}
```

- `model_dump()` gives **all** the fields, including the default values. `note.update(...)` with it would write `title = None`, and the title of the note would disappear.
- `model_dump(exclude_unset=True)` gives only the fields that the client **really sent**. Pydantic remembers this separately from the values.

Look at the second and third lines: the model objects are **the same** (`title=None done=None`), but `exclude_unset` tells them apart. The printed object does not show what exactly arrived. Remember this, you will need it in a minute.

### `find_note`: one check for three endpoints { #find-note }

`GET`, `PATCH` and `DELETE` of a single note start the same way: "is there such a note? If not, `404`". Three identical `if`s are three places to make a mistake. Dmytro moves the check into an ordinary function, `find_note`.

This is where it becomes clear why it is `raise` and not `return` ([chapter 2](02_reading.md#not-found)): `HTTPException` flies from `find_note` **through** the endpoint that called it, all the way to FastAPI. The endpoint does not have to check what `find_note` returned.

### `204 No Content` { #no-content }

After a deletion there is nothing to show: the note is gone. The status **`204 No Content`** means "success, there is no response body". The function `delete_note` returns nothing, and that is right.

## The result { #result }

```text
$ curl -X PATCH http://127.0.0.1:8000/notes/1 -H 'Content-Type: application/json' -d '{"done":true}'
{"id":1,"title":"Купити молоко","done":true}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/1 -H 'Content-Type: application/json' -d '{"title":"Купити 2 л молока"}'
{"id":1,"title":"Купити 2 л молока","done":true}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/99 -H 'Content-Type: application/json' -d '{"done":true}'
{"detail":"Нотатку 99 не знайдено"}
[HTTP 404]
$ curl -X DELETE http://127.0.0.1:8000/notes/1 -i
HTTP/1.1 204 No Content
date: Fri, 18 Dec 2026 08:11:28 GMT
server: uvicorn
content-type: application/json

[HTTP 204]
$ curl http://127.0.0.1:8000/notes/1
{"detail":"Нотатку 1 не знайдено"}
[HTTP 404]
$ curl -X DELETE http://127.0.0.1:8000/notes/1
{"detail":"Нотатку 1 не знайдено"}
[HTTP 404]
```

`Купити 2 л молока` means "Buy 2 l of milk".

- The first `PATCH` changed only `done`, `title` stayed. The second changed only `title`, and `done: true` from the first one was kept.
- `-i` shows the headers: `204 No Content`, and after the headers there is nothing.
- A repeated `DELETE` gives `404`: there is nothing left to delete.

The server console shows how the endpoints call `find_note`:

```text
──► PATCH /notes/1   тіло: {"done": true}
    ендпоінт update_note(note_id=1, changes=NoteUpdate(title=None, done=True))
    функція find_note(note_id=1)
◄── 200 PATCH /notes/1 · 14.5 мс

──► PATCH /notes/99   тіло: {"done": true}
    ендпоінт update_note(note_id=99, changes=NoteUpdate(title=None, done=True))
    функція find_note(note_id=99)
◄── 404 PATCH /notes/99 · 1.3 мс

──► DELETE /notes/1
    ендпоінт delete_note(note_id=1)
    функція find_note(note_id=1)
◄── 204 DELETE /notes/1 · 9.4 мс
```

In the console, `тіло` means "body", `ендпоінт` means "endpoint", `функція` means "function" and `мс` means "ms".

For `99`, `◄── 404` comes right after `find_note`: the exception interrupted both `find_note` and `update_note`.

### The same with `requests` { #client }

Sections 7–9 of the script [`client/requests_notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/client/requests_notes.py):

```python
requests.patch(f"{BASE}/notes/{note_id}", json={"done": True})
requests.delete(f"{BASE}/notes/{note_id}")
r = requests.get(f"{BASE}/notes/{note_id}")
r.raise_for_status()
```

```text
=== 7. PATCH: лише одне поле
  ЗАПИТ     PATCH http://127.0.0.1:8000/notes/4
            Content-Type: application/json
            тіло: {"done": true}
  ВІДПОВІДЬ 200 OK: {"id": 4, "title": "Купити хліб", "done": true}

=== 8. DELETE: 204 без тіла, потім 404
  ЗАПИТ     DELETE http://127.0.0.1:8000/notes/4
            тіла немає
  ВІДПОВІДЬ 204 No Content: (порожнє тіло)
  ЗАПИТ     GET http://127.0.0.1:8000/notes/4
            тіла немає
  ВІДПОВІДЬ 404 Not Found: {"detail": "Нотатку 4 не знайдено"}

=== 9. Помилки — без винятків; raise_for_status() — коли треба зупинитись
  HTTPError: 404 Client Error: Not Found for url: http://127.0.0.1:8000/notes/4
```

In this output, `ЗАПИТ` means "REQUEST", `ВІДПОВІДЬ` means "RESPONSE", `тіла немає` means "no body", `порожнє тіло` means "empty body". The headings say: 7, "only one field"; 8, "204 without a body, then 404"; 9, "errors come without exceptions; `raise_for_status()` is for when you need to stop".

`requests` **does not raise an exception** on `404` or `422`: a response with an error is still a response, so check `r.status_code`. If an error means "there is no point in going on", call `r.raise_for_status()`: it raises `HTTPError` for the `4xx` and `5xx` codes. After a `204` do not call `r.json()`: there is no body, so there is nothing to parse.

## A trap: `{"title": null}` and `500` { #pitfall-null }

Dmytro checks the edge cases:

```text
$ curl -X PATCH http://127.0.0.1:8000/notes/2 -H 'Content-Type: application/json' -d '{}'
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/2 -H 'Content-Type: application/json' -d '{"title":null}'
Internal Server Error
[HTTP 500]
```

An empty body means nothing changed, an honest `200`. But `{"title": null}` gives **`500 Internal Server Error`**. The server console (shortened):

```text
──► PATCH /notes/2   тіло: {"title": null}
    ендпоінт update_note(note_id=2, changes=NoteUpdate(title=None, done=None))
    функція find_note(note_id=2)
ERROR:    Exception in ASGI application
...
fastapi.exceptions.ResponseValidationError: 1 validation error:
  {'type': 'string_type', 'loc': ('response', 'title'), 'msg': 'Input should be a valid string', 'input': None}
```

??? question "Think: what happened, step by step? Who let `null` through and who caught it?"
    1. The **input** let it through: in `NoteUpdate` it is `title: str | None`, so `None` is allowed, because that is how we mark "not sent".
    2. `exclude_unset=True` gave `{'title': None}`, because the field **was sent**.
    3. `note.update(...)` wrote `title = None` into the dictionary. The note in memory is now **spoiled**.
    4. The **output** caught it: `response_model=Note` requires `title: str`. `None` is not a string → `ResponseValidationError` → `500`.

    The response model did not let the spoiled data reach Taras: that is its job. But the write into `NOTES` has already happened: the next `GET /notes/2` will give `500` too. It has to be caught at the **input**.

`None` in `NoteUpdate` has two meanings: "the field was not sent" and "`null` was sent". For `exclude_unset` they are different, for the type `str | None` they are the same. The hole is closed with field rules (`Field`) and validators, in [chapter 5](05_rules_docs.md); for the details see [Partial update with `PATCH`](../03_fastapi_core/request_body.md#patch).

??? question "Think: why `500` and not `422`? Whose fault is it, the client's or the server's?"
    `422` means "the client sent a wrong request", an **input** error. But here the input passed the check: the `NoteUpdate` model allowed `null`. What broke is the **output**: the server itself put together a wrong response. A `5xx` code means "the server is at fault", and here that is true: the input model is not strict enough.

## The whole CRUD picture { #crud-map }

```mermaid
flowchart TD
    subgraph s1["1. The request"]
        direction LR
        req["PATCH /notes/1<br>{done: true}"]
    end
    subgraph s2["2. Input"]
        direction LR
        v{"NoteUpdate<br>types correct?"}
        e422["422"]
    end
    subgraph s3["3. Search"]
        direction LR
        f{"find_note(1)<br>is it there?"}
        e404["404"]
    end
    subgraph s4["4. Change"]
        direction LR
        upd["update(exclude_unset)<br>only done"]
    end
    subgraph s5["5. Output"]
        direction LR
        out{"Note<br>is title a string?"}
        ok["200 JSON"]
        e500["500"]
    end
    s1 --> s2
    v -->|no| e422
    v -->|yes| f
    f -->|no| e404
    f -->|yes| upd
    upd --> out
    out -->|yes| ok
    out -->|no, title=null| e500
    class req,upd step;
    class v,f,out decision;
    class ok success;
    class e422,e404 warning;
    class e500 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| Method and address | Body | Success | Errors |
|---|---|---|---|
| `GET /notes` | — | `200`, a list | `422` (parameters) |
| `GET /notes/{id}` | — | `200`, a note | `404`, `422` |
| `POST /notes` | `NoteCreate` | `201`, a note | `422` |
| `PATCH /notes/{id}` | `NoteUpdate` | `200`, a note | `404`, `422` |
| `DELETE /notes/{id}` | — | `204`, no body | `404`, `422` |

## The rule { #rule }

- A partial change is `@app.patch`, a model with **all** fields optional, and `model_dump(exclude_unset=True)`.
- Deleting is `@app.delete(..., status_code=204)`, and the function returns nothing.
- A repeated check "is there such a resource?" goes into a function that does `raise HTTPException(404)`.
- `None` in a `PATCH` model means both "not sent" and "`null` was sent". Without extra rules `null` passes the input and breaks the data.
- `requests` does not raise exceptions on `4xx`/`5xx`: check `status_code` or call `raise_for_status()`.

## How Django does it { #django }

| What | Django (a site) | FastAPI (an API) |
|---|---|---|
| change | `UpdateView` / a form with `instance=note`, `POST` | `PATCH /notes/{id}` with JSON |
| which fields change | all the fields of the form; an empty field is an empty value | only the ones sent (`exclude_unset`) |
| find or 404 | `get_object_or_404(Note, pk=pk)` | your own `find_note` with `HTTPException(404)` |
| delete | `DeleteView`: `GET` shows an "are you sure?" page, `POST` deletes, then a redirect | `DELETE /notes/{id}` → `204` |
| response after a change | a redirect to the list | the JSON of the changed note |

Browser forms have only `GET` and `POST`, so a Django site deletes with `POST`. An API is not tied to forms and uses the real HTTP methods: `PATCH`, `DELETE`. For how CRUD for notes is done in Django, see [ModelForm and CRUD](https://nikoriak.dev/notes_chat_app/en/tutorials/02_first_model/modelform_and_crud/); for the same CRUD as an API on DRF, see [REST API with DRF](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/drf_rest_api_full/) in the book Notes Chat App.

## Compare with the previous step { #diff }

```bash
git diff --no-index examples/notes_api/api_07_response_model/main.py examples/notes_api/api_08_crud/main.py
```

`1 file changed, 57 insertions(+), 20 deletions(-)`. The main part:

```diff
+class NoteUpdate(BaseModel):
+    title: str | None = None
+    done: bool | None = None
+def find_note(note_id: int) -> dict:
+    if note_id not in NOTES:
+        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
+    return NOTES[note_id]
-    if note_id not in NOTES:
-        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
-    return NOTES[note_id]
+    return find_note(note_id)
+@app.patch("/notes/{note_id}", response_model=Note)
+def update_note(note_id: int, changes: NoteUpdate):
+    note = find_note(note_id)
+    note.update(changes.model_dump(exclude_unset=True))
+    return note
+@app.delete("/notes/{note_id}", status_code=204)
+def delete_note(note_id: int):
+    find_note(note_id)
+    del NOTES[note_id]
```

The internal field `secret` from step 7 has been removed: the response model has shown what it can do.

## Check yourself { #check }

??? question "1. What happens if in `update_note` you write `note.update(changes.model_dump())` without `exclude_unset`?"
    `PATCH {"done": true}` will also write `title = None`. The response model will give `500`, and the note in memory will be spoiled.

??? question "2. Why can't `NoteUpdate` be replaced with `NoteCreate`?"
    In `NoteCreate` `title` is required (`{"done": true}` → `422`), and `done` has the default value `False` (changing only the title would reset `done`).

??? question "3. Why does a repeated `DELETE /notes/1` give `404` and not `204`?"
    The note is already gone, so `find_note` raises `404`. Some APIs answer `204` in this case ("the state the client wanted has been reached anyway"). Both variants are used; the main thing is to be consistent.

??? question "4. The client sent a `PATCH` with `{"done": "так"}` ("yes"). Who answers and with what code?"
    FastAPI, `422`, `bool_parsing`, `loc: ["body", "done"]`. The function `update_note` is not called.

??? question "5. How do you find out in `requests` that a `DELETE` succeeded?"
    `r.status_code == 204`. Do not call `r.json()`: there is no body. Or use `r.raise_for_status()`: if it did not raise, it succeeded.

## What's next { #next }

**Growth point.** CRUD is ready. But the server will accept a note with an empty title `""` or a title of 10,000 characters. `limit=-1` too. And `null` in `PATCH` breaks the data. [Chapter 5. Rules and Documentation: `Field`, `Query`, `summary`](05_rules_docs.md).

Official FastAPI documentation: [Body - Updates](https://fastapi.tiangolo.com/tutorial/body-updates/) — [partial updates with `PATCH`](https://fastapi.tiangolo.com/tutorial/body-updates/#partial-updates-with-patch), [`exclude_unset`](https://fastapi.tiangolo.com/tutorial/body-updates/#using-pydantics-exclude-unset-parameter); [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/); [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/).
