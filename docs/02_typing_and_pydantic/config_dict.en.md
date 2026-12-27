---
title: "Pydantic ConfigDict: extra forbid, frozen, from_attributes"
description: "Pydantic ConfigDict with examples: extra ignore, forbid and allow, protection from mass assignment, frozen, validate_assignment and from_attributes for an ORM."
---

# Pydantic ConfigDict: extra forbid, frozen, from_attributes

**In short.** `model_config = ConfigDict(...)` sets how a model behaves. `extra="forbid"` rejects extra fields with `422`, `frozen=True` forbids changing the object, and `from_attributes=True` lets you build a model from a database row. By default extra fields are dropped silently.

> **What you will take away from this chapter.** You will know how model settings answer three questions: what to do with fields the model does not have; whether a model can be changed after it has been checked; and how to build a model from a database row instead of a dictionary. You will see in real runs how one word in the settings turns a client into an administrator, and another turns a `200` into a `500`.

## Story: three new admins { #story }

Olena is no longer the only one using the notes, so Dmytro adds sign-up to the API. The model of the request body is simple. So that the password does not distract us, we keep only the name:

```python
class UserCreate(BaseModel):
    username: str
```

In the database a user also has an `is_admin` field, `False` by default. The endpoint creates the database row with one line of code: `UserRow(**body.model_dump())`.

Dmytro pretends to be a sly client and sends `{"username": "stranger", "is_admin": true}`. Nothing happens: `stranger` is an ordinary user. "Safe," he tells Taras.

A month later Taras wants to see in the log which extra fields the old versions of his app are sending. He sends Dmytro a change, one line of settings in `UserCreate`: `model_config = ConfigDict(extra="allow")`. The tests are green, and Dmytro accepts the change.

One more week later the database has three new administrators whom nobody appointed.

Who is to blame: Taras with his one line of settings, or Dmytro with `UserRow(**body.model_dump())`? You will get the answer [at the end](#solution), and you will work your way to it yourself.

## Step 1. The idea: instructions for a guard { #idea }

Imagine a guard at the entrance to an office. The guard has a list of invited people and a set of **instructions**. The instructions answer the questions that the list does not:

- **Someone arrives with a person who is not on the list.** The options: quietly keep that person out (and tell nobody); loudly turn everyone away and explain why; let the person in and write them down in a separate log.
- **After the check** the guest gets a badge. Can the name on the badge be rewritten later? The instructions may say "the badge is laminated, so no".
- **The guest has not brought a form but shows a passport.** May the guard copy the data from the passport instead of the form?

The list of invited people is the fields of the model. The instructions are the **model settings**.

??? question "Think: the guard is told to "let in everyone who came together with an invited guest, and write them down in the log". What can go wrong?"
    The guard will let in anyone at all, as long as they came "together" with an invited guest. The log will not stop it, it will only show it afterwards. In a model this is `extra="allow"`: extra fields are not thrown away, they travel on together with the checked ones. This is exactly what happened in the story.

## Step 2. A mental model: the path of the data through the settings { #mental-model }

A client sends `{"username": "stranger", "is_admin": true}`, but the model has only `username`. What happens to `is_admin`: does it quietly disappear, give a 422, or reach the database? A checked note is then passed from function to function, and one of them may change the title after the check. A response model has to be built from a SQLAlchemy row, not from a dictionary. None of this is decided by the code of the fields, it is decided by the model settings: `model_config = ConfigDict(...)`. A mistake in a setting gives either a security hole or a 500 where there should have been a 200.

Here is the path of the data through all three settings:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    IN["input: dict, JSON<br>or an ORM object"] --> A{"an object?"}
    A -->|"yes, from_attributes=True"| B["reads attributes<br>(and a lazy relationship!)"]
    A -->|"yes, without from_attributes"| X["model_type"]
    A -->|"dict"| C{"extra field?"}
    B --> C
    C -->|"ignore"| M["model without it"]
    C -->|"forbid"| F["extra_forbidden → 422"]
    C -->|"allow"| E["model + model_extra"]
    M --> Z{"frozen?"}
    E --> Z
    Z -->|"yes"| H["assignment → frozen_instance<br>hash() works"]
    Z -->|"no"| N["assignment without a check<br>(unless validate_assignment)"]

    class IN,B,M,N step
    class A,C,Z decision
    class E,H success
    class X,F error
```

Let us read the diagram from left to right:

1. **What has arrived?** If it is an object (a database row, for example), the model reads its attributes, but only with `from_attributes=True`. Without it you get a `model_type` error.
2. **Are there extra fields?** The `extra` setting says what to do with them: `ignore` (throw away quietly), `forbid` (an error) or `allow` (keep).
3. **Can the model be changed after the check?** `frozen` says that. If it cannot, any assignment gives a `frozen_instance` error.

`ConfigDict(...)` is an ordinary dictionary, but with described keys: the IDE and mypy suggest the names and catch typos. The settings of a child class are **merged** with the parent's settings, they do not replace them.

Here are the five keys you will meet most often:

| Key | Default | What it does |
|---|---|---|
| `extra` | `"ignore"` (`BaseSettings`: `"forbid"`) | what to do with fields the model does not have |
| `frozen` | `False` | forbid assignment; make the model hashable |
| `from_attributes` | `False` | accept objects with attributes (ORM rows, dataclasses) |
| `validate_assignment` | `False` | check the value on `model.field = ...` |
| `str_strip_whitespace` | `False` | trim spaces in all string fields |

A few words from the table:

- **`BaseSettings`** is a model for application settings from the `pydantic-settings` package. The chapter [Settings](settings.md) is about it.
- **A hashable model** is a model you can call `hash()` on. Such objects can be put into a `set` or used as dictionary keys.
- **ORM** (object-relational mapping) is a library that shows database rows as Python objects. In the notes it is SQLAlchemy ([chapter 10](../notes_tutorial/10_orm.md)).
- **`dataclass`** is a simple Python class with fields, created with the `@dataclass` decorator.

## Step 3. `extra`: fields that are not yours { #extra }

The example is [`examples/pydantic_v2/config_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/config_demo.py). Three models with one field, `username`, differ only in the `extra` setting:

```python title="config_demo.py (fragment)"
class Ignore(BaseModel):
    username: str


class Forbid(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str


class Allow(BaseModel):
    model_config = ConfigDict(extra="allow")
    username: str
```

The input for all of them is `{"username": "olena", "is_admin": True}`.

??? question "Think: what will each of the three models do with `is_admin`? And will `is_admin` show up in the `model_dump()` of the `Allow` model?"
    ```text
    --- 1. extra: що буде з полем, якого немає в моделі
       "ignore" (за замовчуванням)                Ignore(username='olena')
       "forbid"                                   ValidationError: extra_forbidden ('is_admin',) — Extra inputs are not permitted
       "allow": модель                            Allow(username='olena', is_admin=True)
       "allow": model_extra                       {'is_admin': True}
       "allow": model_dump()                      {'username': 'olena', 'is_admin': True}
    ```

    (The heading says "what happens to a field the model does not have"; `за замовчуванням` means "by default", `модель` means "model".)

    `Allow` not only kept `is_admin`, it also gave it back in `model_dump()`. And there was no type check at all: the model has no description of this field.

The script also prints the JSON Schema of both models, the machine description from which FastAPI builds `/docs`:

```text
   JSON Schema "forbid"                       {"additionalProperties": false, "properties": {"username": {"title": "Username", "type": "string"}}, "required": ["username"], "title": "Forbid", "type": "object"}
   JSON Schema "allow"                        {"additionalProperties": true, "properties": {"username": {"title": "Username", "type": "string"}}, "required": ["username"], "title": "Allow", "type": "object"}
```

`additionalProperties` answers "are fields other than the described ones allowed?". The client sees this in `/docs` and knows the contract in advance.

- **`"ignore"`**: an extra field quietly disappears. It is safe, but a client's typo (`"titel"` instead of `"title"`) disappears too, and the client never learns why the title did not change.
- **`"forbid"`**: `extra_forbidden`; in FastAPI a 422 with `loc` `["body", "is_admin"]`. In the JSON Schema and `/docs` it is `additionalProperties: false`, so the client sees the contract.
- **`"allow"`**: extra fields are kept in `model_extra` and **get into `model_dump()`** without any check. It is useful for proxies and for logging raw data, and dangerous for a request body.

When to use which: the body of a request that writes data: `"forbid"` (typos show up at once); a response from someone else's API: `"ignore"` (the API adds a field and our code does not break); data that has to be passed on unchanged: `"allow"`.

## Step 4. Mass assignment { #mass-assignment }

Now the main question of the story. What happens when `model_dump()` goes straight into the constructor of a database row? The database model `UserRow` has an `is_admin` field. The script tries the attack `{"username": "stranger", "is_admin": True}` in four ways:

```python title="config_demo.py (fragment)"
attack = {"username": "stranger", "is_admin": True}
print("--- 8. масове присвоєння: UserRow(**body.model_dump())")
show("ignore → is_admin", lambda: UserRow(**UserCreate.model_validate(attack).model_dump()).is_admin)
show("allow → is_admin", lambda: UserRow(**UserCreateAllow.model_validate(attack).model_dump()).is_admin)
show("forbid", lambda: UserCreateForbid.model_validate(attack))
show("сирий dict з request.json()", lambda: UserRow(**attack).is_admin)
```

The notation `UserRow(**dictionary)` means "pass every key of the dictionary as a named argument". That is, `UserRow(username="stranger", is_admin=True)`.

??? question "Think: in which of the four cases will `stranger` become an admin?"
    In two: with `"allow"` and with the raw dictionary.

    ```text
    --- 8. масове присвоєння: UserRow(**body.model_dump())
       ignore → is_admin                          None
       allow → is_admin                           True
       forbid                                     ValidationError: extra_forbidden ('is_admin',) — Extra inputs are not permitted
       сирий dict з request.json()                True
       POST /users (forbid) → 422 extra_forbidden ['body', 'is_admin']
    ```

    (The heading says "mass assignment"; `сирий dict з request.json()` means "a raw dict from request.json()".)

    `None` in the first line means "the attribute was not set": when the row is written, the database will put in the default value `False`. The last line is the same `"forbid"` in a real FastAPI route: the client gets a `422`.

Mass assignment (OWASP API3:2023, "Broken Object Property Level Authorization") is when a client sets a field it should not be able to set: `is_admin`, `owner_id`, `price`. With a Pydantic model, `UserRow(**body.model_dump())` is safe **only because** the model has no `is_admin` and `extra` is not `"allow"`. There are two roads to a hole:

1. `extra="allow"` in the request model, and `model_dump()` passes `is_admin` into the ORM constructor;
2. `data = await request.json()` and `UserRow(**data)`: the model takes no part at all.

Separate models for input (`UserCreate`) and output (`User`) with an explicit list of fields are the main protection; `"forbid"` adds visibility.

**OWASP** is an open community for web application security. Its "API Security Top 10" list names the ten most common holes in APIs. Mass assignment is number three there.

## The answer to the story { #solution }

Let us return to Dmytro and Taras.

??? question "Think: who is to blame for the three new admins?"
    Both of them, and here is how.

    - Dmytro's code `UserRow(**body.model_dump())` was safe **only by chance**: as long as the model had no `is_admin` and `extra` was not `"allow"`. The security rested on one setting that nobody was thinking about.
    - Taras's change altered that setting. `extra="allow"` put `is_admin` into `model_dump()`, and from there straight into the constructor of the database row.

    What to fix:

    1. **Do not pass the whole `model_dump()` into the database constructor.** Use either an explicit list of fields (`UserRow(username=body.username)`) or a separate request model that definitely has no internal fields.
    2. **`extra="forbid"` in request models that write data.** Then an attempt to send `is_admin` gives a `422` and shows up in the log.
    3. **For a log of extra fields, do not put `"allow"` in a model that goes to the database.** `"allow"` may be set temporarily only where `model_dump()` is not written anywhere.

## Step 5. `frozen`: no changes { #frozen }

The second question for the instructions: can a model be changed after the check. Here is the `FrozenNote` model with `frozen=True` and a list field `tags`, the `Point` model with two numbers, and `Account`, where only one field is frozen:

```python title="config_demo.py (fragment)"
class FrozenNote(BaseModel):
    model_config = ConfigDict(frozen=True)
    title: str
    tags: list[str] = []


class Point(BaseModel):
    model_config = ConfigDict(frozen=True)
    x: int
    y: int


class Account(BaseModel):
    id: int = Field(frozen=True)
    username: str
```

??? question "Think: `note.title = ...` is forbidden. What about `note.tags.append("чужий")`? And can you get around the ban with `model_copy(update={"title": 42})`?"
    ```text
    --- 2. frozen
       note.title = ...                           ValidationError: frozen_instance ('title',) — Instance is frozen
       note.tags.append(...) — вкладене           ['дім', 'чужий']
       model_copy(update=...)                     FrozenNote(title=42, tags=['дім', 'чужий'])
       hash(Point) і множина                      2
       hash(FrozenNote) — у полі list             TypeError: unhashable type: 'list'
       Field(frozen=True): account.id = 2         ValidationError: frozen_field ('id',) — Field is frozen
       Field(frozen=True): account.username = 'b' b
    ```

    (In the output `вкладене` means "nested", `і множина` "and a set", `у полі list` "a list in a field"; the tags `дім` and `чужий` are "home" and "a stranger's".)

    `append` worked, and `model_copy` created a copy with the number `42` in the field `title: str`. The ban covers only direct assignment to an attribute of the model.

The line `hash(Point) і множина 2` means: three points were put into a set, two of them equal, and two were left.

- **Assignment raises a `ValidationError` of type `frozen_instance`**, not `AttributeError` or `TypeError`. If this happens inside a route, it is a 500, not a 422: the error did not come from the request.
- **Freezing is shallow.** `note.tags.append(...)` works: the model is frozen, not the list inside it. For real immutability use `tuple[str, ...]` and `frozenset`.
- **`model_copy(update=...)` gets around both `frozen` and validation**: `title=42` in a model where `title: str`. The right way to create a changed copy is `FrozenNote.model_validate({**note.model_dump(), "title": ...})`.
- **Hashability.** `frozen=True` adds `__hash__`, so models can be put into a `set` or used as `dict` keys, and duplicates disappear. But only if all the fields are hashable: a `list` in a field gives a `TypeError` on `hash()`.
- **`Field(frozen=True)`** freezes one field (`frozen_field`): for an `id` that does not change after creation while the other fields are edited.

`tuple[str, ...]` is a tuple of strings of any length. `frozenset` is an immutable set. Neither has methods that change the content, and both are hashable.

## Step 6. Assignment without `frozen`: `validate_assignment` { #validate-assignment }

And what if the model is not frozen? Dmytro adds a numeric priority to the notes. Two models with a field `priority: int`: `Loose` without settings, and `Checked` with `validate_assignment=True`.

??? question "Think: `model.priority = "висока"` ("high"). What will each of the models do? And `Checked` with `"5"`?"
    ```text
    --- 3. присвоєння без frozen: перевіряється лише з validate_assignment
       Loose: priority = 'висока'                 Loose(priority='висока')
       Checked: priority = 'висока'               ValidationError: int_parsing ('priority',) — Input should be a valid integer, unable to parse string as an integer
       Checked: priority = '5' (lax)              Checked(priority=5)
    ```

    (The heading says "assignment without frozen: checked only with validate_assignment".)

By default Pydantic checks data **only at creation**. `model.priority = "висока"` quietly breaks the type: a model that was "checked" no longer matches its own annotations. `validate_assignment=True` checks every assignment (in lax mode, so `"5"` becomes `5`), at the price of slower assignment. Or use `frozen=True`, and then nothing can be changed at all.

**Lax mode** is Pydantic's non-strict mode, in which the string `"5"` can be turned into the number `5`. The chapter [Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md) is about it.

## Step 7. Inheritance { #inheritance }

Settings pass from a parent to a child class. But how: are they replaced or added?

```python title="config_demo.py (fragment)"
class Base(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    title: str


class Child(Base):
    model_config = ConfigDict(from_attributes=True)
```

??? question "Think: `Child` declared only `from_attributes`. Is it frozen?"
    Yes:

    ```text
    --- 4. успадкування: конфіг дочірнього класу зливається з батьківським
       Child.model_config                         {'frozen': True, 'str_strip_whitespace': True, 'from_attributes': True}
       Child(title='  x  ').title = ...           ValidationError: frozen_instance ('title',) — Instance is frozen
    ```

    (The heading says "inheritance: the child class's config is merged with the parent's".)

`Child` declared only `from_attributes`, yet it inherited `frozen` and `str_strip_whitespace`. A parent's setting can only be cancelled explicitly: `ConfigDict(frozen=False)`.

## Step 8. `from_attributes` and SQLAlchemy { #from-attributes }

The third question for the instructions: data "from the passport", that is, from an object and not from a dictionary.

The basics are on the page [Pydantic 2 models](pydantic_models.md#from-attributes), which also explains why `class Config: orm_mode = True` does not work in Pydantic 2. Here we look at nested relationships and async.

The example has two SQLAlchemy tables: users (`UserRow`, with `password_hash`) and notes (`NoteRow`). A note has a **relationship** `owner`: an attribute through which SQLAlchemy fetches the related row from another table. The response models:

```python title="config_demo.py (fragment)"
class User(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str


class Note(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    owner: User


class UserNoConfig(BaseModel):            # without from_attributes
    id: int
    username: str
```

Two more terms. **Lazy loading**: SQLAlchemy does not load the owner together with the note, it sends a separate query to the database at the moment somebody reads `note.owner`. **`selectinload`** is a query option that says "load this relationship right away, together with the main rows".

??? question "Think: a note was loaded **with** `selectinload(NoteRow.owner)`. Will a nested model `UserNoConfig` without `from_attributes` work? And will `password_hash` get into the `Note` result?"
    ```text
    --- 5. from_attributes з SQLAlchemy
       вкладений owner із selectinload            Note(id=1, title='Купити молоко', owner=User(id=1, username='olena'))
       вкладена модель без from_attributes        ValidationError: model_type ('owner',) — Input should be a valid dictionary or instance of UserNoConfig
       password_hash у результаті?                False
    ```

    (The lines mean: "nested owner with selectinload", "nested model without from_attributes", "password_hash in the result?". The title `Купити молоко` is "Buy milk".)

    The nested model without `from_attributes` did not accept the object. There is no `password_hash` in the result: `User` does not have it.

??? question "Think: now the note was loaded **without** `selectinload`, in an async session. Pydantic reads `note.owner`. What happens?"
    ```text
    --- 6. async: ліниве завантаження зв'язку
       без selectinload → note.owner              ValidationError: get_attribute_error ('owner',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
       UserWithNotes без selectinload             ValidationError: get_attribute_error ('notes',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
    ```

    (The heading says "async: lazy loading of a relationship"; `без` means "without".)

    Reading the attribute started a database query. And in async code SQLAlchemy cannot run a query "unnoticed", in the middle of an ordinary attribute read. Hence `MissingGreenlet`.

??? question "Think: a FastAPI route returns a note with `response_model=Note`, and the session is already closed. What will the client get: `422`, `500` or an empty owner?"
    ```text
    --- 7. маршрут FastAPI: response_model з від'єднаним об'єктом
       GET /notes/1 → 500 Internal Server Error
       причина                                    ResponseValidationError: get_attribute_error ('response', 'owner') — Error extracting attribute: DetachedInstanceError: Parent instance <No
    ```

    (The heading says "a FastAPI route: response_model with a detached object"; `причина` means "cause".)

    `500`. The object is "detached" from the session, so there is no longer any way to load the owner. The error happened while checking the **response**, not the request, which is why it is not a `422`.

Here is the whole output of this step together:

```text
--- 5. from_attributes з SQLAlchemy
   вкладений owner із selectinload            Note(id=1, title='Купити молоко', owner=User(id=1, username='olena'))
   вкладена модель без from_attributes        ValidationError: model_type ('owner',) — Input should be a valid dictionary or instance of UserNoConfig
   password_hash у результаті?                False
--- 6. async: ліниве завантаження зв'язку
   без selectinload → note.owner              ValidationError: get_attribute_error ('owner',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
   UserWithNotes без selectinload             ValidationError: get_attribute_error ('notes',) — Error extracting attribute: StatementError: (sqlalchemy.exc.MissingGreenlet) greenlet_spawn has
--- 7. маршрут FastAPI: response_model з від'єднаним об'єктом
   GET /notes/1 → 500 Internal Server Error
   причина                                    ResponseValidationError: get_attribute_error ('response', 'owner') — Error extracting attribute: DetachedInstanceError: Parent instance <No
```

- **Every nested model needs `from_attributes`.** `Note` has it, `UserNoConfig` does not, hence `model_type` on the `owner` field.
- **Pydantic reads an attribute, and SQLAlchemy runs a query.** For a lazy relationship (`lazy="select"`, the default) accessing `note.owner` is SQL. In an async session implicit SQL is impossible: `MissingGreenlet`. If the session is already closed, you get `DetachedInstanceError`. Pydantic wraps both into `get_attribute_error`, and in a route this is a `ResponseValidationError` → **500**.
- **The solution is to load relationships in the query**: `select(NoteRow).options(selectinload(NoteRow.owner))`. To make a forgotten load fail at once and clearly, not inside Pydantic, use `relationship(lazy="raise")`.
- **A response model is a filter.** `password_hash` is in the `UserRow` row, but not in `User`, and so it is not in the result either.
- **Cycles.** `UserWithNotes` → `notes: list[Note]` → `owner: User`, without `notes` inside. The response model decides how deep Pydantic goes through relationships; a model that refers to itself through ORM relationships means one query for each level and a risk of endless recursion.

## Later, in the news project { #news-hub }

News Hub is the bigger project of the book. Besides requests, HTML from other people's sites and LLM answers come into it, so it needs more settings. Here is where each setting stands in News Hub and why:

| Setting | Where | Why |
|---|---|---|
| `frozen=True, str_strip_whitespace=True` | `NewsItem` in `models.py` ([step 2](../tutorials/02_typing_pydantic/index.md)) | a news item checked by the parser does not change on the way to the database; spaces from the HTML are trimmed |
| `from_attributes=True` | `NewsOut`, `SourceOut` in `api.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | the response is built from `NewsRow` / `SourceRow` |
| `extra="forbid"` | `NewsAnalysis` in `analysis.py` ([step 7](../tutorials/07_llm_api/index.md)) | an LLM answer with an extra field is not what we asked for |
| default `extra` (`"ignore"`) | `NewsPatch`, `SourceCreate` | `{"id": 5}` in the body of a `PATCH` is quietly ignored |

A few details from the code:

- `NewsOut(NewsItem)` inherits `frozen=True` and `str_strip_whitespace=True`: the response model is immutable too.
- `NewsRow` has no relationships, so News Hub does not have the lazy loading trap. Once a relationship appears (`news.source`), the repository will need `selectinload`.
- `PATCH /api/news/{id}` does `setattr(row, field, value)` for every field from `body.model_dump(exclude_unset=True)`. This is mass assignment, and it is safe only because `NewsPatch` has two fields and `extra` is not `"allow"`. Change `NewsPatch` to `extra="allow"`, and a client will be able to overwrite `id` or `scraped_at`.
- For `NewsAnalysis`, `extra="forbid"` has a price: `additionalProperties: false` in the JSON Schema, which the LLM model sees too. A comment in `llm.py` records that Gemini's older `response_schema` field rejects such a schema with a 400, so News Hub passes it in `response_json_schema`, which accepts the full JSON Schema.

The third detail is exactly the story of Dmytro and Taras, only with `setattr` instead of a constructor. Now you know which single word separates a `PATCH` from a hole.

## Traps { #mistakes }

Every trap here is a setting that someone expected more from than it gives. Try to predict the result.

### Case 1: a "frozen" note that got changed { #frozen-shallow }

A note model has `frozen=True` and a field `tags: list[str]`. The developer thinks nobody can change the note any more.

??? question "Think: which two ways of changing such a model did you see in step 5?"
    - `note.tags.append(...)`: freezing is shallow, the list inside changes.
    - `note.model_copy(update={...})`: creates a copy with any values, without a check.

    **Rule:** for immutable collections use `tuple` and `frozenset`; for a changed copy use `model_validate({**m.model_dump(), ...})`.

### Case 2: a model in a set { #unhashable }

A developer wants to remove duplicate notes: `set(notes)`. The model is frozen, but it has a `list` field.

??? question "Think: what happens?"
    `TypeError: unhashable type: 'list'`, as with `hash(FrozenNote)` in step 5. `frozen=True` adds `__hash__`, but the hash is computed from all the fields, and a list has no hash.

    **Rule:** models that go into a `set` or serve as `dict` keys may only have hashable field types.

### Case 3: a checked model with the wrong type { #assignment }

A model without settings was checked at creation. Later the code does `note.priority = form_value`, where `form_value` is a string from a form.

??? question "Think: will Pydantic check this assignment?"
    No: you saw `Loose(priority='висока')` in step 6. The model no longer matches its annotations, and the error will surface far from the place where it was made.

    **Rule:** `validate_assignment=True` or `frozen=True`.

### Case 4: fast in tests, `500` in production { #lazy-relationship }

A route returns a database row with a `response_model`, and the response model has a nested object from a relationship. The synchronous tests pass. After the move to an async session the route gives a `500`.

??? question "Think: what exactly fails, and how do you fix it?"
    Pydantic reads a lazy relationship, SQLAlchemy tries to run a query in an async session: `MissingGreenlet`, or after the session is closed, `DetachedInstanceError`. Both become `get_attribute_error` and `ResponseValidationError` → `500`.

    **Rule:** `selectinload` in the query; `lazy="raise"` on the relationship, so that a forgotten load fails at once and clearly.

### All the traps together { #mistakes-summary }

Here are these cases, plus the mass assignment from the story, in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| `extra="allow"` in a request model + `Row(**body.model_dump())` | the client sets `is_admin` | a separate request model; `"forbid"` or `"ignore"` |
| `Row(**await request.json())` | mass assignment without any check | the body goes through a Pydantic model |
| counting on `frozen` to protect nested lists | `note.tags.append(...)` works | `tuple`, `frozenset` |
| `model_copy(update=...)` to change a frozen model | the new value is not checked | `model_validate({**m.model_dump(), ...})` |
| `hash()` of a model with a `list` field | `TypeError: unhashable type` | hashable field types |
| assignment without `validate_assignment` | a model with the wrong type | `validate_assignment=True` or `frozen=True` |
| a nested model without `from_attributes` | `model_type` | `from_attributes=True` in each |
| a lazy relationship in async | `MissingGreenlet` → 500 | `selectinload`; `lazy="raise"` |
| `class Config: orm_mode = True` | does not work in Pydantic 2 | `ConfigDict(from_attributes=True)` |

## Debugging { #debugging }

When a setting "does not work", start by finding out which setting is really in effect:

- **Which setting is really in effect?** `Model.model_config` is the full dictionary after merging with the parent classes.
- **`get_attribute_error` in a response, or a 500 with `ResponseValidationError`**: look at the error text: `MissingGreenlet` means the relationship was not loaded in async; `DetachedInstanceError` means the object was returned after the session was closed.
- **What extra data arrived?** Use `extra="allow"` and `model.model_extra` temporarily, but not in a model that goes to the database.

## Security { #security }

Model settings are part of the protection. Here is what follows from them:

- **A request model is an allow list of fields.** What is not in it, the client cannot set, as long as `extra` is not `"allow"`.
- **`"forbid"` in a request body** is not protection by itself (the allow list protects), but it makes attempts visible: a 422 in the log instead of silent ignoring.
- **A response model is an allow list of what the client sees.** `password_hash` will not get into the response as long as it is not in the model. Extra attributes of an ORM object are not read even with `extra="allow"`, but from a dictionary `"allow"` lets everything through, which is why response models never get `"allow"`.
- **`frozen` protects against a mistake in our own code, not against an attack**: `model_copy`, `object.__setattr__` and nested lists get around it.

## Summary { #summary }

1. **`extra` decides the fate of fields that are not yours:** `"ignore"` quietly drops them, `"forbid"` gives a `422`, `"allow"` keeps them and returns them in `model_dump()`.
2. **`Row(**body.model_dump())` is safe only with an allow list of fields** and without `"allow"`. A raw `request.json()` in a constructor is always a hole.
3. **`frozen` is shallow** and can be bypassed with `model_copy`. It protects against mistakes, not against attacks.
4. **Without `validate_assignment`, assignment is not checked.** The settings of a child class are merged with the parent's.
5. **Every nested model needs `from_attributes`,** and relationships have to be loaded in the query, otherwise async gives a `500`.

## Check yourself { #questions }

1. What happens to an `is_admin` field in a request body with `extra="ignore"`, `"forbid"`, `"allow"`?
2. Why is `UserRow(**body.model_dump())` safe with `"ignore"` and dangerous with `"allow"`?
3. What error does assignment to a frozen model give, and why is it a 500 inside a route?
4. Why does `note.tags.append("x")` work with `frozen=True`?
5. When does `hash()` of a frozen model fail?
6. What does Pydantic check on `model.priority = "висока"` without extra settings?
7. A child class declared `ConfigDict(from_attributes=True)`. Is it frozen if the parent has `frozen=True`?
8. Why does `Note.model_validate(row)` give `MissingGreenlet` in async code, and how do you fix it?

??? success "Answers"

    1. It disappears; `extra_forbidden` → 422; it is kept in `model_extra` and gets into `model_dump()`.
    2. With `"ignore"`, `model_dump()` contains only the declared fields; with `"allow"`, `is_admin` too.
    3. A `ValidationError` of type `frozen_instance`. The error did not happen while parsing the request, so FastAPI does not turn it into a 422.
    4. Freezing is shallow: what is forbidden is assigning to an attribute, not changing the object inside it.
    5. When some field has an unhashable type (`list`, `dict`).
    6. Nothing: without `validate_assignment=True` assignment is not checked.
    7. Yes: the settings are merged.
    8. Pydantic reads `owner`, and SQLAlchemy tries to run a lazy query synchronously in an async session. `selectinload(NoteRow.owner)` in the query; `lazy="raise"` to make the error clear.

## Reference { #reference }

Copies of the tables from this chapter for quick lookup.

### `ConfigDict` keys { #reference-keys }

| Key | Default | What it does |
|---|---|---|
| `extra` | `"ignore"` (`BaseSettings`: `"forbid"`) | what to do with fields the model does not have |
| `frozen` | `False` | forbid assignment; make the model hashable |
| `from_attributes` | `False` | accept objects with attributes (ORM rows, dataclasses) |
| `validate_assignment` | `False` | check the value on `model.field = ...` |
| `str_strip_whitespace` | `False` | trim spaces in all string fields |

### Common mistakes { #mistakes-table }

| Mistake | Consequence | The right way |
|---|---|---|
| `extra="allow"` in a request model + `Row(**body.model_dump())` | the client sets `is_admin` | a separate request model; `"forbid"` or `"ignore"` |
| `Row(**await request.json())` | mass assignment without any check | the body goes through a Pydantic model |
| counting on `frozen` to protect nested lists | `note.tags.append(...)` works | `tuple`, `frozenset` |
| `model_copy(update=...)` to change a frozen model | the new value is not checked | `model_validate({**m.model_dump(), ...})` |
| `hash()` of a model with a `list` field | `TypeError: unhashable type` | hashable field types |
| assignment without `validate_assignment` | a model with the wrong type | `validate_assignment=True` or `frozen=True` |
| a nested model without `from_attributes` | `model_type` | `from_attributes=True` in each |
| a lazy relationship in async | `MissingGreenlet` → 500 | `selectinload`; `lazy="raise"` |
| `class Config: orm_mode = True` | does not work in Pydantic 2 | `ConfigDict(from_attributes=True)` |

### Later, in the news project { #news-hub-table }

| Setting | Where | Why |
|---|---|---|
| `frozen=True, str_strip_whitespace=True` | `NewsItem` in `models.py` ([step 2](../tutorials/02_typing_pydantic/index.md)) | a news item checked by the parser does not change on the way to the database; spaces from the HTML are trimmed |
| `from_attributes=True` | `NewsOut`, `SourceOut` in `api.py` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | the response is built from `NewsRow` / `SourceRow` |
| `extra="forbid"` | `NewsAnalysis` in `analysis.py` ([step 7](../tutorials/07_llm_api/index.md)) | an LLM answer with an extra field is not what we asked for |
| default `extra` (`"ignore"`) | `NewsPatch`, `SourceCreate` | `{"id": 5}` in the body of a `PATCH` is quietly ignored |

The output of `config_demo.py` was verified on 2026-12-24 with Pydantic 2.14.4, FastAPI 0.168.4 and SQLAlchemy 2.1.10.

## What's next { #next }

You have already seen several doors through which data enters an application: the request body, a database row, an LLM answer. The next question is **how to miss none of them**: where exactly to put the check and what to count as "not ours".

[Trust boundary](trust_boundary.md): all the doors through which data enters News Hub, and what is checked at each one.

**Sources:** Pydantic — [Configuration](https://docs.pydantic.dev/latest/api/config/) (`extra`, `frozen`, `from_attributes`, `validate_assignment`), [Models — Extra data](https://docs.pydantic.dev/latest/concepts/models/#extra-data), [Models — Faux immutability](https://docs.pydantic.dev/latest/concepts/models/#faux-immutability), [Models — Arbitrary class instances](https://docs.pydantic.dev/latest/concepts/models/#arbitrary-class-instances); SQLAlchemy — [Asyncio: preventing implicit IO](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html#preventing-implicit-io-when-using-asyncsession), [Relationship loading techniques](https://docs.sqlalchemy.org/en/20/orm/queryguide/relationships.html); [OWASP API3:2023 Broken Object Property Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/).
