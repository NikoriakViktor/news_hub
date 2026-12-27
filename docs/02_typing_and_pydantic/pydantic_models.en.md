---
title: "Pydantic BaseModel: Field, model_validate and model_dump"
description: "Pydantic BaseModel with examples: Field limits, model_validate, model_dump and mode json, exclude_unset for PATCH, from_attributes and changes since v1."
---

# Pydantic BaseModel: Field, model_validate and model_dump

**In short.** A Pydantic model is a class based on `BaseModel` whose fields have types. `Model.model_validate(data)` checks incoming data and creates an object, and `model.model_dump()` returns a dictionary. Use `model_dump(mode="json")` for JSON and `model_dump(exclude_unset=True)` for `PATCH`.

> **What you will take away from this chapter.** You will know both directions in which a model works: how it **checks** data on the way in (`model_validate`) and how it **gives it out** (`model_dump`). You will see in real runs why `PATCH` wipes fields, why `json.dumps` fails on a model and how not to give a password hash to a client. And if you have code on Pydantic 1, you will know what in it will break silently.

## First, plain Python { #plain-python }

Dmytro is writing a notes server. For him data from outside is a dictionary: it comes from the JSON of a request from Taras's app or from a web form that Olena writes in. Let us check a note without any library. It has three fields: a title, a due date and a "done" mark:

```python title="plain_note.py"
from datetime import date


def check_note(raw: dict) -> dict:
    """Check a note by hand: every rule is its own if."""
    title = raw.get("title")
    if not isinstance(title, str):
        raise ValueError("title: має бути рядком")
    title = title.strip()
    if not 1 <= len(title) <= 100:
        raise ValueError("title: від 1 до 100 символів")
    due = raw.get("due")
    try:
        due = date.fromisoformat(due)    # from JSON the date arrives as text
    except (TypeError, ValueError):
        raise ValueError("due: має бути дата РРРР-ММ-ДД") from None
    done = raw.get("done", False)
    if done in ("true", "1"):            # from a form or a query string text arrives
        done = True
    elif done in ("false", "0"):
        done = False
    if not isinstance(done, bool):
        raise ValueError("done: має бути true/false")
    return {"title": title, "due": due, "done": done}
```

```text
{"title": "  Купити молоко  ", "due": "2026-12-25", "done": "true"}
  -> {'title': 'Купити молоко', 'due': datetime.date(2026, 12, 25), 'done': True}
{"title": "", "due": "завтра"}
  -> помилка: title: від 1 до 100 символів
```

(The title in the first body means "Buy milk". In the second one `завтра` means "tomorrow", and the error says `title: from 1 to 100 characters`. The error messages in the code mean: `title` must be a string, `title` must be 1 to 100 characters, `due` must be a YYYY-MM-DD date, `done` must be true/false.)

More than twenty lines for three fields. And you can already see what hurts:

- **errors come one at a time**: in the second example both `title` and `due` are broken, but the client learned only about `title`;
- **the result is a dictionary again**: the editor will not suggest `note.title`, and you will see the typo `note["titel"]` only while the program runs;
- **conversion by hand**: `"true"` → `True`, text → date, strip spaces: you have to remember and write every such rule;
- **the rules are scattered** over `if`s: to find out what a note must be, you have to read all the code.

## How Pydantic solves it { #pydantic-solution }

The same rules as a class declaration:

```python title="pyd_note.py"
from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class NoteCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)   # strip spaces

    title: str = Field(min_length=1, max_length=100)        # a string of 1 to 100 characters
    due: date                                               # a real date
    done: bool = False                                      # "true" → True by itself
```

```text
{"title": "  Купити молоко  ", "due": "2026-12-25", "done": "true"}
  -> NoteCreate(title='Купити молоко', due=datetime.date(2026, 12, 25), done=True)
{"title": "", "due": "завтра"}
  -> 2 помилки: [('title', 'String should have at least 1 character'),
                 ('due', 'Input should be a valid date or datetime, invalid character in year')]
```

(`2 помилки` means "2 errors".)

| Plain Python | Pydantic |
|---|---|
| every rule is its own `if` | a rule is the type and `Field(...)` of a class field |
| the first error stops the check | **all** errors together, each with its place (`loc`) |
| the result is a dictionary | the result is a `NoteCreate` object with editor hints |
| you write the conversion (`"true"` → `True`, spaces) yourself | the model does it by the type and `ConfigDict` |
| to understand the rules, read all the code | the rules are visible in one class |

A model **checks** data on the way in (`model_validate`) and **gives it out** (`model_dump`). Both directions come later in this chapter. And FastAPI then only calls this same model for the body of every request: see [request body and validation](../03_fastapi_core/request_body.md#plain-python).

## Story: the update that damaged a note { #story }

Dmytro has an endpoint `PATCH /notes/{note_id}`: it must change **only** the fields the client sent. The body model is simple: no field is required:

```python
class NoteUpdate(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None
    done: bool = False
```

Olena marked the note "Купити молоко" ("Buy milk") as done, and then added "2,5 %" to it. Taras's app sent `{"content": "2,5 %"}`. The text changed. But the title of the note became `null`, and the note itself was suddenly "not done" again.

Dmytro reads the code and sees: he writes `patch.model_dump()` into the database. He changes it to `model_dump(exclude_none=True)`, "do not write `None`". The title no longer disappears. But the "done" mark still drops off after every change of the text: `done: False` is written, although nobody sent it.

Then Dmytro tries `model_dump(exclude_defaults=True)`, "do not write default values". A change of the text is now clean. But Olena can no longer remove the "done" mark: the body `{"done": false}` simply changes nothing.

On top of that, Dmytro wants to put a ready model into the Redis cache with `json.dumps(model.model_dump())` and gets a `TypeError`.

Three problems, and all of them are about how a model **gives out** data. You will get the answer [at the end](#solution), and by then you will have worked it out yourself.

## Step 1. The idea: a reception desk and a packing room { #idea }

Imagine a parcel drop-off point.

- **The reception desk.** You bring a box labelled "a book, up to 2 kg". A worker opens it, weighs it, checks it. If there is a brick inside, the parcel is not accepted, and you are told what exactly is wrong. If all is well, the parcel is now "checked", and from then on people work with it without worry.
- **The packing room.** A checked parcel has to be sent somewhere. To the department next door it can be handed as it is. For air mail it has to be repacked by strict rules: only allowed materials. And the waybill lists only the things that really are in the parcel.

A Pydantic model is both rooms. The reception is the check on the way in. The packing room is the conversion on the way out.

??? question "Think: on the way out you want to give "only what the client sent in `PATCH`". What information must the model remember from the reception for this?"
    Not only the values of the fields but also **which fields arrived**. The value `None` in a field can mean two different things: "the client sent `null`" or "the client did not send this field, and the default value was used". Pydantic really does remember this; you will see it in [step 6](#exclude-unset).

## Step 2. The mental model: two directions { #mental-model }

Data arrives from outside as dictionaries and strings: the JSON of a request, a database row, an LLM answer, a snapshot file. The code further on wants to work with objects whose fields have the promised types and limits. A Pydantic model is the place where one turns into the other: **checking on the way in** (`model_validate`) and **conversion on the way out** (`model_dump`). Both directions have parameters that decide whether `null` gets into the database, whether a password hash goes to the client and whether `json.dumps` fails. A separate matter is those who are moving from Pydantic 1: some old code works with a warning, and some behaves differently without any warning.

Here are both directions on one diagram:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    IN["dict, JSON, an object with attributes"] -->|"model_validate<br>model_validate_json"| M["model:<br>types + Field limits"]
    IN -->|"did not pass"| E["ValidationError"]
    M -->|"model_dump()"| PY["dict with Python objects:<br>datetime, UUID, Decimal"]
    M -->|"model_dump(mode='json')"| JS["dict with JSON types only"]
    M -->|"model_dump_json()"| STR["a JSON string"]

    class IN step
    class M,PY,JS,STR success
    class E error
```

Let us read the diagram from left to right:

- **Input.** `model_validate` accepts a dictionary or an object with attributes. `model_validate_json` accepts a JSON string and parses it by itself. If the data does not fit, a `ValidationError` is raised: an exception (a Python error) that lists **all** the problems.
- **The model.** An object whose fields have the promised types and limits from `Field`.
- **Output.** Three ways to give the data out. `model_dump()` is a dictionary with Python objects. `model_dump(mode="json")` is a dictionary with only what exists in JSON. `model_dump_json()` is a ready JSON string right away.

If you have seen Pydantic 1, the names there were different. Here is the full correspondence:

| Task | Pydantic 2 | Pydantic 1 |
|---|---|---|
| check a dictionary | `Model.model_validate(data)` | `Model.parse_obj(data)` |
| check a JSON string | `Model.model_validate_json(text)` | `Model.parse_raw(text)` |
| check an object with attributes (ORM) | `model_validate(obj)` + `ConfigDict(from_attributes=True)` | `from_orm(obj)` + `Config.orm_mode` |
| to a dictionary | `model_dump()` | `.dict()` |
| to a JSON string | `model_dump_json()` | `.json()` |
| a copy with changes | `model_copy(update=...)` | `.copy(update=...)` |
| JSON Schema | `Model.model_json_schema()` | `Model.schema()` |
| settings | `model_config = ConfigDict(...)` | `class Config:` |
| field / model validator | `@field_validator` / `@model_validator` | `@validator` / `@root_validator` |
| check a non-model (`list[X]`, `TypedDict`) | `TypeAdapter(list[X]).validate_python(...)` | `parse_obj_as(list[X], ...)` |

A few terms from the table:

- **ORM** (object-relational mapping) is a library that shows database rows as Python objects. In the notes server it is SQLAlchemy.
- **JSON Schema** is a standard machine-readable description of what JSON must look like. FastAPI builds `/docs` from it.
- **A validator** is your own function that checks a field or the whole model. More in [Validators](validators.md).
- **`TypeAdapter`** is "a model without a model": it checks any type, for example `list[X]`, without a separate class.

All the methods of Pydantic 2 start with `model_`. This way they do not clash with your fields: a field `json` or `copy` in a model is not a problem.

## Step 3. `Field`: limits { #field }

Let us start with the reception. `Field(...)` adds limits to a field: a minimum length, bounds of a number, a pattern. The example is [`examples/pydantic_v2/models_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/models_demo.py):

```python title="models_demo.py (fragment)"
class NoteCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    budget: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    tags: list[str] = Field(default_factory=list, max_length=5)
```

Besides the title there are three new fields here, to show limits for different types. Let us read them:

- `title` is a string from 1 to 100 characters.
- `budget` is how much money the task of the note needs. `Decimal` (an exact decimal number, without the rounding errors of `float`), greater than zero (`gt` is greater than), at most 10 digits, 2 of them after the point.
- `color` is the colour of the card by a **regular expression** (a string pattern): `#` and six hexadecimal digits, for example `#ffcc00`.
- `tags` is a list of at most 5 items. `default_factory=list` creates a new empty list for every object.

The script sends bad data to the model in **all four** fields at once: `{"title": "", "budget": -10, "color": "червоний", "tags": ["a"] * 6}` (`червоний` means "red").

??? question "Think: will Pydantic stop at the first error or show all four? And what will the `input` for the budget be, `-10` or `-10.0`?"
    All four. Each line is the error type, the path to the field and the value that arrived:

    ```text
    --- 1. Field: обмеження
       ('string_too_short', ('title',), '')
       ('greater_than', ('budget',), -10)
       ('string_pattern_mismatch', ('color',), 'червоний')
       ('too_long', ('tags',), ['a', 'a', 'a', 'a', 'a', 'a'])
    ```

    (The heading means "Field: limits".)

The errors are collected all at once, not only up to the first one: the client fixes the request in one go. `input` is the value the client sent, unchanged (`-10`, not `-10.0`).

Here are all the `Field` parameters you meet most often:

| What for | `Field` parameters |
|---|---|
| numbers | `gt`, `ge`, `lt`, `le`, `multiple_of`; for `Decimal`: `max_digits`, `decimal_places` |
| strings | `min_length`, `max_length`, `pattern` |
| lists, sets | `min_length`, `max_length`: the number of items |
| default value | `default`, `default_factory` (for `list`, `dict` and everything mutable) |
| names in JSON | `alias`, `validation_alias`, `serialization_alias` |
| documentation | `description`, `examples`, `title`: they get into `/docs` |
| output | `exclude=True`: never gets into `model_dump` |

Let us decode the abbreviations. `gt` is greater than, `ge` greater than or equal, `lt` less than, `le` less than or equal, `multiple_of` means a multiple of. An **alias** is another name of a field in JSON: for example `published_at` in Python and `publishedAt` in JSON. `validation_alias` works only on the way in, `serialization_alias` only on the way out.

## Step 4. `model_dump`: `mode="python"` and `mode="json"` { #dump }

Now the packing room. A note with a link to a recipe is given out. The `Note` model has fields of six different types: `UUID` (a unique identifier), `str`, `Decimal`, `datetime`, `HttpUrl` (a web address) and `set`. The script compares `model_dump()` and `model_dump(mode="json")` for each field.

??? question "Think: which of these six values can you put into `json.dumps` without an error?"
    Only the `str`. On the left is the type in `model_dump()`, on the right what `mode="json"` gives:

    ```text
    --- 2. model_dump(): mode='python' проти mode='json'
       id         UUID      → '6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f'
       title      str       → 'Купити на борщ'
       budget     Decimal   → '350.50'
       created_at datetime  → '2026-11-11T12:05:00Z'
       link       HttpUrl   → 'https://recipes.example/'
       tags       set       → ['кухня']
       json.dumps(model_dump()): Object of type UUID is not JSON serializable
       model_dump_json(): {"id":"6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f","title":"Купити на борщ","budget":" ...
    ```

    (The heading compares `mode='python'` with `mode='json'`; the title "Купити на борщ" means "Buy for borshch", and the tag `кухня` means "kitchen".)

    `json.dumps` failed on the very first unfamiliar type, `UUID`. The `json` module knows only strings, numbers, `True`/`False`, `None`, lists and dictionaries.

- **`model_dump()`** (mode `python`) leaves Python objects: `UUID`, `Decimal`, `datetime`, `HttpUrl`, `set`. Convenient further in the code, but `json.dumps` fails on it.
- **`model_dump(mode="json")`** gives only JSON types. `Decimal` becomes the **string** `"350.50"` (not a number, so that precision is not lost). A `datetime` with UTC becomes an ISO 8601 string with `Z`. A `set` becomes a list. An `HttpUrl` becomes a normalized address with `/` at the end.
- **`model_dump_json()`** gives a JSON string right away, faster than `json.dumps(model_dump(mode="json"))`. It is a convenient way to put a model into Redis.

Two terms from here. **ISO 8601** is the international format for writing dates and times: `2026-11-11T12:05:00Z`. The letter `Z` means UTC, universal time without an offset. A **normalized address** is an address brought to one standard form. More in [URLs, email and dates](special_types.md).

FastAPI turns a model into JSON for the response by itself. `mode="json"` is needed when the dictionary does **not** go into a FastAPI response: into Redis, queues, `JSONResponse`, a file.

## Step 5. `model_validate` from an object: `from_attributes` { #from-attributes }

A database row arrives not as a dictionary but as **an object with attributes**: `row.id`, `row.username`. In the example a row of the users table is imitated by a simple `dataclass` `UserRow` with three fields: `id`, `username` and `password_hash`. Two models have only `id` and `username`: `User` with `ConfigDict(from_attributes=True)` and `UserNoAttrs` without it.

```python title="models_demo.py (fragment)"
@dataclass
class UserRow:                  # instead of a database row: an object with attributes, not a dictionary
    id: int
    username: str
    password_hash: str


class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
```

??? question "Think: what will `User.model_validate(row)` give? And `UserNoAttrs.model_validate(row)`? And will `password_hash` get into the result?"
    ```text
    --- 3. model_validate з об'єкта
       from_attributes=True: id=1 username='olena'
       без from_attributes: model_type
    ```

    (The heading means "model_validate from an object", and `без` means "without".)

    With `from_attributes` the model read the attributes of the object. Without it you get the error `model_type`: "I expected a dictionary or a model". `password_hash` did not get into the result: the model has no such field.

A database row (`NoteRow` and `UserRow` in the notes server) is an object with attributes, not a dictionary. Without `ConfigDict(from_attributes=True)` the model will not accept it. Fields that the model does not have (`password_hash` in `UserRow`) do not get into the result: a response model is also a filter.

`ConfigDict` holds the settings of a model. About `from_attributes` with nested models and an async database, see [`ConfigDict`](config_dict.md#from-attributes).

## Step 6. `exclude_unset` and `PATCH` { #exclude-unset }

`PATCH` must change only the fields the client sent. For this the model remembers what exactly was sent (`model_fields_set`):

This is the same `NoteUpdate` model from the story: `title` and `content` default to `None`, `done` to `False`. The script sends three different bodies and prints for each one four variants of `model_dump` and `model_fields_set`, the set of fields that really arrived.

- `exclude_unset=True`: drop the fields that **were not** in the body.
- `exclude_defaults=True`: drop the fields whose value **equals** the default.
- `exclude_none=True`: drop the fields whose value is **`None`**.

??? question "Think: the body `{"content": "2,5 %"}`. Which of the four variants gives exactly `{'content': '2,5 %'}`?"
    Two: `exclude_unset` and `exclude_defaults`. `model_dump()` gave `title: None` and `done: False`, which nobody sent. This is exactly what wiped Olena's note. `exclude_none` left `done: False`.

    ```text
       тіло {"content": "2,5 %"}   model_dump()={'title': None, 'content': '2,5 %', 'done': False}
                                   exclude_unset={'content': '2,5 %'}  exclude_defaults={'content': '2,5 %'}  exclude_none={'content': '2,5 %', 'done': False}  fields_set={'content'}
    ```

    (`тіло` means "body".)

??? question "Think: the body `{"done": false}`: the client deliberately removes the "done" mark. Which variant keeps this change?"
    Only `exclude_unset` (and `exclude_none`, but by accident: `False` is not `None`). `exclude_defaults` dropped `done`, because `False` equals the default value. The change disappeared.

    ```text
       тіло {"done": false}        model_dump()={'title': None, 'content': None, 'done': False}
                                   exclude_unset={'done': False}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'done'}
    ```

??? question "Think: and the body `{"title": null}`? The field was sent, but the value is `null`."
    `exclude_unset` let the `None` through: the field was sent, after all.

    ```text
       тіло {"title": null}        model_dump()={'title': None, 'content': None, 'done': False}
                                   exclude_unset={'title': None}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'title'}
    ```

    Now `title = None` goes into the database. What to do about it is below.

Here is the whole output together:

```text
--- 4. exclude_unset, exclude_defaults, exclude_none
   тіло {"content": "2,5 %"}   model_dump()={'title': None, 'content': '2,5 %', 'done': False}
                               exclude_unset={'content': '2,5 %'}  exclude_defaults={'content': '2,5 %'}  exclude_none={'content': '2,5 %', 'done': False}  fields_set={'content'}
   тіло {"title": null}        model_dump()={'title': None, 'content': None, 'done': False}
                               exclude_unset={'title': None}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'title'}
   тіло {"done": false}        model_dump()={'title': None, 'content': None, 'done': False}
                               exclude_unset={'done': False}  exclude_defaults={}  exclude_none={'done': False}  fields_set={'done'}
```

And a table that brings all four variants together:

| Parameter | What it drops | For `PATCH` |
|---|---|---|
| nothing | — | **no**: `title: None` and `done: False` will overwrite what is in the database |
| `exclude_unset=True` | fields that were not in the body | **yes**: the only correct one |
| `exclude_defaults=True` | fields whose value equals the default | no: `{"done": false}` is a deliberate change, and it vanished |
| `exclude_none=True` | fields with the value `None` | no: `done: False`, which nobody sent, stayed |

**An explicit `null` is the trap of `exclude_unset`.** The body `{"title": null}` gave `{'title': None}`: the field was sent, so it is "set". If the database column is `NOT NULL` or the response model requires a string, you get `500`, not `422`. The type `str | None = None` here means "may be left out", but it also allows `null`. You can forbid `null` and keep the field optional with a validator:

```python title="models_demo.py (fragment)"
class NoteUpdateSafe(BaseModel):
    title: str | None = Field(None, min_length=1)
    content: str | None = None

    @field_validator("title", "content")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        if value is None:                 # the validator does not see the default value, only a sent one
            raise ValueError("поле можна не передавати, але не можна передати null")
        return value
```

Let us read the validator:

- `@field_validator("title", "content")` means "run this function for the fields `title` and `content`".
- `@classmethod`: the validator belongs to the class, not to a particular object: there is no object yet, it is being checked.
- If `None` arrived, the validator raises `ValueError`. Pydantic turns it into a validation error of the type `value_error`.

??? question "Think: an empty body `{}`. The field `title` has the default value `None`. Will the validator fail on it too?"
    It will not:

    ```text
    --- 4b. явний null у PATCH
       без тіла: {}
       {'title': None}: [('value_error', ('title',), None)] Value error, поле можна не передавати, але не можна передати null
    ```

    (The heading means "an explicit null in PATCH", `без тіла` means "without a body", and the message says "the field may be left out, but null may not be sent".)

A field validator does not run for a default value (`validate_default=False`), so an empty body passes, and an explicit `null` does not.

## Step 7. What `model_dump` gives out: subclasses and `exclude` { #output }

Two more questions of the packing room: what happens when a "bigger" object is put into a field, and how to hide a field for good.

In the example `Admin` is a subclass of `User` with an extra field `password_hash`. The model `NoteWithOwner` (a note together with its owner) has two fields: `owner: User` and `any_owner: SerializeAsAny[User]`. The same `Admin` is put into both.

??? question "Think: the field is declared as `User`, and an `Admin` with `password_hash` was put into it. Will the hash go into `model_dump()`?"
    In the ordinary field, no. In `SerializeAsAny`, yes:

    ```text
    --- 5. підклас у полі базового типу
       {'owner': {'id': 1, 'username': 'dmytro'}, 'any_owner': {'id': 1, 'username': 'dmytro', 'password_hash': '$argon2id$...'}}
    --- 6. Field(exclude=True)
       {'username': 'olena'}
    ```

    (The headings mean "a subclass in a field of the base type" and `Field(exclude=True)`.)

    The second block is the model `Account` with `password_hash: str = Field(exclude=True)`. The field is in the model, but it did not get into the output.

- **A field of type `User` that holds an `Admin`** gives out only the fields of `User`. Pydantic 1 gave out all the fields of the subclass, including `password_hash`. `SerializeAsAny[User]` brings the old behaviour back, and the leak with it.
- **`Field(exclude=True)`**: the field is in the model but never gets into the output. A separate response model without this field is more reliable, like `User` in the notes server: it has only `id` and `username`.

## The answer to the story { #solution }

Back to Dmytro.

??? question "Think: how can Dmytro write into the database only what the app sent, and lose nothing?"
    - **`model_dump(exclude_unset=True)`.** It drops only the fields that were not in the body. `{"content": "2,5 %"}` gives exactly `{'content': '2,5 %'}`, and `{"done": false}` exactly `{'done': False}`.
    - `exclude_none` does not fit: it leaves `done: False`, which nobody sent. `exclude_defaults` does not fit: it loses a deliberate `{"done": false}`.
    - **The `not_null` validator** closes the last gap: an explicit `{"title": null}` gives `422` right at the entrance, not `500` in the database.
    - **For Redis**, use `model_dump_json()` or `model_dump(mode="json")`. Then `UUID`, `datetime` and `Decimal` become strings, and `json.dumps` is not needed.

The finished notes server does exactly this: `update_note` passes `changes.model_dump(exclude_unset=True)` to the storage, and the `not_null` validator forbids an explicit `null` ([CRUD](../notes_tutorial/04_crud.md)).

## Step 8. Migration from Pydantic 1 { #migration }

A lot of code on the internet and in old projects is written for Pydantic 1. What will happen to it on Pydantic 2? [`examples/pydantic_v2/migration_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/migration_demo.py) is the same code run on Pydantic 1.10 and 2.14:

First the output on Pydantic 1. This is "how it was" (the section headings mean "type conversion", "old methods", and "a subclass in a field of the base type"; `без content` means "without content"):

```text
=== Pydantic 1.10.27
--- перетворення типів
   title=123 (int → str)                   '123'
   priority='5' (str → int)                5
   priority=1.5 (float → int)              1
   priority=True (bool → int)              1
   Optional[str] без content               Note(title='a', priority=1, content=None)
--- старі методи
   .dict()                                 {'title': 'a', 'priority': 1, 'content': None}
   .json()                                 '{"title": "a", "priority": 1, "content": null}'
   .parse_obj({...})                       Note(title='a', priority=1, content=None)
   .copy(update=...)                       2
   .schema()['required']                   ['title', 'priority']
--- class Config: orm_mode
   Config.orm_mode + from_orm()            Out(title='a')
--- @validator
   @validator                              'a'
--- підклас у полі базового типу
   NoteWithOwner(owner=Admin(...)).dict()  {'owner': {'username': 'o', 'password_hash': 'h'}}
```

Pydantic 1 was very easy-going: the number `123` became a string, `1.5` was silently cut to `1`, and `Optional[str]` without a value became optional.

??? question "Think: which of these lines will give a different result on Pydantic 2? Try to guess at least three."
    ```text
    === Pydantic 2.14.4
    --- перетворення типів
       title=123 (int → str)                   ValidationError: string_type
       priority='5' (str → int)                5
       priority=1.5 (float → int)              ValidationError: int_from_float
       priority=True (bool → int)              1
       Optional[str] без content               ValidationError: missing
    --- старі методи
       .dict()                                 {'title': 'a', 'priority': 1, 'content': None}  ⚠ PydanticDeprecatedSince20
       .json()                                 '{"title":"a","priority":1,"content":null}'  ⚠ PydanticDeprecatedSince20
       .parse_obj({...})                       Note(title='a', priority=1, content=None)  ⚠ PydanticDeprecatedSince20
       .copy(update=...)                       2  ⚠ PydanticDeprecatedSince20
       .schema()['required']                   ['title', 'priority', 'content']  ⚠ PydanticDeprecatedSince20
       .model_dump()                           {'title': 'a', 'priority': 1, 'content': None}
       .model_copy(update=...)                 '2'
    --- class Config: orm_mode
       Config.orm_mode + from_orm()            PydanticUserError: You must set the config attribute `from_attributes=True` to use from_or  ⚠ PydanticDeprecatedSince20
    --- @validator
       @validator                              'a'  ⚠ PydanticDeprecatedSince20
    --- підклас у полі базового типу
       NoteWithOwner(owner=Admin(...)).dict()  {'owner': {'username': 'o'}}  ⚠ PydanticDeprecatedSince20
    ```

    The mark `⚠ PydanticDeprecatedSince20` means "works, but deprecated since version 2.0".

Three groups of changes:

1. **Works, but with a warning**: the old methods `.dict()`, `.json()`, `.parse_obj()`, `.copy()`, `.schema()`, `@validator`. The warning is `PydanticDeprecatedSince20`, and removal is promised in Pydantic 3. The replacement is mechanical, by the table above.
2. **Changed silently**: no warning, just a different result:
    - **an `int` no longer becomes a string** (`string_type`), and `1.5` is not cut to `1` (`int_from_float`). The string `"5"` into an integer and `True` into `1` Pydantic 2 still converts (more in [Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md));
    - **`Optional[str]` without a default value is now required.** In Pydantic 1 `Optional` added `= None` by itself;
    - **a subclass gives out only the fields of the declared type**;
    - **`model_copy(update=...)` does not check the values**: the field `priority: int` got the string `'2'`. `.copy` in Pydantic 1 did not check either, but it is easy to expect it from `model_*`. To check, use `Model.model_validate({**old.model_dump(), **changes})`.
3. **Breaks with a misleading message**: `class Config: orm_mode = True`. Pydantic 2 warns "'orm_mode' has been renamed to 'from_attributes'", but it does not rename it by itself: `{'orm_mode': True}` stays in `model_config`, and `from_orm` / `model_validate` from an object fails. You have to write `model_config = ConfigDict(from_attributes=True)`.

The second group is the most dangerous. Tests that only check "no exception" will not notice it. After a migration it is worth running the tests with data on the edges: numbers as strings, fractions in integer fields, omitted `Optional` fields.

## In the notes server { #notes-models }

The techniques of this chapter have their place in the finished notes server:

| What | Where |
|---|---|
| `Field(min_length=1, max_length=100)` on the title | `NoteCreate` in `schemas.py` ([rules and `/docs`](../notes_tutorial/05_rules_docs.md)) |
| `model_dump(exclude_unset=True)` for `PATCH`, the `not_null` validator | `update_note`, the `NoteUpdate` model ([CRUD](../notes_tutorial/04_crud.md)) |
| `model_validate` from a database row, `from_attributes=True` | `Note` from `NoteRow`, `User` from `UserRow` ([ORM](../notes_tutorial/10_orm.md)) |
| `model_dump()` into the constructor of a database row | `NoteRow(**data.model_dump(), owner_id=...)` in `storage.py` ([whose notes](../notes_tutorial/16_owner.md)) |
| a response model without `password_hash` | `User`: only `id` and `username` ([login](../notes_tutorial/15_auth.md)) |

## Later, in the news { #news-hub }

News Hub is the more complex project of the book: it collects news from other people's sites. Models work the same way there, there are just more sources of data: HTML, an LLM answer, a snapshot file:

| What | Where |
|---|---|
| `Field(min_length=10, max_length=300)` on the title | `NewsItem` in `models.py` ([step 2](../tutorials/02_typing_pydantic/index.md)) |
| `model_validate` from a database row, `from_attributes=True` | `NewsOut`, `SourceOut` in `api.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) |
| `model_dump(exclude_unset=True)` for `PATCH` | `update_news`, the `NewsPatch` model (step 3) |
| `model_validate_json` / `model_dump_json` | LLM analysis: the model's answer and the cache in Redis ([step 7](../tutorials/07_llm_api/index.md)) |
| `model_dump(exclude_none=True)` | the status of a background job in Redis ([step 4](../tutorials/04_middleware_redis/index.md)): there `None` means "not yet", and not storing it is right |
| `TypeAdapter(list[RawNews])` | checking the snapshot `rbc_news_snapshot.json` (step 2) |
| `max_length` on every string from a request | `TokenRequest.password` (`max_length=1000`), `SourceCreate.url`, `NewsPatch` |

Note the `exclude_none` in the job status. For `PATCH` it is bad, but here it is right. There `None` means "there is no result yet", and there is no point in storing an empty field. A parameter is not "good" or "bad" by itself: what matters is what `None` means in your data.

## Traps { #mistakes }

Each trap here is wrong packing or a forgotten check. Try to predict the consequence.

### Case 1: a model into Redis through `json.dumps` { #json-dumps }

The code puts a model into the cache: `redis.set(key, json.dumps(model.model_dump()))`.

??? question "Think: the model has a field `id: UUID`. What happens?"
    `TypeError: Object of type UUID is not JSON serializable`: you saw this in [step 4](#dump). The same with `datetime`, `Decimal`, `HttpUrl`.

    **Rule:** `model.model_dump_json()` or `model.model_dump(mode="json")`.

### Case 2: the "clever" `exclude_none` in `PATCH` { #patch-exclude }

A developer knows that `model_dump()` wipes fields, and writes `exclude_none=True` or `exclude_defaults=True`.

??? question "Think: what breaks in each of the two variants?"
    - `exclude_none` lets through fields that were not sent but have a value other than `None` (`done: False`), and drops a deliberately sent `null`.
    - `exclude_defaults` loses a deliberate change to the default value (`{"done": false}`).

    **Rule:** for `PATCH` only `exclude_unset=True`. And if `null` is forbidden, a validator like the one in `NoteUpdateSafe`.

### Case 3: a checked copy that checked nothing { #model-copy }

The code takes a checked model and applies changes from a request: `note.model_copy(update=changes)`.

??? question "Think: `changes` brought `{"priority": "2"}`, and the field is `priority: int`. What will the copy hold?"
    The string `'2'`: you saw this in the migration: `.model_copy(update=...) '2'`. `model_copy` does not check values at all.

    **Rule:** for data from outside use `Model.model_validate({**old.model_dump(), **changes})`.

### Case 4: `orm_mode` that was "renamed" { #orm-mode }

Code from Pydantic 1 has `class Config: orm_mode = True`. Pydantic 2 writes the warning "'orm_mode' has been renamed to 'from_attributes'".

??? question "Think: if Pydantic itself says "renamed", then it did rename it?"
    No. The key stays `orm_mode`, and `from_attributes` is not switched on. `from_orm` fails with `PydanticUserError`.

    **Rule:** `model_config = ConfigDict(from_attributes=True)`.

### Case 5: a shared default list { #mutable-default }

An ordinary Python class has a well-known trap: `def __init__(self, tags=[])`. Do Pydantic models have it?

```python
class Plain:
    def __init__(self, tags=[]):
        self.tags = tags


class Model(BaseModel):
    tags: list[str] = []


a, b = Plain(), Plain()
a.tags.append("x")
print("звичайний клас:", b.tags)

m1, m2 = Model(), Model()
m1.tags.append("x")
print("модель Pydantic:", m2.tags)
```

(`звичайний клас` means "ordinary class", `модель Pydantic` "Pydantic model".)

??? question "Think: `"x"` was added to the first object. What will we see in the second one, in the ordinary class and in the model?"
    ```text
    звичайний клас: ['x']
    модель Pydantic: []
    ```

    In the ordinary class both objects share **one** list: the default value is created once. Pydantic copies `[]` for every object, so a model does not have the trap.

    **Rule:** in models `[]` is safe, but `default_factory=list` is clearer and works everywhere, including `dataclass`.

### All the traps together { #mistakes-summary }

Here are these cases, and also the traps from the steps above, in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| `model_dump()` without parameters in `PATCH` | fields that were not sent are overwritten with `None` and default values | `exclude_unset=True` |
| `exclude_none` or `exclude_defaults` in `PATCH` | a deliberately sent `false` / `0` vanishes, or an unsent one gets in | `exclude_unset=True` |
| <code>str &#124; None = None</code> in `PATCH` without a check for `null` | `{"title": null}` reaches the database: `500` | a validator that forbids `None` |
| `json.dumps(model.model_dump())` | `TypeError` on `UUID`, `datetime`, `Decimal` | `model_dump(mode="json")` or `model_dump_json()` |
| `class Config: orm_mode = True` in Pydantic 2 | `from_orm` / `model_validate` from an object fails, despite "renamed" in the warning | `model_config = ConfigDict(from_attributes=True)` |
| expecting `Optional[X]` to be optional | `422 Field required` after migration | <code>X &#124; None = None</code> |
| `model_copy(update=...)` for data from outside | values are not checked | `model_validate` with a changed dictionary |
| `default=[]` instead of `default_factory=list` in an ordinary class | one list shared by all instances | in Pydantic models `[]` is safe (it is copied), but `default_factory` is clearer and works everywhere |
| `SerializeAsAny` "so that it gives out everything" | internal fields of a subclass go to the client | a separate response model |

## Debugging { #debugging }

When a model behaves not as you expected, start with this:

- **`model_fields_set`** shows which fields were sent: the first thing to look at when `PATCH` changes the wrong thing.
- **`exc.errors()`** is a list with `type`, `loc`, `msg`, `input`. `type` is stable between Pydantic versions, so check it in tests, not `msg`.
- **Migration warnings**: `python -W error::DeprecationWarning -m pytest` turns every `PydanticDeprecatedSince20` into an error and shows every old place.
- **`Model.model_json_schema()`** shows what exactly the model checks; FastAPI takes the schema from there.

## Security { #security }

A model is not only a convenience but also a protection. Here is what to pay attention to:

- **A separate response model is the main protection against leaks.** `User` and `Note` have no fields that a client must not see, and `from_attributes` takes only those from a database row. `Field(exclude=True)` and `SerializeAsAny`: remember what each one does.
- **`max_length` on every string and list from a request.** Without it a string of megabytes gets into the database or to the LLM. But `max_length` is checked **after** the body has been read and parsed. Against huge bodies you need a request size limit that works before parsing: `max_body_size` in FastAPI 0.164+ ([step 8](../tutorials/08_security/security_tests.md#body-limit)) and `client_max_body_size 1m` in nginx ([step 11](../tutorials/11_compose_deploy/index.md)).
- **`input` in a `ValidationError`** holds the sent value, passwords included: do not write `exc.errors()` into a log as it is ([Error format](../01_http_and_rest/errors.md#naive)).
- **An explicit `null` and `PATCH`**: if a business rule forbids `null` for a field, check it in the model and do not rely on `NOT NULL` in the database: that gives `500` instead of `422`.

## Summary { #summary }

1. **A model works both ways:** `model_validate` checks the input, `model_dump` packs the output. Input errors are collected all at once.
2. **`model_dump()` leaves Python objects.** For JSON outside FastAPI use `mode="json"` or `model_dump_json()`.
3. **For `PATCH` only `exclude_unset=True`.** An explicit `null` still gets through, so forbid it with a validator.
4. **A response model is a filter.** Fields it does not have will not go to the client. `SerializeAsAny` switches this filter off.
5. **Pydantic 2 changed behaviour silently** in several places: an `int` does not become a string, `Optional` without `= None` is required, `orm_mode` does not work.

## Check yourself { #questions }

1. How does `model_dump()` differ from `model_dump(mode="json")` for `Decimal` and `datetime`?
2. Which `model_dump` parameter is right for `PATCH`, and why not `exclude_none`?
3. What gets into `model_dump(exclude_unset=True)` if the body is `{"title": null}`?
4. What is needed for `model_validate` to accept a row from an SQLAlchemy database?
5. Which three changes of Pydantic 2 give no warning at all, only a different result?
6. Why does `class Config: orm_mode = True` not work in Pydantic 2, although the warning says "renamed"?
7. Why does `max_length` not protect against a request body of 100 MB?

??? success "Answers"

    1. `model_dump()` keeps `Decimal` and `datetime`; `mode="json"` gives strings: `"350.50"` and `"2026-11-11T12:05:00Z"`.
    2. `exclude_unset=True`: it drops only the fields that were not sent. `exclude_none` lets through unsent fields that have a value other than `None` (`done: False`) and drops a deliberately sent `null`.
    3. `{"title": None}`: the field was sent, so it is in `model_fields_set`.
    4. `model_config = ConfigDict(from_attributes=True)`.
    5. Any two or three of: an `int` does not become a string; a `float` with a fractional part does not become an `int`; `Optional[X]` without a default value is required; a subclass gives out only the fields of the declared type.
    6. Pydantic only warns, while the key stays `orm_mode`, and `from_attributes` is not switched on.
    7. The check comes after the body is read and parsed; the size has to be limited before parsing: `max_body_size` in FastAPI 0.164+ or `client_max_body_size` in nginx.

## Reference { #reference }

Copies of the tables of this chapter for quick lookup.

### Pydantic 2 and Pydantic 1 { #reference-methods }

| Task | Pydantic 2 | Pydantic 1 |
|---|---|---|
| check a dictionary | `Model.model_validate(data)` | `Model.parse_obj(data)` |
| check a JSON string | `Model.model_validate_json(text)` | `Model.parse_raw(text)` |
| check an object with attributes (ORM) | `model_validate(obj)` + `ConfigDict(from_attributes=True)` | `from_orm(obj)` + `Config.orm_mode` |
| to a dictionary | `model_dump()` | `.dict()` |
| to a JSON string | `model_dump_json()` | `.json()` |
| a copy with changes | `model_copy(update=...)` | `.copy(update=...)` |
| JSON Schema | `Model.model_json_schema()` | `Model.schema()` |
| settings | `model_config = ConfigDict(...)` | `class Config:` |
| field / model validator | `@field_validator` / `@model_validator` | `@validator` / `@root_validator` |
| check a non-model (`list[X]`, `TypedDict`) | `TypeAdapter(list[X]).validate_python(...)` | `parse_obj_as(list[X], ...)` |

### `Field` parameters { #reference-field }

| What for | `Field` parameters |
|---|---|
| numbers | `gt`, `ge`, `lt`, `le`, `multiple_of`; for `Decimal`: `max_digits`, `decimal_places` |
| strings | `min_length`, `max_length`, `pattern` |
| lists, sets | `min_length`, `max_length`: the number of items |
| default value | `default`, `default_factory` (for `list`, `dict` and everything mutable) |
| names in JSON | `alias`, `validation_alias`, `serialization_alias` |
| documentation | `description`, `examples`, `title`: they get into `/docs` |
| output | `exclude=True`: never gets into `model_dump` |

### `model_dump` for `PATCH` { #reference-patch }

| Parameter | What it drops | For `PATCH` |
|---|---|---|
| nothing | — | **no**: `title: None` and `done: False` will overwrite what is in the database |
| `exclude_unset=True` | fields that were not in the body | **yes**: the only correct one |
| `exclude_defaults=True` | fields whose value equals the default | no: `{"done": false}` is a deliberate change, and it vanished |
| `exclude_none=True` | fields with the value `None` | no: `done: False`, which nobody sent, stayed |

### Typical mistakes { #mistakes-table }

| Mistake | Consequence | The right way |
|---|---|---|
| `model_dump()` without parameters in `PATCH` | fields that were not sent are overwritten with `None` and default values | `exclude_unset=True` |
| `exclude_none` or `exclude_defaults` in `PATCH` | a deliberately sent `false` / `0` vanishes, or an unsent one gets in | `exclude_unset=True` |
| <code>str &#124; None = None</code> in `PATCH` without a check for `null` | `{"title": null}` reaches the database: `500` | a validator that forbids `None` |
| `json.dumps(model.model_dump())` | `TypeError` on `UUID`, `datetime`, `Decimal` | `model_dump(mode="json")` or `model_dump_json()` |
| `class Config: orm_mode = True` in Pydantic 2 | `from_orm` / `model_validate` from an object fails, despite "renamed" in the warning | `model_config = ConfigDict(from_attributes=True)` |
| expecting `Optional[X]` to be optional | `422 Field required` after migration | <code>X &#124; None = None</code> |
| `model_copy(update=...)` for data from outside | values are not checked | `model_validate` with a changed dictionary |
| `default=[]` instead of `default_factory=list` in an ordinary class | one list shared by all instances | in Pydantic models `[]` is safe (it is copied), but `default_factory` is clearer and works everywhere |
| `SerializeAsAny` "so that it gives out everything" | internal fields of a subclass go to the client | a separate response model |

### In the news: News Hub { #news-hub-table }

| What | Where |
|---|---|
| `Field(min_length=10, max_length=300)` on the title | `NewsItem` in `models.py` ([step 2](../tutorials/02_typing_pydantic/index.md)) |
| `model_validate` from a database row, `from_attributes=True` | `NewsOut`, `SourceOut` in `api.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) |
| `model_dump(exclude_unset=True)` for `PATCH` | `update_news`, the `NewsPatch` model (step 3) |
| `model_validate_json` / `model_dump_json` | LLM analysis: the model's answer and the cache in Redis ([step 7](../tutorials/07_llm_api/index.md)) |
| `model_dump(exclude_none=True)` | the status of a background job in Redis ([step 4](../tutorials/04_middleware_redis/index.md)): there `None` means "not yet", and not storing it is right |
| `TypeAdapter(list[RawNews])` | checking the snapshot `rbc_news_snapshot.json` (step 2) |
| `max_length` on every string from a request | `TokenRequest.password` (`max_length=1000`), `SourceCreate.url`, `NewsPatch` |

The outputs of `models_demo.py` and `migration_demo.py` and the comparison of `plain_note.py` with `pyd_note.py` were checked on 2026-12-24 with Pydantic 2.14.4, and `migration_demo.py` also with 1.10.27.

## What is next { #next }

In the migration you saw a strange thing: Pydantic turns `"5"` into `5`, but no longer turns `123` into `"123"`. Who decides what may be converted and what may not, and how do you switch off all conversions? That is [Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md).

**Sources:** Pydantic — [Models](https://docs.pydantic.dev/latest/concepts/models/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Serialization](https://docs.pydantic.dev/latest/concepts/serialization/) (the sections "model_dump", "Serializing with duck-typing / SerializeAsAny"), [Validators](https://docs.pydantic.dev/latest/concepts/validators/), [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/), [Migration Guide](https://docs.pydantic.dev/latest/migration/); FastAPI — [Body — Updates: Partial updates with PATCH](https://fastapi.tiangolo.com/tutorial/body-updates/).
