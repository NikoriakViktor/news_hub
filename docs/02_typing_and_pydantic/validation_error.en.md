---
title: "Pydantic ValidationError: loc, msg, type and How to Handle"
description: "What a Pydantic ValidationError contains: loc, msg, type and input, how to turn it into clear messages for a form, and why it gives 500 instead of 422."
---

# Pydantic ValidationError: loc, msg, type and How to Handle

**In short.** A `ValidationError` holds a list of errors: `loc` shows the field, `type` is a code for the program, `msg` is the text. Get it with `e.errors()` and translate by `type`. Do not return `input` to the client, because it may contain a password. If your own code creates the model, the error gives `500`, not `422`.

> **What you will take away from this chapter.** You will know what every Pydantic validation error is made of and what each of its keys is for: for a program, for a person, or "careful, a leak". You will write a handler that turns a list of errors into understandable messages in Ukrainian under the fields of a form. And you will see when a `ValidationError` becomes a `500` instead of a `422`, and how to avoid it.

## Story: a form that speaks English { #problem }

Taras is making a web version of his app: a note form with a shopping list that Olena will use. Dmytro's FastAPI backend already checks the data. When something is wrong, it answers `422` with a long list in English: `"Input should be greater than or equal to 1"`. Olena does not understand what to fix.

Taras asks Dmytro: "Give me the errors per field and in Ukrainian." Dmytro writes his own handler and returns `JSONResponse({"errors": exc.errors()})`. The handler fails with a `500`. Dmytro works around it, but a week later he finds users' passwords in plain text in the logs. And the note import endpoint, where the model is checked inside the code, answers bad data with `500 Internal Server Error`, although it should give `422`.

Three different problems, and all have one source: Dmytro did not know what exactly is inside a `ValidationError`. Let us take it apart key by key. You will get the answer [at the end](#solution).

## The idea: a vehicle inspection report { #idea }

Imagine a car inspection. The mechanic checks everything and only then gives you the report. They do not stop at the first fault: otherwise you would go to the inspection five times.

Each row of the report has several columns:

1. **Fault code**: `B-204`. The service computer and any other mechanic understand it.
2. **Unit**: "front left brake pad". The exact place.
3. **Description**: a short text for the mechanic, in professional language.
4. **What was measured**: "thickness 1 mm".
5. **The norm**: "at least 3 mm".

The mechanic does not show the car owner the code `B-204`. They say: "Front left pad: replace it, 1 mm of 3 is left." They made this phrase from the code, the unit and the norm.

??? question "Think: the inspection report lies on the table in the waiting room. Which of the five columns can be dangerous if a stranger sees it?"
    "What was measured". It holds actual data about your car. In an inspection it is "1 mm", but in an error of a login form it would be your password: the value that did not pass.

    A Pydantic error is built just like a row of the report. And it has the "what was measured" column too. It became the cause of the passwords in Dmytro's log.

## The mental model { #mental-model }

When data does not pass validation, Pydantic does not stop at the first error: it collects all of them and raises one `ValidationError`. Each error is a dictionary with several keys. Some of them are for a program (`type`, `loc`), some for a person (`msg`), and some are dangerous (`input`, `ctx`). FastAPI gives this list to the client as it is, in English and together with what the client sent.

| Key | What it is | For whom | Caution |
|---|---|---|---|
| `type` | a machine code: `missing`, `string_too_short`, `greater_than_equal`, `value_error`… | a program: used for translation and checked in tests | stable between versions, unlike `msg` |
| `loc` | the path to the field: `("items", 1, "qty")`; in FastAPI the source comes first: `body`, `query`, `path`, `header`, `cookie` | a program: which form field to attach it to | `()` or `("body",)` is an error of the whole model |
| `msg` | a message in English | a developer | for `ValueError` it has the prefix "Value error, " |
| `input` | the value that did not pass | debugging | **passwords and tokens**; `bytes` after `model_validate_json` |
| `ctx` | the parameters of the rule: `{"ge": 1}`, `{"min_length": 12}`, `{"pattern": ...}` | translating messages | for `ValueError` it is `{"error": ValueError(...)}`, an object and not JSON |
| `url` | a link to the documentation of the error type | a developer | FastAPI does not send it |

Let us compare with the inspection report:

- **`type`** is the fault code. It does not change between Pydantic versions, so you can translate by it and check it in tests.
- **`loc`** (from location) is the unit. It is a tuple: names of fields and numbers of list items. `("items", 1, "qty")` means "the field `qty` of the second item of the list `items`" (counting starts at zero).
- **`msg`** is the description for the mechanic. In English, and the text can change with a new version of Pydantic.
- **`input`** is what was measured: the very value that did not pass. There may be passwords here.
- **`ctx`** (from context) is the norm. The parameters of the rule: `{"ge": 1}` means "at least 1".
- **`url`** is a link to the documentation page about this error type.

One more thing you need to know: **who** raises the error and what happens to it. FastAPI has three different exceptions:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    A["route parameters and body"] -->|"FastAPI checks by itself"| R["RequestValidationError → 422"]
    B["Model.model_validate(...)<br>in your code"] -->|"nobody caught it"| P["pydantic.ValidationError → 500"]
    C["the response failed response_model"] --> S["ResponseValidationError → 500"]

    class A,B,C step
    class R success
    class P,S error
```

- **`RequestValidationError`**: FastAPI itself checked the parameters and the body of the request, and they did not pass. The client is at fault: `422`.
- **`pydantic.ValidationError`**: your code checked the model. FastAPI does not know where this data comes from, so it does not catch the exception: `500`.
- **`ResponseValidationError`**: the server's response does not match `response_model`. The server is at fault: `500`.

??? question "Think: why does FastAPI not turn every `pydantic.ValidationError` into `422` automatically? That would seem more convenient."
    Because `422` means "client, fix your request". But a `ValidationError` in your code can come from any source: a database row, the answer of another service, an LLM answer. If the server's data did not pass, the client can fix nothing. The honest answer then is `5xx`. FastAPI cannot guess where the data is from, so you have to decide.

## All the keys on an example { #structure }

Let us look at real errors. The code is [`examples/pydantic_v2/validation_error_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/validation_error_demo.py):

```python title="validation_error_demo.py (fragment)"
class Item(BaseModel):                               # an item of the list in a note
    text: str = ""
    color: str = Field(pattern=r"^#[0-9a-f]{6}$")
    qty: int = Field(ge=1, le=1000)


class NoteCreate(BaseModel):
    title: str
    items: list[Item] = Field(min_length=1)
    tag: str | None = None
    # title: field_validator → ValueError("назва з самих пробілів") (a title of spaces only)
    # tag: field_validator → PydanticCustomError("tag_unknown", "Тега «{tag}» немає", {"tag": value}) (no such tag)
```

What is checked here:

- **`color`** (the colour mark of an item): the pattern `^#[0-9a-f]{6}$`: `#` and six hexadecimal digits. For example, `#cc0033`.
- **`qty`** (quantity): from 1 to 1000.
- **`items`**: the list of items, at least one.
- **`title`**: your own validator raises `ValueError` if the title is only spaces.
- **`tag`**: your own validator raises `PydanticCustomError`: an error with its **own** code `tag_unknown`.

The script checks a note with four problems: `title` is two spaces; the first item is correct (beetroot, `#cc0033`, 5 pieces); the second has `color="білий"` ("white") and `qty=0`; the tag is `"дача"` ("country house"), and there is no such tag.

??? question "Think: how many errors will there be, and what `loc` will the quantity error of the second item have?"
    Four: `title`, `color` of the second item, `qty` of the second item and `tag`. The path to the quantity is `('items', 1, 'qty')`: the field `items`, the item number 1 (the second, because counting starts at zero), the field `qty`.

```text
--- 1. exc.errors(): усі ключі
   title='NoteCreate' error_count=4
   {'type': 'value_error', 'loc': ('title',), 'msg': 'Value error, назва з самих пробілів', 'input': '  ', 'ctx': {'error': ValueError('назва з самих пробілів')}, 'url': 'https://errors.pydantic.dev/2.14/v/value_error'}
   {'type': 'string_pattern_mismatch', 'loc': ('items', 1, 'color'), 'msg': "String should match pattern '^#[0-9a-f]{6}$'", 'input': 'білий', 'ctx': {'pattern': '^#[0-9a-f]{6}$'}, 'url': 'https://errors.pydantic.dev/2.14/v/string_pattern_mismatch'}
   {'type': 'greater_than_equal', 'loc': ('items', 1, 'qty'), 'msg': 'Input should be greater than or equal to 1', 'input': 0, 'ctx': {'ge': 1}, 'url': 'https://errors.pydantic.dev/2.14/v/greater_than_equal'}
   {'type': 'tag_unknown', 'loc': ('tag',), 'msg': 'Тега «дача» немає', 'input': 'дача', 'ctx': {'tag': 'дача'}}
```

(The messages in this output mean: "the title is only spaces" and "there is no tag «дача»". The heading means "all keys".)

- **`loc` for nested data** is a path with the list index: `('items', 1, 'qty')`. The first item is correct, so there are no errors for `items.0`.
- **A `ValueError` from a validator** gives the general `type: value_error` and puts the exception object itself into `ctx.error`.
- **`PydanticCustomError`** gives its own `type` (`tag_unknown`) and a `ctx` with the parameters of the message. By such a code the frontend can tell errors apart without parsing text. Custom types have no `url`.
- `exc.title` is the name of the model, `exc.error_count()` is the number of errors.

??? question "Think: in the first error `ctx` is `{'error': ValueError('назва з самих пробілів')}`. What is the danger if you return the list of errors as JSON?"
    `ValueError(...)` is a Python object, not a string or a number. JSON cannot write it. An attempt to turn such a list into JSON will fail. This is exactly what happened to Dmytro's first handler. We check it in the next section.

## What can be thrown away and what fails { #serialize }

The method `exc.errors()` has three parameters that remove some keys: `include_url`, `include_context`, `include_input`. There are also two ways to get JSON: the standard `json.dumps(...)` and the built-in `exc.json()`. The script tries them all.

```text
--- 2. errors(include_url=False, include_context=False, include_input=False)
   {'type': 'value_error', 'loc': ('title',), 'msg': 'Value error, назва з самих пробілів'}
   {'type': 'string_pattern_mismatch', 'loc': ('items', 1, 'color'), 'msg': "String should match pattern '^#[0-9a-f]{6}$'"}
   {'type': 'greater_than_equal', 'loc': ('items', 1, 'qty'), 'msg': 'Input should be greater than or equal to 1'}
   {'type': 'tag_unknown', 'loc': ('tag',), 'msg': 'Тега «дача» немає'}
--- 3. json.dumps(exc.errors()) і exc.json()
   json.dumps: Object of type ValueError is not JSON serializable
   exc.json(): [{"type":"value_error","loc":["title"],"msg":"Value error, назва з самих пробілів","input":"  ","ctx":{"error" ...
--- 4. input — bytes, якщо перевіряли model_validate_json(bytes)
   json_invalid loc=() input=b'{"title": "TODO"'
```

(The heading of part 4 means "input is bytes if you checked with model_validate_json(bytes)".)

Let us take apart the three parts of the output:

1. **Without `url`, `ctx` and `input`** only `type`, `loc` and `msg` are left. Such a list is safe to return and easy to turn into JSON.
2. **`json.dumps`** fails: the `ValueError` in `ctx` cannot be serialized. **Serialization** is turning an object into text (here, into JSON). And `exc.json()` copes: it turns the exception object into a string by itself.
3. **`model_validate_json(bytes)`** is a check whose input is the raw bytes of JSON. Here the JSON is cut off (there is no closing brace), so the error is `json_invalid`. And `input` holds those same raw bytes `b'...'`, which are not JSON either.

- **You cannot simply put `exc.errors()` into `json.dumps` or `JSONResponse`**: `ctx.error` is an exception object. The options: `exc.json()`, `jsonable_encoder(exc.errors())` (FastAPI does this and turns the exception into `{}`) or `include_context=False`.
- **`model_validate_json(bytes)`** puts raw `bytes` into `input`, which is not JSON either. For such places call `error.errors(include_url=False, include_context=False, include_input=False)`.

## Messages for a person { #friendly }

The frontend needs not a table of errors but a text under each field, in the user's language. `type` and `ctx` give everything needed for translation. This is exactly what the mechanic does at an inspection: from the code and the norm they make a phrase for the owner.

```python title="validation_error_demo.py (fragment)"
UK = {
    "missing": "Обов'язкове поле",
    "string_too_short": "Щонайменше {min_length} символів",
    "string_pattern_mismatch": "Не відповідає формату",
    "greater_than_equal": "Має бути не менше {ge}",
    "less_than_equal": "Має бути не більше {le}",
    "too_short": "Потрібно щонайменше {min_length} елемент(и)",
    "int_parsing": "Має бути цілим числом",
}


def to_user(errors: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Errors → {"field": ["message in Ukrainian"]}; no input, no internal objects."""
    result: dict[str, list[str]] = {}
    for error in errors:
        loc = [str(part) for part in error["loc"] if part not in ("body", "query", "path", "header", "cookie")]
        field = ".".join(loc) or "__all__"
        template = UK.get(error["type"])
        message = template.format(**error.get("ctx", {})) if template else error["msg"].removeprefix("Value error, ")
        result.setdefault(field, []).append(message)
    return result


@app.exception_handler(RequestValidationError)
async def friendly(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"errors": to_user(exc.errors())}, status_code=422)
```

(The dictionary `UK` holds the Ukrainian messages: "required field", "at least {min_length} characters", "does not match the format", "must be at least {ge}", "must be at most {le}", "at least {min_length} item(s) needed", "must be a whole number".)

Line by line:

1. **`UK`** is a dictionary of translations: error code → phrase template. In a template, `{ge}` and `{min_length}` are places for parameters from `ctx`.
2. **`loc = [...]`** is the path to the field without the source (`body`, `query`…). List numbers become strings.
3. **`field = ".".join(loc) or "__all__"`** is the path joined with dots: `items.1.qty`. An empty path (an error of the whole model) gives `__all__`.
4. **`template.format(**error.get("ctx", {}))`** puts the parameters into the template: "Має бути не менше {ge}" ("must be at least {ge}") + `{"ge": 1}` = "Має бути не менше 1".
5. **If there is no translation**, take the English `msg` and remove the prefix "Value error, ". This way your own messages from `ValueError` (they are already in Ukrainian) work too.
6. **`@app.exception_handler(RequestValidationError)`** registers this handler for all request validation errors.

??? question "Think: the handler's response has only the field name and the message. What is deliberately missing?"
    There is no `input` and no `ctx`. So neither a password nor an exception object gets there. And JSON serialization does not fail.

Here are three requests through this handler:

```text
--- 5. обробник RequestValidationError: повідомлення для людини
   POST /notes → {'errors': {'title': ['назва з самих пробілів'], 'items.1.color': ['Не відповідає формату'], 'items.1.qty': ['Має бути не менше 1'], 'tag': ['Тега «дача» немає']}}
   GET /search → {'errors': {'limit': ['Має бути цілим числом'], 'x-request-id': ['Щонайменше 8 символів']}}
   POST /users → {'errors': {'password': ['Щонайменше 12 символів']}}
```

(The messages mean, in order: "the title is only spaces", "does not match the format", "must be at least 1", "there is no tag «дача»", "must be a whole number", "at least 8 characters", "at least 12 characters".)

- **`POST /notes`** is the same note with four errors. Now each one is under its own field and in Ukrainian.
- **`GET /search`**: the errors are not from a body but from a query parameter (`limit=x`) and a header (`X-Request-ID: 1`).
- **`POST /users`** (registration): the password `hunter2` is too short. The "passwords match" check did not even run: it is in a `model_validator`, and that waits until all fields pass.

- **Translate by `type`, parameters from `ctx`**: "Має бути не менше {ge}" + `{"ge": 1}`. Not by `msg`: the English text can change with a Pydantic version, `type` cannot.
- **No `input` and no `ctx` in the response**: neither key leaves this handler, so neither a password nor an exception object gets there. Compare with the naive filter "hide `input` if the field name contains `password`": the error of a `model_validator` has `loc: ["body"]`, and a filter by field name lets it through ([below](#model-validator-input)).
- **The source (`body`, `query`, `header`) is removed from the field name**: the frontend needs `items.1.qty`. For headers FastAPI writes the name with a hyphen (`x-request-id`).
- When there is no translation, `msg` remains: an English message is better than none.

A full replacement of the error format of the whole API (RFC 9457) is on the page [Error format](../01_http_and_rest/errors.md#problem-details).

## A `model_validator` error: the whole body in `input` { #model-validator-input }

Now about the passwords in Dmytro's log. The script creates a second application, **without** its own handler, and sends a registration form where the passwords do not match. This time the password is long, so the field checks pass and the `model_validator` runs.

??? question "Think: the standard FastAPI response for the error "passwords do not match". Which field will be in `loc`, and what will be in `input`?"
    ```text
    --- 7. стандартний detail FastAPI і model_validator: що в input
       [{'type': 'value_error', 'loc': ['body'], 'msg': 'Value error, паролі не збігаються', 'input': {'username': 'olena', 'password': 'correct horse battery', 'password_repeat': 'x'}, 'ctx': {'error': {}}}]
    ```

    (The message means "the passwords do not match"; the heading means "the standard FastAPI detail and model_validator: what is in input".)

    `loc` is only `['body']`: the error is about the whole model, not one field. And `input` holds the whole request body.

The standard FastAPI response for a model-level error returns the **whole body** in `input`, password included. `ctx.error` became `{}`: this is how `jsonable_encoder` converts an exception object.

That is why the filter "hide `input` if the field is called `password`" does not save you: the field name here is `body`.

## A `ValidationError` in your code is a `500` { #inside-route }

Now the import endpoint. It accepts an arbitrary dictionary and checks it with a model inside the function:

```python title="validation_error_demo.py (fragment)"
@app.post("/import")
def import_raw(payload: dict[str, Any]) -> dict[str, int]:
    note = NoteCreate.model_validate(payload)     # a ValidationError inside a route is not a RequestValidationError
    return {"items": len(note.items)}
```

??? question "Think: will FastAPI answer a bad note with `422`, as for a model in the signature?"
    No:

    ```text
    --- 6. ValidationError усередині маршруту
       POST /import → 500 Internal Server Error
    ```

    (The heading means "ValidationError inside a route".)

    For FastAPI the body is just a `dict`, and it passed. The `ValidationError` arose already in your code.

FastAPI catches only `RequestValidationError`: errors of parameters and bodies that it checked itself. A `pydantic.ValidationError` from `model_validate` in your code is an ordinary unhandled exception. Two ways:

- catch it on the spot and raise `HTTPException(422, detail=exc.errors(include_url=False, include_context=False))`;
- or describe the body with a model in the route signature, so that FastAPI does the check.

A handler `@app.exception_handler(ValidationError)` works too, but for **all** `ValidationError`s, including those from bad data in the database or an LLM answer, where the server is at fault and not the client.

## The answer to the story { #solution }

Back to Dmytro and his three problems.

??? question "Think: what exactly should Dmytro have done in each of the three cases?"
    1. **`500` in the handler.** `exc.errors()` holds a `ValueError` in `ctx.error`, and `JSONResponse` cannot serialize it. Do not return the raw list; translate it with a function like `to_user`: only the field and the text.
    2. **Passwords in the log.** The `input` key is raw data. For a `model_validator` error it is the whole body. Your own handler must not return `input` at all, instead of hiding it "by field name".
    3. **`500` in the import.** `NoteCreate.model_validate` inside a route raises `pydantic.ValidationError`, not `RequestValidationError`. You need `try` → `HTTPException(422, ...)` or a model in the signature.

    And Taras gets what he asked for: `{"errors": {"items.1.qty": ["Має бути не менше 1"]}}`.

## In the notes server { #notes-errors }

The notes server returns the standard FastAPI `detail`, without its own handler. For notes this is enough, but for registration it is not: in `POST /users` the body has a password, and a too short password comes back in `input`. The `to_user` handler of this chapter closes exactly this gap.

And the tests check the response code and the field, not the text of the message ([testing](../notes_tutorial/17_testing.md)).

## Later, in the news { #news-hub }

News Hub is the more complex project of the book: it collects news from other people's sites and asks an LLM to analyse them. It shows well that the same `ValidationError` can be the fault of different sides. The diagram shows the path of a news item from HTML to a checked model, and where the ones that did not pass end up.

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../interactive/parser_validation_flow.html){ target=_blank }

| Where | What it does |
|---|---|
| all routes | the standard FastAPI `detail` ([Error format](../01_http_and_rest/errors.md#news-hub)) |
| `create_news` ([step 3](../tutorials/03_sqlalchemy_alembic/index.md)) | a news item added by hand passes the same model as one from the parser: `NewsItem.from_raw(...)` in `try`, `ValidationError` → `HTTPException(422, detail=error.errors(include_url=False, include_context=False))` |
| collection webhook ([step 8](../tutorials/08_security/index.md)) | `model_validate_json(body)`; `include_input=False`, because `input` is `bytes` |
| LLM analysis | `NewsAnalysis.model_validate_json(reply.text)`; a `ValidationError` here is the fault of the LLM, not of the client, so `InvalidLLMOutput` → `502` ([step 7](../tutorials/07_llm_api/index.md)) |
| tests | check `type` and `loc`, not `msg`: `{error["loc"][0] for error in response.json()["detail"]} == {"title", "url"}` |

Note two rows:

- **LLM analysis.** Here a `ValidationError` means "the LLM answered off schema". The client is not at fault, so it is not `422` but `502`: "the server got a bad answer from another service".
- **Tests.** They check **which fields** did not pass (`loc`), not the English text. A Pydantic upgrade will not break such tests.

## Traps { #traps }

Each trap here is one error key used for the wrong purpose. Try to predict the consequence.

### Case 1: the raw list in `JSONResponse` { #trap-json }

A handler returns `JSONResponse({"errors": exc.errors()})`. One of the fields has its own validator with `ValueError`.

??? question "Think: what will the client get?"
    `500`. `ctx.error` holds a `ValueError` object, and JSON cannot write it.

    **Rule:** `include_context=False`, `exc.json()` or `jsonable_encoder`.

### Case 2: `input` in the log { #trap-input }

To "debug better", all validation errors are written into the log in full.

??? question "Think: what ends up in the log after a failed login attempt?"
    The password, in the `input` key. And logs are read by more people and systems than the database.

    **Rule:** do not give out `input`; or `include_input=False`.

### Case 3: a filter by field name { #trap-filter }

Somebody decided: "I will hide `input` if the field name contains `password`."

??? question "Think: which errors will this filter let through?"
    The errors of a `model_validator`. They have `loc: ["body"]`, and `input` holds the whole body, password included.

    **Rule:** do not give out `input` at all.

### Case 4: `model_validate` without `try` { #trap-try }

A route accepts a `dict` and checks it with a model inside.

??? question "Think: what code will the client get for bad data?"
    `500` instead of `422`. FastAPI catches only its own `RequestValidationError`.

    **Rule:** `try` → `HTTPException(422, ...)` or a model in the signature.

### Case 5: the wrong exception in a handler { #trap-handler }

Somebody writes `@app.exception_handler(ValidationError)` to "translate request errors".

??? question "Think: will the request errors change? And what happens to errors when a database row did not pass?"
    The request errors will not: FastAPI raises `RequestValidationError` for them, not `ValidationError`. But server errors (a database row, an LLM answer) will suddenly become `422`, as if the client were at fault.

    **Rule:** `RequestValidationError` for requests.

### Case 6: tests by the message text { #trap-msg }

A test checks: `assert error["msg"] == "Input should be greater than or equal to 1"`.

??? question "Think: when will this test break although the code did not change?"
    After a Pydantic upgrade, if the English text changes. And `type` (`greater_than_equal`) is stable.

    **Rule:** by `type` and `ctx`.

### Case 7: `bytes` in a response { #trap-bytes }

A webhook checks the body with `model_validate_json(body)` and returns `exc.errors(include_url=False, include_context=False)`.

??? question "Think: what happens if the body is cut-off JSON?"
    `500`: `input` holds raw `bytes`, and they cannot be serialized into JSON.

    **Rule:** `include_input=False`.

### All the traps together { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `JSONResponse({"errors": exc.errors()})` | `500` when `ctx` holds a `ValueError` | `include_context=False`, `exc.json()` or `jsonable_encoder` |
| give `input` to the client or the log | passwords and tokens in the response and the logs | do not give out `input`; or `include_input=False` |
| hide `input` by field name (`"password" in field`) | a `model_validator` error (`loc: ["body"]`) gives out the whole body | do not give out `input` at all |
| `model_validate` in a route without `try` | `500` instead of `422` | `try` → `HTTPException(422, ...)` or a model in the signature |
| `@app.exception_handler(ValidationError)` instead of `RequestValidationError` | it does not change request errors; but server errors become `422` | `RequestValidationError` for requests |
| translating or checking in tests by `msg` | breaks with a Pydantic upgrade | by `type` and `ctx` |
| `include_input=False` forgotten with `model_validate_json(bytes)` | `500`: `bytes` cannot be serialized | `include_input=False` |

## Security { #security }

- **`input` is the main leak.** It is in the standard FastAPI response. For login and registration forms write your own handler without `input`.
- **`loc` reveals the structure of models.** For public APIs this is acceptable (the structure is in OpenAPI anyway), for internal models checked in code it is not: `include_input=False` and a short `detail`.
- **Large bodies come back.** A string of a megabyte that did not pass `max_length` returns in `input` in full. One more reason not to give out `input`.
- **A `ValidationError` from the server's data is not `422`.** If an LLM answer or a database row did not pass, the client is not at fault: `5xx` and a log entry, not "fix your request".

## Summary { #summary }

1. **A `ValidationError` collects all the errors**, not the first one. Each is a dictionary with the keys `type`, `loc`, `msg`, `input`, `ctx`, `url`.
2. **`type` and `loc` are for a program.** You translate by them, attach them to form fields and check them in tests. `msg` changes between versions.
3. **Be careful with `input` and `ctx`.** `input` holds passwords and, for a `model_validator`, the whole body. `ctx` can hold an exception object that breaks JSON.
4. **A message for a person** = translation by `type` + parameters from `ctx`, without `input`.
5. **`422` is only for the client's mistakes.** A `ValidationError` in your code without `try` is a `500`; server data that did not pass is a `5xx`.

## Check yourself { #questions }

1. Which keys does an error in `exc.errors()` have, and which of them should you use for translation?
2. What is in `loc` for an error in the field `qty` of the second item of the list `items`? And in FastAPI?
3. Why can `JSONResponse({"errors": exc.errors()})` give a `500`?
4. What gets into `input` if a `model_validator(mode="after")` failed?
5. Why does `NoteCreate.model_validate(...)` inside a route give `500`, while a model in the signature gives `422`?
6. Why use `PydanticCustomError` if there is `ValueError`?

??? success "Answers"

    1. `type`, `loc`, `msg`, `input`, `ctx`, `url`. For translation, `type` and the parameters from `ctx`.
    2. `('items', 1, 'qty')`; in FastAPI `['body', 'items', 1, 'qty']`.
    3. For a `ValueError`, `ctx.error` holds the exception object, which cannot be serialized into JSON.
    4. The whole request body.
    5. FastAPI catches only the `RequestValidationError` of its own check; a `pydantic.ValidationError` from your code is an unhandled exception.
    6. Its own `type` (for example `tag_unknown`) and a `ctx` with parameters: the client tells errors apart by the code, not by the text.

## Reference { #reference }

Copies of the tables of this chapter for quick lookup.

### The keys of an error { #reference-keys }

| Key | What it is | For whom | Caution |
|---|---|---|---|
| `type` | a machine code: `missing`, `string_too_short`, `greater_than_equal`, `value_error`… | a program: used for translation and checked in tests | stable between versions, unlike `msg` |
| `loc` | the path to the field: `("items", 1, "qty")`; in FastAPI the source comes first: `body`, `query`, `path`, `header`, `cookie` | a program: which form field to attach it to | `()` or `("body",)` is an error of the whole model |
| `msg` | a message in English | a developer | for `ValueError` it has the prefix "Value error, " |
| `input` | the value that did not pass | debugging | **passwords and tokens**; `bytes` after `model_validate_json` |
| `ctx` | the parameters of the rule: `{"ge": 1}`, `{"min_length": 12}`, `{"pattern": ...}` | translating messages | for `ValueError` it is `{"error": ValueError(...)}`, an object and not JSON |
| `url` | a link to the documentation of the error type | a developer | FastAPI does not send it |

### The three exceptions in FastAPI { #reference-exceptions }

| Exception | Where it comes from | Code |
|---|---|---|
| `RequestValidationError` | FastAPI checked the parameters and body of a route | `422` |
| `pydantic.ValidationError` | `Model.model_validate(...)` in your code, nobody caught it | `500` |
| `ResponseValidationError` | the response did not pass `response_model` | `500` |

### Typical mistakes { #reference-mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `JSONResponse({"errors": exc.errors()})` | `500` when `ctx` holds a `ValueError` | `include_context=False`, `exc.json()` or `jsonable_encoder` |
| give `input` to the client or the log | passwords and tokens in the response and the logs | do not give out `input`; or `include_input=False` |
| hide `input` by field name (`"password" in field`) | a `model_validator` error (`loc: ["body"]`) gives out the whole body | do not give out `input` at all |
| `model_validate` in a route without `try` | `500` instead of `422` | `try` → `HTTPException(422, ...)` or a model in the signature |
| `@app.exception_handler(ValidationError)` instead of `RequestValidationError` | it does not change request errors; but server errors become `422` | `RequestValidationError` for requests |
| translating or checking in tests by `msg` | breaks with a Pydantic upgrade | by `type` and `ctx` |
| `include_input=False` forgotten with `model_validate_json(bytes)` | `500`: `bytes` cannot be serialized | `include_input=False` |

The output of `validation_error_demo.py` was checked on 2026-12-24 with Pydantic 2.14.4 and FastAPI 0.168.4: it matches what is shown in the chapter.

## What is next { #next }

[Pydantic Settings Example: BaseSettings and .env Files](settings.md): the same models and the same `ValidationError`s, but the data comes not from a request but from environment variables at startup.

**Sources:** Pydantic — [Validation Errors](https://docs.pydantic.dev/latest/errors/validation_errors/), [Errors — ValidationError](https://docs.pydantic.dev/latest/api/pydantic_core/#pydantic_core.ValidationError), [Validators — Raising validation errors](https://docs.pydantic.dev/latest/concepts/validators/#raising-validation-errors); FastAPI — [Handling Errors — Override request validation exceptions](https://fastapi.tiangolo.com/tutorial/handling-errors/#override-request-validation-exceptions).
