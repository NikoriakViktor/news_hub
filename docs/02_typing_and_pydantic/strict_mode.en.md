---
title: "Pydantic Strict Mode: Stop Automatic Type Conversion"
description: "Pydantic turns the string 5 into the number 5 by itself. When that is a mistake, how to turn on strict mode, and why a strict model can break FastAPI requests."
---

# Pydantic Strict Mode: Stop Automatic Type Conversion

**In short.** By default Pydantic works in lax mode: the string `"5"` becomes the number `5` if nothing is lost. Strict mode accepts only the exact type. Turn it on selectively, for example `StrictBool` for a flag: strict on a whole model in FastAPI rejects valid dates and `UUID` values.

> **What you will take away from this chapter.** You will know which values Pydantic converts by itself and which it rejects, and why there is one rule here: "convert only without losing information". You will see four ways to turn on strict mode and learn which of them is the strongest. And also why strict on a whole model breaks correct requests in FastAPI, and where it is really needed.

## Story: a VIP whom nobody appointed { #problem }

Some friends of Dmytro run a small hotel, and he is writing a booking API for them. The booking model is simple: the number of guests, the check-in date and a `vip` flag. Requests come from two places: from the mobile app that Taras made (JSON), and from a form on a partner's site. The form sends everything as strings, because an HTML form has no other types.

One day the owners notice that an ordinary guest has the VIP mark. Dmytro finds the request. The partner's form sent `"vip": "on"`, which is how a browser marks a ticked checkbox. Pydantic saw a field of type `bool` and the string `"on"` and **converted** it to `True`. Nobody consciously made the guest a VIP.

Dmytro decides: "No more conversions." He turns on strict mode for the whole model: `ConfigDict(strict=True)`. Now `"on"` really is rejected. But the next morning the mobile app stops booking altogether. Every request gets a `422`, even a completely correct one: `{"guests": 2, "start": "2026-12-01"}`.

Conversion does harm in one place, and switching it off does harm in another. To sort it out, you need to know what exactly Pydantic converts, how to switch that off precisely, and why FastAPI behaves differently from what the documentation promises. You will get the answer [at the end](#solution).

## The idea: two clerks at a bank { #idea }

Imagine a bank. You ask a clerk to fill in a transfer form. The form has a box "amount, whole hryvnias".

The first clerk is lenient. You say "five", or write " 5 " with spaces or "5.0" on a slip of paper, and the clerk still puts `5` in the box. The meaning is clear and nothing is lost.

The second clerk is strict. This one accepts only a form where there is already a number in the box. A slip with the text "5" comes back: "Fill it in properly."

Pydantic can work both ways. The lenient mode is called **lax**, and it is on by default. The strict one is called **strict**. Converting a value from one type to another is called **coercion** here.

??? question "Think: even the lenient clerk has to say "no" to something. Which of these requests should be turned down: "5.50 UAH" into the box for whole hryvnias, «так» (Ukrainian for "yes") into a "yes or no" box?"
    Both.

    - **"5.50"** in a box for whole hryvnias means losing 50 kopiykas. Rounding quietly means changing the amount. So even lax refuses.
    - **"так"**: Pydantic does not know Ukrainian words. For it this is an unintelligible string, not a "yes". It does not guess, it refuses.

    The main rule of lax: **convert only if the meaning is unambiguous and nothing is lost**. Next you will see this rule in a run.

## A mental model { #mental-model }

Here is how the two modes treat typical values:

| | lax (default) | strict |
|---|---|---|
| idea | accept a value if it can be converted **unambiguously** | accept only a value of the required type |
| `"5"` → `int` | `5` | error `int_type` |
| `5.5` → `int` | error `int_from_float`: Pydantic 2 does not throw away the fraction | error |
| `123` → `str` | error `string_type`: Pydantic 2 does not convert a number to a string | error |
| exception | — | in **JSON** strings are allowed for `date`, `datetime`, `UUID`, `Decimal` (JSON has no such types). But FastAPI does not use this exception, see [below](#fastapi) |

Let us read the table slowly:

- **Idea.** Lax is the lenient clerk. Strict is the strict one: it accepts only a value that already has the required type.
- **`"5"` → `int`.** Lax turns a string of digits into the number `5`. Strict refuses with the error code `int_type` ("an `int` was expected").
- **`5.5` → `int`.** Here both modes refuse. Lax does not quietly throw away the fraction, because that loses information. The error code is `int_from_float`.
- **`123` → `str`.** Both refuse too. Pydantic 2 does not convert a number to a string. (Pydantic 1 did, so in old examples you may see something else.)
- **The exception for JSON.** The JSON format has only strings, numbers, `true`/`false`, `null`, lists and objects. A date, a UUID or a `Decimal` can only be written in JSON as a string. So strict, when parsing JSON, allows a string for these types. But, as we will see, FastAPI does not use this exception.

Each error code (`int_type`, `int_from_float`…) is the value of the `type` key in a validation error. How to read the errors as a whole is in the chapter [`ValidationError`](validation_error.md#structure).

## What lax converts { #lax }

Let us check it in a run. The script [`examples/pydantic_v2/strict_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/strict_demo.py) takes a "type ← value" pair and checks it twice: in lax and in strict. To check a single type (without a model) it uses `TypeAdapter`, a wrapper that can validate any type, not only a model.

Before you look at the output, try to predict a few lines.

??? question "Think: what will lax do with `' 5 '` (with spaces) for `int`? With `True` for `int`? With `2` for `bool`? With `b'cheese'` (bytes) for `str`?"
    - `' 5 '` → `5`. Spaces around a number mean nothing, so lax removes them.
    - `True` → `1`. In Python `bool` is a kind of `int`, and `True` equals `1`. Nothing is lost.
    - `2` for `bool` → error `bool_parsing`. "Yes" is `1`, "no" is `0`. And `2` is ambiguous.
    - `b'cheese'` → `'cheese'`. Bytes that can be read as text are turned into a string by lax.

    In strict mode all four are refused: none of the values has the required type.

Here is the whole output. The left column is the type and the value, the middle one is the result of lax, the right one is the result of strict. The `✗` sign means an error, and next to it is its code.

```text
--- 1. lax: що Pydantic перетворює сам (validate_python)
   int       ← '5'                                        lax: 5                                  strict: ✗ int_type
   int       ← ' 5 '                                      lax: 5                                  strict: ✗ int_type
   int       ← 5.0                                        lax: 5                                  strict: ✗ int_type
   int       ← 5.5                                        lax: ✗ int_from_float                   strict: ✗ int_type
   int       ← True                                       lax: 1                                  strict: ✗ int_type
   int       ← '5.0'                                      lax: 5                                  strict: ✗ int_type
   float     ← '1.5'                                      lax: 1.5                                strict: ✗ float_type
   float     ← 3                                          lax: 3.0                                strict: 3.0
   str       ← 123                                        lax: ✗ string_type                      strict: ✗ string_type
   str       ← b'cheese'                                  lax: 'cheese'                           strict: ✗ string_type
   bool      ← 'true'                                     lax: True                               strict: ✗ bool_type
   bool      ← 'yes'                                      lax: True                               strict: ✗ bool_type
   bool      ← 'on'                                       lax: True                               strict: ✗ bool_type
   bool      ← '1'                                        lax: True                               strict: ✗ bool_type
   bool      ← 1                                          lax: True                               strict: ✗ bool_type
   bool      ← 2                                          lax: ✗ bool_parsing                     strict: ✗ bool_type
   bool      ← 'так'                                      lax: ✗ bool_parsing                     strict: ✗ bool_type
   date      ← '2026-12-01'                               lax: datetime.date(2026, 12, 1)         strict: ✗ date_type
   datetime  ← 1700000000                                 lax: datetime.datetime(2023, 11, 14, 22, 13, 20, tzinfo=TzInfo(0)) strict: ✗ datetime_type
   UUID      ← '6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f'     lax: UUID('6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f') strict: ✗ is_instance_of
   Decimal   ← 0.1                                        lax: Decimal('0.1')                     strict: ✗ is_instance_of
   list      ← ('1', 2)                                   lax: [1, 2]                             strict: ✗ list_type
```

The `validate_python` in the heading (which says "lax: what Pydantic converts by itself") means that the values arrived as Python objects (a string, a number, a tuple), not as JSON text. This matters, and we will come back to it in the [FastAPI](#fastapi) section.

The rule of lax is to **convert only without losing information**:

- a string with a number, even with spaces or `"5.0"`, becomes an `int`; `5.0` does too, but `5.5` does not;
- `bool` accepts `true/false`, `yes/no`, `on/off`, `1/0` (strings and numbers), but not `2` and not `"так"`;
- an ISO 8601 string is a `date`/`datetime`; a number is Unix time in UTC;
- `int` → `float` is allowed even in strict: a whole number is a correct `float`;
- a tuple is a list, and the items are converted one by one.

Two terms from this list:

- **ISO 8601** is the international date format: year-month-day, `2026-12-01`. This is what Pydantic expects in a date string.
- **Unix time** is the number of seconds since 1 January 1970 in UTC. The number `1700000000` is 14 November 2023, 22:13:20 UTC. That is why the output has `tzinfo=TzInfo(0)`: a time zone with a zero offset.

??? question "Think: why does `float ← 3` pass even in strict, although `3` is an `int` and not a `float`?"
    Because any whole number can be written as a fraction without loss: `3` and `3.0` are the same value. Strict mode forbids *doubtful* conversions, and this one is not doubtful. The reverse, `5.0` into an `int`, strict no longer accepts: the type is different, even though the value is whole.

The full table is the [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/) in the Pydantic documentation.

## How to turn on strict { #enable }

Strict can be turned on at four levels: for one field, through the type of a field, for the whole model, or for one validation call. Here are all four in one fragment:

```python title="strict_demo.py (fragment)"
class Account(BaseModel):
    number: int = Field(strict=True)              # 1. field
    pin: Annotated[int, Strict()]                 # 2. Annotated + Strict() (or StrictInt)
    balance: float                                # lax


class StrictAccount(BaseModel):
    model_config = ConfigDict(strict=True)        # 3. the whole model
    number: int
    balance: float = Field(strict=False)          # exception for one field

StrictAccount.model_validate(data, strict=False)  # 4. a call parameter
```

Line by line:

1. **`Field(strict=True)`**: exactly this field is strict. The rest of the model stays lax.
2. **`Annotated[int, Strict()]`**: strictness becomes part of the type. `Annotated` lets you "attach" extra rules to a type. You can give such a type a name and use it in many models.
3. **`ConfigDict(strict=True)`**: the whole model is strict. A single field can be returned to lax with `Field(strict=False)`.
4. **`model_validate(data, strict=...)`**: the mode for one particular validation call.

In the script all the attempts get the same data: `{"number": "42", "pin": "1234", "balance": "10.5"}`. All three values are strings.

??? question "Think: `number` has `Field(strict=True)`. Someone calls `Account.model_validate(data, strict=False)`. Who wins, the author of the field or the one who called the validation?"
    The call wins. The output:

    ```text
    --- 3. чотири способи увімкнути strict і що сильніше
       Account (Field strict + Strict())                    ✗ [('number', 'int_type'), ('pin', 'int_type')]
       StrictAccount (ConfigDict strict, balance lax)       ✗ [('number', 'int_type')]
       StrictAccount, number=42                             StrictAccount(number=42, balance=10.5)
       StrictAccount.model_validate(..., strict=False)      StrictAccount(number=42, balance=10.5)
       Account.model_validate(..., strict=False)            Account(number=42, pin=1234, balance=10.5)
       Account.model_validate(number=42, pin=1234, strict=True) ✗ [('balance', 'float_type')]
    ```

    (The heading says "four ways to turn on strict, and which is stronger".)

    In the fifth line `number` accepted the string `"42"`, although the author of the model wrote `Field(strict=True)`. The call parameter is stronger than everything.

Let us go through each line of the output:

- **Line 1.** `Account` rejected `number` and `pin`: both are strict. `balance` passed: it is lax and accepted `"10.5"`.
- **Line 2.** `StrictAccount` rejected only `number`. `balance` has the exception `Field(strict=False)`.
- **Line 3.** When `number` is a real number `42`, the model is created.
- **Lines 4–5.** `strict=False` in the call turns off the strictness of both the model and the fields.
- **Line 6.** `strict=True` in the call, on the contrary, makes all the fields strict. Now even `balance` rejects the string `"10.5"`.

The conclusions:

- `Field(strict=False)` on a field overrides the model's `strict=True`: `balance` accepted `"10.5"`.
- **The call parameter `strict=` overrides everything**, even `Field(strict=True)`: with `strict=False` the field `number` accepted `"42"`. So `strict=False` in a call turns off a protection that the author of the model considered mandatory.
- The ready-made types `StrictInt`, `StrictFloat`, `StrictStr`, `StrictBool`, `StrictBytes` are the same as `Annotated[int, Strict()]`.

## Strict in FastAPI { #fastapi }

Now let us return to Dmytro. Here is the booking model with strict mode on the whole model, and a route with a strict query parameter. A **query parameter** is a value from the query string of the address, after `?`: in `/rooms?floor=3` it is `floor`.

```python title="strict_demo.py (fragment)"
class Booking(BaseModel):
    model_config = ConfigDict(strict=True)
    guests: int
    start: date
    vip: StrictBool = False


@app.get("/rooms")
def rooms(floor: Annotated[int, Query(strict=True)] = 1) -> dict[str, int]: ...
```

First let us check Pydantic itself, without FastAPI. Pydantic has two ways to check data:

- **`validate_python`**: the data is already parsed: these are Python dictionaries, strings and numbers.
- **`validate_json`**: the data is still JSON text. Pydantic parses it itself and checks it right away.

??? question "Think: strict, type `date`, value the string `"2026-12-01"`. Will there be a difference between `validate_python` and `validate_json`?"
    There will. Here is the output:

    ```text
    --- 2. strict у Python і в JSON: рядок дати
       date     validate_python(strict) ✗ date_type            validate_json(strict) datetime.date(2026, 12, 1)
       UUID     validate_python(strict) ✗ is_instance_of       validate_json(strict) UUID('6f1c0a2e-8f4b-4e7e-9a77-2a1f3c4d5e6f')
       Decimal  validate_python(strict) ✗ is_instance_of       validate_json(strict) Decimal('0.10')
       int      validate_python(strict) ✗ int_type             validate_json(strict) ✗ int_type
    ```

    (The heading says "strict in Python and in JSON: a date string".)

    In Python a string is not a date, so strict refuses. In JSON a date cannot be written any other way than as a string, so strict accepts it. The same with `UUID` and `Decimal`. But there is no exception for `int`: JSON has real numbers, and `"5"` in quotes is a string.

Now the same thing through FastAPI. The script sends three bodies to `POST /bookings` and one request to `GET /rooms`.

??? question "Think: the body `{"guests": 2, "start": "2026-12-01"}` is correct JSON: a number and a date string. What will FastAPI answer with a `ConfigDict(strict=True)` model?"
    ```text
    --- 4. strict у FastAPI
       POST /bookings JSON-число і дата-рядок    → 422 [('start', 'date_type')]
       POST /bookings guests: "2"                → 422 [('guests', 'int_type'), ('start', 'date_type')]
       POST /bookings vip: 1                     → 422 [('start', 'date_type'), ('vip', 'bool_type')]
       GET /rooms?floor=3 (Query strict=True)   → 422 [('floor', 'int_type')]
    ```

    (`JSON-число і дата-рядок` means "a JSON number and a date string".)

    A `422`. A correct request was rejected because of the date. This is exactly what happened to Dmytro with the mobile app.

Why is that? Let us take it in turn.

**Strict on a whole model in FastAPI rejects a correct request**: `{"guests": 2, "start": "2026-12-01"}` → `422 date_type`. `model_validate_json` in strict mode would accept the date string. But FastAPI first parses the JSON into a dictionary and then checks it as Python objects (`validate_python` in `fastapi/_compat/v2.py`), so the exception for JSON does not apply. The same goes for `UUID` and `Decimal`.

In other words, the Pydantic documentation does not lie: `validate_json` has the exception. It is just that FastAPI never gets to it. When the model receives the data, it is no longer JSON text but a Python dictionary, where the date is an ordinary string.

**`Query(strict=True)` for a number rejects every request.** An address has no types, `?floor=3` is always the string `"3"`. The same goes for `Path`, `Header`, `Cookie` and forms.

??? question "Think: and `vip: 1` in the third request? Why are there two errors here and not one?"
    `start` is the same date problem. And `vip` has the type `StrictBool`: it accepts only a real `true` or `false`. The number `1` is not a `bool`, hence `bool_type`. This is precisely the protection Dmytro wanted: the flag does not get switched on "by accident" by a number or a string.

A practical rule for FastAPI: use strict **precisely on body fields** where a conversion is dangerous (`StrictBool` for flags, `StrictInt` for amounts and counts), not `ConfigDict(strict=True)` on the whole model and not on query/path.

## The answer to the story { #solution }

Let us return to Dmytro. He has two problems, and both are now clear.

??? question "Think: how can Dmytro close the hole with `"vip": "on"` without breaking the mobile app?"
    Remove `ConfigDict(strict=True)` from the whole model. Make **only** the flag strict: `vip: StrictBool = False`. The dates and the number of guests stay lax.

    Then JSON with a date string passes, while `"on"`, `"yes"` or `1` in `vip` do not. The partner's form has to send a real `true`, or the server has to convert `"on"` explicitly itself, on purpose, in one place.

Let us check the same idea on a small model. `Member` is lax, `SafeMember` has `StrictBool`:

```python
from pydantic import BaseModel, StrictBool, ValidationError

class Member(BaseModel):
    name: str
    is_admin: bool

class SafeMember(BaseModel):
    name: str
    is_admin: StrictBool

for value in ["yes", "on", 1]:
    print(Member.model_validate({"name": "Olena", "is_admin": value}))
try:
    SafeMember.model_validate({"name": "Olena", "is_admin": "yes"})
except ValidationError as error:
    print(error.errors()[0]["type"], "→", error.errors()[0]["msg"])
print(SafeMember.model_validate({"name": "Olena", "is_admin": True}))
```

```text
name='Olena' is_admin=True
name='Olena' is_admin=True
name='Olena' is_admin=True
bool_type → Input should be a valid boolean
name='Olena' is_admin=True
```

Three different "almost yes" values, and three administrators. `StrictBool` lets only a real `True` through.

## Later, in the news project { #news-hub }

The bigger project of the book, News Hub, has no strict, and lax works in its favor there:

- `published_time: time | None` accepts `"10:30"` from HTML and turns it into a `time` ([step 2](../tutorials/02_typing_pydantic/index.md));
- the query parameter `limit` in `GET /api/news` and in search is a string from the address, which lax turns into an `int`, and `Query(ge=..., le=...)` limits it;
- the LLM answer is checked with `model_validate_json` ([step 7](../tutorials/07_llm_api/index.md)): the model may return a number as a string, and lax fixes that. The bounds are set by `Literal` and `Field`, not by strict.

??? question "Think: why did News Hub not need `StrictBool`?"
    The request bodies of News Hub have no flags that rights depend on. Who is an administrator is decided not by a field in JSON but by a verified token ([step 8](../tutorials/08_security/index.md)). So lax conversion opens nothing dangerous here.

## Traps { #traps }

Every trap here is a wrong expectation of one of the two modes. Try to predict the result.

### Case 1: strict on a whole body model { #trap-model }

A developer wants "maximum security" and puts `ConfigDict(strict=True)` on a FastAPI body model. The model has a field `start: date`.

??? question "Think: what will a client get who sent a correct date `"2026-12-01"`?"
    `422 date_type`. FastAPI checks a dictionary with `validate_python`, and the exception for dates in JSON does not apply. The same with `UUID` and `Decimal`.

    **Rule:** strict precisely: `StrictInt`, `StrictBool`.

### Case 2: strict on a query parameter { #trap-query }

Someone writes `page: Annotated[int, Query(strict=True)]`, "so that no text arrives as a page number".

??? question "Think: which requests will pass?"
    None. Everything in an address is a string, `?page=2` gives `"2"`, and a strict `int` does not accept a string. The same with `Path`, `Header` and `Cookie`.

    **Rule:** lax + the constraints `ge`/`le`/`Literal`.

### Case 3: strict on a live API { #trap-live }

A public API has been running for a year. The team decides to turn on strict on a few fields.

??? question "Think: who will suffer first?"
    Clients who have been sending numbers as strings all this time (`"guests": "2"`). Everything worked for them, and suddenly there is a `422`.

    **Rule:** a new API version, or gradually, watching for `int_type` in the logs.

### Case 4: a price with cents in an `int` field { #trap-float }

A field `price: int`. A client sends `12.99` and expects lax to simply drop the fraction.

??? question "Think: what will lax do?"
    An `int_from_float` error. And that is right: quietly losing 99 kopiykas is worse than refusing.

    **Rule:** if you need kopiykas, use `Decimal`, not `int`/`float`.

### Case 5: a number in a text field { #trap-str }

A field `code: str`. A client sends `123` without quotes.

??? question "Think: will lax turn `123` into `"123"`?"
    No, `string_type`. Pydantic 2 does not convert numbers to strings.

    **Rule:** the client sends a string, or use `Field(coerce_numbers_to_str=True)`.

### Case 6: "so that it passes" { #trap-call }

A test fails with `int_type`. Someone "fixes" it like this: `Model.model_validate(data, strict=False)`.

??? question "Think: what else did this call turn off besides the strictness of the model?"
    All the `Field(strict=True)` on fields too. The call parameter is stronger than everything, so a protection the author of the model considered mandatory is gone.

    **Rule:** fix the data, not the mode.

### All the traps together { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `ConfigDict(strict=True)` on a FastAPI body model with `date`/`UUID`/`Decimal` | correct requests → `422` | strict precisely: `StrictInt`, `StrictBool` |
| `strict=True` on `Query`/`Path`/`Header` | no request passes | lax + the constraints `ge`/`le`/`Literal` |
| turning on strict on a live public API | clients that sent numbers as strings get `422` | a new API version, or gradually, watching for `int_type` in the logs |
| expecting lax to cut `12.99` down to `12` | `int_from_float`, and that is right | if you need kopiykas, `Decimal`, not `int`/`float` |
| expecting lax to turn `123` into `"123"` | `string_type` | the client sends a string, or `Field(coerce_numbers_to_str=True)` |
| `model_validate(data, strict=False)` "so that it passes" | turns off `Field(strict=True)` too | fix the data, not the mode |

## Security { #security }

- **Access flags should be `StrictBool`.** In lax `"yes"`, `"on"`, `"1"` and `1` become `True`. If another service or a form assembles the value, it is easy to get a `True` where nobody sent it on purpose.
- **Money should be `Decimal` with `max_digits`/`decimal_places`, not `float`.** Lax does not lose the fraction (`5.5` → an error for `int`), but `float` itself loses precision.
- **Strict does not replace constraints.** `StrictInt` will accept `-1_000_000`; the bounds are set by `ge`/`le`, `Literal`, `max_length`.

## Summary { #summary }

1. **Lax is the default mode.** It converts a value only when the meaning is unambiguous and nothing is lost: `"5"` → `5`, but `5.5` → error.
2. **Strict accepts only the required type.** You can turn it on for a field, in a type (`StrictBool`), on a model or in one call. **The call is stronger than everything.**
3. **In FastAPI strict on a whole model breaks dates, `UUID` and `Decimal`**, because FastAPI checks a dictionary, not JSON text. On query/path/header strict breaks everything.
4. **Use strict precisely**: `StrictBool` for flags, `StrictInt` for counts. The bounds of values are set by `ge`/`le`/`Literal`, not by strict.

## Check yourself { #questions }

1. What will lax do with `"5"`, `5.5` and `123` for fields of type `int`, `int` and `str`?
2. Which strings does lax accept as `True` for `bool`?
3. Why does `ConfigDict(strict=True)` in a FastAPI body model reject a date string, although the Pydantic documentation says that strict accepts it in JSON?
4. Why does `Query(strict=True)` for an `int` make no sense?
5. Which is stronger: `Field(strict=True)` or `model_validate(..., strict=False)`?
6. Where in an API is `StrictBool` appropriate?

??? success "Answers"

    1. `5`; an `int_from_float` error; a `string_type` error.
    2. `"true"`, `"yes"`, `"on"`, `"1"` (and their variants in other letter case); also the number `1`.
    3. FastAPI parses the JSON itself and checks a dictionary with `validate_python`, while the exception for dates applies only in `validate_json`.
    4. A query parameter is always a string, so a strict `int` will never pass.
    5. The call parameter: `strict=False` in `model_validate` overrides even `Field(strict=True)`.
    6. For flags that rights or actions depend on: `is_admin`, `confirm`, `notify`.

## Reference { #reference }

Copies of the tables from this chapter for quick lookup.

### Lax and strict { #reference-modes }

| | lax (default) | strict |
|---|---|---|
| idea | accept a value if it can be converted **unambiguously** | accept only a value of the required type |
| `"5"` → `int` | `5` | error `int_type` |
| `5.5` → `int` | error `int_from_float`: Pydantic 2 does not throw away the fraction | error |
| `123` → `str` | error `string_type`: Pydantic 2 does not convert a number to a string | error |
| exception | — | in **JSON** strings are allowed for `date`, `datetime`, `UUID`, `Decimal`; FastAPI does not use this exception |

### How to turn on strict { #reference-enable }

| Way | Applies to | Strength |
|---|---|---|
| `Field(strict=True)` | one field | overrides the model |
| `Annotated[int, Strict()]`, `StrictInt`, `StrictBool`… | a field with this type | like `Field` |
| `ConfigDict(strict=True)` | the whole model | weaker than the field |
| `model_validate(data, strict=...)` | one call | **stronger than everything** |

### Common mistakes { #reference-mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `ConfigDict(strict=True)` on a FastAPI body model with `date`/`UUID`/`Decimal` | correct requests → `422` | strict precisely: `StrictInt`, `StrictBool` |
| `strict=True` on `Query`/`Path`/`Header` | no request passes | lax + the constraints `ge`/`le`/`Literal` |
| turning on strict on a live public API | clients that sent numbers as strings get `422` | a new API version, or gradually, watching for `int_type` in the logs |
| expecting lax to cut `12.99` down to `12` | `int_from_float`, and that is right | if you need kopiykas, `Decimal`, not `int`/`float` |
| expecting lax to turn `123` into `"123"` | `string_type` | the client sends a string, or `Field(coerce_numbers_to_str=True)` |
| `model_validate(data, strict=False)` "so that it passes" | turns off `Field(strict=True)` too | fix the data, not the mode |

The output of `strict_demo.py` was verified on 2026-12-24 with Pydantic 2.14.4 and FastAPI 0.168.4.

## What's next { #next }

Lax and strict decide **of which type** a value may pass. But often a rule is more complex than a type: a note's tag has to be cleared of spaces first, and the reminder day must be no later than the due date. For that there is [Pydantic field_validator, model_validator, computed_field](validators.md).

**Sources:** Pydantic — [Strict Mode](https://docs.pydantic.dev/latest/concepts/strict_mode/), [Conversion Table](https://docs.pydantic.dev/latest/concepts/conversion_table/), [Standard Library Types — Booleans](https://docs.pydantic.dev/latest/api/standard_library_types/#booleans); FastAPI — [Query Parameters and String Validations](https://fastapi.tiangolo.com/tutorial/query-params-str-validations/).
