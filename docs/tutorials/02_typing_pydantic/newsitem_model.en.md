---
title: "Pydantic Model Example: a News Item with Validators"
description: "A Pydantic model by a real example: fields, Field, Literal, HttpUrl, field_validator, reading a ValidationError, model_dump and JSON Schema for a news item."
---

# Pydantic Model Example: a News Item with Validators

**In short.** Describe a news item with a class based on `BaseModel`: the type of every field, limits with `Field`, allowed values with `Literal`, and harder rules with `@field_validator`. Pydantic turns the string `"14:19"` into a time and an address string into `HttpUrl`. If something is wrong, one error lists every violation.

> Step 2 · chapter 2 of 4. Code: [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py).
> Theory: [Pydantic BaseModel: Field, model_validate and model_dump](../../02_typing_and_pydantic/pydantic_models.md), [Validators](../../02_typing_and_pydantic/validators.md), [URLs and dates](../../02_typing_and_pydantic/special_types.md), [Pydantic ConfigDict](../../02_typing_and_pydantic/config_dict.md).

> **What you will take away from this chapter.** You will build the model `NewsItem`: a news object that is **either checked or not created at all**. You will know how Pydantic turns the string `"14:19"` into a real time, how to derive the language and the category from a URL, how to read a `ValidationError` and how to turn a model into JSON.

## Story: A Dictionary That Agrees to Anything { #story }

In the [previous chapter](type_hints_typeddict.md#runtime) you saw something unpleasant. Python creates a "`RawNews`" like this without a single word:

```text
<class 'dict'> 42 None
```

The headline is the number `42`, the address is `None`. `mypy` never saw this line, because the data came at run time. And further down the code this dictionary will get to the dashboard, into the database, into the Telegram bot. And it will crash somewhere there, far from the place where it appeared.

There are quieter troubles too. A news item from the snapshot has `"datetime": "14:19"` — this is a string, not a time: you cannot compare it with another time or take the hour from it without `int(...[:2])`. And `category` is empty in all 168 news items.

We need an object that **cannot have** a bad state: either all fields are correct, or there is no object at all, and there is an explanation why. At the end of the chapter you will test such an object on a real news item and on deliberately broken data, and you will [see](#result) that it lets none of the three errors through.

## The Idea: A Form at a Bank Window { #idea }

Imagine that you bring an application to a bank. The clerk at the window takes the form and checks it by the rules:

- **every field is in its place** — the surname in the "surname" field, the date in the "date" field;
- **the value looks right** — the date is real and not "31 February", the sum is a number;
- **the clerk fills in some fields themselves** — for example, the branch, because it can be seen from the stamp on the envelope;
- if there are several errors, the clerk **names all of them at once** instead of sending you away three times in turn;
- they **seal** an accepted form: after that nothing can be added to it.

??? question "Think: which items of this list can `RawNews` (`TypedDict`) already do, and which not?"
    `RawNews` only **describes** the fields for `mypy`. At run time it does nothing from this list: it checks no values, fills in nothing, collects no errors, does not "seal" the object.

    A Pydantic model does all five. So the next step is to turn the description into a check.

## The Task: What a News Item Must Guarantee { #task }

`RawNews` describes the shape of a news item for `mypy`, but at run time it is an ordinary dictionary: `{"title": 42, "url": None}` passes without a word. We need an object that is **either checked or not created**. Let's translate the "form" into the language of news fields:

- `title` — from 10 to 300 characters, without spaces at the edges;
- `url` — a real URL, and from rbc.ua;
- `source`, `lang`, `category` — filled in, although the HTML does not have them (in the snapshot `category` is empty in all 168 news items);
- `published_time` — a real time or `None`, not the string `"14:19"` or `""`;
- after the check the object cannot be spoiled by accident.

## The Change: The `NewsItem` Model { #change }

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../../interactive/parser_validation_flow.html){ target=_blank }

**Pydantic** is a library that turns type annotations into a **check**. You write a model class and describe its fields and their types in it. When you create an object of this class, Pydantic either checks the data and converts it to the needed types, or raises a `ValidationError` with an explanation per field.

"Converts" is an important word. Pydantic does not only say "yes" or "no". If a field has the type `time` and the string `"14:19"` arrives, Pydantic parses the string and puts a real `datetime.time(14, 19)` into the field.

We will build the model in parts. Every fragment below is taken from `news_hub/models.py` word for word (only the comments are translated here), and you will see the whole model [a bit further](#full-model).

### Fields and Their Types { #fields }

```python title="news_hub/models.py — NewsItem fields"
class NewsItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    title: str = Field(min_length=10, max_length=300)
    url: HttpUrl
    source: str                      # domain without www: rbc.ua, auto.rbc.ua
    lang: Literal["uk", "ru"]        # from the first part of the path: /ukr/ or /rus/
    category: str                    # from the section in the path: /ukr/news/ → "Новини" (News)
    published_time: time | None = None
```

Line by line:

1. **`class NewsItem(BaseModel)`** is a Pydantic model: an ordinary class inherited from `BaseModel`.
2. **`model_config = ConfigDict(...)`** holds the settings of the whole model. `str_strip_whitespace=True` cuts the spaces at the edges of **all** string fields. `frozen=True` forbids changing the object after it is created.
3. **`title: str = Field(min_length=10, max_length=300)`** is a string, but with length limits. `Field(...)` is a way to add rules to a field that the type itself does not have.
4. **`url: HttpUrl`** is not just a string but a URL: Pydantic checks the scheme (`http`/`https`) and the domain, and splits the address into parts.
5. **`source`, `category: str`** are ordinary strings. They are required: there is no default value.
6. **`lang: Literal["uk", "ru"]`** — only one of two values.
7. **`published_time: time | None = None`** — a time or `None`. `= None` makes the field optional: if it is not passed, it will be `None`.

??? question "Think: what will Pydantic put into `published_time` if you pass the string `"14:19"`? The string as it is, or something else?"
    A real time object:

    ```text
    datetime.time(14, 19)
    ```

    Pydantic **converts** the value to the type of the field. Now you can take `.hour` from it without any `int(...[:2])`.

??? question "Think: the headline `"   Коротко   "` has 13 characters including the spaces. The limit is at least 10. Will it pass the check?"
    No:

    ```text
    title
      String should have at least 10 characters [type=string_too_short, input_value='   Коротко   ', input_type=str]
    ```

    `str_strip_whitespace=True` first cuts the spaces, and `"Коротко"` ("In brief") remains — 7 characters. Only then does Pydantic check the length. Notice: `input_value` in the error shows what arrived, with the spaces.

??? question "Think: what happens if you pass `lang="en"`?"
    ```text
    1 validation error for NewsItem
    lang
      Input should be 'uk' or 'ru' [type=literal_error, input_value='en', input_type=str]
    ```

    `Literal` lets through only the listed values. The error even tells you which ones are allowed.

### The Dictionaries `CATEGORIES` and `LANGS` { #dictionaries }

The HTML has no language and no category, but the URL has them: `/ukr/news/…`. To translate the parts of the path into clear values, the module has two dictionaries:

```python title="news_hub/models.py — dictionaries"
# Section of the site in the URL → category name
CATEGORIES: dict[str, str] = {
    "news": "Новини", "economic": "Економіка", "economics": "Економіка",
    "politics": "Політика", "society": "Суспільство", "sport": "Спорт",
    "world": "Світ", "technology": "Технології",
}
LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "uk", "rus": "ru"}
```

The annotation `LANGS: dict[str, Literal["uk", "ru"]]` is not by chance. It tells `mypy`: the values in this dictionary can only be `"uk"` or `"ru"` — the same ones as in the field `lang`. If someone adds a new language here and forgets about the field, `mypy` will notice the mismatch (this task is waiting for you in the [Checkpoint](checkpoint.md#modify)).

### A Model Validator: Deriving Fields from the URL { #derive }

Now the most interesting part. `source`, `lang`, `category` are required fields. But they do not come from the HTML. Someone has to fill them in, like the bank clerk who adds the branch from the stamp.

For this Pydantic has **validators** — your functions that Pydantic calls during the check. A model validator (`model_validator`) sees all the data together. The mode `mode="before"` means: call me **before** you check the fields, and give me the raw data.

```python title="news_hub/models.py — derive_from_url"
    @model_validator(mode="before")
    @classmethod
    def derive_from_url(cls, data: Any) -> Any:
        """source, lang and category are not in the HTML: we take them from the URL by parsing it, not as a string."""
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            return data
        parts = urlsplit(data["url"])
        path = [segment for segment in parts.path.split("/") if segment]
        derived: dict[str, Any] = {"source": (parts.hostname or "").removeprefix("www.")}
        if path and path[0] in LANGS:
            derived["lang"] = LANGS[path[0]]
        if len(path) > 1:
            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
        return derived | {key: value for key, value in data.items() if value not in (None, "")}
```

What happens, line by line:

1. **`if not isinstance(data, dict) ...: return data`** — if something unusual arrived (not a dictionary, or without a string `url`), the validator does nothing. Then the ordinary check of the fields will say what is wrong.
2. **`urlsplit(data["url"])`** splits the URL **by the standard**: the domain (`hostname`) and the path (`path`) separately.
3. **`path = [...]`** — the path `/rus/news/x.html` becomes the list `['rus', 'news', 'x.html']`; empty pieces between slashes are dropped.
4. **`source`** is the domain without `www.`: `www.rbc.ua` → `rbc.ua`, while `auto.rbc.ua` stays `auto.rbc.ua`.
5. **`lang`** is the first part of the path through `LANGS`: `rus` → `ru`, `ukr` → `uk`. If the language is not in the dictionary, `lang` is not derived.
6. **`category`** is the second part of the path through `CATEGORIES`. For an unknown section it is the section itself with a capital letter.
7. **`derived | {...}`** merges two dictionaries. On the right is what arrived, but only the non-empty values. The `|` operator takes the value from the right dictionary if the key is in both.

??? question "Think: why `mode="before"` and not `mode="after"`, that is, after the check of the fields?"
    At the stage of checking the fields there is no `source`, `lang` or `category` yet. And they are required. So the check of the fields would stop with the error "Field required", and it would simply never get to a `mode="after"` validator: a model without its required fields is not created. So they must be derived **earlier**.

??? question "Think: the HTML gives `category=""`, and `Новини` ("News") is derived from the URL. Who wins? And if a non-empty `category="Спорт"` ("Sport") arrives?"
    The empty string `""` is dropped before the merge (`value not in (None, "")`). So `category=""` from the HTML does not override `Новини`. For the same reason `published_time=""` does not get into the model, and the field gets the default value `None`.

    A non-empty value, however, has **priority** over the derived one:

    ```text
    'Спорт'
    ```

    What was passed explicitly wins. But it goes through the same type check: an explicit `lang="en"` gives a `literal_error`, as you saw above.

??? question "Think: the address is `https://www.rbc.ua/ukr/kyiv/x.html`. The section `kyiv` is not in `CATEGORIES`. Which category will the news item get?"
    ```text
    'Kyiv'
    ```

    `CATEGORIES.get(path[1], path[1].capitalize())`: a known section gives the Ukrainian name, an unknown one gives the section itself with a capital letter. The dictionary of categories was taken from the first prototype of the aggregator.

### A Field Validator: Only rbc.ua { #only-rbc }

The second validator checks one field, `url`:

```python title="news_hub/models.py — only_rbc"
    @field_validator("url")
    @classmethod
    def only_rbc(cls, url: HttpUrl) -> HttpUrl:
        if not (url.host or "").endswith("rbc.ua"):
            raise ValueError("очікуємо новину з rbc.ua")
        return url
```

A `field_validator` without `mode` works **after** the check of the field type. To reject a value, the validator raises a `ValueError` with an explanation. To accept it, the validator returns the value.

??? question "Think: in `only_rbc`, is the parameter `url` still a string or already an `HttpUrl`? Where does it get `.host` from?"
    Already an `HttpUrl`. By default a field validator works **after** the type check. So the string has already become an `HttpUrl` object, and it has a ready attribute `url.host`. There is no need to cut the string by hand.

    And if the string is not a URL at all, it does not get to `only_rbc`: the `HttpUrl` type itself gives the error. For example, for `ftp://…`:

    ```text
    url
      URL scheme should be 'http' or 'https' [type=url_scheme, input_value='ftp://www.rbc.ua/ukr/news/x.html', input_type=str]
    ```

### The Alternative Constructor `from_raw` { #from-raw }

The last piece is a bridge from `RawNews` to the model:

```python title="news_hub/models.py — from_raw"
    @classmethod
    def from_raw(cls, raw: RawNews) -> "NewsItem":
        """A raw row of the parser → a model. The datetime field from the feed is only "HH:MM"."""
        return cls.model_validate({"title": raw["title"], "url": raw["url"],
                                   "category": raw["category"], "published_time": raw["datetime"]})
```

`model_validate(dictionary)` is the standard way to create a model from a dictionary with a check. `from_raw` is an "alternative constructor": a class method that prepares the data in the shape the model needs.

??? question "Think: what does `from_raw` do with the keys `datetime` and `description` of `RawNews`?"
    It renames `datetime` to `published_time`: in the model the field has another name, because it already holds a real time. It drops `description`: the model has no such field, and in the feed it is always empty anyway.

### The Whole Model { #full-model }

Now that you know every part, here is the whole model, as it lies in the file:

```python title="news_hub/models.py — NewsItem"
# Section of the site in the URL → category name
CATEGORIES: dict[str, str] = {
    "news": "Новини", "economic": "Економіка", "economics": "Економіка",
    "politics": "Політика", "society": "Суспільство", "sport": "Спорт",
    "world": "Світ", "technology": "Технології",
}
LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "uk", "rus": "ru"}


class NewsItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    title: str = Field(min_length=10, max_length=300)
    url: HttpUrl
    source: str                      # domain without www: rbc.ua, auto.rbc.ua
    lang: Literal["uk", "ru"]        # from the first part of the path: /ukr/ or /rus/
    category: str                    # from the section in the path: /ukr/news/ → "Новини" (News)
    published_time: time | None = None

    @model_validator(mode="before")
    @classmethod
    def derive_from_url(cls, data: Any) -> Any:
        """source, lang and category are not in the HTML: we take them from the URL by parsing it, not as a string."""
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            return data
        parts = urlsplit(data["url"])
        path = [segment for segment in parts.path.split("/") if segment]
        derived: dict[str, Any] = {"source": (parts.hostname or "").removeprefix("www.")}
        if path and path[0] in LANGS:
            derived["lang"] = LANGS[path[0]]
        if len(path) > 1:
            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
        return derived | {key: value for key, value in data.items() if value not in (None, "")}

    @field_validator("url")
    @classmethod
    def only_rbc(cls, url: HttpUrl) -> HttpUrl:
        if not (url.host or "").endswith("rbc.ua"):
            raise ValueError("очікуємо новину з rbc.ua")
        return url

    @classmethod
    def from_raw(cls, raw: RawNews) -> "NewsItem":
        """A raw row of the parser → a model. The datetime field from the feed is only "HH:MM"."""
        return cls.model_validate({"title": raw["title"], "url": raw["url"],
                                   "category": raw["category"], "published_time": raw["datetime"]})
```

Each tool and its role in the model:

| Tool | What it does in `NewsItem` |
|---|---|
| field annotation | type and conversion: `"14:19"` → `time(14, 19)`, string → `HttpUrl` |
| `Field(min_length=10, max_length=300)` | a constraint on the value |
| `Literal["uk", "ru"]` | only the allowed values |
| `field_validator("url")` | your own rule for one field — **after** the type check: `url` is already an `HttpUrl`, so there is `url.host` |
| `model_validator(mode="before")` | processing of the **raw** data before the fields are checked: we derive `source`, `lang`, `category` from the URL |
| `str_strip_whitespace=True` | cut the spaces in all strings |
| `frozen=True` | the model cannot be changed after it is created |
| `@classmethod from_raw` | the "alternative constructor": renames `datetime` → `published_time`, drops `description` |

Three details that are easy to miss:

- **`mode="before"`, not `"after"`.** At the stage of checking the fields there is no `source`, `lang` or `category` yet. After the check (`mode="after"`) a model without its required fields would simply not be created, so they must be derived earlier.
- **`derived | {…non-empty…}`.** Values that arrived non-empty have priority over those derived from the URL. And the empty string `""` is dropped: `category=""` from the HTML does not override `Новини`, and `published_time=""` does not get into the model, so the field gets the default value `None`.
- **`CATEGORIES.get(path[1], path[1].capitalize())`.** A known section gives the Ukrainian name, an unknown one the section itself with a capital letter: `/ukr/kyiv/…` → `Kyiv`. The dictionary of categories was taken from the first prototype of the aggregator.

### Step by Step: One Real News Item { #walkthrough }

How all of this works together, on a real news item from the snapshot, the one from the subdomain `auto.rbc.ua`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. from_raw: RawNews → a dictionary of fields"]
        direction LR
        R1["url: auto.rbc.ua/rus/news/…<br>category: '' · datetime: '08:08'"] --> R2["title · url<br>category · published_time"]
    end
    subgraph S2 ["2. model_validator before: derive_from_url"]
        direction LR
        D1["urlsplit<br>host auto.rbc.ua · path rus/news"] --> D2["source auto.rbc.ua<br>lang ru · category Новини"] --> D3["empty '' do not override<br>derived values"]
    end
    subgraph S3 ["3. fields: type and constraints"]
        direction LR
        F1["title: 10–300 characters"] --> F2["url: HttpUrl"] --> F3["lang: uk or ru"] --> F4["published_time<br>'08:08' → time(8, 8)"]
    end
    subgraph S4 ["4. field_validator after: only_rbc"]
        direction LR
        V1["url.host ends<br>with rbc.ua?"] --> V2["yes"]
    end
    subgraph S5 ["5. result"]
        direction LR
        OK["NewsItem, frozen<br>source auto.rbc.ua · Новини"]
    end
    S1 --> S2 --> S3 --> S4 --> S5

    class R1,R2,D1,F1,F2,F3,F4 step
    class D2,D3 warning
    class V1 decision
    class V2,OK success
```

```python
from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw = [r for r in load_snapshot() if "auto." in r["url"]][0]
print(raw)
print(repr(NewsItem.from_raw(raw)))
```

??? question "Think: which `source`, `lang` and `category` will the news item from `https://auto.rbc.ua/rus/news/…` get? Go through the diagram in your head."
    ```text
    {'title': 'Спека VS авто: як високі температури ламають вашу машину', 'url': 'https://auto.rbc.ua/rus/news/speka-pislya-holodiv-ryatuemo-vid-rizikiv-1778085857.html', 'category': '', 'description': '', 'datetime': '08:08'}
    NewsItem(title='Спека VS авто: як високі температури ламають вашу машину', url=HttpUrl('https://auto.rbc.ua/rus/news/speka-pislya-holodiv-ryatuemo-vid-rizikiv-1778085857.html'), source='auto.rbc.ua', lang='ru', category='Новини', published_time=datetime.time(8, 8))
    ```

    `source='auto.rbc.ua'` — the subdomain is kept as it is. `lang='ru'` comes from `/rus/`. `category='Новини'` comes from `/news/`. The string `'08:08'` became `datetime.time(8, 8)`.

Any error at steps 3–4 is added to one `ValidationError`. The model is created only if there are no errors.

## The Solution: A Real News Item and Broken Data { #result }

Let's return to the promise from the story. We will test the model on a real news item from the snapshot, on broken data, and on an attempt to change a checked object:

```python
from pydantic import ValidationError

from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
item = NewsItem.from_raw(raw_news[1])
print(repr(item))
print(item.model_dump_json())

broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
try:
    NewsItem.from_raw(broken)
except ValidationError as error:
    print(error.error_count(), "помилки:")
    for e in error.errors():
        print("  ", e["loc"][0], "→", e["msg"])

try:
    item.title = "Інший заголовок новини"
except ValidationError as error:
    print("frozen →", error.errors()[0]["msg"])
```

`error.errors()` is a list of errors, each one a dictionary. In it, `loc` (location) says where the error is, that is, the field name, and `msg` is the explanation.

??? question "Think: `broken` has three problems — a short headline, a foreign domain and the time `25:99`. How many errors will the `ValidationError` show: the first or all three? And what happens on an attempt to change `item.title`?"
    ```text
    NewsItem(title='У Путіна заявили, що вихід на мирну угоду з Україною "займе багато часу"', url=HttpUrl('https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html'), source='rbc.ua', lang='ru', category='Новини', published_time=datetime.time(14, 19))
    {"title":"У Путіна заявили, що вихід на мирну угоду з Україною \"займе багато часу\"","url":"https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html","source":"rbc.ua","lang":"ru","category":"Новини","published_time":"14:19:00"}
    3 помилки:
       title → String should have at least 10 characters
       url → Value error, очікуємо новину з rbc.ua
       published_time → Input should be in a valid time format, hour value is outside expected range of 0-23
    frozen → Instance is frozen
    ```

    All three, as at the bank window. The line `3 помилки:` means "3 errors:", and `очікуємо новину з rbc.ua` means "we expect a news item from rbc.ua".

What this run shows:

- `published_time` is a real `datetime.time`, in JSON it is `"14:19:00"`; Pydantic derived `source`, `lang` and `category` from the URL;
- one `ValidationError` collected **all** three errors, not only the first one — for an API client this is a list of what to fix;
- the error from `only_rbc` has the prefix `Value error, …`: this is how Pydantic marks a `ValueError` from your own validator;
- `frozen=True`: you can no longer spoil a checked object by an accidental assignment.

That is the answer to the story: `{"title": 42, "url": None}` will not get any further. Either all fields are correct, or there is a `ValidationError` with a list of reasons. How to read a `ValidationError` and show it to a person is [in the theory](../../02_typing_and_pydantic/validation_error.md#structure).

## `str_strip_whitespace` and `model_dump` { #dump }

A headline in HTML often comes with spaces and line breaks at the edges. `str_strip_whitespace=True` cuts them in **all** string fields before the length check.

And to hand the model further — into JSON, into a database, into a template — you have to turn it back into a dictionary or a string. For this there are three methods of the `model_dump` family.

```python
item = NewsItem.model_validate({"title": "   Уряд затвердив новий бюджет   ",
                                "url": "https://www.rbc.ua/ukr/news/budget-1.html", "published_time": "14:19"})
print(repr(item.title))
print(item.model_dump())
print(item.model_dump(mode="json"))
```

??? question "Think: will the last two lines give the same output? How can `url` and `published_time` differ?"
    ```text
    'Уряд затвердив новий бюджет'
    {'title': 'Уряд затвердив новий бюджет', 'url': HttpUrl('https://www.rbc.ua/ukr/news/budget-1.html'), 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': datetime.time(14, 19)}
    {'title': 'Уряд затвердив новий бюджет', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'source': 'rbc.ua', 'lang': 'uk', 'category': 'Новини', 'published_time': '14:19:00'}
    ```

    The spaces are cut. A plain `model_dump()` keeps Python objects: `HttpUrl(...)` and `datetime.time(14, 19)`. And `mode="json"` turns them into strings — types that JSON understands.

| Method | What it returns |
|---|---|
| `model_dump()` | a dictionary with Python objects: `HttpUrl`, `datetime.time` |
| `model_dump(mode="json")` | a dictionary with JSON types only: strings instead of `HttpUrl` and `time` |
| `model_dump_json()` | a JSON string right away |

??? question "Think: what happens if you pass the result of a plain `model_dump()` to `json.dumps`?"
    ```text
    TypeError: Object of type HttpUrl is not JSON serializable
    ```

    The `json` module does not know what to do with an `HttpUrl`. So you cannot just pass `model_dump()` without `mode="json"` to `json.dumps`. Use `model_dump(mode="json")`, or `model_dump_json()` right away. More details are [in the theory](../../02_typing_and_pydantic/pydantic_models.md#dump).

## JSON Schema: A Description of the Model for Other Programs { #json-schema }

The model knows everything about its fields. This knowledge can be shared with programs that do not read Python. From a model Pydantic builds a **JSON Schema** — a machine-readable description of fields and constraints in JSON format. FastAPI will put it into `/docs` and the OpenAPI schema ([FastAPI with Pydantic Models: Replace dict in Your API](newsitem_in_api.md#docs)), and a client in another language will generate its own classes from it:

```python
schema = NewsItem.model_json_schema()
print(schema["required"])
print(schema["properties"]["title"])
print(schema["properties"]["lang"])
print(schema["properties"]["published_time"])
```

??? question "Think: will the schema know that `url` must be from rbc.ua? And will `source`, `lang`, `category` be in the list of required fields?"
    ```text
    ['title', 'url', 'source', 'lang', 'category']
    {'maxLength': 300, 'minLength': 10, 'title': 'Title', 'type': 'string'}
    {'enum': ['uk', 'ru'], 'title': 'Lang', 'type': 'string'}
    {'anyOf': [{'format': 'time', 'type': 'string'}, {'type': 'null'}], 'default': None, 'title': 'Published Time'}
    ```

    The schema knows about `Field` (`minLength`, `maxLength`), `Literal` (`enum`) and `| None` (`anyOf` with `null`). But it **does not know** about `derive_from_url` and `only_rbc`: your own validators are code, not a description. That is why `source`, `lang`, `category` are required in the schema, although `from_raw` does not pass them, and there is no "only rbc.ua" constraint in it.

## Traps { #pitfalls }

### Case 1: "Updated" a Frozen Model { #pitfall-copy }

`frozen=True` forbids assignment. But a model has the method `model_copy(update={...})`, which makes a copy with changed fields.

```python
item.model_copy(update={"title": "x", "lang": "en"})
```

??? question "Think: a headline of one character and the language `en`. Will the copy be created, or will there be a `ValidationError`?"
    It will be created:

    ```text
    NewsItem(title='x', url=HttpUrl('https://www.rbc.ua/ukr/news/x.html'), source='rbc.ua', lang='en', category='Новини', published_time=None)
    ```

    `model_copy` **does not check** the new values. Now you have a "checked" model with an impossible state.

    **Rule:** to change a news item, create a new model through `model_validate`, not `model_copy(update=...)`.

### Case 2: A Language That Is Not in `LANGS` { #pitfall-lang }

rbc.ua has English pages too: `https://www.rbc.ua/eng/news/x.html`.

??? question "Think: what happens to such a news item? Will `lang` become `None`, `"en"`, or will there be an error?"
    ```text
    lang
      Field required [type=missing, input_value={'source': 'rbc.ua', 'cat...rbc.ua/eng/news/x.html'}, input_type=dict]
    ```

    `derive_from_url` knows only `ukr` and `rus`, so `lang` is not derived. And the field is required. This is intended: the model accepts only `uk` and `ru`. How to extend it is a task in the [Checkpoint](checkpoint.md#modify).

## Summary and Rule { #rule }

1. A Pydantic model is an object that is **either checked or not created**. There are no other states.
2. Pydantic does not only check, it also converts: `"14:19"` becomes a `time`, a string becomes an `HttpUrl`.
3. The rules live in the model: type, `Field`, `Literal`, validators. `mode="before"` sees the raw data, a field validator sees an already checked value.
4. One `ValidationError` collects **all** errors, and each has a `loc` — where exactly.
5. To hand the model outside, use `model_dump(mode="json")` or `model_dump_json()`; JSON Schema describes the fields, but not your validators.

!!! tip "Rule"
    Describe the rules of the data in the model — with types, `Field`, validators — and not with `if`s where the data is used. Then `NewsItem` is either created checked or not created at all, and a `ValidationError` tells you about **all** violations at once.

!!! tip "Going deeper"
    Pydantic: [Models](https://docs.pydantic.dev/latest/concepts/models/), [Fields](https://docs.pydantic.dev/latest/concepts/fields/), [Validators](https://docs.pydantic.dev/latest/concepts/validators/), [JSON Schema](https://docs.pydantic.dev/latest/concepts/json_schema/). Pydantic schemas in Django: the book chapter [Django Ninja](https://nikoriak.dev/notes_chat_app/en/06_application_architecture/django_ninja_templates_full/).

## Check Yourself { #questions }

1. A news item arrives with `title="  Уряд  "` (`Уряд` means "Government"). Which error will you see, and in which field?
2. Why can `only_rbc` write `url.host` instead of parsing a string?
3. What do `NewsItem.model_validate({"title": "Заголовок для перевірки", "url": "https://www.rbc.ua/ukr/economic/x.html"}).category` and `.lang` return? (The title means "A headline for the check".)
4. A colleague writes `json.dumps(item.model_dump())`. What happens and how do you fix it?
5. Why is there no "only rbc.ua" rule in the JSON Schema?

??? success "Answers"

    1. `title: String should have at least 10 characters`: the spaces are cut, `Уряд` remains — 4 characters.
    2. A `field_validator` without `mode` works after the type check, so `url` is already an `HttpUrl` with a ready `host`.
    3. `category` is `Економіка` ("Economy", from `CATEGORIES`), `lang` is `"uk"` (from `/ukr/`).
    4. `TypeError: Object of type HttpUrl is not JSON serializable`. The fix: `item.model_dump(mode="json")` or `item.model_dump_json()`.
    5. Because `only_rbc` is the code of a validator, not a description of the field. The schema knows only about types, `Field` and `Literal`.

## Reference { #reference }

Copies of the tables from the chapter for a quick search.

| Tool | What it does in `NewsItem` |
|---|---|
| field annotation | type and conversion: `"14:19"` → `time(14, 19)`, string → `HttpUrl` |
| `Field(min_length=10, max_length=300)` | a constraint on the value |
| `Literal["uk", "ru"]` | only the allowed values |
| `field_validator("url")` | your own rule for one field — **after** the type check |
| `model_validator(mode="before")` | processing of the **raw** data before the fields are checked |
| `str_strip_whitespace=True` | cut the spaces in all strings |
| `frozen=True` | the model cannot be changed after it is created |
| `@classmethod from_raw` | the "alternative constructor" |

| Method | What it returns |
|---|---|
| `model_dump()` | a dictionary with Python objects: `HttpUrl`, `datetime.time` |
| `model_dump(mode="json")` | a dictionary with JSON types only |
| `model_dump_json()` | a JSON string right away |
| `model_json_schema()` | JSON Schema: fields, types, `Field`, `Literal`; without your own validators |
| `model_copy(update=...)` | a copy with changed fields — **without** a check |

The output in this chapter was checked on 2026-12-09 with Pydantic 2.14. In the full texts of a `ValidationError` Pydantic adds one more line, `For further information visit https://errors.pydantic.dev/...`; it is left out here.

## What Next { #next }

`NewsItem` can check **one** news item. But the parser returns dozens of them, and some may be bad. The natural next question is what to do with those that did not pass: [Python Data Validation: Keep Good Records, Report Bad Ones](trust_boundary.md).
