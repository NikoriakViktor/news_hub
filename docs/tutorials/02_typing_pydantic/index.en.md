---
title: "Pydantic in a FastAPI Project: How to Validate Data"
description: "How to add Pydantic to a FastAPI project: from dictionaries to a NewsItem model, checking code with mypy and data at run time. Step 2 of the aggregator."
---

# Pydantic in a FastAPI Project: How to Validate Data

**In short.** Replace dictionaries with a Pydantic model: it is either created with correct data or explains what is wrong. `mypy` looks for errors in the code before it runs, using type annotations, and Pydantic stops bad data at run time. You need both, and in this step we add them to the news aggregator.

> **Code of this step:** [`steps/02_typing_pydantic`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic).
>
> **Prerequisites:** [Step 1. The First API with FastAPI](../01_fastapi_basics/index.md) — a service on top of dictionaries and its pains; classes and `@classmethod`.

> **What you will take away from this step.** You will take the working but "trusting" service from step 1 and teach it not to take data at its word. `mypy` will find errors in the code before you run it. The Pydantic model `NewsItem` will stop errors in the data. Bad news items will no longer disappear silently: you will see each one together with the reason. And `/docs` will finally learn which fields a news item has.
>
> **How to read.** The pages contain "Think" questions. First answer on your own, even if it is a guess, and only then open the hint. Keep the code of the step open next to you: you can repeat every output in the book.

## Where We Are Now { #where }

After step 1, News Hub is an HTTP service. `POST /api/scrape` collects news, `GET /api/news` returns them with filters, `/docs` describes the API. FastAPI checks the **request** perfectly: `limit=0` or `lang=en` never reach the code.

But inside, a news item is a dictionary from the parser, and after a week of work Taras came with five complaints ([Why Not dict: 5 Problems](../01_fastapi_basics/pains.md)):

| Pain of step 1 | Output |
|---|---|
| junk reaches the client | the news item `Коротко` ("In brief") and the time `25:99` are in the feed |
| a dictionary promises nothing | a news item without `category` → `GET /api/news?category=…` fails with `500`, `KeyError: 'category'` |
| `/docs` does not know the fields of a news item | `{'type': 'object', 'additionalProperties': True}` |
| language and source come from a piece of a string | `/rus/news/ukr/1.html` → `uk`; the category is `''` everywhere |
| the body is checked by hand | two formats of `422`; `ftp://www.rbc.ua/x` gets through |

FastAPI will not solve this on its own: it checks only what is described by types, and a news item is not described by a type. This step gives it a description.

For Dmytro this is not a small thing. He is building a filter so that there is less noise in the feed, not more. `Коротко` ("In brief") instead of a headline or the time `25:99` is the same noise, only now from his own service. The filter has to screen out broken records at the entrance and say honestly what it dropped and why.

## The Problem: A Dictionary Promises Nothing { #problem }

Let's start with the smallest of the pains. A news item is a dictionary with five strings: `title`, `url`, `category`, `description`, `datetime`. Imagine you were asked for a simple function: show the headline in capital letters. You write `item["titel"].upper()` — with a typo, as happens at two in the morning.

??? question "Think: when exactly will you learn about the typo `titel`? When you save the file, when you start the program, or when execution reaches this line?"
    Only when the line actually runs:

    ```text
    KeyError: 'titel'
    ```

    A dictionary does not know which keys are "correct". For it, `titel` is a key just like `title`, it simply is not there. So the error waits for the run. And the run is often the worst moment: production, real data, users.

The typo is only the first of the troubles. Here is what else hides in the data of the feed:

- a key may have a typo or be missing: `item["titel"]` or `item["category"]` is a `KeyError` at run time, like the `500` in step 1;
- a value may be an empty string: in the snapshot, `category` and `description` are empty **in all** 168 news items;
- the "date" is only `"14:19"` or even `""`;
- a URL may be from another domain or subdomain, and code that "cuts" it like a string quietly gets it wrong.

??? question "Think: is this one problem or two? How does the typo `titel` differ from an empty `datetime`?"
    These are **two different** problems.

    - The typo `titel` is an error in the **code**. A programmer wrote it. It is there no matter which news arrived today.
    - An empty `datetime` is a feature of the **data**. The code may be flawless, and tomorrow the site will serve something new.

    So you need two things: errors in the code must be found **before** the run, and errors in the data must not get **past** the parser.

## The Idea: A Warehouse, a Proofreader and an Inspector { #idea }

Imagine a warehouse where trucks full of boxes arrive every day.

- Before the warehouse opens, a **proofreader** reads the instructions for the workers. They notice: "it says 'take the box from shelf B-7' here, but there is no shelf B-7". The proofreader does not see today's boxes. They only check that the instructions agree with each other.
- At the gate stands an **inspector**. They open every box that arrives and compare it with the delivery note. Broken and foreign things are not let into the warehouse. They are put aside with a report: what exactly is wrong.
- Past the gate, the workers **do not check** the boxes a second time. They know: everything inside has passed inspection.

??? question "Think: which of them is `mypy` in Python, and which is Pydantic?"
    **`mypy` is the proofreader.** It reads the code before the run and looks for places where the code contradicts itself: a key that is not in the description of a news item, a forgotten "the value may be `None`" case.

    **Pydantic is the inspector at the gate.** It checks the real data at run time: is the headline too short, is the URL really from rbc.ua, is "14:19" a real time.

    The gate is the **trust boundary**: the place where "raw" data from outside becomes checked. One does not replace the other. The proofreader will not see a broken box, and the inspector will not fix an error in the instructions.

## What We Add { #what }

Two refactorings of the starting code:

1. **Type annotations.** These are hints in the code: what type a parameter or a result has. `mypy` reads them before the run.
2. **The Pydantic model `NewsItem`.** It checks the data at run time. Pydantic is the foundation of FastAPI, so this same model will also become the API response.

| What | Where | Chapter |
|---|---|---|
| annotations for all functions of the parser, `list[dict]` → `list[RawNews]` (`TypedDict`), `mypy` | `news_hub/parser.py`, `examples/` | [Python TypedDict and mypy: TypedDict vs Pydantic](type_hints_typeddict.md) |
| the model `NewsItem`: `Field`, `HttpUrl`, `Literal`, validators, `frozen`, JSON and JSON Schema | `news_hub/models.py` | [Pydantic Model Example: a News Item with Validators](newsitem_model.md) |
| `validate_news` and `Rejected`: checked ones separately, rejected ones with reasons; the snapshot through `TypeAdapter` | `news_hub/models.py`, `news_hub/snapshot.py` | [Python Data Validation: Keep Good Records, Report Bad Ones](trust_boundary.md) |
| `NewsItem` in the API: `response_model`, a report with `rejected`, `HttpUrl` in the body, the models `Stats` and `ScrapeReport` | `news_hub/api.py`, `store.py` | [FastAPI with Pydantic Models: Replace dict in Your API](newsitem_in_api.md) |

## Architecture: Before → After { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["step 1: dictionaries everywhere"]
        direction LR
        H0["HTML rbc.ua"] --> P0["parse_rbc_news<br>list of dict"] --> S0["NewsStore<br>dict as is"] --> U0["GET /api/news<br>junk, KeyError, object without fields"]
    end
    subgraph NEW ["step 2: a check at the boundary"]
        direction LR
        H1["HTML or snapshot"] --> P1["parser.py, snapshot.py<br>list of RawNews"] --> V["models.py<br>NewsItem, validate_news"]
        V -- "rejected + reasons" --> R["Rejected → report"]
        V -- "checked" --> OK["NewsStore → GET /api/news<br>list of NewsItem"]
    end
    OLD --> NEW

    class H0,H1,P1 step
    class P0,S0,U0 error
    class V warning
    class R error
    class OK success
```

Read the diagram as the path of one news item:

- **The trust boundary.** Everything that came from outside (HTML, a file, the body of an HTTP request) is "raw": `RawNews`, only strings. The check happens **once**, in `NewsItem`. After that the code works with guarantees.
- **Two tools, two moments.** `mypy` catches errors in the *code* before the run. Pydantic catches errors in the *data* at run time.
- **Nothing is lost silently.** `validate_news` returns not only the checked news but also the rejected ones with reasons.

??? question "Think: why does the check stand right after the parser and not in `GET /api/news`, where the news goes out to Taras?"
    Because there will be many places that use the news: the API, the database (step 3), the bot (step 9). There would be just as many checks, and each could be a little different. And in step 1 we saw what happens when the store has already accepted a crooked dictionary: a `500` on a filter. One check at the entrance, and all the next steps already get a `NewsItem`. Like the warehouse workers past the gate: they do not need to know the inspection rules, it is enough to know that there was an inspection.

## Files of the Step { #files }

| File | What is in it | New? |
|---|---|---|
| [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/parser.py) | `parse_rbc_news` with annotations, `RawNews` (`TypedDict`), two parsing strategies as separate functions | changed |
| [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py) | `NewsItem`, `Rejected`, `validate_news`, the dictionaries `CATEGORIES` and `LANGS` | new |
| [`news_hub/snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/snapshot.py) | `load_snapshot` — the snapshot through `TypeAdapter(list[RawNews])` | changed |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/api.py) | `response_model=list[NewsItem]`, `ScrapeReport`, `Stats`, `pages: list[HttpUrl]` with a validator | changed |
| [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/store.py) | `NewsStore` stores `NewsItem`; `guess_lang` and `guess_source` are no longer needed | changed |
| [`news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/scraper.py) | `PageResult` and `ScrapeOutcome` are Pydantic models, the news is `list[RawNews]` | changed |
| [`examples/before_dict.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/before_dict.py), [`after_typed.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/examples/after_typed.py) | the same errors with `dict` and with types — what `mypy` sees | new |
| [`tests/test_models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/tests/test_models.py) | tests of the model: fields from the URL, a subdomain, `None`, wrong values, `frozen`, `validate_news`, the snapshot | new |
| [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/tests/test_api.py) | API tests; the pains of step 1 are turned around: the `NewsItem` schema in `/docs`, the language from the parsed URL | changed |

## Reading Order { #reading-order }

1. [Python TypedDict and mypy: TypedDict vs Pydantic](type_hints_typeddict.md) — what is really in the data, `RawNews`, what `mypy` sees and what it does not.
2. [Pydantic Model Example: a News Item with Validators](newsitem_model.md) — fields, constraints, validators, `ValidationError`, JSON Schema.
3. [Python Data Validation: Keep Good Records, Report Bad Ones](trust_boundary.md) — `validate_news`, `Rejected`, the snapshot through `TypeAdapter`, tests.
4. [FastAPI with Pydantic Models: Replace dict in Your API](newsitem_in_api.md) — the model in the response, a report with the rejected ones, `HttpUrl` in the body; the pains of step 1 are closed.
5. [Checkpoint](checkpoint.md) — verification, practice, self-check, what Pydantic will not solve.

Theory for this step: [Part III. Types and Pydantic](../../02_typing_and_pydantic/README.md).

## Running It { #run }

From the step folder `steps/02_typing_pydantic`:

```bash
pip install -r requirements.txt
pytest -q                   # 25 passed
mypy --strict news_hub      # Success: no issues found in 7 source files
fastapi dev                 # → http://127.0.0.1:8000/docs
python -c "from news_hub.snapshot import load_snapshot; from news_hub.models import validate_news; print([len(x) for x in validate_news(load_snapshot())])"
```

??? question "Think: the last command prints a list of two numbers. What are these numbers, if `validate_news` returns the checked and the rejected news?"
    It prints `[168, 0]`: 168 checked news items and 0 rejected. The starting parser collected correct news. But now this is not an assumption, it is a fact checked by code.

A fresh feed works when `www.rbc.ua` is reachable from your network. We do not show the output here: it depends on what is on the site today.

```python
import requests
from news_hub.parser import parse_rbc_news
from news_hub.models import validate_news

html = requests.get("https://www.rbc.ua/ukr/news/", headers={"User-Agent": "EduScraper/1.0"}, timeout=15).text
valid, rejected = validate_news(parse_rbc_news(html))
```

`requests` is not in the `requirements.txt` of the step. Install it separately (`pip install requests`) if you want to try.

## What Next { #next }

Start with the chapter [Python TypedDict and mypy: TypedDict vs Pydantic](type_hints_typeddict.md) and follow the [reading order](#reading-order); the [checkpoint](checkpoint.md) closes the step. And after the step, here is what comes next.

After this step the service trusts only checked data, and `/docs` describes a news item down to the field. One weakness from step 1 remains: after a restart the store is empty. [Step 3. The Database: SQLAlchemy and Alembic](../03_sqlalchemy_alembic/index.md) will replace `NewsStore` with a database that has the same methods — and the same `NewsItem` model will become the boundary between the database and the API.

**Official documentation:** [Python Types Intro](https://fastapi.tiangolo.com/python-types/) — type annotations; [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — validation and serialization.
