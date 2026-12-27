---
title: "Pydantic field_validator, model_validator, computed_field"
description: "Pydantic validators with examples: field_validator before and after, model_validator for several fields, computed_field in the response, and 500 errors."
---

# Pydantic field_validator, model_validator, computed_field

**In short.** `@field_validator` checks one field, `@model_validator` checks several fields together. The `before` mode sees raw data, `after` sees converted data. Reject a bad value with `raise ValueError(...)` and always return the result. `@computed_field` adds a calculated field to the response.

> **What you will take away from this chapter.** You will know the four places in Pydantic's validation pipeline where you can insert your own rule, and how they differ. You will see in real runs how a rule that is "in the wrong place" gives a `500` instead of a `422`, a silent `None` in a field or a password in an error message. And you will learn to add fields that nobody sends but that are present in the response: `computed_field`.

## Story: three bugs in one week { #problem }

Olena's notes have become more detailed. Dmytro added to the `NoteCreate` model a tag, a shopping budget, the amount already spent, and two dates: the reminder day and the due date. Type checks and `Field(gt=0)` are already there. But within a week three complaints arrive.

1. **Monday.** Olena wrote the tag ` Кухня ` ("Kitchen"), with a space and a capital letter, because that is what the phone keyboard filled in. The note was saved, but it is not in the list for the tag `кухня` ("kitchen"). Although it is the same tag.
2. **Wednesday.** The reminder "pick up the parcel" arrived a day later than the due date. Each date is correct by itself, so `Field` noticed nothing.
3. **Friday.** Dmytro fixed the first bug: he added cleaning of the tag. Now Taras's app, which sent the tag as a number (`2026`), gets not a `422` but a `500 Internal Server Error`. And passwords in plain text have appeared in the error log of the sign-up form.

`Field` checks **one field with one simple rule**: a length, a range, a pattern. But there are more complex rules. A tag has to be cleared of spaces first. A reminder has to come before the due date. Sometimes one field can only be learned from another. And some fields are not sent by anyone: they have to be computed for the response.

For this Pydantic 2 has three tools, and each has its own place in the validation pipeline. Put a rule in the wrong place, and you get a `500` instead of a `422`, a silent `None` in a field or a password in an error message. You will get the answer to the three bugs [at the end](#solution).

## The idea: a restaurant kitchen { #idea }

Imagine a restaurant kitchen. A dish goes through several stations, and each station checks its own thing.

1. **Receiving the produce.** A crate is delivered. There may be anything in it: potatoes, or maybe bricks. Here the produce is washed and peeled. But first they look at **what** was delivered: peeling a brick with a potato knife is a bad plan.
2. **The standard check.** "Is this really a potato and not a stone? Is the weight normal?" This is an automatic check, the same for everyone.
3. **The cook tastes an ingredient.** The potato is definitely a potato. But is it fresh? Here a single product is checked by the rules of this particular restaurant.
4. **The chef looks at the whole dish.** Each ingredient is good. But do they go together? A sweet sauce with fish: no.
5. **The price on the menu.** The supplier does not deliver it. It is calculated for the guest once the dish is cooked.

??? question "Think: at which station can you check the rule "a dessert is not more expensive than the main course"? And "peel the potatoes"?"
    - **"A dessert is not more expensive than the main course"** is a rule between two parts. It can only be checked when both are ready and checked. This is station 4, the chef.
    - **"Peel the potatoes"** is the preparation of raw produce. Station 1, receiving. And first make sure it is a potato.

    In Pydantic these five stations have their own names. You will see them in the next section.

## A mental model { #mental-model }

Here are the same stations, this time in Pydantic. The data goes from left to right:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    IN["raw data"] --> MB["model_validator<br>(mode='before')<br>the whole input, anything"]
    MB --> FB["field_validator<br>(mode='before')<br>raw value of a field"]
    FB --> T["type and Field<br>(Pydantic)"]
    T --> FA["field_validator<br>(mode='after')<br>already the right type"]
    FA --> MA["model_validator<br>(mode='after')<br>self with all fields"]
    MA --> OBJ["model"]
    OBJ -->|"model_dump / response"| CF["computed_field<br>computed on output"]

    class IN,OBJ step
    class MB,FB warning
    class T,FA,MA success
    class CF decision
```

First a few words. A **validator** is your function that Pydantic calls during validation. It receives a value and either returns it (possibly changed) or raises an error. A **decorator** is a line with `@` above a function; it tells Pydantic when and why to call this function.

| Tool | Receives | What for |
|---|---|---|
| `@model_validator(mode="before")` | the whole input as it is: `dict`, list, object, anything | rebuild the input: derive fields from others, accept another format |
| `@field_validator(..., mode="before")` | the raw value of one field | normalize before the type check: trim, split a string, extract a part |
| `@field_validator(...)` (`mode="after"`) | a value that already has the required type | a business rule for one field |
| `@model_validator(mode="after")` | `self`, the model with all fields checked | a rule between fields: `remind_on < due`, `spent <= budget` |
| `@computed_field` | `self` | an output-only field: in `model_dump`, the response and the OpenAPI schema |

The "before" blocks are marked yellow: there the value is not checked yet, and the code has to be ready for any type.

Let us read the table together with the kitchen:

- **`model_validator(mode="before")`** is receiving the whole crate. The input may be a dictionary, a list, an object from a database. Here the input is rebuilt: for example, fields are derived from other fields.
- **`field_validator(mode="before")`** is washing a single product. It receives the raw value of one field, before the type check. Here spaces are trimmed and strings are split.
- **The type and `Field`** are the standard check. Pydantic does it itself.
- **`field_validator` (`mode="after"`, the default mode)** is the cook tasting an ingredient. The type is already guaranteed. Here are your application's rules for one field.
- **`model_validator(mode="after")`** is the chef looking at the whole dish. It receives the finished model `self` with all fields checked. Here are the rules between fields.
- **`computed_field`** is the price on the menu. It is not in the input. It appears when the model is turned into a dictionary or JSON.

## The full example { #example }

Here is Dmytro's model, now with all the rules in their places. The code is [`examples/pydantic_v2/validators_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/validators_demo.py):

```python title="validators_demo.py (fragment)"
class NoteCreate(BaseModel):
    tag: str
    budget: Decimal = Field(gt=0)
    spent: Decimal = Field(default=Decimal(0), ge=0)
    remind_on: date
    due: date

    @field_validator("tag", mode="before")        # raw value: it can be anything
    @classmethod
    def normalize(cls, value: Any) -> Any:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("tag")                             # mode="after": already str
    @classmethod
    def known_format(cls, value: str) -> str:
        if not value.isalnum() or len(value) < 3:
            raise ValueError("тег: щонайменше 3 літери чи цифри")
        return value

    @model_validator(mode="after")                     # all fields are already checked
    def dates_and_budget(self) -> "NoteCreate":
        if self.remind_on >= self.due:
            raise ValueError("нагадування має бути раніше за термін")
        if self.spent > self.budget:
            raise ValueError("витрачено більше за бюджет")
        return self

    @computed_field                                    # not accepted on input, appears on output
    @property
    def left(self) -> Decimal:
        return self.budget - self.spent
```

(The three error messages mean: "tag: at least 3 letters or digits", "the reminder must be earlier than the due date", "more was spent than the budget".)

Block by block:

1. **The fields.** `budget` must be greater than zero, `spent` not less than zero. These are simple rules, `Field` is enough for them. `Decimal` is a type for exact decimal numbers (money), without the errors of `float`.
2. **`normalize` (before).** If a string arrived, trim the spaces (`strip`) and turn it into lower case (`lower`). If something else arrived, return it as it is. Pydantic will do the type check next.
3. **`known_format` (after).** Here `value` is definitely a `str`. The rule: only letters and digits (`isalnum`) and at least 3 characters. Broken: `raise ValueError(...)`.
4. **`dates_and_budget` (model after).** All the fields are here, so you can compare `remind_on` with `due` and `spent` with `budget`.
5. **`left` (computed_field).** How much money is left. Nobody sends this field: the model computes it itself.

`@classmethod` above `field_validator` means that the method receives the class (`cls`), not a finished object: while a field is being checked, there is no object yet. And `model_validator(mode="after")` receives the finished object, `self`.

The script checks the model on six different inputs. Try to predict a few results.

??? question "Think: `tag=123` (a number). `normalize` sees that it is not a string and returns it unchanged. Who will raise the error then, and which one?"
    Pydantic itself, at the type check step: `string_type`. A number is not converted to a string (see [lax and strict](strict_mode.md#mental-model)). `before` only prepares the value, it does not check the type.

??? question "Think: `remind_on > due` **and** `budget=-1` at the same time. How many errors will Pydantic return: one or two?"
    One, about `budget`. `model_validator(mode="after")` does not run if even one field failed: it needs all the fields, and `budget` is not ready. The client will learn about the dates only after fixing the budget.

The output:

```text
--- 1. before → after → model_validator → computed_field
   правильна нотатка                        {'tag': 'кухня', 'budget': '500', 'spent': '150', 'remind_on': '2026-12-24', 'due': '2026-12-25', 'left': '350'}
   tag=123 (before пропустив не-str)        ValidationError [('string_type', ('tag',), 'Input should be a valid string')]
   tag='ab'                                 ValidationError [('value_error', ('tag',), 'Value error, тег: щонайменше 3 літери чи цифри')]
   remind_on > due                          ValidationError [('value_error', (), 'Value error, нагадування має бути раніше за термін')]
   remind_on > due і budget=-1              ValidationError [('greater_than', ('budget',), 'Input should be greater than 0')]
   left у вхідних даних                     Decimal('350')
```

(The labels mean: "a correct note", "tag=123 (before let a non-str through)", "remind_on > due and budget=-1", "left in the input data".)

Each error here is a triple: a code (`type`), a path to the field (`loc`) and a message (`msg`). More about them in the chapter [`ValidationError`](validation_error.md#structure). What the output shows:

- **`before` does not check the type, it only prepares the value.** It let `123` through unchanged, and then Pydantic itself raised the error (`string_type`). If `normalize` called `.strip()` without the `isinstance` check, there would be an `AttributeError` (see [below](#mistakes-demo)).
- **A `ValueError` in a validator becomes `value_error`** with the prefix "Value error, " in the message.
- **A `model_validator` error has no field** in `loc` (`()`): it concerns the model as a whole.
- **`model_validator(mode="after")` does not run if even one field failed**: with `budget=-1` there is no error about the dates. The client fixes the budget and only then sees the error about the dates.
- **A `computed_field` in the input is ignored**: `left: 1` in the input data changed nothing, the result is `350`.

## The order of several validators { #order }

One field can have several validators. The script declares four on one field: `before_1`, `before_2`, `after_1`, `after_2`, in exactly this order. Each one only prints its name.

??? question "Think: in what order will they print their names?"
    ```text
    --- 2. порядок кількох валідаторів одного поля
          before_2 'x'
          before_1 'x'
          after_1 'x'
          after_2 'x'
    ```

    (The heading says "the order of several validators of one field".)

    `before` goes backwards: the last one declared runs first. `after` goes in the order of declaration.

`before` validators run **in reverse order** of declaration, `after` validators in direct order. If the validators of one field depend on each other, it is better to merge them into one.

Why is that? Pydantic "wraps" each new `before` around the previous ones, like the layers of an onion. The outer layer (the last one declared) sees the value first. You do not have to remember this: it is easier not to make the validators of one field depend on each other.

## `model_validator(mode="before")`: another input format { #model-before }

Sometimes the data does not arrive in the shape of a dictionary at all. For example, Taras draws the notes as cards on a board, and the app sends the position of a card as a pair of numbers `[1, 2]`, not as `{"x": 1, "y": 2}`. `model_validator(mode="before")` sees **the whole input** and can rebuild it:

```python title="validators_demo.py (fragment)"
class Point(BaseModel):
    x: int
    y: int

    @model_validator(mode="before")
    @classmethod
    def from_pair(cls, data: Any) -> Any:
        if isinstance(data, (list, tuple)) and len(data) == 2:   # [1, 2] → {"x": 1, "y": 2}
            return {"x": data[0], "y": data[1]}
        return data
```

??? question "Think: what happens to an ordinary dictionary `{'x': 1, 'y': 2}`? It is not a list, so the `if` will not fire."
    It goes on unchanged (`return data`), and Pydantic checks it as usual. Both formats work:

    ```text
    --- 4. model_validator(mode='before'): вхід може бути не словником
       Point.model_validate([1, 2])             Point(x=1, y=2)
       Point.model_validate({'x': 1, 'y': 2})   Point(x=1, y=2)
    ```

    (The heading says "the input may be something other than a dictionary".)

The input may be anything: a dictionary, a list, a database row (`from_attributes`), `None`. So the first action is a type check, and everything unfamiliar is returned unchanged, so that Pydantic raises the error.

## In FastAPI { #fastapi }

Now the same validators in a real application. The script declares `POST /notes` with the `NoteCreate` model and a sign-up `POST /users` with a `UserCreate` model. `UserCreate` has a `model_validator(mode="after")` that checks that `password` and `password_repeat` match.

??? question "Think: the passwords did not match. FastAPI will return a `422` with a list of errors. What will be in the `input` key of this error: one field only, or something bigger?"
    The whole body of the request, together with both passwords. Here is the second line of the output:

    ```text
    --- 5. у FastAPI
       {'tag': 'кухня', 'budget': '500', 'spent': '150', 'remind_on': '2026-12-24', 'due': '2026-12-25', 'left': '350'}
       422 {'type': 'value_error', 'loc': ['body'], 'msg': 'Value error, паролі не збігаються', 'input': {'username': 'olena', 'password': 'hunter2-secret', 'password_repeat': 'hunter3'}, 'ctx': {'error': {}}}
       OpenAPI: ['NoteCreate-Input', 'NoteCreate-Output']
       NoteCreate-Output.left: {'type': 'string', 'title': 'Left', 'readOnly': True} | required: True
       NoteCreate-Input має left: False
    ```

    (`паролі не збігаються` means "the passwords do not match", `має` means "has".)

    `model_validator` checks the whole model, so "the value that did not pass" is the whole model.

Let us go through the output:

- **A `model_validator` error returns the whole request body in `input`**: here both passwords in plain text. With `field_validator`, `input` holds only the value of the field. For forms with passwords you need your own error handler without `input` ([Error format](../01_http_and_rest/errors.md#problem-details)).
- **`computed_field` split the schema into two**: `NoteCreate-Input` without `left`, and `NoteCreate-Output`, where `left` is required and `readOnly`. In `/docs` the client sees that it does not need to send it.
- A `Decimal` in JSON is a string (`'350'`), see [Pydantic 2 models](pydantic_models.md#dump).

**OpenAPI** is the machine description of an API from which FastAPI builds the `/docs` page. `readOnly` in it means "a read-only field: the server gives it out but does not accept it".

## A validator as part of a type: `Annotated` { #annotated }

If the same rule is needed in several models, it is moved into a type:

```python
from typing import Annotated
from pydantic import AfterValidator, BeforeValidator

Tag = Annotated[str, BeforeValidator(lambda v: v.strip().lower() if isinstance(v, str) else v),
                AfterValidator(check_tag)]

class NoteCreate(BaseModel):
    tag: Tag
```

`Tag` is a `str` with two "attached" validators. Now every model that has a field of type `Tag` (`NoteCreate`, `NoteUpdate`) gets both the cleaning and the check. You do not need to write them again. (`check_tag` here is your function with the rule, like `known_format` above.)

The order is the same: `BeforeValidator` before the type check, `AfterValidator` after it. This is how `CORS_ORIGINS` is made in [FastAPI CORS Error: What It Means and How to Fix It](../06_middleware_cache_jobs/cors.md#settings), only through `field_validator`.

## The answer to the story { #solution }

Let us return to Dmytro's three bugs.

??? question "Think: where should Dmytro have put each rule, so that all three bugs disappear?"
    1. **The tag with spaces**: `field_validator(mode="before")`: clean the string before the check. The first line is `isinstance(value, str)`, otherwise return it as it is.
    2. **The reminder after the due date**: `model_validator(mode="after")`: a rule between two fields, when both are already checked.
    3. **The `500` and the passwords in the log.** The `500`, because in `before` he called `.strip()` without `isinstance`, and a number gave an `AttributeError` (Case 2 below). The passwords, because a `model_validator` error in the sign-up form puts the whole body into `input`. You need your own error handler without `input`.

    This is exactly how `NoteCreate` in the example above is built: all three rules are in their places.

## In the notes server { #notes-validators }

In the finished notes server there is one validator: `not_null` in the `NoteUpdate` model ([CRUD](../notes_tutorial/04_crud.md)). It is a `field_validator` in `after` mode, and it stands on three fields at once: `title`, `done`, `content`. Its rule: a field may be left out, but `null` may not be sent. `Field` is enough for the other rules of the notes.

## Later, in the news project { #news-hub }

News Hub is the bigger project of the book: it collects news from other people's sites itself, and the data there arrives in different formats. So validators are needed at every station. The diagram shows the path of one news item from HTML to a checked model.

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../interactive/parser_validation_flow.html){ target=_blank }

`NewsItem` in `models.py` ([step 2](../tutorials/02_typing_pydantic/index.md)) uses all the kinds:

| Validator | What it does |
|---|---|
| `@model_validator(mode="before")` `derive_from_url` | there is no `source`, `lang` or `category` in the HTML, so it takes them from the URL (`urlsplit`). First `if not isinstance(data, dict) or not isinstance(data.get("url"), str): return data` |
| `@field_validator("published_time", mode="before")` | the feed gives `"14:19"`, and the `<time datetime>` attribute gives `"2024-05-08T10:30:00"`; from the second it takes only the time |
| `@field_validator("url")` (after) | `url` is already an `HttpUrl`, so there is a `url.host`; it lets through only allowed sites |
| `@field_validator("pages")` in `ScrapeRequest` (`api.py`) | the server downloads only rbc.ua pages: protection against SSRF ([step 8](../tutorials/08_security/index.md)) |

Notice how each validator stands at its own station:

- `derive_from_url` is at the receiving of the whole crate: it adds to the input the fields that are not there. And the first thing it does is check that this is a dictionary with a string `url`.
- The `published_time` validator is washing the product: it turns two different time formats into one.
- The `url` validator is the cook: the `HttpUrl` type is already guaranteed, so you can safely take `url.host`.

**SSRF** (Server-Side Request Forgery) is an attack in which a client makes the server download an address chosen by the attacker, for example an internal service.

News Hub has no `computed_field`: the derived fields (`source`, `lang`, `category`) are computed once on input and stored in the database, not on every response.

## Traps { #mistakes-demo }

Every trap here is a rule "at the wrong station" or without a needed detail. The script checks them by running them. Try to predict the result.

### Case 1: a validator without `return` { #trap-no-return }

The validator of the field `title: str` checks the value, but someone forgot to write `return value`.

??? question "Think: what value will the `title` field have after validation?"
    ```text
    --- 3. типові помилки
       валідатор без return                     None
    ```

    (`типові помилки` means "common mistakes", `валідатор без return` "a validator without return".)

    **Forgetting `return`**: the field `title: str` silently became `None`. No error and no warning. A function in Python without `return` returns `None`, and Pydantic faithfully writes that into the field.

    **Rule:** always `return value`.

### Case 2: `before` without `isinstance` { #trap-isinstance }

A `before` validator calls `value.strip()` without checking the type. A client sends `tag=5`, a number.

??? question "Think: what will the client get, a `422` or something else?"
    ```text
       before без isinstance, tag=5             AttributeError: 'int' object has no attribute 'strip'  ← не ValidationError
    ```

    (`без` means "without", `не ValidationError` "not a ValidationError".)

    **`before` without `isinstance`**: `AttributeError` is not a `ValueError`, and Pydantic does not catch it. In FastAPI this is a `500`:

    ```text
    /unsafe tag=5 → 500 Internal Server Error
    ```

    Pydantic turns only `ValueError`, `AssertionError` and `PydanticCustomError` into a validation error. Everything else is a crash.

    **Rule:** `isinstance` on the first line; return anything unfamiliar as it is.

### Case 3: `assert` instead of `raise` { #trap-assert }

The rule "the priority must be positive" was written briefly: `assert value > 0, "важливість має бути додатною"` (the message means "the priority must be positive").

??? question "Think: does this work? And will it always work?"
    It works:

    ```text
       assert у валідаторі                      ValidationError [('assertion_error', ('priority',), 'Assertion failed, важливість має бути додатною')]
    ```

    (`assert у валідаторі` means "assert in a validator".)

    **`assert` works, but `python -O` removes all `assert`s**, and the rule will vanish in production. The `-O` (optimize) switch is sometimes turned on in production runs. Then for Python the line with `assert` simply does not exist.

    **Rule:** `raise ValueError(...)`.

### Case 4: another field through `info.data` { #trap-info-data }

In the `field_validator` for `remind_on` someone wants to compare it with `due` and takes `info.data["due"]`. `info.data` is a dictionary of the fields already checked. The `due` field is declared **below** `remind_on`.

??? question "Think: what will be in `info.data` in the `remind_on` validator?"
    ```text
          info.data у валідаторі remind_on: {}
       info.data з полем, оголошеним нижче      KeyError: 'due'  ← не ValidationError
    ```

    (The lines mean: "info.data in the remind_on validator", "info.data with a field declared below".)

    An empty dictionary. **`info.data` in a `field_validator`** contains only the fields declared **above** and already checked. `due` is declared below `remind_on`: `KeyError`, that is, a `500` again. Rules between fields belong in `model_validator(mode="after")`, where all the fields are.

    **Rule:** `model_validator(mode="after")`.

### Case 5: two things that only look like mistakes { #trap-myths }

Explanations on the internet (and in AI-generated answers) often say that without `@classmethod` or without `@property` "nothing will work". Pydantic 2.14 in fact forgives them:

??? question "Think: what happens if you forget `@classmethod` above `@field_validator`, or `@property` under `@computed_field`?"
    - **`@field_validator` without `@classmethod`** works: Pydantic makes the method a class method itself. `@classmethod` is written for mypy and for the reader.
    - **`@computed_field` without `@property`** also works at runtime. But mypy sees a method: `n: int = a.size` → "expression has type "Callable[[], int]"". So `@computed_field` + `@property` always go together.

    **Rule:** `@computed_field` + `@property`.

### Case 6: a heavy computation in `computed_field` { #trap-heavy }

In a `computed_field` someone makes a database query or a long calculation.

??? question "Think: how many times will this query run?"
    Every time the model is turned into a dictionary or JSON: every `model_dump` and every response. `computed_field` does not remember anything.

    **Rule:** compute in advance or use `functools.cached_property`.

### All the traps together { #mistakes }

Here are these cases, and two more from the chapter, in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| a validator without `return` | the field silently becomes `None` | always `return value` |
| `before` without a type check | `AttributeError`/`TypeError` → `500` | `isinstance` on the first line; return anything unfamiliar as it is |
| `info.data["other_field"]` | `KeyError` → `500` if the field is below or did not pass | `model_validator(mode="after")` |
| `assert` for rules | disappears with `python -O` | `raise ValueError(...)` |
| a rule between fields in a `field_validator` | depends on the order of the fields | `model_validator(mode="after")` |
| `@computed_field` without `@property` | mypy considers the field a method | `@computed_field` + `@property` |
| heavy calculations or queries in `computed_field` | run on every `model_dump` and response | compute in advance or `functools.cached_property` |
| `@validator` / `@root_validator` from Pydantic 1 | `PydanticDeprecatedSince20` | `@field_validator` / `@model_validator` |

The last row is about old code. In Pydantic 1 validators were called `@validator` and `@root_validator`. In Pydantic 2 they still work, but with the warning `PydanticDeprecatedSince20` ("deprecated since version 2.0").

## Security { #security }

- **A `model_validator` error means the whole body in `input`.** Passwords and tokens will go into the `422` response, and into the logs if errors are written there as they are.
- **Security checks belong in `after`.** In `before` the value may still be of any type, and a string check will let a list or a number through. In `after` the type is guaranteed: `url.host` in News Hub is taken from an already parsed `HttpUrl`, not from a string.
- **A `500` from a validator is also a leak and a DoS risk.** An `AttributeError` on an unexpected type gives a traceback in the log and an unhandled error on every such request.
- **The message of a `ValueError` goes to the client.** Do not put internal data into it (`f"ключ {secret} не підходить"`, that is, "the key {secret} does not fit").

**DoS** (Denial of Service) is an attack in which a server is made to spend resources on bad requests until it stops answering the good ones.

## Summary { #summary }

1. **The validation pipeline has five stations**: `model_validator(before)` → `field_validator(before)` → type and `Field` → `field_validator(after)` → `model_validator(after)`. Plus `computed_field` on output.
2. **`before` prepares, `after` checks.** In `before` the value may be of any type: `isinstance` first, return anything unfamiliar as it is.
3. **Rules between fields belong in `model_validator(mode="after")`**, not in `info.data`. It does not run if some field failed.
4. **Only `ValueError`, `AssertionError` and `PydanticCustomError` become a `422`.** Any other exception in a validator is a `500`.
5. **A `model_validator` error puts the whole body into `input`**, passwords included.

## Check yourself { #questions }

1. How does `field_validator(mode="before")` differ from `mode="after"` in what it receives?
2. Where do you write the rule "`remind_on` is earlier than `due`", and why not in a `field_validator`?
3. What happens to a field if the validator returned no value?
4. Why does an `AttributeError` in a validator give a `500`, and a `ValueError` a `422`?
5. Will the model accept a field `left` from the input data? What will the client see in the OpenAPI schema?
6. In what order do two `before` and two `after` validators of one field run?
7. Why is a `model_validator` error in a sign-up form dangerous?

??? success "Answers"

    1. `before` gets the raw value of any type; `after` gets a value of the required type, after `Field`.
    2. In `model_validator(mode="after")`: all the fields are checked there. In a `field_validator`, `info.data` has only the fields declared above.
    3. It becomes `None` without any error.
    4. Pydantic turns only `ValueError`, `AssertionError` and `PydanticCustomError` into a validation error; other exceptions are a crash.
    5. No, it ignores it. The schema has two models: `-Input` without the field and `-Output`, where it is `readOnly`.
    6. `before` in reverse order of declaration, `after` in direct order.
    7. The `input` of the error contains the whole body, passwords included.

## Reference { #reference }

Copies of the tables from this chapter for quick lookup.

### The tools { #reference-tools }

| Tool | Receives | What for |
|---|---|---|
| `@model_validator(mode="before")` | the whole input as it is: `dict`, list, object, anything | rebuild the input: derive fields from others, accept another format |
| `@field_validator(..., mode="before")` | the raw value of one field | normalize before the type check: trim, split a string, extract a part |
| `@field_validator(...)` (`mode="after"`) | a value that already has the required type | a business rule for one field |
| `@model_validator(mode="after")` | `self`, the model with all fields checked | a rule between fields: `remind_on < due`, `spent <= budget` |
| `@computed_field` | `self` | an output-only field: in `model_dump`, the response and the OpenAPI schema |

### What becomes a validation error { #reference-exceptions }

| Exception in a validator | Result | `type` |
|---|---|---|
| `ValueError` | `ValidationError` → `422` in FastAPI | `value_error` |
| `AssertionError` (`assert`) | `ValidationError` → `422`, but disappears with `python -O` | `assertion_error` |
| `PydanticCustomError` | `ValidationError` → `422` | your own |
| any other (`AttributeError`, `KeyError`, `TypeError`…) | a crash → `500` in FastAPI | — |

### Common mistakes { #reference-mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a validator without `return` | the field silently becomes `None` | always `return value` |
| `before` without a type check | `AttributeError`/`TypeError` → `500` | `isinstance` on the first line; return anything unfamiliar as it is |
| `info.data["other_field"]` | `KeyError` → `500` if the field is below or did not pass | `model_validator(mode="after")` |
| `assert` for rules | disappears with `python -O` | `raise ValueError(...)` |
| a rule between fields in a `field_validator` | depends on the order of the fields | `model_validator(mode="after")` |
| `@computed_field` without `@property` | mypy considers the field a method | `@computed_field` + `@property` |
| heavy calculations or queries in `computed_field` | run on every `model_dump` and response | compute in advance or `functools.cached_property` |
| `@validator` / `@root_validator` from Pydantic 1 | `PydanticDeprecatedSince20` | `@field_validator` / `@model_validator` |

The output of `validators_demo.py` was verified on 2026-12-24 with Pydantic 2.14.4 and FastAPI 0.168.4: it matches what is shown in this chapter.

## What's next { #next }

Validators are written by you. But for many common rules there are ready-made types: a site address, an email, a date with a time zone. About them: [Pydantic HttpUrl, EmailStr and datetime with Timezone](special_types.md).

**Sources:** Pydantic — [Validators](https://docs.pydantic.dev/latest/concepts/validators/) (the sections "Field validators", "Model validators", "Ordering of validators", "Raising validation errors"), [Fields — The computed_field decorator](https://docs.pydantic.dev/latest/concepts/fields/#the-computed_field-decorator), [JSON Schema — mode](https://docs.pydantic.dev/latest/concepts/json_schema/); FastAPI — [Separate Input and Output Schemas](https://fastapi.tiangolo.com/how-to/separate-openapi-schemas/).
