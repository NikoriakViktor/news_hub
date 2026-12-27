---
title: "FastAPI Request Body: Pydantic BaseModel and 422 Errors"
description: "How FastAPI accepts a JSON request body: a Pydantic BaseModel, nested models, partial updates with PATCH, and why you get 422 and what loc means."
---

# FastAPI Request Body: Pydantic BaseModel and 422 Errors

**In short.** To accept JSON, describe it with a class based on `BaseModel` and use that class as the type of an endpoint parameter. FastAPI reads the body, checks all the fields and passes a ready object to the function. If the data does not fit, the client gets `422`, and `loc` in the response shows which field is wrong.

> **What you will take away from this chapter.** You will see how a client sends the server a whole document (a note with a title, a "done" mark, a shopping list) and how much manual work it takes to accept it without a framework. Then the same work will move into a Pydantic model, and FastAPI will connect the model to HTTP: it reads the body, checks all the fields together and answers `422` with the exact place of each error. Finally: nested models, a body together with path and query parameters, and a partial update with `PATCH`. Code: [`examples/fastapi_core/body_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/body_demo.py), versions: FastAPI 0.168.4, Pydantic 2.14.

## Story: a new note from the phone { #story }

In the [previous chapter](path_and_query.md) Taras only **read** notes: a number in the address, filters after `?`. Now Olena wants to **add** a note from her phone. A title, "done or not", a shopping list, tags: this is no longer a couple of numbers, and it will not fit into an address.

??? question "Think: where in an HTTP request do you put a "note" document?"
    In the request **body**. The address says *where* to send it (`POST /notes`), and the body carries the document itself, most often JSON:

    ```text
    POST /notes HTTP/1.1
    Content-Type: application/json

    {"title": "Купити хліб", "done": false}
    ```

    (The title "Купити хліб" means "Buy bread".) The structure of a request byte by byte is in [Part I](../01_http_and_rest/http_anatomy.md).

## First, plain Python { #plain-python }

The server receives the body as **bytes**. To accept a note without a framework means to parse the JSON, check every field and decide what to answer:

```python title="body_demo.py (plain Python)"
def create_note_plain(raw_body: bytes) -> tuple[int, dict]:
    try:
        data = json.loads(raw_body)                                   # bytes → dictionary
    except json.JSONDecodeError:
        return 400, {"error": "тіло не JSON"}
    title = data.get("title")
    if not isinstance(title, str) or not 1 <= len(title) <= 100:     # rules for title
        return 400, {"error": "title: рядок 1–100 символів"}
    done = data.get("done", False)
    if not isinstance(done, bool):                                    # rules for done
        return 400, {"error": "done: true або false"}
    return 201, {"title": title, "done": done}
```

Four bodies that Taras sent:

```text
   {"title": "Купити хліб", "done": false}  -> (201, {'title': 'Купити хліб', 'done': False})
   {"title": "", "done": "maybe"}           -> (400, {'error': 'title: рядок 1–100 символів'})
   not json                                 -> (400, {'error': 'тіло не JSON'})
   {"title": "Купити хліб", "done": "true"} -> (400, {'error': 'done: true або false'})
```

(The error messages in the output mean: `title: a string of 1–100 characters`, `the body is not JSON`, `done: true or false`.)

??? question "Think: in the second body both fields are wrong. How many errors did Taras learn about? And is the refusal of the fourth one fair?"
    Only one: the `title` check returned an answer, and it never got to `done`. Taras will fix the title, send it again, and only then learn about `done`: two rounds instead of one.

    The fourth refusal is unfair. The mark came as the string `"true"` (values from forms are often sent this way), and the manual check `isinstance(done, bool)` rejected it, although turning `"true"` into `True` would be reasonable.

## The problem { #problem }

Checking the body by hand hurts in four places:

1. **Every rule is its own `if`.** Twenty fields mean twenty `if`s, and you can make a mistake in each.
2. **Errors arrive one at a time.** The client fixes them in rounds.
3. **Type conversion is also manual.** Either too strict, as with `"true"`, or too lax.
4. **Every endpoint invents its own error format.** And the documentation for the client has to be written separately, and it will go out of date.

## How Pydantic solves it { #pydantic-solution }

First without FastAPI, only the model. The rules move from `if`s into **types**:

```python
class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    done: bool = False
```

This is the same `NoteCreate` as in [chapters 3](../notes_tutorial/03_writing.md#create) and [5](../notes_tutorial/05_rules_docs.md) of the notes.

The same four bodies through `NoteCreate.model_validate_json(...)`:

```text
   {"title": "Купити хліб", "done": false}  -> NoteCreate(title='Купити хліб', done=False)
   {"title": "", "done": "maybe"}           -> 2 помилки: [(('title',), 'String should have at least 1 character'), (('done',), 'Input should be a valid boolean, unable to interpret input')]
   not json                                 -> 1 помилки: [((), 'Invalid JSON: expected ident at line 1 column 2')]
   {"title": "Купити хліб", "done": "true"} -> NoteCreate(title='Купити хліб', done=True)
```

(`2 помилки` means "2 errors", `1 помилки` "1 error".)

The model did the JSON parsing, the `title` check and the `done` check. Both errors come together, and the string `"true"` became the value `True`. Why types are converted exactly this way is in [Pydantic Strict Mode: Stop Automatic Type Conversion](../02_typing_and_pydantic/strict_mode.md).

But Pydantic knows nothing about HTTP. It does not read the request body, does not answer the client and does not turn a `ValidationError` into a response. FastAPI takes care of that part.

## How FastAPI solves it { #solution }

In FastAPI it is enough to declare a function parameter with the model's type:

```python
@app.post("/notes", status_code=201)
def create_note(note: NoteCreate) -> NoteCreate:
    return note
```

??? question "Think: there is no `{note}` in the path, and the type is not a simple one. Where will FastAPI take `note` from?"
    From the request body. The rule from the [previous chapter](path_and_query.md#where-from): a parameter whose type is a Pydantic model is looked for in the **body** (JSON). A simple type would be looked for in the query string.

The same four bodies, now as real HTTP requests:

```text
   {"title": "Купити хліб", "done": false}  -> 201 {'title': 'Купити хліб', 'done': False}
   {"title": "", "done": "maybe"}           -> 422 [(['body', 'title'], 'String should have at least 1 character'), (['body', 'done'], 'Input should be a valid boolean, unable to interpret input')]
   not json                                 -> 422 [(['body', 0], 'JSON decode error')]
   {"title": "Купити хліб", "done": "true"} -> 201 {'title': 'Купити хліб', 'done': True}
```

| Who | What it does |
|---|---|
| **Pydantic** | checks and converts the data according to the model: `NoteCreate`, `Field`, `bool`, `Literal` |
| **FastAPI** | decides **where** to take a value from (path, query string, body); reads the body; calls Pydantic; turns errors into `422` with `loc`; describes the model in OpenAPI |

`loc` now starts with `body`: the error is in the body. The code `422 Unprocessable Content` means the request arrived and was understood, but the data did not pass the check. How it differs from `400` is in [HTTP Status Codes for REST APIs: List and When to Use](../01_http_and_rest/status_codes.md).

### How it works inside { #inside }

A `POST /notes` request with the body `{"title": "", "done": "maybe"}`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1 · body → JSON"]
        direction LR
        A1["body bytes"] --> A2["{'title': '', 'done': 'maybe'}"]
    end
    subgraph S2 ["2 · NoteCreate checks every field"]
        direction LR
        B1["title='': min_length=1"] --> B2["error 1"]
        B3["done='maybe': bool"] --> B4["error 2"]
    end
    subgraph S3 ["3 · all errors collected at once"]
        direction LR
        C1["detail: 2 errors<br>loc body.title, body.done"] --> C2["422"]
    end
    S1 --> S2 --> S3

    class A1,A2,B1,B3 step
    class B2,B4 warning
    class C1 decision
    class C2 error
```

Pydantic does not stop at the first error: the client sees **all** the problems of the request at once. The `create_note` function is not called: only checked data ever reaches it.

### Extra fields { #extra }

Taras also sent a color, which the server does not know: `{"title": "Купити хліб", "color": "yellow"}`.

```text
   зайве поле color                         -> 201 {'title': 'Купити хліб', 'done': False}
```

(`зайве поле color` means "extra field color".)

By default the model **ignores** unknown fields: `color` was silently dropped (and `done`, which Taras did not send, got its default value). If an extra field is more likely a client's typo than its right, turn on `model_config = {"extra": "forbid"}`: then you get `422` with `Extra inputs are not permitted`. There is an example in [step 3](#patch) below.

## Step 1. Nested models and lists { #nested }

Olena is going to the market. Her note is a list: several items, and each item has its own fields, a text and a quantity. A model can contain another model and lists:

```python
class Item(BaseModel):
    text: str = Field(min_length=1)
    count: int | None = None


class NoteWithItems(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    items: list[Item] = Field(min_length=1)
    tags: set[str] = set()
```

```text
   два пункти, мітка двічі -> 201 {'title': 'На базар', 'items': [{'text': 'молоко', 'count': None}, {'text': 'яйця', 'count': 10}], 'tags': ['покупки', 'дім']}
   порожній текст пункту   -> 422 [(['body', 'items', 0, 'text'], 'String should have at least 1 character')]
   без пунктів             -> 422 [(['body', 'items'], 'List should have at least 1 item after validation, not 0')]
```

(The three rows mean: "two items, a tag twice", "empty item text", "no items". `На базар` is "To the market", `яйця` "eggs", `покупки` "shopping", `дім` "home".)

??? question "Think: what does `loc: ['body', 'items', 0, 'text']` mean?"
    The path to the error, like an address inside a document: body → the `items` list → element number `0` (the first) → the `text` field. The client can highlight exactly the row of the list that needs fixing.

`set[str]` removed the repeated tag `дім`: a set keeps each value once. It does not guarantee the order, so your tags may come out the other way round.

## Step 2. Path, query string and body together { #mixed }

Replace note number 3 completely (`PUT`) and at the same time ask to notify Olena's other devices:

```python
@app.put("/notes/{note_id}")
def replace_note(note_id: int, note: NoteCreate, notify: Annotated[bool, Query()] = False) -> dict:
    ...
```

FastAPI sorts the parameters by the same rule: `note_id` is in the path, `note` is a model, so it is the body, and `notify` is the query string.

```text
   PUT /notes/3?notify=true -> 200 {'note_id': 3, 'notify': True, 'note': {'title': 'Подзвонити мамі ввечері', 'done': False}}
   PUT /notes/x (дві помилки) -> 422 [(['path', 'note_id'], 'Input should be a valid integer, unable to parse string as an integer'), (['body', 'title'], 'String should have at least 1 character')]
```

(`дві помилки` means "two errors"; the title "Подзвонити мамі ввечері" is "Call mum in the evening".)

Errors from different places of the request also arrive together: one in `path`, the other in `body`.

## Step 3. Partial update: `PATCH` { #patch }

Olena ticked the "done" box. Sending the whole note for the sake of one field is awkward, and that is what `PATCH` is for: "change only what I sent". In a model for `PATCH` all fields are optional:

```python
class NoteUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    title: str | None = Field(default=None, min_length=1, max_length=100)
    done: bool | None = None


@app.patch("/notes/1")
def update_note(changes: NoteUpdate) -> dict:
    fields = changes.model_dump(exclude_unset=True)  # only the fields the client really sent
    STORED.update(fields)
    return {"changes": fields, "stored": STORED}
```

??? question "Think: why `exclude_unset=True`? What happens without it if you send only `{"done": true}`?"
    Without it `model_dump()` returns **all** the fields, and the ones that were not sent come with their default values: `{'title': None, 'done': True}`. The note's title would be erased, although the client did not touch it. `exclude_unset=True` keeps only what really came in the body.

```text
   {'done': True}        -> 200 {'changes': {'done': True}, 'stored': {'title': 'Купити молоко', 'done': True}}
   {'title': None}       -> 200 {'changes': {'title': None}, 'stored': {'title': None, 'done': True}}
   {'tittle': 'X'}       -> 422 [(['body', 'tittle'], 'Extra inputs are not permitted')]
```

The first and third rows work as intended: only the "done" mark changed, and the typo `tittle` was caught by `extra="forbid"`. The second is a trap: the client **explicitly** sent `null`, and the note was left without a title.

??? question "Think: `title: str | None` allows `None`, because otherwise the field could not be left out. How then do you forbid an explicit `null` but allow leaving the field out?"
    With a validator. A validator does not see the default value, but it does see an explicitly sent one:

    ```python
    class NoteUpdateSafe(NoteUpdate):
        @field_validator("title", "done")
        @classmethod
        def not_null(cls, value: object) -> object:
            if value is None:
                raise ValueError("не може бути null; щоб не змінювати поле, просто не надсилай його")
            return value
    ```

    ```text
       {'title': None}       -> 422 [(['body', 'title'], 'Value error, не може бути null; щоб не змінювати поле, просто не надсилай його')]
       {'done': True}        -> 200 {'changes': {'done': True}}
    ```

    The message says: "cannot be null; to leave the field unchanged, just do not send it".

    This is exactly how `NoteUpdate` is made in [chapter 5 of the notes](../notes_tutorial/05_rules_docs.md): there the validator lives in the model itself. About validators: [Pydantic field_validator, model_validator, computed_field](../02_typing_and_pydantic/validators.md).

## The body in the documentation { #openapi }

The model gets into `/openapi.json` as a schema, and `/docs` shows it to the client with an example and the rules:

```text
   {"properties": {"title": {"type": "string", "maxLength": 100, "minLength": 1, "title": "Title"}, "done": {"type": "boolean", "title": "Done", "default": false}}, "type": "object", "required": ["title"], "title": "NoteCreate"}
```

`Field(min_length=1)` became `minLength: 1`, `max_length=100` became `maxLength: 100`, and `done: bool = False` became an optional field with `default: false`. In the same way the numeric bounds `ge` and `le` become `minimum` and `maximum`. You wrote the rules once and got both the check and the documentation.

## Later, in the news project { #news-hub }

In the news aggregator the request body is not a note but a task "collect the news from these pages" or a correction of an already collected news item. The techniques are the same:

| Technique | Where |
|---|---|
| the body is a model with a validator | `ScrapeRequest` with `@field_validator("pages")` in `POST /api/scrape` ([step 2](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages); in [step 1](../tutorials/01_fastapi_basics/scrape_endpoint.md) it is still a manual check) |
| limiting a list | `pages: list[HttpUrl] = Field(max_length=20)` |
| `PATCH` with `exclude_unset=True` and a ban on `null`, as in `NoteUpdateSafe` | `NewsPatch` in `PATCH /api/news/{news_id}` ([step 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |

## Error 422 and other common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `def f(note: dict)` for the body | no field checks and no schema in `/docs` | a Pydantic model |
| `POST` with data as `def f(title: str)` | `title` goes into the query string, not the body | a model in the body |
| `model_dump()` without `exclude_unset=True` in `PATCH` | fields that were not sent are overwritten with default values | `model_dump(exclude_unset=True)` |
| <code>title: str &#124; None = None</code> in `PATCH` without a validator | an explicit `null` erases a required field | a validator that rejects `None` |
| a list without `max_length` | the client sends a million elements | `Field(max_length=...)` |

## Debugging { #debugging }

- `422` with `loc: ['body', 0]` and `JSON decode error` means the body is not JSON. Check the `Content-Type: application/json` header and the quotes (JSON allows only double ones).
- `422` with `loc: ['body']` and `Field required` means there is no body at all: the client sent a `POST` without one.
- Fields do not change in `PATCH`? Look at what `model_dump(exclude_unset=True)` returns: maybe the client sends the field under a different name.

## Security { #security }

- **Limit sizes:** `max_length` for strings and lists. The limit on the size of the whole body is `max_body_size` ([Middleware](../06_middleware_cache_jobs/middleware.md)).
- **A validator checks not only the format but also whether something is allowed.** In the notes this is hardly needed, but in the news project the client sends an address that the server will then open itself: `only_rbc` in `ScrapeRequest` does not let other domains in, and this check has to be written precisely: [step 1 → SSRF](../tutorials/01_fastapi_basics/scrape_endpoint.md#ssrf), [step 2 → `HttpUrl` in the body](../tutorials/02_typing_pydantic/newsitem_in_api.md#pages).
- **Do not accept in the body what the client has no right to change.** The input model (`NoteCreate`) contains no `id` and no note owner: the server sets them. This is OWASP API3, mass assignment: [OWASP API Top 10](../08_security/owasp_api_top10.md).

## Check yourself { #questions }

1. Where does FastAPI take `note` from in `def f(note: NoteCreate)`? And `limit` in `def f(limit: int = 10)`?
2. The body has two errors. How many elements will `detail` have?
3. What does `loc: ['body', 'items', 0, 'text']` mean?
4. What happens to a `color` field that the model does not have? How can you make it behave differently?
5. Why `exclude_unset=True` in `PATCH`?

??? success "Answers"

    1. `note` is a Pydantic model, so from the body (JSON); `limit` is a simple type, so from the query string.
    2. Two: Pydantic collects all errors at once.
    3. Body → the `items` list → the first element → the `text` field.
    4. It is silently dropped. With `model_config = {"extra": "forbid"}` you get `422`.
    5. So that the changes include only the fields that were sent, not the default values of all the others.

## What's next { #next }

[FastAPI Response Model, Status Codes and HTTPException](responses_and_errors.md): what the server returns: the shape of the response, the codes `201` and `204`, `404` through `HTTPException` and your own domain error.

**Sources:** FastAPI — [Request Body](https://fastapi.tiangolo.com/tutorial/body/), [Body — Multiple Parameters](https://fastapi.tiangolo.com/tutorial/body-multiple-params/), [Body — Fields](https://fastapi.tiangolo.com/tutorial/body-fields/), [Body — Nested Models](https://fastapi.tiangolo.com/tutorial/body-nested-models/), [Body — Updates](https://fastapi.tiangolo.com/tutorial/body-updates/); Pydantic — [Models](https://docs.pydantic.dev/latest/concepts/models/).
