---
title: "FastAPI Validation: Field, Query and Better API Docs"
description: "Validation in FastAPI: length limits with Field, number limits with Query ge and le, the 422 error, and clear endpoint descriptions in the /docs page."
---

# FastAPI Validation: Field, Query and Better API Docs { #rules-docs }

**In short.** `Field(min_length=1, max_length=100)` sets the rules for model fields, and `Annotated[int, Query(ge=1, le=100)]` sets them for query parameters. If the data breaks them, FastAPI answers `422` before your code runs, and the rules themselves show up in `/docs`.

> Route ["Zero to Hero: Notes"](index.md) · chapter 5 of 24 · [← 4. CRUD: PATCH and DELETE](04_crud.md) · [6. Depends: Shared Checks →](06_dependencies.md)
> Code: [`examples/notes_api/api_09_validation_docs`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_09_validation_docs) — [`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_09_validation_docs/main.py).
> Theory: [Path and query parameters: `Query` rules](../03_fastapi_core/path_and_query.md#query-validation), [OpenAPI and `/docs`](../03_fastapi_core/openapi.md).

> **What you will take away from this chapter.** You will learn to write rules for data where both the server and the client can see them: `Field(min_length=1, max_length=100)` for the fields of a model and `Annotated[int, Query(ge=1, le=100)] = 10` for query string parameters. You will see that FastAPI stops a broken rule **before** your code, with the exact address of the error. And you will turn `/docs` from a list of addresses into a real manual for the client: `summary` headings, `tags` groups, field descriptions and examples.

## Where we are { #where }

After [chapter 4](04_crud.md) Dmytro has full CRUD: `GET`, `POST`, `PATCH`, `DELETE`. Taras has already connected his app to the API and is tapping buttons.

| Method | Address | What it does |
|---|---|---|
| `GET` | `/notes?search=&done=&limit=` | the list |
| `GET` | `/notes/{note_id}` | one note |
| `POST` | `/notes` | create |
| `PATCH` | `/notes/{note_id}` | change |
| `DELETE` | `/notes/{note_id}` | delete |

## Story: an empty note and minus one { #story }

On Monday Taras writes to Dmytro: "A note without any text has appeared in my list. Just an empty line. And one more thing: by accident I passed `limit=-1`, and I got all the notes except the last one. Is that how it is meant to be?"

Dmytro opens the code of step 8 and checks. The answers of the `api_08_crud` server:

```text
POST /notes {'title': ''}        -> 201 {"id":4,"title":"","done":false}
POST /notes {'title': 'яяя…'}    -> 201 {"id":5,"title":"яяяяяяяяяяяяяяяяяяяяяяяяяяяя…   (500 символів)
GET /notes?limit=0               -> 200 []
GET /notes?limit=-1              -> 200 [ … усі, крім останньої … ]
GET /notes?limit=100000          -> 200 [ … усі … ]
```

In this output, `500 символів` means "500 characters", `усі, крім останньої` means "all except the last one", and `усі` means "all".

The server accepted everything. An empty text is a string, so the type `str` is satisfied. `-1` is a whole number, so the type `int` is satisfied. And the code says `result[:limit]`, so Python honestly ran `result[:-1]`: "everything except the last one".

??? question "Think: the type `title: str` is checked. So why did the empty note get through? And why is `limit=-1` not a type error?"
    A type answers the question "**what is it**?": a string or a number. But not the question "**what must it be like**?": not empty, no longer than 100 characters, from 1 to 100. `""` is a perfectly good string, and `-1` is a perfectly good whole number. A type does not see this.

    We need **rules** on top of the type. And they have to be written so that not only the server sees them but Taras too: otherwise he will find them out by trial and error.

Dmytro could add `if not note.title: raise HTTPException(...)` and `if limit < 1 or limit > 100: ...` to every endpoint. But he remembers his Django site: there the rules lived right in the description of a form field, `forms.CharField(min_length=1, max_length=100)`, and the form checked them by itself.

## Idea: a paper form with hints in the margins { #idea }

Imagine a paper form at a bank. Next to every field, in small print: "full name: in block letters, up to 100 characters", "amount: from 1 to 100,000". The cashier checks the form **before** taking it to the vault. A wrongly filled form is handed back at once, with a mark showing which field is wrong.

??? question "Think: in this comparison, what is the cashier, and what are the hints in the margins?"
    The **hints in the margins** are the rules written next to a field: `Field(min_length=1, max_length=100)`, `Query(ge=1, le=100)`. The **cashier** is FastAPI together with Pydantic: it checks the request before it calls your function (the "vault"). And the **mark on the form** is a `422` response with `loc`: the exact address of the field that is wrong.

    And one more thing: the same hints are printed on the form for the client. In FastAPI that is `/docs`: there Taras sees "from 1 to 100" before his first request.

## Theory: rules on top of the type { #theory }

### Rules for a model field: `Field` { #field }

A field of a Pydantic model can have not only a type but also **rules**, written in `Field(...)`:

```python
from pydantic import BaseModel, Field

class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")
```

The strings in the code are in Ukrainian: `текст нотатки` means "the text of the note", `Купити хліб` means "Buy bread", and `чи виконано` means "whether it is done".

| What is in `Field` | What it means | Where you see it |
|---|---|---|
| `min_length=1` | the string is at least 1 character long | the check + `/docs` (`minLength`) |
| `max_length=100` | no longer than 100 | the check + `/docs` (`maxLength`) |
| the first argument `False` | the default value: the field is optional | `/docs` (`default`) |
| no default value | the field is required | `/docs` (`required`) |
| `description="..."` | a description of the field | only `/docs` |
| `examples=[...]` | an example value | only `/docs`: the **Try it out** button fills it in |

For numbers there are `ge` (≥, greater or equal), `gt` (>), `le` (≤), `lt` (<). For strings there is also `pattern=` (a regular expression). The full list is in the [Pydantic reference](../02_typing_and_pydantic/README.md).

**Rules are part of the description of the data, not of the code of an endpoint.** The `NoteCreate` model is used in `POST`, and `NoteUpdate` with the same `Field(None, min_length=1, max_length=100)` is used in `PATCH`. A rule is written once next to a field and works everywhere the model is used.

### Rules for a query string parameter: `Query` in `Annotated` { #query }

The parameter `limit` is not a field of a model but a parameter of a function. It gets its rules like this:

```python
from typing import Annotated
from fastapi import Query

def list_notes(
    limit: Annotated[int, Query(ge=1, le=100, description="скільки нотаток віддати (1–100)")] = 10,
): ...
```

The description `скільки нотаток віддати (1–100)` means "how many notes to return (1–100)". Let us take this apart piece by piece:

```text
limit:  Annotated[ int,  Query(ge=1, le=100, ...) ]  = 10
 ^ ім'я           ^ тип  ^ правила і опис для FastAPI    ^ значення за замовчуванням
```

The labels under the line say: `ім'я` is "name", `тип` is "type", `правила і опис для FastAPI` is "rules and description for FastAPI", `значення за замовчуванням` is "default value".

- **`Annotated[type, ...]`** is a standard Python notation (the `typing` module): "the type is `int`, and here are some extra notes for it". Python ignores these notes, FastAPI reads them.
- **`Query(...)`** is a note that says "this is a query string parameter, and these are its rules". The same `ge`, `le`, `min_length`, `max_length`, `description` as in `Field`.
- **`= 10`** is an ordinary Python default value. If `?limit=` is not passed, it will be 10.

This is what the official FastAPI documentation advises: the rules go into `Annotated`, the default value goes after `=`. You will meet the old notation `limit: int = Query(10, ge=1)` in other people's code; it works the same way, but it is not written in new code.

??? question "Think: why did `search` get a rule too, `max_length=50`? What is wrong with a search a million characters long?"
    The server compares every character of the search with every note. A million characters in `?search=` is extra work for the server and a huge line in the logs. A length limit is a cheap protection against accidental and deliberate "heavy" requests. Taras sees the rule too: the search field in his app will also be limited to 50 characters.

### Who checks, and when { #who-checks }

It is not your code that checks but FastAPI, **before** the function is called:

```mermaid
flowchart TD
    subgraph s1["1. A request arrives"]
        direction LR
        req["GET /notes?limit=0"]
    end
    subgraph s2["2. FastAPI reads the function's parameters"]
        direction LR
        sig["limit: Annotated[int,<br>Query(ge=1, le=100)] = 10"]
    end
    subgraph s3["3. The check"]
        direction LR
        t["'0' → int 0"] --> chk{"0 ≥ 1?"}
    end
    subgraph s4["4. The result"]
        direction LR
        bad["422 greater_than_equal<br>loc: query, limit"]
        ok["call list_notes(limit=…)"]
    end
    s1 --> s2 --> s3
    chk -- no --> bad
    chk -- yes --> ok
    class req,sig,t step;
    class chk decision;
    class bad error;
    class ok success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

The consequence: inside `list_notes` you can **trust** `limit`, it is certainly from 1 to 100. Not a single `if limit < 1` in the code.

### Closing the `null` trap: a validator { #not-null }

In [chapter 4](04_crud.md#pitfall-null) a `PATCH` with the body `{"title": null}` broke the server with `500`. The reason: in `NoteUpdate` the value `None` meant two different things, "the field was not sent" and "`null` was sent". `Field(min_length=1)` will not help here: length rules apply only to strings, and `None` is not a string.

??? question "Think: how do you tell "not sent" from "`null` was sent" if the model field equals `None` in both cases?"
    Look at **whether the field check was run**. If the field was not sent, Pydantic takes the default value and by default **does not check** it. But if `null` came in the body, the field check runs with `None`. So a check that sees `None` knows for certain: the client sent `null` explicitly.

You write such a check of your own for a field with the `@field_validator` decorator. This is a **validator**:

```python
class NoteUpdate(BaseModel):
    """Input for PATCH: you send only what you change."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value):
        """None means "the field was not sent". An explicit null in the body is a 422 error, not "erase the field"."""
        if value is None:
            raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
        return value
```

The error message `не може бути null; щоб не змінювати поле, просто не надсилай його` means "cannot be null; to leave the field unchanged, just do not send it".

| Line | What it means |
|---|---|
| `@field_validator("title", "done")` | "call this function for the fields `title` and `done` when they came in the data" |
| `raise ValueError(...)` | the check failed: Pydantic turns it into a `value_error` error, and FastAPI into `422` |
| `return value` | the check passed: this value goes into the field |

The responses of the `api_09_validation_docs` step (`TestClient`):

```text
{"title": null} → 422 {"detail": [{"type": "value_error", "loc": ["body", "title"], "msg": "Value error, не може бути null; щоб не змінювати поле, просто не надсилай його", "input": null, "ctx": {"error": {}}}]}
{"done": null} → 422 {"detail": [{"type": "value_error", "loc": ["body", "done"], "msg": "Value error, не може бути null; щоб не змінювати поле, просто не надсилай його", "input": null, "ctx": {"error": {}}}]}
{"done": true} → 200 {"id": 1, "title": "Купити молоко", "done": true}
```

Now the error is where it belongs: the **input** failed the check, so `422`, and from `msg` the client understands what to do. Such a request does not reach the endpoint, and the data is not spoiled. This validator stays in `NoteUpdate` in all the following steps, and in the step with migrations it covers the new field `content` too. More about validators: [Pydantic BaseModel: Field, model_validate and model_dump](../02_typing_and_pydantic/pydantic_models.md) and [the official docs](https://docs.pydantic.dev/latest/concepts/validators/#field-validators).

### Documentation: `summary`, `tags`, `description` { #docs }

Rules are half of the work. The other half is for Taras to learn about them without reading Dmytro's code. FastAPI builds a description of the API (**OpenAPI**) from the code and shows it at `/docs`. This is what goes there:

| Where in the code | What appears in `/docs` |
|---|---|
| `FastAPI(title=..., description=..., version=...)` | the title and description of the whole API at the top of the page |
| `@app.get(..., summary="Список нотаток")` | a short heading of the endpoint in the list (`Список нотаток` means "List of notes") |
| `@app.get(..., tags=["notes"])` | a group: endpoints with the same tag stand together |
| the function's docstring | the longer description of the endpoint |
| `Field(description=..., examples=[...])` | the description and example of a field in the model schema |
| `Query(ge=1, le=100, description=...)` | the rules and description of a parameter: `minimum`, `maximum` |

`/docs` is only a nice page. The real description is the JSON at `/openapi.json`. That is what client generators, Postman and other programs read.

## Code change { #change }

The [`main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_09_validation_docs/main.py) of step 9 is the same CRUD as in step 8, with three changes.

**1. The description of the application:**

```python
app = FastAPI(
    title="Нотатки",
    description="Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.",
    version="0.9.0",
)
```

The title means "Notes", and the description says: "A learning API for notes: create, find, change, delete. The data is in the memory of the process."

**2. Rules for the model fields:**

```python
class NoteCreate(BaseModel):
    """Input for POST."""
    title: str = Field(min_length=1, max_length=100, description="текст нотатки", examples=["Купити хліб"])
    done: bool = Field(False, description="чи виконано")


class NoteUpdate(BaseModel):
    """Input for PATCH: you send only what you change."""
    title: str | None = Field(None, min_length=1, max_length=100)
    done: bool | None = None

    @field_validator("title", "done")
    @classmethod
    def not_null(cls, value): ...   # the body is above, in the section on null
```

**3. Rules for query parameters and documentation of the endpoints:**

```python
@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(
    search: Annotated[str, Query(max_length=50, description="шукати текст у назві")] = "",
    done: Annotated[bool | None, Query(description="true — виконані, false — невиконані")] = None,
    limit: Annotated[int, Query(ge=1, le=100, description="скільки нотаток віддати (1–100)")] = 10,
):
    """Notes with a search, a filter and a limit on the amount."""
```

`шукати текст у назві` means "search for text in the title", and `true — виконані, false — невиконані` means "true: done, false: not done".

There is a new endpoint `GET /health` with `tags=["system"]`: "is the server alive?". Monitoring systems love it: once a minute they ask `/health` and wait for `200`.

The bodies of the functions have not changed by a single line: the rules and the documentation are in the signature and the decorator.

## The result { #result }

Run it from the folder `examples/notes_api/api_09_validation_docs`: `fastapi dev`. The same "bad" requests that broke step 8 (run on 2026-12-18, FastAPI 0.168):

```text
POST /notes {"title": ""}
→ 422 {"detail":[{"type":"string_too_short","loc":["body","title"],
       "msg":"String should have at least 1 character","input":"","ctx":{"min_length":1}}]}

POST /notes {"title": "яяя…"}   (101 символ)
→ 422 {"detail":[{"type":"string_too_long","loc":["body","title"],
       "msg":"String should have at most 100 characters", … ,"ctx":{"max_length":100}}]}

GET /notes?limit=0
→ 422 {"detail":[{"type":"greater_than_equal","loc":["query","limit"],
       "msg":"Input should be greater than or equal to 1","input":"0","ctx":{"ge":1}}]}

GET /notes?limit=101
→ 422 {"detail":[{"type":"less_than_equal","loc":["query","limit"],
       "msg":"Input should be less than or equal to 100","input":"101","ctx":{"le":100}}]}

GET /notes?search=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx   (51 символ)
→ 422 {"detail":[{"type":"string_too_long","loc":["query","search"],
       "msg":"String should have at most 50 characters", … ,"ctx":{"max_length":50}}]}

GET /notes?limit=2
→ 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
```

(`символ` means "characters".)

How to read the error:

| Field | Value | What it says |
|---|---|---|
| `loc` | `["body", "title"]` | where: in the **body**, the field `title` |
| `loc` | `["query", "limit"]` | where: in the **query string**, the parameter `limit` |
| `type` | `string_too_short`, `greater_than_equal` | which rule is broken: a stable name for a program |
| `msg` | `String should have at least 1 character` | the same in human language |
| `input` | `"0"` | what exactly arrived (note: from the address it is the string `"0"`) |
| `ctx` | `{"ge": 1}` | the parameters of the rule |

Taras's app can take `loc` and highlight in red exactly the field that is wrong.

And this is what the server console shows at the same time:

```text
──► POST /notes   тіло: {"title": ""}
◄── 422 POST /notes · 7.4 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes?limit=0
◄── 422 GET /notes?limit=0 · 2.3 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes?limit=2
    ендпоінт list_notes(search='', done=None, limit=2)
◄── 200 GET /notes?limit=2 · 1.4 мс
```

In the console, `тіло` means "body", `ендпоінт` means "endpoint", `мс` means "ms", and the note with the arrow says: "FastAPI answered by itself, our code was not called".

Between `──►` and `◄──` there is nothing for the bad requests: Dmytro's functions were not even called. The "cashier" handed the form back at the window.

### What Taras saw in `/docs` { #result-docs }

Open `http://127.0.0.1:8000/docs`. The endpoints are now in two groups, **notes** and **system**, and each one has a short heading. This is what is in `/openapi.json` (shortened):

```text
info: {'title': 'Нотатки', 'description': "Навчальний API нотаток: створити, знайти, змінити, видалити. Дані — у пам'яті процесу.", 'version': '0.9.0'}

GET    /health            ['system'] Сервер працює
GET    /notes             ['notes']  Список нотаток
POST   /notes             ['notes']  Створити нотатку
GET    /notes/{note_id}   ['notes']  Одна нотатка
PATCH  /notes/{note_id}   ['notes']  Змінити нотатку
DELETE /notes/{note_id}   ['notes']  Видалити нотатку
```

The headings are, from top to bottom: "The server works", "List of notes", "Create a note", "One note", "Change a note", "Delete a note".

The parameter `limit` in the schema:

```json
{
  "name": "limit",
  "in": "query",
  "required": false,
  "schema": {"type": "integer", "maximum": 100, "minimum": 1, "default": 10,
             "description": "скільки нотаток віддати (1–100)", "title": "Limit"},
  "description": "скільки нотаток віддати (1–100)"
}
```

The model `NoteCreate`:

```json
{"properties": {"title": {"type": "string", "maxLength": 100, "minLength": 1, "title": "Title",
                          "description": "текст нотатки", "examples": ["Купити хліб"]},
                "done": {"type": "boolean", "title": "Done", "description": "чи виконано", "default": false}},
 "type": "object", "required": ["title"], "title": "NoteCreate", "description": "Вхід для POST."}
```

(`Вхід для POST.` means "Input for POST.")

The line `ge=1, le=100` in Dmytro's code became `"minimum": 1, "maximum": 100` in Taras's documentation. One source of truth: the rule changed in the code, so it changed in `/docs` too.

??? question "Think: the rule `Field(min_length=1)` is both in `NoteCreate` and in `NoteUpdate`. What happens if you send `PATCH /notes/1` with the body `{}`?"
    `200`, the note does not change. In `NoteUpdate` the field `title` is optional (`Field(None, ...)`). The rule `min_length=1` is checked only when the field **has arrived**. No field, nothing to check. But `{"title": ""}` gives `422 string_too_short`.

## The rule { #rule }

> **The type says "what it is", the rule says "what it must be like".** Write rules next to a field or a parameter: `Field(...)` for models, `Annotated[type, Query(...)] = default` for the query string. Then FastAPI checks them before your code, and `/docs` shows them to the client. Give endpoints a `summary` and `tags`, and the application a `title` and a `description`.

## How Django does it { #django }

| What | Django | FastAPI |
|---|---|---|
| a rule for a field | `forms.CharField(min_length=1, max_length=100)` in a form, or `serializers.CharField(max_length=100)` in DRF | `Field(min_length=1, max_length=100)` in a Pydantic model |
| length in the database | `models.CharField(max_length=100)`: the column `VARCHAR(100)` | there is no database yet in this chapter; we will get to it in [chapter 10](10_orm.md) |
| checking | `form.is_valid()` / `serializer.is_valid()`: **you** call it in the view | FastAPI does it itself, before the function is called |
| `?limit=` parameters | `int(request.GET.get("limit", 10))` + your own checks | `Annotated[int, Query(ge=1, le=100)] = 10` |
| an error | a form with `form.errors`; DRF gives `400 {"title": ["..."]}` | `422 {"detail": [{"loc": [...], "type": ..., "msg": ...}]}` |
| API documentation | DRF + `drf-spectacular`, descriptions through `@extend_schema` | `/docs` automatically from types and `Field`/`Query` |

The idea is the same as in Django forms: the rule lives next to the field. The difference is in **who** starts the check. In Django you write `if form.is_valid():` in the view. In FastAPI the check is part of calling the function: if you are inside the body of the function, the data is already correct. For how this works in Django, see [forms](https://nikoriak.dev/notes_chat_app/en/04_forms_and_validation/django_forms_full/) and [DRF serializers](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_serializers_full/) in the Django book.

## Compare with the previous step { #diff }

```bash
git diff --no-index examples/notes_api/api_08_crud/main.py examples/notes_api/api_09_validation_docs/main.py
```

What you will see in the diff:

- imports: `+ from typing import Annotated`, `Query`, `Field`, `field_validator`;
- `FastAPI(title=...)` → `FastAPI(title=..., description=..., version=...)`;
- `title: str` → `title: str = Field(min_length=1, max_length=100, ...)`;
- `NoteUpdate`: + the validator `not_null`;
- `limit: int = 10` → `limit: Annotated[int, Query(ge=1, le=100, ...)] = 10`;
- in every decorator: `+ tags=[...], summary="..."`;
- a new endpoint `GET /health`;
- the bodies of the functions are unchanged.

## Check yourself { #check }

??? question "1. `GET /notes?limit=abc` and `GET /notes?limit=0` both give `422`. How do their `type` values differ?"
    `limit=abc` is `int_parsing`: it is not a number at all, the type does not fit. `limit=0` is `greater_than_equal`: there is a number, but it breaks the rule `ge=1`. The type is checked first, then the rules.

??? question "2. Dmytro wants the search to be at least 2 characters long if it is passed. What has to be added?"
    `search: Annotated[str, Query(min_length=2, max_length=50, ...)] = ""`. The trick: the rule does not check the default value `""`, because it did not come from the client. And `?search=a` gives `422 string_too_short`.

??? question "3. Where in `/docs` will Taras see that `title` is required and `done` is not?"
    In the `NoteCreate` schema: `"required": ["title"]`, and `done` has `"default": false`. In the `/docs` interface required fields are marked with a red asterisk `*`.

??? question "4. Why are `tags` and `summary` still needed if they do not affect a single request?"
    They are only for people and programs that read the description of the API. But without them `/docs` is a list of dozens of `GET`s that look alike. Groups and headings turn the documentation from a list into a manual.

## What's next { #next }

**Growth point.** There are rules and there is documentation. But Dmytro notices a repetition: the call `find_note(note_id)` stands in three endpoints: `get`, `patch`, `delete`. If he forgets it in a fourth one, there will be a `500` instead of a `404`. And the `skip`/`limit` rules will be needed in one more list too: copy them? In [chapter 6](06_dependencies.md) FastAPI will call shared code before an endpoint by itself: **dependencies**.

**Official FastAPI documentation:**

- [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/) — `Annotated` and `Query(max_length=...)`; [numeric rules](https://fastapi.tiangolo.com/tutorial/path-params-numeric-validations/) — `ge`, `le`.
- [Body - Fields](https://fastapi.tiangolo.com/tutorial/body-fields/) — `Field` in models.
- [Path Operation Configuration](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/) — `tags`, `summary`, the description from the docstring.
- [Metadata and Docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/) — `title`, `description`, `version`.
