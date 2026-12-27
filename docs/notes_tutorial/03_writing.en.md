---
title: "FastAPI POST Request Example: JSON Body and Python Client"
description: "A FastAPI POST request example: a JSON body, a Pydantic model for input and another for the response, status 201 and a Python client with requests."
---

# FastAPI POST Request Example: JSON Body and Python Client { #writing }

**In short.** For `POST`, describe the incoming JSON with a class based on `BaseModel` and use it as the type of a function parameter. FastAPI reads the body and checks the fields itself. Make a second model for the response so that the client sees only what it needs. To send the request from Python, use `requests.post(url, json={...})`.

> Route ["Zero to Hero: Notes"](index.md) · chapter 3 of 24 · [← 2. GET: One Item, 404 and Search](02_reading.md) · [4. CRUD: PATCH and DELETE →](04_crud.md)
> Code: [`api_06_create`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_06_create), [`api_07_response_model`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_07_response_model), [`client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/client).
> Theory: [Request body](../03_fastapi_core/request_body.md), [Pydantic models](../02_typing_and_pydantic/pydantic_models.md), [Response model](../03_fastapi_core/responses_and_errors.md#response-model), [HTTP clients](../01_http_and_rest/http_clients.md).

> **What you will take away from this chapter.** You will create a note with a `POST` request, describe the incoming data with a **Pydantic model** `NoteCreate`, and see how FastAPI checks the request body by itself. Then you will add a **response model** `Note`, which does not let internal fields out. At the end you will write a client with `requests` and use the server's answers to find out why you cannot create a note by putting the data into the address.

## Where we are { #where-we-are }

After [chapter 2](02_reading.md) the server can return a list with a search (`GET /notes?search=...`) and one note (`GET /notes/{note_id}`, with `404` and `422`). All of it is reading only.

## Story: the "Add" button { #story }

An "Add note" button appears in Taras's app. The user writes `Купити хліб` ("Buy bread"), taps it, and the note has to appear on Dmytro's server.

In Django Dmytro would make an HTML form: `<form method="post">`, a `title` field, a button. The browser would send the data by itself, and the view would read `request.POST["title"]`. But Taras's app is not a browser, and it has no HTML forms. It can send **JSON**.

??? question "Think: why not create a note like this: `GET /notes?title=Купити хліб`? Our address can already carry data."
    Three reasons, starting with the most important one:

    1. **By the rules of HTTP, `GET` only reads.** A browser, a proxy or a search robot may repeat a `GET` at any time: load a page in advance, check a link. Every such repeat would create a new note.
    2. **The address is visible everywhere**: in the browser history, in the server logs, in the `Referer` header. The text of a note should not be lying there.
    3. **An address is only a flat string of "name=value" pairs.** Numbers, `true`/`false`, nested lists are all text in it. JSON in the body carries structure and types.

    For creating there is the **`POST`** method, and the data travels in the **request body**. At the end of the chapter you will check this on a real server.

## Idea: the address on an envelope and the letter inside { #idea }

An HTTP request is an envelope.

| Envelope | HTTP request |
|---|---|
| what to do: "deliver", "hand over in person" | the method: `GET`, `POST` |
| the address on the envelope: every postman sees it | the path and the query string: `/notes?search=мол` |
| a mark "inside is a letter in Ukrainian" | the header `Content-Type: application/json` |
| the letter inside | the **request body**: `{"title": "Купити хліб"}` |
| the blank form the letter is checked against | the Pydantic model `NoteCreate` |

`GET` is a postcard: everything is on the address side, there is no envelope. `POST` is an envelope with a letter. FastAPI opens the envelope, checks the letter against the form (`NoteCreate`), and only then hands it to your function.

## Step 6. `POST` and the `NoteCreate` model { #create }

First comes the **form**: what the client has to send. [`api_06_create/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_06_create/main.py):

```python title="api_06_create/main.py"
from pydantic import BaseModel


class NoteCreate(BaseModel):
    """What the client sends to create a note. It does not send the id: the server gives it."""
    title: str              # required: there is no default value
    done: bool = False      # optional: not sent → False


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate):
    """Create a note. The body is JSON with a title field (and, if you wish, done)."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1                   # the next free id
    NOTES[new_id] = {"id": new_id, **note.model_dump()}  # model → dictionary
    return NOTES[new_id]
```

Let us go through the new things one by one:

| Code | What it means |
|---|---|
| `class NoteCreate(BaseModel)` | a **Pydantic model**: a class that describes the shape of the data with typed fields |
| `title: str` | a required field: there is no default value |
| `done: bool = False` | an optional field: if it is not sent, it is `False` |
| `@app.post("/notes")` | the same address as in `GET /notes`, but **another method**, so another sign |
| `status_code=201` | on success answer **`201 Created`**, not `200` |
| `note: NoteCreate` | a model parameter: FastAPI takes it **from the body** of the request |
| `note.model_dump()` | model → an ordinary dictionary `{"title": ..., "done": ...}` |
| `max(NOTES, default=0) + 1` | the next number; `default=0` is for the case of an empty dictionary |

Now FastAPI has **three** sources of parameters: the path, the query string and the body. The rule grows like this: a parameter annotated with a **Pydantic model** is taken from the body.

??? question "Think: why does `NoteCreate` have no `id` field?"
    The number is given by the **server**, not the client. If `id` were in the model, Taras could send `{"id": 1, "title": "..."}` and overwrite somebody else's note. The input model describes only what the client is **allowed** to send. What it gets back is another model (step 7).

### The result { #result-6 }

```text
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Купити хліб"}'
{"id":4,"title":"Купити хліб","done":false}
[HTTP 201]
$ curl http://127.0.0.1:8000/notes/4
{"id":4,"title":"Купити хліб","done":false}
[HTTP 200]
```

- `-X POST` is the method; `-H 'Content-Type: application/json'` is the mark on the envelope; `-d '...'` is the body.
- `done` was not sent, so the model put in `False`.
- Note `4` can now be read with `GET`, until the server restarts.

The server console shows both the **body** and what the function received, which is no longer a dictionary but a model object:

```text
──► POST /notes   тіло: {"title": "Купити хліб"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
◄── 201 POST /notes · 9.0 мс
```

In the console, `тіло` means "body", `ендпоінт` means "endpoint" and `мс` means "ms".

### When the letter does not match the form { #validation }

The answers to "wrong letters":

```text
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"done":true}'
{"detail":[{"type":"missing","loc":["body","title"],"msg":"Field required","input":{"done":true}}]}
[HTTP 422]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Помити посуд","done":"так"}'
{"detail":[{"type":"bool_parsing","loc":["body","done"],"msg":"Input should be a valid boolean, unable to interpret input","input":"так"}]}
[HTTP 422]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"x","done":"yes"}'
{"id":5,"title":"x","done":true}
[HTTP 201]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Поле зайве","color":"red"}'
{"id":6,"title":"Поле зайве","done":false}
[HTTP 201]
```

```text
──► POST /notes   тіло: {"done": true}
◄── 422 POST /notes · 1.0 мс   ← FastAPI відповів сам, наш код не викликався

──► POST /notes   тіло: {"title": "x", "done": "yes"}
    ендпоінт create_note(note=NoteCreate(title='x', done=True))
◄── 201 POST /notes · 1.5 мс

──► POST /notes   тіло: {"title": "Поле зайве", "color": "red"}
    ендпоінт create_note(note=NoteCreate(title='Поле зайве', done=False))
◄── 201 POST /notes · 1.2 мс
```

In these outputs, `Помити посуд` means "Wash the dishes", `так` means "yes", `Поле зайве` means "An extra field", and the note with the arrow says: "FastAPI answered by itself, our code was not called".

| Body | Response | Why |
|---|---|---|
| `{"done": true}` | `422`, `missing`, `loc: ["body", "title"]` | a required field is missing |
| `{"title": "...", "done": "так"}` | `422`, `bool_parsing` | Pydantic does not treat `так` as a boolean |
| `{"title": "x", "done": "yes"}` | `201`, `done: true` | Pydantic **converted** the string `"yes"` to `True` |
| `{"title": "...", "color": "red"}` | `201`, without `color` | **extra fields are silently dropped**: the model does not have them |

Two more cases that happen in real life (through `TestClient`):

```text
тіло {}                    → {'detail': [{'type': 'missing', 'loc': ['body', 'title'], 'msg': 'Field required', 'input': {}}]}
тіло '{"title": "x",'      → {'detail': [{'type': 'json_invalid', 'loc': ['body', 14], 'msg': 'JSON decode error', ...}]}
```

Broken JSON gives `422` too, and `loc` shows the position of the character where parsing stopped.

??? question "Think: `"yes"` became `True`, and the extra field `color` disappeared without an error. Is that good or bad?"
    It depends on the API. The usual mode of Pydantic is **lax**: it converts what it can and does not complain about extras. That is easier for clients.

    But Taras could send `"colour"` with a different spelling for years and not know that the server ignores it. A model can be made strict: with `model_config = ConfigDict(extra="forbid")` an extra field gives `422`. For strict mode, see [Part III: strict mode](../02_typing_and_pydantic/strict_mode.md) and [Pydantic ConfigDict](../02_typing_and_pydantic/config_dict.md).

## Step 7. A response model: what the client sees { #response-model }

A week goes by. Dmytro adds an internal field `secret` to the notes, for himself and not for clients. And he sees with horror that `GET /notes/1` hands it to Taras: the function returns the whole dictionary, and FastAPI turns **all of it** into JSON.

??? question "Think: how can you guarantee that only `id`, `title` and `done` go outside, even if something else appears in the dictionary?"
    You could build a new dictionary of three fields by hand in every function. But there are many functions, and you are sure to forget one.

    It is better to describe the **output** the same way you described the input: a model `Note` with three fields. And to tell FastAPI: "before sending, pass the result through this model". Then the extras are cut off in one place for everyone.

[`api_07_response_model/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_07_response_model/main.py):

```python title="api_07_response_model/main.py"
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False, "secret": "внутрішнє"},
    # ...
}


class NoteCreate(BaseModel):
    """Input: what the client sends to create a note."""
    title: str
    done: bool = False


class Note(BaseModel):
    """Output: a note as the client sees it."""
    id: int
    title: str
    done: bool


@app.get("/notes", response_model=list[Note])
def list_notes(...): ...


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int):
    ...
    return NOTES[note_id]                # a dictionary with secret → FastAPI keeps only id, title, done


@app.post("/notes", response_model=Note, status_code=201)
def create_note(note: NoteCreate): ...
```

The value `внутрішнє` means "internal".

`response_model=Note` in the decorator is a **filter on the way out**: FastAPI takes what the function returned, builds a `Note` from it and sends only the fields of `Note`. For a list it is `list[Note]`.

### The result { #result-7 }

```text
у словнику: {'id': 1, 'title': 'Купити молоко', 'done': False, 'secret': 'внутрішнє'}
відповідь:  {'id': 1, 'title': 'Купити молоко', 'done': False}
```

The first line is what is "in the dictionary", the second is the "response". The dictionary has `secret`, the response does not. There is one more gift: a **Schemas** section has appeared at the bottom of `/docs`, because `/openapi.json` now describes both models:

```text
schemas: ['HTTPValidationError', 'Note', 'NoteCreate', 'ValidationError']
```

Taras sees in `/docs` what to send (`NoteCreate`) and what he will get (`Note`), with no messages back and forth with Dmytro.

A response model also **checks** the output: if the function returns a dictionary without `title`, the client gets `500`, and the server console shows `ResponseValidationError`. An error on the server is better than broken data in Taras's app. You will see such an error live in [chapter 4](04_crud.md#pitfall-null).

### Two models, two directions { #two-models }

```mermaid
flowchart TD
    subgraph s1["1. The request"]
        direction LR
        body["JSON body<br>{title, color}"]
    end
    subgraph s2["2. Input: NoteCreate"]
        direction LR
        in{"is there a title?<br>is done a bool?"}
        e422["422<br>the function is not called"]
    end
    subgraph s3["3. The function"]
        direction LR
        fn["create_note(note)<br>a dictionary with secret"]
    end
    subgraph s4["4. Output: Note"]
        direction LR
        out["only id, title, done<br>201 JSON"]
    end
    s1 --> s2
    in -->|no| e422
    in -->|yes, extras dropped| fn
    fn --> out
    class body step;
    class in decision;
    class e422 error;
    class fn step;
    class out success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| | `NoteCreate` (input) | `Note` (output) |
|---|---|---|
| who fills it in | the client | the server |
| `id` | no: the server gives it | yes |
| where it is stated | the parameter type `note: NoteCreate` | `response_model=Note` |
| what FastAPI does | checks the body, `422` on an error | cuts off the extras, checks the output |

## A client in Python: `requests` { #client }

Taras does not write his app in Python, but Python is handy for checking Dmytro's API. The **`requests`** library is the most popular HTTP client for Python: the same as `curl`, but from code.

The script [`client/requests_notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/client/requests_notes.py) checks `/health`, so run it against [`api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project), the full version of the API that we will reach in [chapter 7](07_project.md). The endpoints are the ones you already know:

```bash
cd examples/notes_api/api_12_project && fastapi dev     # first terminal
cd examples/notes_api/client
pip install -r requirements.txt
python requests_notes.py                                 # second terminal
```

Three ways to pass data in `requests`:

| Argument | Where it puts the data | `Content-Type` | What for |
|---|---|---|---|
| `params={"search": "мол"}` | into the **address**: `?search=мол` | — | `GET`: search, filters |
| `json={"title": "..."}` | into the **body**, as JSON | `application/json` | `POST`/`PATCH` to FastAPI |
| `data={"title": "..."}` | into the **body**, as an HTML form | `application/x-www-form-urlencoded` | sites with forms (Django) |

### Correct requests { #client-ok }

```python
requests.get(f"{BASE}/notes", params={"search": "мол", "limit": 5})
requests.post(f"{BASE}/notes", json={"title": "Купити хліб"})
```

The output:

```text
=== 1. GET: дані в адресі — params=
  ЗАПИТ     GET http://127.0.0.1:8000/notes?search=мол&limit=5
            тіла немає
  ВІДПОВІДЬ 200 OK: [{"id": 1, "title": "Купити молоко", "done": false}]

=== 2. POST: дані в тілі — json=
  ЗАПИТ     POST http://127.0.0.1:8000/notes
            Content-Type: application/json
            тіло: {"title": "Купити хліб"}
  ВІДПОВІДЬ 201 Created: {"id": 4, "title": "Купити хліб", "done": false}
```

In this output, `ЗАПИТ` means "REQUEST", `ВІДПОВІДЬ` means "RESPONSE", `тіла немає` means "no body", `тіло` means "body". The headings say "1. GET: data in the address" and "2. POST: data in the body".

`params=` built the query string and encoded the Cyrillic letters by itself. `json=` turned the dictionary into JSON and set `Content-Type` by itself.

### Four "wrong" attempts { #client-wrong }

Now let us check the question from the start of the chapter on a real server:

```python
requests.get(f"{BASE}/notes", params={"title": "Купити сир"})       # 3. GET with ?title=
requests.post(f"{BASE}/notes", params={"title": "Купити сир"})      # 4. POST, data in the address
requests.post(f"{BASE}/notes", data={"title": "Купити сир"})        # 5. POST with a form
requests.put(f"{BASE}/notes/{note_id}", json={"title": "Нове"})     # 6. the wrong method
```

`Купити сир` means "Buy cheese", and `Нове` means "New".

```text
=== 3. Спроба: GET /notes?title=... — чи створить нотатку?
  ЗАПИТ     GET http://127.0.0.1:8000/notes?title=Купити+сир
            тіла немає
  ВІДПОВІДЬ 200 OK: [{"id": 1, "title": "Купити молоко", "done": false}, {"id": 2, "title": "Вивчити FastAPI", "done": false}, {"id": 3, "title": "Подзвонити мамі", "done": true}, {"id": 4, "title": "Купити хліб", "done": false}]
  нотаток до: 4, після: 4

=== 4. Спроба: POST, але дані в адресі — params=
  ЗАПИТ     POST http://127.0.0.1:8000/notes?title=Купити+сир
            тіла немає
  ВІДПОВІДЬ 422 Unprocessable Entity: {"detail": [{"type": "missing", "loc": ["body"], "msg": "Field required", "input": null}]}

=== 5. Спроба: POST з формою — data=
  ЗАПИТ     POST http://127.0.0.1:8000/notes
            Content-Type: application/x-www-form-urlencoded
            тіло: title=Купити сир
  ВІДПОВІДЬ 422 Unprocessable Entity: {"detail": [{"type": "model_attributes_type", "loc": ["body"], "msg": "Input should be a valid dictionary or object to extract fields from", "input": "title=%D0%9A%D1%83%D0%BF%D0%B8%D1%82%D0%B8+%D1%81%D0%B8%D1%80"}]}

=== 6. Спроба: не той метод — PUT
  ЗАПИТ     PUT http://127.0.0.1:8000/notes/4
            Content-Type: application/json
            тіло: {"title": "Нове"}
  ВІДПОВІДЬ 405 Method Not Allowed: {"detail": "Method Not Allowed"}
```

`Спроба` means "Attempt". The headings ask or say: 3, "will it create a note?"; 4, "POST, but data in the address"; 5, "POST with a form"; 6, "the wrong method". The line `нотаток до: 4, після: 4` says "notes before: 4, after: 4".

| Attempt | Response | What happened |
|---|---|---|
| 3. `GET` with `?title=` | `200`, notes **4 → 4** | `GET /notes` is the list. FastAPI simply **ignores** the unknown parameter `title`. Nothing was created, and there is no error either: the sneakiest case |
| 4. `POST` with `params=` | `422`, `loc: ["body"]`, `missing` | the `POST` came to the right sign, but the **envelope is empty**: the data is on the address, and FastAPI expects it in the body |
| 5. `POST` with `data=` | `422`, `model_attributes_type` | there is a body, but it is a **form** `title=...`, not JSON. Pydantic could not make an object out of a string |
| 6. `PUT` | `405 Method Not Allowed` | the address `/notes/4` exists, but there is no `PUT` sign above it. It is not `404`: the door is there, just not for this verb |

The conclusion, checked on the server: **a `POST` to FastAPI = `json=`**. Data in the address does not create anything, neither with `GET` nor with `POST`.

??? question "Think: why did attempt 3 give `200` and not an error? It is clearly not what the client wanted."
    The server does not know what the client wanted. It sees `GET /notes`, a lawful request for the list. FastAPI does not check query string parameters that the function has not declared and does not treat them as an error. So the client got the list and would decide that all is well.

    That is why "did it get created?" is checked by the **status** (`201`) and the **response** (there is an `id`), not by the fact that "there was no error". The script counts the notes before and after: 4 and 4.

??? question "Think: and how do you accept a real HTML form, if you really need to?"
    For forms FastAPI has a separate marker `Form()` and the `python-multipart` library: [Form Data](https://fastapi.tiangolo.com/tutorial/request-forms/). But an API for apps almost always takes JSON.

## The rule { #rule }

- Creating is `@app.post`, the data goes in the JSON **body**, success is `201`.
- The input is described by a Pydantic model (`NoteCreate`): FastAPI takes a model parameter from the body and checks it. An error → `422` with `loc: ["body", ...]`.
- The output is described by a response model (`response_model=Note`): the extras are cut off, the output is checked.
- In `requests`: `params=` goes into the address, `json=` into a JSON body, `data=` into a form body. To FastAPI, use `json=`.
- FastAPI silently ignores unknown query string parameters and extra body fields, so check the status and the response.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| what we accept | an HTML form, `request.POST` | JSON, a Pydantic model |
| description of the input data | `forms.Form` / `ModelForm` | `class NoteCreate(BaseModel)` |
| the check | `form.is_valid()`, you call it yourself | automatic, before the function is called |
| check errors | `form.errors` in the template, status `200` with the page | `422` with JSON `detail` |
| what we return | `redirect(...)` or a page | `201` and the JSON of the new note |
| what to give out | the template shows what you decide | `response_model=Note` |
| protection from other people's forms | a CSRF token | not needed for a JSON API (authentication is another topic) |

`NoteCreate` is a Django form for JSON: fields, types, what is required, the check. The difference is that FastAPI calls `is_valid()` for you. For how Django creates the same note, see [ModelForm and CRUD](https://nikoriak.dev/notes_chat_app/en/tutorials/02_first_model/modelform_and_crud/) and [Django forms](https://nikoriak.dev/notes_chat_app/en/04_forms_and_validation/django_forms_full/) in the book Notes Chat App.

## Compare with the previous step { #diff }

Step 5 → 6 (`1 file changed, 31 insertions(+), 20 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_05_query_params/main.py examples/notes_api/api_06_create/main.py
```

```diff
+from pydantic import BaseModel
+class NoteCreate(BaseModel):
+    title: str              # required: there is no default value
+    done: bool = False      # optional: not sent → False
+@app.post("/notes", status_code=201)
+def create_note(note: NoteCreate):
+    log_step("ендпоінт create_note", note=note)
+    new_id = max(NOTES, default=0) + 1
+    NOTES[new_id] = {"id": new_id, **note.model_dump()}
+    return NOTES[new_id]
```

Step 6 → 7 (`1 file changed, 30 insertions(+), 25 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_06_create/main.py examples/notes_api/api_07_response_model/main.py
```

```diff
-    1: {"id": 1, "title": "Купити молоко", "done": False},
+    1: {"id": 1, "title": "Купити молоко", "done": False, "secret": "внутрішнє"},
+class Note(BaseModel):
+    id: int
+    title: str
+    done: bool
-@app.get("/notes")
+@app.get("/notes", response_model=list[Note])
-@app.get("/notes/{note_id}")
+@app.get("/notes/{note_id}", response_model=Note)
-@app.post("/notes", status_code=201)
+@app.post("/notes", response_model=Note, status_code=201)
```

## Check yourself { #check }

??? question "1. Where does FastAPI take the parameter `note: NoteCreate` from: the path, the query string or the body? And `note_id: int`?"
    `note: NoteCreate` comes from the body (the annotation is a Pydantic model). `note_id: int` comes from the path if the path has `{note_id}`, otherwise from the query string.

??? question "2. The client sent `{"title": 123}`. What happens?"
    `422`, `string_type`: in its usual mode Pydantic does **not** convert a number to a string for a `str` field. (But it does convert the string `"yes"` to a `bool`.)

??? question "3. Why did a `POST` with `params={"title": ...}` give `422` with `loc: ["body"]` and not `["body", "title"]`?"
    There was no body at all. FastAPI never got to checking the fields: the whole body is missing.

??? question "4. You removed `response_model=Note`, and the function returns a dictionary with `secret`. What will the client see?"
    The whole dictionary, `secret` included. Without a response model FastAPI turns everything the function returned into JSON.

??? question "5. What do `405` and `404` mean, and how do they differ?"
    `404`: there is no such address. `405`: the address exists, but this method is not supported on it (`PUT` on `/notes/4`, where there are only `GET`, `PATCH`, `DELETE`).

## What's next { #next }

**Growth point.** Taras creates notes. But the user has ticked "done", and there is no way to change a note. And a wrong note cannot be deleted. [Chapter 4. Changing and Deleting: `PATCH` and `DELETE`](04_crud.md).

Official FastAPI documentation: [Request Body](https://fastapi.tiangolo.com/tutorial/body/) — [the data model](https://fastapi.tiangolo.com/tutorial/body/#create-your-data-model), [the result](https://fastapi.tiangolo.com/tutorial/body/#results); [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/) — [the `response_model` parameter](https://fastapi.tiangolo.com/tutorial/response-model/#response-model-parameter); [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/). The `requests` library: [Quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/) — [parameters in the address](https://requests.readthedocs.io/en/latest/user/quickstart/#passing-parameters-in-urls), [more complicated `POST` requests](https://requests.readthedocs.io/en/latest/user/quickstart/#more-complicated-post-requests).
