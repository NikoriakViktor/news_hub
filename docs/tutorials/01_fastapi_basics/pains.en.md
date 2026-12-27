---
title: "FastAPI Returning dict: 5 Problems Without a Pydantic Model"
description: "Why returning a dict from FastAPI hurts: bad data reaches the client, /docs knows no fields, errors are found late. Five problems shown on real runs."
---

# FastAPI Returning dict: 5 Problems Without a Pydantic Model

**In short.** FastAPI checks only what is described with types. If an endpoint returns `list[dict]`, an empty title or a broken address reaches the client with code `200`, and `/docs` shows no fields. The way out is to describe the news item with a Pydantic model, which is the next step.

> Step 1 · section 7 of 7. Code: [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/tests/test_api.py), the `test_pain_*` tests.
> Theory: [Part II. The FastAPI Core → what FastAPI will not solve](../../03_fastapi_core/README.md#limits).

> **What you will take away from this section.** You will see in runs what the service of this step lets through, and understand why: FastAPI checks what is described by types, while our news item is a dictionary without a description. At the end there is an honest list of what FastAPI on its own will not solve, and a bridge to step 2.

## Story: a week after the launch { #story }

Taras connected `GET /api/news` to his app. A week later he comes with four complaints:

1. "The feed has a news item with the headline **`Коротко`** (\"In brief\"). What is that?"
2. "I opened `/docs` to learn the fields of a news item. It says \"object\". Which fields? Is there always a `datetime`?"
3. "The category filter fell with a `500`. It worked yesterday."
4. "Your statistics say that the category of every news item is an empty string".

None of these complaints is about request parameters. Those FastAPI checks flawlessly: `limit=0` or `lang=en` do not reach our code. All four are about the **data we give out**.

??? question "Think: on the input we have `Query(ge=1)`, `Literal`, the `ScrapeRequest` body. What stands on the output, between the parser and the response to Taras?"
    Nothing. The parser returns `list[dict]`, the storage keeps these dictionaries, the endpoint returns `list[dict]`. No link says which keys a dictionary must have and what can lie in them. FastAPI sees the annotation `-> list[dict]` and honestly gives out what there is.

Let us take each complaint apart with a run. The scraper is replaced (as in the [tests](depends_and_lifespan.md#tests)): it "found" three news items on a page, as it might after yet another change of the rbc.ua layout.

```python
FAKE = [
    {"title": "Уряд затвердив новий бюджет на рік", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
     "category": "", "description": "", "datetime": "10:30"},
    {"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/short-2.html",
     "category": "", "description": "", "datetime": ""},
    {"title": "Новина без категорії", "url": "https://www.rbc.ua/ukr/news/no-cat-3.html",
     "description": "", "datetime": "25:99"},
]
```

The headlines mean "The government approved the new budget for the year", "In brief" and "News without a category".

## Pain 1: garbage reaches the client { #garbage }

??? question "Think: `POST /api/scrape` with this scraper. How many news items will be saved, and what will Taras see in `GET /api/news`?"
    ```text
    {'news_found': 3, 'news_saved': 3, 'news_total': 3}
    {'title': 'Уряд затвердив новий бюджет на рік', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'category': '', 'description': '', 'datetime': '10:30'}
    {'title': 'Коротко', 'url': 'https://www.rbc.ua/ukr/news/short-2.html', 'category': '', 'description': '', 'datetime': ''}
    {'title': 'Новина без категорії', 'url': 'https://www.rbc.ua/ukr/news/no-cat-3.html', 'description': '', 'datetime': '25:99'}
    ```

    All three. `Коротко` ("In brief") is the label of a layout block, not a headline, but who would check that? The time `25:99` does not exist. The third news item has no `category` key at all, and the shape of the response differs from item to item.

The collection report says "found 3, saved 3", and that is true. But Taras wanted **news**, and got everything the parser pulled out of the page.

## Pain 2: a dictionary promises nothing { #keyerror }

The third news item without a `category` key lies in the storage. Taras filters by category:

??? question "Think: `GET /api/news?category=Економіка`. An empty list, `422` or something else?"
    ```text
    500 Internal Server Error
    ```

    In the server log:

    ```text
        if (not category or item["category"] == category)
                            ~~~~^^^^^^^^^^^^
    KeyError: 'category'
    ```

    The same with `GET /api/news/stats`. One crooked news item breaks two endpoints for all clients. And without a filter everything works, so the error is easy to miss until Taras finds it.

The storage code **assumes** that every dictionary has a `category`. Where does this assumption come from? From the parser, in another file. Nothing in the code connects one to the other. The parser changed, the storage broke, and we learn about it from a `500` in production.

`mypy --strict` sees a problem before the run, but cannot name it: `Found 21 errors in 5 files`, almost all `Missing type arguments for generic type "dict"`. The type `dict` does not say which keys are in it.

## Pain 3: `/docs` does not know the fields of a news item { #docs }

The request parameters in `/docs` are described down to the last `maximum`. And the response of `GET /api/news`:

```text
{'type': 'array', 'items': {'type': 'object', 'additionalProperties': True}, 'title': 'Response List News Api News Get'}
```

"An array of objects with any fields". The description does not lie: `-> list[dict]` is exactly as much as we told FastAPI. Taras has to guess the fields from a sample response, and the samples, as we saw, differ.

The test `test_pain_docs_do_not_know_fields` records this fact: the schema of an element has no `properties`.

## Pain 4: language, source and category are guessed from a string { #guessing }

The dictionary from the parser has no language or source. The storage **guesses** them from the URL:

```python
LANG_IN_URL = {"uk": "/ukr/", "ru": "/rus/"}

def guess_lang(item: dict) -> str:
    return next((lang for lang, part in LANG_IN_URL.items() if part in item["url"]), "")

def guess_source(item: dict) -> str:
    return item["url"].split("/")[2].removeprefix("www.")
```

??? question "Think: what will `guess_lang` return for `https://www.rbc.ua/rus/news/ukr/1.html`? And `guess_source` for an address with the typo `https:/www.rbc.ua/ukr/news/1.html` (one slash)?"
    ```text
    uk
    ukr
    ```

    First: a Russian news item became "Ukrainian", because `"/ukr/"` occurred in the string before `"/rus/"` was checked. Second: the source of the news item is "ukr", because the third piece after `split("/")` turned out not to be a domain. No error at all, just untruth in the statistics.

And the category? The feed does not have it at all, so on the snapshot the statistics say `{'': 168}`. The section of the site is in the address (`/ukr/news/…`, `auto.rbc.ua`), but to get it, the address must be **parsed**, not cut as a string.

## Pain 5: checking the body by hand { #manual-check }

In [section 4](scrape_endpoint.md#result) we checked the addresses in `pages` by hand: `urlsplit`, `hostname`, `HTTPException(422, ...)`. The result:

- two `422` errors in one endpoint have **different formats**: from FastAPI a list with `loc`, from us a string;
- `not a url` was rejected with a wrong explanation ("not rbc.ua");
- `ftp://www.rbc.ua/x` passed and failed only in the scraper.

A manual check catches what you thought of. A type catches everything that was put into it.

## What FastAPI will not solve { #limits }

All five pains have one cause, and FastAPI is not to blame here. It does exactly what it promises:

| FastAPI can | What FastAPI cannot do on its own |
|---|---|
| check a **request** if it is described by types | check data your code **got itself**: from a scraper, a file, someone else's API. A scraper is not a request, FastAPI does not see it |
| describe a response in `/docs` if it is described by a type | learn what lies in a `dict`. No type, no description |
| return `422` with a `loc` for a model field | give the same format to your manual check with `HTTPException` |
| turn a response into JSON | decide that `Коротко` is not a headline and `25:99` is not a time. These are the rules of **your** subject area |

In other words, FastAPI is a waiter who checks the order slip flawlessly. But what the cook puts on the plate, the waiter does not look at. For that you need a **description of the dish**: which ingredients, within what limits, what to do with a reject.

Such a description in Python is a **Pydantic model**. The same library that already checks our `ScrapeRequest` can check the data from the parser too. That is [Step 2. Types and Pydantic](../02_typing_pydantic/index.md). Here is how it will close each pain:

| Pain | What closes it in step 2 |
|---|---|
| 1. garbage in the feed | `NewsItem` with rules (`min_length` of the headline, the time format); `validate_news` sets the reject aside into `rejected` with a reason |
| 2. `KeyError` on a missing key | `RawNews` describes the keys of the parser's dictionary, and mypy finds a missing key before the run; further on the code works with `NewsItem`, where the field is always there |
| 3. `/docs` without fields | `response_model=list[NewsItem]`: the news item schema in `/docs` |
| 4. the language from a substring | `HttpUrl` parses the address; language, source and category come from parts of the path, not from a substring |
| 5. a manual check | `list[HttpUrl]` + `@field_validator`: an error in the standard format with `loc` |

In step 2 the `test_pain_*` tests are turned around: "garbage gets through" becomes "garbage is rejected", "`/docs` does not know the fields" becomes "`/docs` knows the fields".

## Check yourself { #self-check }

1. Why does `GET /api/news?limit=0` give `422`, while a news item with `datetime: "25:99"` calmly reaches the client?
2. The third news item has no `category`. Why does `GET /api/news` work without a filter and give `500` with a filter?
3. What has to change for `/docs` to show the fields of a news item? Is it enough to write `-> list[dict[str, str]]`?

??? success "Answers"

    1. `limit` is described by a type with a constraint, so FastAPI checks the request. A news item is a dictionary without a description, and FastAPI has nothing to compare it with.
    2. Without a filter the code does not access `item["category"]` (the condition `not category` is already true). With a filter it does, and there is no key: `KeyError` → `500`.
    3. `dict[str, str]` says only "string keys and values": there will still be no field names in the schema. You need a class with named fields, a model. That is step 2.

**Next:** [Checkpoint](checkpoint.md): check that the step works, and fix it all in practice.

**Official documentation:** [Features](https://fastapi.tiangolo.com/features/): what FastAPI gives out of the box.
