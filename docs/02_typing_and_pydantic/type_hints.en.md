---
title: "Python Type Hints: Optional, Annotated and Protocol"
description: "Python type hints with examples: what mypy checks and what FastAPI and Pydantic check, Optional vs a field you can skip, Annotated and Protocol."
---

# Python Type Hints: Optional, Annotated and Protocol

**In short.** A type hint says which value is expected: `def get(note_id: int) -> Note`. Python itself does not check it, others do: `mypy` before the run, FastAPI and Pydantic during a request. `str | None` allows `null`, but a field becomes optional only when it has a default value.

> **What you will take away from this chapter.** You will know that one type annotation has two readers: `mypy` checks the code before it runs, while FastAPI and Pydantic check the data during a request. You will see in real runs what each of them catches and what it lets through. And you will never again mix up "the field may be `null`" with "the field may be left out".

## Story: an "optional" field that is demanded { #story }

Dmytro is writing a notes server with FastAPI, and Taras a mobile app for it. The first person to use the notes is Olena, Dmytro's mum, and she asked for two things: to mark what is important and to write down a due date. Dmytro added a priority `priority` and a due date `due` to the note model. Not every note has a due date, so he decided to make it optional:

```python
due: str | None      # due date: it may be there, or it may not
```

Taras sends a note without a due date: `{"title": "Купити молоко", "priority": "normal"}` (the title means "Buy milk"). The server answers `422`, and the body says `"missing"` for the field `due`.

Taras writes to Dmytro: "Your code says `| None`. Why do you demand a field that is not there?" Dmytro checks the code with the `mypy` program, and it has no complaints. "The types are correct," says Dmytro. "The client is probably sending something wrong."

The same day Taras writes himself a small helper function `def double(x: int) -> int` and passes a string into it by accident. Python does not protest. "Strange," Taras thinks. "In the server annotations are checked, and here they are not?"

Both riddles have one cause: an annotation is read by **different** readers, and each of them sees something of its own in it. You will get the answer [at the end](#solution), and by then you will have worked it out yourself.

## Step 1. The idea: one note, two readers { #idea }

Imagine a train ticket: "car 5, seat 12". Two people read this text.

- The **dispatcher** checks the timetable and the seating plan **before** departure. They will notice that two tickets were sold for one seat. But they do not see the passengers themselves.
- The **conductor** stands at the door of the car and looks at the **real** ticket of every passenger who gets on. Inside the train, when a passenger walks from one car to another, nobody checks tickets.

In Python a **type annotation** is such a text: a hint about the type of a variable, a parameter or a function result. For example, `def double(x: int) -> int` says: "`x` is an integer, and so is the result".

- The dispatcher is **mypy**: a separate program that reads the code before it runs and looks for places where the code contradicts the annotations.
- The conductor is **FastAPI and Pydantic**: they check the real data while the program runs. But only "at the door": at the entrance to a route and in the fields of a model.
- Inside ordinary functions **nobody checks** annotations. Python only stores them in a special attribute, `__annotations__`.

??? question "Think: what will `double("ab")` return if `def double(x: int) -> int: return x * 2`? Will Python raise an error?"
    It will not. Here is the result and the function's dictionary of annotations.

    ```text
    --- звичайна функція: анотації не перевіряються
       'abab' {'x': <class 'int'>, 'return': <class 'int'>}
    ```

    (The first line of the output means "an ordinary function: annotations are not checked".)

    Python ran `"ab" * 2` and got `'abab'`. It stored the annotations in `double.__annotations__` but did not check them. There are no checks while the program runs (people say **at runtime**) here. This is exactly what Taras noticed.

## Step 2. The mental model: who reads what { #mental-model }

Here are both readers on one diagram. An annotation always reaches `mypy`. It reaches FastAPI/Pydantic only when it stands "in the doorway": on a parameter or the response type of a route, or on a model field.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    A["annotation in the code"] --> M["mypy: before running,<br>over all the code"]
    A --> P{"where is it?"}
    P -->|"a route parameter or<br>response type; a model field"| R["FastAPI / Pydantic:<br>data is checked during a request"]
    P -->|"an ordinary function,<br>a variable"| N["the runtime does not check<br>(only __annotations__)"]

    class A step
    class P decision
    class M,R success
    class N warning
```

Now, the seven annotations you meet most often. First I will briefly explain each notation, and then show a table.

- <code>X &#124; None</code>: "either `X`, or `None`". In JSON `None` is written as `null`.
- `list[str]`: a list with only strings in it.
- `Literal["a", "b"]`: "only one of these values". Any other value is an error.
- `Annotated[T, ...]`: the type `T` plus **metadata**: extra information for other tools. For example, `Annotated[str, Field(min_length=1)]` is "a string, and Pydantic has to check that it is not empty".
- `TypedDict`: a dictionary with **known** keys and value types.
- `Protocol`: a description of "which methods an object must have", without inheritance. Any object that has these methods fits.
- **Response type** `-> Model`: what a route function returns. FastAPI uses it as `response_model`: the model that the response to the client passes through.

??? question "Think: `Annotated[str, Field(min_length=1)]`. What does `mypy` see in this notation, and what does Pydantic see?"
    `mypy` sees only `str`: it is not interested in the metadata. Pydantic reads the metadata and checks the length. So one annotation works for both readers, and neither gets in the other's way.

Here is how both readers see each annotation:

| Annotation | FastAPI / Pydantic at runtime | mypy |
|---|---|---|
| <code>X &#124; None</code> | allows `null`; **whether it is required is set by `= None`, not by <code>&#124; None</code>** | requires a `None` check before use |
| `list[str]` | checks every item; schema `array` with `items` | checks that strings are what you put into the list |
| `Literal["a", "b"]` | accepts only these values (`literal_error`); schema `enum` | forbids other values; catches a missing branch |
| `Annotated[T, ...]` | reads the metadata: `Query`, `Depends`, `Field`, `AfterValidator` | sees only `T`, ignores the metadata |
| `TypedDict` | checks a dictionary with fixed keys, like a model | checks the keys and value types |
| `Protocol` | **does not check**; as the type of a dependency in `Depends` it works, because FastAPI does not check a dependency | checks that the object has the needed methods |
| response type `-> Model` | filters and checks the response (`response_model`) | checks that the function returns `Model` |

Let us read the table slowly, row by row:

- **<code>X &#124; None</code>.** For Pydantic this is "the value may be `null`". But it is **not** "the field may be left out". Whether a field can be skipped is decided only by the default value `= None`. For `mypy` this is "before you use the value, check that it is not `None`".
- **`list[str]`.** Pydantic checks **every** item of the list. In the OpenAPI schema (a machine-readable description of the API, from which FastAPI builds the `/docs` page) this is an `array` with a description of its items, `items`.
- **`Literal`.** Pydantic accepts only the listed values, otherwise it raises `literal_error`. In the schema this is `enum`, a list of allowed values. `mypy` will not let you pass another value and will notice if you forgot to handle one of them.
- **`Annotated`.** Pydantic and FastAPI read the metadata: `Query` (a parameter from the query string), `Depends` (a dependency), `Field` (limits of a field), `AfterValidator` (your own check after the standard one). `mypy` sees only the first argument.
- **`TypedDict`.** Pydantic checks such a dictionary the same way as a model. `mypy` checks the keys and value types in the code.
- **`Protocol`.** Pydantic **does not check** it and does not build a schema from it. As the type of a **dependency** it works, because FastAPI does not check the result of a dependency at all.
- **Response type.** FastAPI passes the returned value through this model: it checks it and throws away extra fields.

## Step 3. What the runtime sees { #runtime }

Let us check the table with a run. The example is [`examples/type_hints/runtime_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/runtime_app.py). It is a small notes server, like Dmytro's:

```python title="runtime_app.py (fragment)"
Priority = Literal["low", "normal", "high"]


class NoteCreate(BaseModel):
    title: Annotated[str, Field(min_length=1)]   # Annotated: a type for mypy + limits for Pydantic
    priority: Priority
    remind_at: str | None = None                 # may be left out, may be sent as null
    due: str | None                              # may be null, but may NOT be left out
    tags: list[str] = []


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate, notifier: Annotated[Notifier, Depends(get_notifier)]) -> Note:
    row = {"id": len(NOTES) + 1, **note.model_dump(), "secret": "internal"}
    ...
    return row                                   # FastAPI makes a Note by itself


@app.get("/raw")
def raw_notes() -> list[dict[str, Any]]:         # a response type without a schema: returns everything there is
    return NOTES
```

Let us read it in plain words:

- `Priority` is an alias for a `Literal` with three levels of importance. You can use it like an ordinary type.
- `NoteCreate` is the model of the request body. `remind_at` (when to remind) and `due` (due date) have the same type <code>str &#124; None</code>, but only `remind_at` has `= None`. For now both are ordinary strings: real dates appear in the chapter [URLs, email and dates](special_types.md).
- `create_note` returns a dictionary with a `secret` field, although it promises a `Note`. `Note` has only `id`, `title`, `priority`.
- `notifier` is a dependency whose type is the `Protocol` `Notifier`. We will come back to it in a [separate step](#protocol).
- `raw_notes` promises "a list of dictionaries with any values" (`Any` is a special type meaning "anything").

The script [`runtime_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/runtime_demo.py) sends requests through the FastAPI test client and prints what came back. Predict the result first, then open it.

??? question "Think: `create_note` returns a dictionary with `"secret": "internal"`. Will the client see this field?"
    It will not:

    ```text
       notifier: нова нотатка 'Купити молоко'
    --- POST /notes → 201
       {"id": 1, "title": "Купити молоко", "priority": "normal"}
    ```

    The first line was printed by the `notifier` dependency (it means "new note 'Buy milk'"): it did run. And the response holds only the fields of `Note`.

    **`-> Note` is not only for mypy.** The function returned a dictionary with `secret`, but the client got only the fields of `Note`. FastAPI (since version 0.89) turns the response type of a route into `response_model`.

??? question "Think: a client sent `priority: "urgent"`. What will the server answer?"
    ```text
    --- priority поза Literal → 422
       [["literal_error", ["body", "priority"], "Input should be 'low', 'normal' or 'high'"]]
    ```

    (The label of the output means "priority outside the Literal".)

    `Literal` lets through only three values. Each error here has three parts: the error type (`literal_error`), the path to the field (`loc`: body → `priority`) and the message.

??? question "Think: a client did not send `due` at all. The type is <code>str &#124; None</code>. What happens?"
    ```text
    --- без due (str | None без = None) → 422
       [["missing", ["body", "due"], "Field required"]]
    ```

    (The label means "without due (`str | None` without `= None`)".)

    **`due: str | None` without `= None` is a required field.** `| None` allows you to send `null`, not to skip the field. Only a default value makes a field optional.

??? question "Think: `tags: [1, 2]` with the type `list[str]`. How many errors will the server return: one for the list or one for each item?"
    ```text
    --- tags: [1, 2] → 422
       [["string_type", ["body", "tags", 0], "Input should be a valid string"], ["string_type", ["body", "tags", 1], "Input should be a valid string"]]
    ```

    **`list[str]`**: an error for each item separately, with the index in `loc`. The client sees exactly which item is bad: `0` and `1`.

??? question "Think: in the route `GET /notes` there is a parameter `limit: Annotated[int, Query(ge=1, le=50)] = 10`. A client asks for `limit=99`. What happens?"
    ```text
    --- GET /notes?priority=high&limit=99 → 422
       [["less_than_equal", ["query", "limit"], "Input should be less than or equal to 50"]]
    ```

    **`Annotated[int, Query(ge=1, le=50)]`**: the limit from the metadata worked for a query parameter. `ge` means "greater than or equal", `le` means "less than or equal". `loc` starts with `query`: the parameter came from the query string.

??? question "Think: and `GET /raw` with the response type `-> list[dict[str, Any]]`? Will `secret` be hidden now?"
    ```text
    --- GET /raw (-> list[dict]) → 200
       [{"id": 1, "title": "Купити молоко", "priority": "normal", "remind_at": null, "due": null, "tags": ["дім"], "secret": "internal"}]
    ```

    **`-> list[dict[str, Any]]`**: there is no schema of fields, and `secret` went to the client. A response type filters only when it describes the fields.

??? question "Think: Taras draws notes as cards on a board and sends the position of a card. The request body is described by a `TypedDict` `Point` with the fields `x: int` and `y: int`. The `move` route adds one to each coordinate. A client sends `{"x": 1, "y": "2"}`, with `y` as a string. What happens? And if `y` is not sent?"
    ```text
    --- POST /points (TypedDict) → 200
       {"x": 2, "y": 3}
    --- POST /points без y → 422
       [["missing", ["body", "y"], "Field required"]]
    ```

    (`без y` in the label means "without y".)

    **A `TypedDict` as a request body** is checked like a model, and `"y": "2"` turned into `2` (Pydantic's lax mode). Then the route added one to each: `x` 1 → 2, `y` 2 → 3. Without `y` you get `missing`, as with an ordinary model. What lax mode is, you will read in [Pydantic Strict Mode: Stop Automatic Type Conversion](strict_mode.md).

Here is the whole output together, as the script prints it:

```text
--- POST /notes → 201
   {"id": 1, "title": "Купити молоко", "priority": "normal"}
--- priority поза Literal → 422
   [["literal_error", ["body", "priority"], "Input should be 'low', 'normal' or 'high'"]]
--- без due (str | None без = None) → 422
   [["missing", ["body", "due"], "Field required"]]
--- tags: [1, 2] → 422
   [["string_type", ["body", "tags", 0], "Input should be a valid string"], ["string_type", ["body", "tags", 1], "Input should be a valid string"]]
--- GET /notes?priority=high&limit=99 → 422
   [["less_than_equal", ["query", "limit"], "Input should be less than or equal to 50"]]
--- GET /raw (-> list[dict]) → 200
   [{"id": 1, "title": "Купити молоко", "priority": "normal", "remind_at": null, "due": null, "tags": ["дім"], "secret": "internal"}]
--- POST /points (TypedDict) → 200
   {"x": 2, "y": 3}
--- POST /points без y → 422
   [["missing", ["body", "y"], "Field required"]]
```

Let us sum up what the run showed:

- **`-> Note` is not only for mypy.** The function returned a dictionary with `secret`, but the client got only the fields of `Note`. FastAPI (since version 0.89) turns the response type of a route into `response_model`.
- **`-> list[dict[str, Any]]`**: there is no schema of fields, and `secret` went to the client.
- **`due: str | None` without `= None` is a required field.** `| None` allows you to send `null`, not to skip the field. Only a default value makes a field optional.
- **`list[str]`**: an error for each item separately, with the index in `loc`.
- **`Annotated[int, Query(ge=1, le=50)]`**: the limit from the metadata worked for a query parameter.
- **A `TypedDict` as a request body** is checked like a model, and `"y": "2"` turned into `2` (Pydantic's lax mode).

## Step 4. What the OpenAPI schema sees { #openapi }

From the annotations FastAPI also builds an **OpenAPI schema**, a machine-readable description of the whole API. The `/docs` page is generated from it, and other programs generate clients from it. The same script prints what got into the schema.

??? question "Think: `remind_at: str | None = None` and `due: str | None`. How will their descriptions in the schema differ?"
    The descriptions themselves do not differ at all. The only difference is in the list of required fields, `required`:

    ```text
    --- OpenAPI
       NoteCreate.priority: {"type": "string", "enum": ["low", "normal", "high"], "title": "Priority"}
       NoteCreate.remind_at: {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Remind At"}
       NoteCreate.due: {"anyOf": [{"type": "string"}, {"type": "null"}], "title": "Due"}
       NoteCreate.tags: {"items": {"type": "string"}, "type": "array", "title": "Tags", "default": []}
       NoteCreate.title: {"type": "string", "minLength": 1, "title": "Title"}
       NoteCreate.required: ['title', 'priority', 'due']
       Point: {"properties": {"x": {"type": "integer", "title": "X"}, "y": {"type": "integer", "title": "Y"}}, "type": "object", "required": ["x", "y"], "title": "Point"}
    ```

`remind_at` and `due` have the same schema (`anyOf` with `null`). The only difference is in `required`, and it is set by `= None`. `Field(min_length=1)` from `Annotated` became `minLength`, `Literal` became `enum`. The field name became `title` in the schema: `remind_at` → `Remind At`.

Let us look at the words from the schema:

- `anyOf`: "any of the listed": either a string or `null`.
- `enum`: a list of allowed values. This is how `Literal` looks in the schema.
- `minLength`: the smallest length of a string. This is how `Field(min_length=1)` looks.
- `items`: the description of the array's items; `default`: the default value.
- `required`: the list of fields without which a request will not pass.

So a client who reads `/docs` sees the same answer to Taras's question: `due` is in `required`.

## Step 5. What only mypy sees { #mypy }

Now the other side. [`examples/type_hints/mypy_only.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/type_hints/mypy_only.py) is code with mistakes that Python runs silently. Here it is in full, with line numbers, because `mypy` will refer to them:

```python title="mypy_only.py" linenums="1"
"""Mistakes only mypy sees: python mypy_only.py passes, mypy --strict mypy_only.py does not.

    mypy --strict mypy_only.py
"""
from typing import Annotated, Literal, Protocol

from pydantic import Field
from typing_extensions import TypedDict

Priority = Literal["low", "normal", "high"]


class Point(TypedDict):
    x: int
    y: int


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class EmailNotifier:
    def send(self, text: str, to: str) -> None:      # an extra required parameter: no longer a Notifier
        print(f"{to}: {text}")


def notify(notifier: Notifier) -> None:
    notifier.send("готово")


def set_priority(priority: Priority) -> None:
    print("priority:", priority)


def first_letter(name: str | None) -> str:
    return name[0]                                   # name may be None


def label(priority: Priority) -> str:
    if priority == "low":
        return "колись"
    elif priority == "normal":
        return "звичайна"
    # "high" is forgotten: the function returns None


Title = Annotated[str, Field(min_length=1)]
bad_title: Title = 42                                # for mypy Annotated[str, ...] is just str; Field checks nothing here


def shout(title: Title) -> str:
    return title.upper()


point: Point = {"x": 1, "yy": 2}                     # a typo in the key
set_priority("urgent")                               # not in the Literal
print("рантайм пройшов до кінця:", point, label("high"))
notify(EmailNotifier())                              # fails only here, at runtime: TypeError
```

??? question "Think: there are six mistakes in the file. How many of them will Python notice when it simply runs the file?"
    Only one, and only at the very end:

    ```text
    $ python mypy_only.py
    priority: urgent
    рантайм пройшов до кінця: {'x': 1, 'yy': 2} None
    Traceback (most recent call last):
      ...
    TypeError: EmailNotifier.send() missing 1 required positional argument: 'to'
    ```

    (The line `рантайм пройшов до кінця` means "the run reached the end".)

    `"urgent"` was printed, the dictionary with the typo was created, `label("high")` returned `None` instead of a string. Python failed only when it reached the call of `send` without a needed argument.

??? question "Think: and what will `mypy --strict` say, before the code even runs?"
    It will find everything:

    ```text
    $ mypy --strict mypy_only.py
    mypy_only.py:36: error: Value of type "str | None" is not indexable  [index]
    mypy_only.py:39: error: Missing return statement  [return]
    mypy_only.py:48: error: Incompatible types in assignment (expression has type "int", variable has type "str")  [assignment]
    mypy_only.py:55: error: Missing key "y" for TypedDict "Point"  [typeddict-item]
    mypy_only.py:55: error: Extra key "yy" for TypedDict "Point"  [typeddict-unknown-key]
    mypy_only.py:56: error: Argument 1 to "set_priority" has incompatible type "Literal['urgent']"; expected "Literal['low', 'normal', 'high']"  [arg-type]
    mypy_only.py:58: error: Argument 1 to "notify" has incompatible type "EmailNotifier"; expected "Notifier"  [arg-type]
    mypy_only.py:58: note: Following member(s) of "EmailNotifier" have conflicts:
    mypy_only.py:58: note:     Expected:
    mypy_only.py:58: note:         def send(self, text: str) -> None
    mypy_only.py:58: note:     Got:
    mypy_only.py:58: note:         def send(self, text: str, to: str) -> None
    Found 7 errors in 1 file (checked 1 source file)
    ```

    `--strict` is the strictest mode of `mypy`: every function must have annotations, and no implicit `Any` is allowed. Line 55 gave two errors (no `y`, an extra `yy`), so there are seven in total.

Let us put both runs into one table. On the left is the line number, in the middle what `mypy` saw, on the right what Python did:

| Line | What mypy caught | What Python did |
|---|---|---|
| 36 | `name[0]` where <code>name: str &#124; None</code> | nothing: the function was not called with `None`, not yet |
| 39 | `label()` for a `Literal` without the `"high"` branch | returned `None` instead of a string |
| 48 | `bad_title: Annotated[str, Field(min_length=1)] = 42` | nothing: outside a model `Field` checks nothing |
| 55 | the typo `"yy"` in a `TypedDict` key | created a dictionary with the typo |
| 56 | `"urgent"` outside the `Literal` | printed `priority: urgent` |
| 58 | `EmailNotifier` does not match `Protocol Notifier` | `TypeError`, only at the moment of the call |

??? question "Think: why does `mypy` write "Missing return statement" for the forgotten `"high"` branch on line 39, and not something like "you forgot `high`"?"
    `mypy` reasons like this: if `priority` is `"high"`, then none of the conditions is true, and the function reaches its end. And there is no `return` at the end, although the function promises a `str`.

mypy reports the exhaustiveness check for a `Literal` (line 39) as "Missing return statement": it sees that for `"high"` the function reaches the end without a `return`. A more precise way is `assert_never(priority)` in the last branch.

`assert_never` is a function from the `typing` module. You put it where the code **must not** get to. If some `Literal` value is not handled, `mypy` will show an error on exactly that line and name the missing value.

## Step 6. `Protocol`: an interface for code, not for data { #protocol }

A `Protocol` describes which methods an object must have, without inheritance: `PrintNotifier` does not inherit from `Notifier`, but it fits, because it has `send(text)`. This is a check for mypy. Pydantic and FastAPI cannot work with it as a data schema. You will see why in a minute.

Such a check "by shape" is called **structural typing**: what matters is not the family tree of a class but which methods it has. Hence the temptation: what if we describe the request data with a `Protocol` too?

??? question "Think: what happens if you make a `Protocol` a field of a Pydantic model or the type of a FastAPI request body?"
    The application will not even start:

    ```text
    --- Protocol як поле моделі
       PydanticSchemaGenerationError: Unable to generate pydantic-core schema for <class '__main__.Notifier'>. Set `arbitrary_types_allowed=True` in the model_config to ignore this error or implement `__get_pydantic_core_schema__` on your type to fully support it.
    --- Protocol як тіло запиту
       FastAPIError: Invalid args for response field! Hint: check that <class '__main__.Notifier'> is a valid Pydantic field type. ...
    ```

    (The labels mean "Protocol as a model field" and "Protocol as a request body".)

    The full text of the second error is longer. Here it is without cuts, from the same run:

    ```text
       FastAPIError: Invalid args for response field! Hint: check that <class '__main__.Notifier'> is a valid Pydantic field type. If you are using a return type annotation that is not a valid Pydantic field (e.g. Union[Response, dict, None]) you can disable generating the response model from the type annotation with the path operation decorator parameter response_model=None. Read more: https://fastapi.tiangolo.com/tutorial/response-model/
    ```

Both errors happen at declaration time, before the first request. A "raw dictionary in the business logic" will not get through here: the application simply will not start.

But as the type of a **dependency** a `Protocol` does work: `notifier: Annotated[Notifier, Depends(get_notifier)]` in `create_note` above. FastAPI does not check what a dependency returns. The annotation there is for mypy and for whoever reads the code. This is how `LLMClient` is built in the notes server: a language model that can be replaced ([a real language model](../notes_tutorial/19_llm.md)).

Here is how it looks in `runtime_app.py`:

```python title="runtime_app.py (fragment)"
class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class PrintNotifier:                              # does not inherit from Notifier; fits by its shape
    def send(self, text: str) -> None:
        print("   notifier:", text)


def get_notifier() -> Notifier:
    return PrintNotifier()
```

The rule is simple: **data** is described by `BaseModel` (or `TypedDict`), and **services and dependencies** by `Protocol`.

## Step 7. `Annotated`: the type first, the metadata after { #annotated }

`Annotated` has a strict structure: first the type, then any number of metadata items. What happens if you mix up the order?

??? question "Think: somebody wrote `Annotated[Depends(get_db), str]`, metadata first. And somebody wrote `Annotated[int]`, with no metadata. What happens?"
    Both variants fail:

    ```text
    --- Annotated з метаданими на першому місці
       AttributeError: 'Depends' object has no attribute '__qualname__'
       Annotated[int]: Annotated[...] should be used with at least two arguments (a type and an annotation).
    ```

    (The first label means "Annotated with metadata in the first place".)

`Annotated[Depends(get_db), str]` fails at route declaration with a confusing `AttributeError`. The order is always `Annotated[type, metadata...]`. Without metadata `Annotated` makes no sense, and Python does not let you create it.

`Annotated` has been the way FastAPI recommends since version 0.95. The old notation `limit: int = Query(10, ge=1)` works and gives no warnings, but `Annotated` is better: the default value stays an ordinary Python value, and the function can be called outside FastAPI. The same with Pydantic: `constr(min_length=3)` works in Pydantic 2.13 without warnings, but the documentation advises `Annotated[str, StringConstraints(...)]` or `Annotated[str, Field(...)]`, because mypy does not understand `constr(...)` as a type.

This was also checked on Pydantic 2.14: `constr` still works without a single warning.

```text
--- constr у Pydantic 2
   попереджень: []
   працює: string_too_short
```

(The output means: "constr in Pydantic 2", "warnings: []", "works: string_too_short".)

So why not `constr`, then? `constr(min_length=3)` is a **function call** in the place of a type. `mypy` cannot work out which type it returns, and stops checking the field. `Annotated[str, ...]` is an honest `str` for `mypy`.

## The answer to the story { #solution }

Back to Dmytro and Taras.

??? question "Think: why did the server demand `due`, although it says `| None`? And why was `mypy` silent?"
    Because `| None` answers a different question. It says "the value may be `null`". And "the field may be left out" is said only by the default value `= None`. You saw this in the run: `due` without `= None` gave `missing`, and in the schema it ended up in `required`.

    `mypy` was silent because for it everything is correct: the type is described honestly. The mistake is not in the types but in **how Pydantic reads** this type. Only the second reader sees that.

    The fix is one word:

    ```python
    due: str | None = None      # may be left out, may be sent as null
    ```

??? question "Think: and why did `double("ab")` pass without an error, although annotations are checked in the server?"
    Because `double` is an ordinary function, not a route and not a model. The conductor stands only at the door. Inside, Python does not check annotations. Here `mypy` helps (before running) or Pydantic's `@validate_call`, if you need the check exactly at runtime.

### In the notes server { #notes-annotations }

The same annotations are used in the finished notes server, which is built [chapter by chapter](../notes_tutorial/index.md):

| Annotation | Where | For whom |
|---|---|---|
| <code>X &#124; None</code> | `NoteUpdate` (`title`, `done`, `content`) and the filter <code>done: bool &#124; None = None</code> in the list ([CRUD](../notes_tutorial/04_crud.md)) | FastAPI: the field may be left out; mypy makes you check for `None` |
| response type `-> Note`, `-> list[Note]` | all note routes ([creating a note](../notes_tutorial/03_writing.md)) | FastAPI (`response_model`), mypy |
| `Annotated[..., Depends(...)]` | `SessionDep`, `StorageDep`, `NoteDep`, `CurrentUser` ([dependencies](../notes_tutorial/06_dependencies.md)) | FastAPI |
| `Protocol LLMClient` | `llm.py`: the real model and a fake one for tests, without a common base class ([language model](../notes_tutorial/19_llm.md)) | only mypy; FastAPI sees it in `Depends` and does not check it |

### Later, in the news { #news-hub }

News Hub is the more complex project of this book: it collects news from other people's sites. The annotations there are the same, there are just more doors. Here is where each of them works and for which reader it stands there:

| Annotation | Where | For whom |
|---|---|---|
| `TypedDict RawNews` | `parser.py`: a news item as the HTML gives it, only strings ([step 2](../tutorials/02_typing_pydantic/index.md)) | mypy in the parser; Pydantic in `snapshot.py` through `TypeAdapter(list[RawNews])` |
| `Literal` | `ScrapeRequest.source`/`mode`, `NewsItem.lang`, `JobStatus.status`, topics and sentiment of the LLM analysis | FastAPI (`422` and `enum` in `/docs`), mypy |
| <code>X &#124; None</code> | <code>published_time: time &#124; None</code>: 31 of 168 news items have no time | mypy makes you check for `None` |
| `Annotated[..., Depends(...)]` | `SessionDep`, `RedisDep`, `LLMDep` in `api.py` | FastAPI |
| `Protocol LLMClient` | `llm.py`: `GeminiClient`, `AnthropicClient`, `FakeLLM` for tests, without a common base class | only mypy; FastAPI sees it in `Depends` and does not check it |

Step 2 shows the difference on the parser: [`before_dict.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/before_dict.py) with `list[dict]` and [`after_typed.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/after_typed.py) with `RawNews` and `NewsItem`.

??? question "Think: in `after_typed.py` the function `headline` reads `item["titel"]` (a typo), and `hour` reads `item.published_time.hour`. What of this will `mypy --strict` find?"
    Both mistakes, and one more:

    ```text
    $ mypy --strict examples/after_typed.py
    examples/after_typed.py:7: error: Returning Any from function declared to return "str"  [no-any-return]
    examples/after_typed.py:7: error: TypedDict "RawNews" has no key "titel"  [typeddict-item]
    examples/after_typed.py:7: note: Did you mean "title"?
    examples/after_typed.py:11: error: Item "None" of "time | None" has no attribute "hour"  [union-attr]
    Found 3 errors in 1 file (checked 1 source file)
    ```

    The third error is a consequence of the first. There is no key `"titel"`, so `mypy` does not know the type of the value and treats it as `Any`. And the function promises a `str`, which `--strict` notices.

With a `dict`, mypy lets the same typo `"titel"` through.

## Traps { #mistakes }

Each trap here is an annotation read by the wrong reader. Try to predict the consequence.

### Case 1: "a list of anything" { #bare-list }

A model says `items: list`, without what is inside.

??? question "Think: what will Pydantic accept into such a field? And what will the client see in `/docs`?"
    Anything:

    ```text
    --- bare list
       [1, 'a', None] {'items': {}, 'title': 'Items', 'type': 'array'}
    ```

    A number, a string and `None` in one list. In the schema `items: {}` means "any items". The client does not know what to send.

    **Rule:** always state the type of the items: `list[str]`.

### Case 2: `TypedDict` from `typing` on an old Python { #runtime-gotchas }

In two runtime traps the code looks right, but breaks only on a certain version or in a certain place. The first is `TypedDict` from the `typing` module instead of `typing_extensions`.

**`TypedDict` from `typing` on Python < 3.12:**

??? question "Think: the same class `Point(TypedDict)` with `from typing import TypedDict`. What will Pydantic say on Python 3.10 and on 3.12?"
    ```text
    (3, 10) PydanticUserError Please use `typing_extensions.TypedDict` instead of `typing.TypedDict` on Python < 3.12.
    (3, 12) {'x': 1}
    ```

    On 3.10 it is an error, on 3.12 it works (and the string `"1"` became the number `1`). The full text of the error on 3.10 also has a link:

    ```text
    For further information visit https://errors.pydantic.dev/2.14/u/typed-dict-version
    ```

That is why `runtime_app.py` and News Hub import `TypedDict` from `typing_extensions`: this way the code works on any version.

`typing_extensions` is a package that brings new features of `typing` to older versions of Python. Pydantic installs it by itself.

### Case 3: a model that became a query parameter { #future-annotations }

**`from __future__ import annotations` and a class inside a function.** With this import annotations are stored as strings, and FastAPI looks for `NoteCreate` by name in the global scope of the module. It does not find a class declared inside a function. There is no error, the parameter just becomes a different one:

```python title="future_gotcha.py (fragment)"
from __future__ import annotations
...
def make_app() -> FastAPI:
    class NoteCreate(BaseModel):
        title: str
    app = FastAPI()
    @app.post("/notes")
    def create_note(note: NoteCreate) -> NoteCreate:
        return note
    return app
```

??? question "Think: a client sends a correct body `{"title": "Купити молоко"}`. What will the server answer?"
    ```text
    $ python future_gotcha.py
    422 {"detail":[{"type":"missing","loc":["query","note"],"msg":"Field required","input":null}]}
    ```

The request body is correct, but FastAPI expects `note` in the **query**. Declare route models at module level: then the string annotations are found.

Why is that? FastAPI decides where to take a parameter from by its type. A model comes from the body, a simple type from the query string. Here FastAPI sees the string `"NoteCreate"`, does not find such a name in the module, and does not recognize a model. And it treats an unrecognized type as a simple one.

### Case 4: sorting that accepts anything { #sort-literal }

The sort parameter of a list is described as `sort: str`, and the code puts it into the database query.

??? question "Think: what is the danger here, and which annotation closes the hole before your code is even reached?"
    `str` lets any value through, and it reaches the code that builds the database query. `Literal["title", "-title"]` allows only two values: FastAPI rejects the rest with `422`, and in `/docs` the client sees an `enum`.

    **Rule:** everything that becomes part of a database query (sort field, direction, table name) is a `Literal`. More in [Collections](../01_http_and_rest/collections.md).

### All the traps together { #mistakes-summary }

Here are these cases, and also the mistakes from the steps above, in one table:

| Mistake | Consequence | The right way |
|---|---|---|
| <code>x: str &#124; None</code> and expecting the field to be optional | `422 Field required` | <code>x: str &#124; None = None</code> |
| `items: list` without a parameter | any items; in the schema `items: {}` | `list[str]` |
| `-> list[dict]` or `-> dict` in a route | the client gets all fields, including internal ones | `-> list[Note]` |
| `Protocol` as a model field or a body | the application does not start | `BaseModel` for data; `Protocol` for dependencies and services |
| `Annotated[Depends(...), T]` | `AttributeError` at declaration | `Annotated[T, Depends(...)]` |
| `Annotated[str, Field(...)]` in an ordinary function | nothing is checked | `@validate_call` or a model |
| `typing.TypedDict` on Python 3.10–3.11 | `PydanticUserError` | `typing_extensions.TypedDict` |
| a model inside a function with `from __future__ import annotations` | the body becomes a query parameter, `422` | models at module level |
| `str` for a sort parameter | any value reaches the code that builds the database query | `Literal["title", "-title"]` ([Collections](../01_http_and_rest/collections.md)) |

## Debugging { #debugging }

When an annotation "did not work", first find out **which reader** was supposed to read it:

- **`/docs` or `/openapi.json`** is the fastest way to see how FastAPI understood a parameter: `in: query` instead of a body is visible at once.
- **`422` with `loc: ["query", ...]` for something that should have been the body** means the type was not recognized as a model: see `from __future__ import annotations` above.
- **`reveal_type(x)`** in the code, and `mypy` shows which type mypy sees; `typing.get_type_hints(func, include_extras=True)` shows what the runtime sees, together with the `Annotated` metadata.
- **`mypy --strict`** in CI catches what tests may miss: `None`, typos in keys, a mismatch with a `Protocol`.

## Security { #security }

Annotations are also part of the protection, if you know who checks them:

- **The response type of a route is a field filter.** `-> Note` guarantees that a password or an internal field will not go to the client, even if the function returned it. `dict` gives no such guarantee.
- **`Literal` for everything that becomes part of a database query**: sort field, direction, table name. FastAPI checks the list of allowed values before your code.
- **mypy does not protect against data from outside.** The annotation `note: Point` in an ordinary function checks nothing at runtime. Data from the network, a file or an LLM goes through a Pydantic model or a `TypeAdapter`: this is how News Hub checks the saved news snapshot.

## Summary { #summary }

1. **An annotation has two readers.** `mypy` checks the code before it runs. FastAPI and Pydantic check the data while it runs, but only in routes and models.
2. **In an ordinary function nobody checks annotations** at runtime. `double("ab")` returns `'abab'`.
3. **`| None` is about `null`, `= None` is about being required.** A field without a default value is required.
4. **The response type of a route is a filter.** `-> Model` throws away extra fields, `-> dict` does not.
5. **`Protocol` is for services, `BaseModel` is for data.** In `Annotated` the type always comes first.

## Check yourself { #questions }

1. How does `x: str | None` differ from `x: str | None = None` for FastAPI?
2. What does FastAPI do with the response type `-> Note`, apart from the hint for mypy?
3. Why can a `Protocol` not be used as the type of a request body, but can be used as the type of a dependency?
4. What does mypy see in `Annotated[str, Field(min_length=1)]`?
5. How does mypy show that a branch was forgotten for one of the `Literal` values?
6. Why is it better to import `TypedDict` from `typing_extensions`?
7. Why, with `from __future__ import annotations`, does a model declared in a function become a query parameter?

??? success "Answers"

    1. The first is a required field that can be sent as `null`; the second is optional.
    2. It uses it as `response_model`: it checks the response and throws away fields that the model does not have.
    3. A body needs a data schema, while a `Protocol` describes methods; FastAPI fails at declaration. FastAPI does not check the result of a dependency, so the annotation there is only for mypy.
    4. Just `str`; it ignores the metadata.
    5. "Missing return statement": for the missing value the function reaches the end without a `return`. More precise is `assert_never` in the last branch.
    6. Pydantic accepts `typing.TypedDict` only on Python 3.12+; `typing_extensions` works on any version.
    7. The annotation becomes the string `"NoteCreate"`, FastAPI does not find such a name in the module and does not recognize a model, so it treats the parameter as a query one.

## Reference { #reference }

Copies of the tables of this chapter for quick lookup.

### Who reads what { #reference-readers }

| Annotation | FastAPI / Pydantic at runtime | mypy |
|---|---|---|
| <code>X &#124; None</code> | allows `null`; **whether it is required is set by `= None`, not by <code>&#124; None</code>** | requires a `None` check before use |
| `list[str]` | checks every item; schema `array` with `items` | checks that strings are what you put into the list |
| `Literal["a", "b"]` | accepts only these values (`literal_error`); schema `enum` | forbids other values; catches a missing branch |
| `Annotated[T, ...]` | reads the metadata: `Query`, `Depends`, `Field`, `AfterValidator` | sees only `T`, ignores the metadata |
| `TypedDict` | checks a dictionary with fixed keys, like a model | checks the keys and value types |
| `Protocol` | **does not check**; as the type of a dependency in `Depends` it works, because FastAPI does not check a dependency | checks that the object has the needed methods |
| response type `-> Model` | filters and checks the response (`response_model`) | checks that the function returns `Model` |

### Typical mistakes { #mistakes-table }

| Mistake | Consequence | The right way |
|---|---|---|
| <code>x: str &#124; None</code> and expecting the field to be optional | `422 Field required` | <code>x: str &#124; None = None</code> |
| `items: list` without a parameter | any items; in the schema `items: {}` | `list[str]` |
| `-> list[dict]` or `-> dict` in a route | the client gets all fields, including internal ones | `-> list[Note]` |
| `Protocol` as a model field or a body | the application does not start | `BaseModel` for data; `Protocol` for dependencies and services |
| `Annotated[Depends(...), T]` | `AttributeError` at declaration | `Annotated[T, Depends(...)]` |
| `Annotated[str, Field(...)]` in an ordinary function | nothing is checked | `@validate_call` or a model |
| `typing.TypedDict` on Python 3.10–3.11 | `PydanticUserError` | `typing_extensions.TypedDict` |
| a model inside a function with `from __future__ import annotations` | the body becomes a query parameter, `422` | models at module level |
| `str` for a sort parameter | any value reaches the code that builds the database query | `Literal["title", "-title"]` ([Collections](../01_http_and_rest/collections.md)) |

### In the news: News Hub { #news-hub-table }

| Annotation | Where | For whom |
|---|---|---|
| `TypedDict RawNews` | `parser.py`: a news item as the HTML gives it, only strings ([step 2](../tutorials/02_typing_pydantic/index.md)) | mypy in the parser; Pydantic in `snapshot.py` through `TypeAdapter(list[RawNews])` |
| `Literal` | `ScrapeRequest.source`/`mode`, `NewsItem.lang`, `JobStatus.status`, topics and sentiment of the LLM analysis | FastAPI (`422` and `enum` in `/docs`), mypy |
| <code>X &#124; None</code> | <code>published_time: time &#124; None</code>: 31 of 168 news items have no time | mypy makes you check for `None` |
| `Annotated[..., Depends(...)]` | `SessionDep`, `RedisDep`, `LLMDep` in `api.py` | FastAPI |
| `Protocol LLMClient` | `llm.py`: `GeminiClient`, `AnthropicClient`, `FakeLLM` for tests, without a common base class | only mypy; FastAPI sees it in `Depends` and does not check it |

The outputs of `runtime_demo.py`, `mypy_only.py`, `future_gotcha.py` and `mypy --strict` were checked on 2026-12-24 with FastAPI 0.168.4, Pydantic 2.14.4 and mypy 2.5 (Python 3.12). The `TypedDict` case on Python 3.10 and the mypy output for `after_typed.py` come from a run of 2026-12-10.

## What is next { #next }

Now you know that Pydantic checks data only in models and routes. The natural next question is **how a model itself works**: how it accepts a dictionary, JSON or a database row, how it gives the data back and what changed after Pydantic 1. That is [Pydantic BaseModel: Field, model_validate and model_dump](pydantic_models.md).

**Sources:** [Python — typing](https://docs.python.org/3/library/typing.html); PEP [604](https://peps.python.org/pep-0604/) (`X | Y`), [585](https://peps.python.org/pep-0585/) (`list[str]`), [586](https://peps.python.org/pep-0586/) (`Literal`), [589](https://peps.python.org/pep-0589/) (`TypedDict`), [593](https://peps.python.org/pep-0593/) (`Annotated`), [544](https://peps.python.org/pep-0544/) (`Protocol`), [563](https://peps.python.org/pep-0563/) (`from __future__ import annotations`); FastAPI — [Python Types Intro](https://fastapi.tiangolo.com/python-types/), [Response Model — Return Type](https://fastapi.tiangolo.com/tutorial/response-model/), [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/); Pydantic — [Types](https://docs.pydantic.dev/latest/concepts/types/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Standard Library Types — TypedDict](https://docs.pydantic.dev/latest/api/standard_library_types/); [mypy — Protocols and structural subtyping](https://mypy.readthedocs.io/en/stable/protocols.html), [Literal types — exhaustiveness checking](https://mypy.readthedocs.io/en/stable/literal_types.html#exhaustiveness-checking).
