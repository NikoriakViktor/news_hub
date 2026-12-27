---
title: "Pydantic Practice Exercises: Change the Model Yourself"
description: "Pydantic and mypy practice: checking the project, common errors explained, exercises that change the model, self-check questions and what Pydantic cannot do."
---

# Pydantic Practice Exercises: Change the Model Yourself

**In short.** To practise Pydantic, run the project tests, study the common errors and change the model yourself: add a field or a rule and see what breaks. Remember the main thing: `mypy` checks the code before it runs, and Pydantic checks the data at run time.

> **What you will take away from this page.** You will make sure the step works on your machine, work through typical errors as small investigations, change the model yourself and check whether you can explain every decision of the step in your own words. For every question, first answer on your own and then open the hint.

## Check That the Step Works { #check }

Before changing anything, you need to know that the starting point works. Otherwise you will not tell your own error from one that was there before you.

From the folder `steps/02_typing_pydantic` run three commands: the tests, the type check and the check of the whole snapshot.

??? question "Think: which three results do you expect if all is well? How many tests, what will `mypy` say, and what will the last command print?"
    ```text
    $ pytest -q -p no:cacheprovider
    .........................                                                [100%]
    25 passed in 1.25s
    $ mypy --strict news_hub
    Success: no issues found in 7 source files
    $ python -c "from news_hub.snapshot import load_snapshot; from news_hub.models import validate_news; print([len(x) for x in validate_news(load_snapshot())])"
    [168, 0]
    ```

    25 tests: 10 for the model and `validate_news` (fields from the URL, a subdomain, an empty time, four wrong values, `frozen`, rejected ones, the whole snapshot), 2 for the two strategies of the parser, 13 for the API, among them two that turn around the pains of step 1 (`test_docs_know_news_fields`, `test_lang_from_parsed_url_not_substring`). `mypy --strict` now passes all 7 files of the package — in step 1 it found 21 errors. `[168, 0]` means 168 checked news items and 0 rejected. The run time depends on the machine.

## Checklist { #checklist }

Each item is not only "it ran" but also "I can explain why".

- [ ] `pytest -q` → `25 passed`, `mypy --strict news_hub` → `Success: no issues found in 7 source files`.
- [ ] In `/docs` the response of `GET /api/news` is an array of `NewsItem` with fields, not an "object".
- [ ] `POST /api/scrape` with a scraper that returned `Коротко` gives a `news_valid` smaller than `news_found` and a reason in `rejected`.
- [ ] `mypy examples/before_dict.py` is silent, while `mypy examples/after_typed.py` finds 2 errors — and you can explain why.
- [ ] `NewsItem.from_raw(...)` for a news item from `auto.rbc.ua` gives `source='auto.rbc.ua'`, `lang='ru'`, `category='Новини'`.
- [ ] A broken news item (`"Коротко"`, `example.com`, `25:99`) gives **one** `ValidationError` with three errors.
- [ ] `validate_news(load_snapshot())` → 168 checked, 0 rejected; 31 without a publication time.
- [ ] You can explain why it is `model_validator(mode="before")` and not `mode="after"`.
- [ ] You can explain what `mypy` checks and what Pydantic checks, and why you need both.

## Typical Errors { #mistakes }

When something does not work, the error message is the first hint, not a verdict. First a few investigations, then a table of all known cases.

### Case 1: "No Module", Although It Is Right There { #mistake-import }

You saved your experiment to the file `probe.py` in another folder and run it like this: `python path/to/probe.py`. The current folder is `steps/02_typing_pydantic`, and the package `news_hub` lies right in it.

??? question "Think: will Python find `news_hub`?"
    No:

    ```text
    ModuleNotFoundError: No module named 'news_hub'
    ```

    When you run `python path/to/script.py`, Python looks for modules in the **folder of the script**, not in the current folder. The package `news_hub` is in the current one, so it is not visible.

    **How to work:** from the folder `steps/02_typing_pydantic` — a Python console, `python -c "…"` or `pytest` (`pytest.ini` has `pythonpath = .`).

### Case 2: `json.dumps` Could Not Handle the Model { #mistake-json }

You want to write a news item to a file and write `json.dumps(item.model_dump())`.

??? question "Think: what goes wrong? Hint: what is in the field `url` after `model_dump()`?"
    ```text
    TypeError: Object of type HttpUrl is not JSON serializable
    ```

    `model_dump()` keeps Python objects: `HttpUrl`, `datetime.time`. The `json` module does not know them. The fix: `item.model_dump(mode="json")`, or `item.model_dump_json()` right away.

### Case 3: An English News Item { #mistake-lang }

A news item `https://www.rbc.ua/eng/news/…` came in.

??? question "Think: which error will `validate_news` give, and in which field?"
    ```text
    ['lang: Field required']
    ```

    `derive_from_url` knows only `/ukr/` and `/rus/` (`LANGS`), so `lang` is not derived. This is intended: the model accepts only `uk`/`ru`. How to extend it is in the task [Change the example](#modify).

All known cases in one list:

| Symptom | Cause | What to do |
|---|---|---|
| `ModuleNotFoundError: No module named 'news_hub'` | the script was run not from the step folder, or `python path/to/script.py` (the folder of the script gets into `sys.path`, not the current one) | work from `steps/02_typing_pydantic`: a Python console, `python -c "…"` or `pytest` (`pytest.ini` has `pythonpath = .`) |
| `PydanticUserError: Please use typing_extensions.TypedDict instead of typing.TypedDict on Python < 3.12.` | `TypedDict` imported from `typing` on Python 3.10–3.11 | `from typing_extensions import TypedDict`, as in `parser.py` |
| <code>error: Item "None" of "time &#124; None" has no attribute "hour"  [union-attr]</code> | `published_time` may be `None` (31 news items of the snapshot) | first `if item.published_time is not None:` |
| `error: Missing type arguments for generic type "dict"  [type-arg]` | `mypy --strict` does not accept a "bare" `dict` | `dict[str, str]` or, better, `TypedDict` |
| `Instance is frozen` | assignment to a field of a model with `frozen=True` | create a new model; `model_copy(update={...})` works too, but **does not check** the new values |
| `TypeError: Object of type HttpUrl is not JSON serializable` | `json.dumps(item.model_dump())` | `item.model_dump(mode="json")` or `item.model_dump_json()` |
| `lang: Field required` for `https://www.rbc.ua/eng/news/…` | `derive_from_url` knows only `/ukr/` and `/rus/` (`LANGS`), so `lang` is not derived | this is intended: the model accepts only `uk`/`ru`; how to extend it: [Change the example](#modify) |

## Practice { #practice }

### A Worked Example: `model_validator(mode="before")` { #worked-example }

The HTML has neither a language nor a category, but the URL has them: `https://www.rbc.ua/ukr/news/…`. `derive_from_url` gets the **raw** dictionary before the fields are checked and completes it:

1. `urlsplit(url)` splits the URL into parts: `hostname` → `www.rbc.ua`, `path` → `/ukr/news/…`;
2. `source` is the domain without `www.`;
3. the first part of the path → `lang` through `LANGS = {"ukr": "uk", "rus": "ru"}`;
4. the second → `category` through the dictionary `CATEGORIES` from the first prototype of the aggregator;
5. `derived | {…}` — values that arrived non-empty have priority over the derived ones.

Apply these five steps to three addresses:

```python
from news_hub.models import NewsItem

for url in ["https://www.rbc.ua/ukr/news/budget-1.html",
            "https://auto.rbc.ua/rus/news/speka-1778085857.html",
            "https://www.rbc.ua/ukr/economic/hryvnia-2.html"]:
    news = NewsItem.model_validate({"title": "Заголовок для перевірки", "url": url})
    print(news.source, news.lang, news.category)
```

??? question "Think: write down three lines `source lang category` on paper before you open this."
    ```text
    rbc.ua uk Новини
    auto.rbc.ua ru Новини
    rbc.ua uk Економіка
    ```

    The subdomain `auto.` stayed in `source`, because `www.` is removed only as a prefix. The section `economic` was found in `CATEGORIES`.

??? question "Think: why `mode="before"` here? What would happen with `mode="after"`?"
    `mode="before"` because at this stage there are no fields `source`, `lang`, `category` yet: after the check of the fields (`mode="after"`) a model without them would simply not be created.

And if a value was passed explicitly, it wins over the derived one, and it goes through the same type check:

```python
NewsItem.model_validate({"title": "Заголовок для перевірки", "url": "https://www.rbc.ua/ukr/news/x.html", "lang": "en"})
```

??? question "Think: the URL gives `uk`, and `en` is passed explicitly. What happens?"
    ```text
    1 validation error for NewsItem
    lang
      Input should be 'uk' or 'ru' [type=literal_error, input_value='en', input_type=str]
    ```

    The explicit `en` beat the derived `uk` but did not pass `Literal["uk", "ru"]`. Priority does not cancel the checks.

### Change the Example { #modify }

1. rbc.ua has English pages too (`/eng/news/…`). Add `"eng": "en"` to `LANGS` and `"en"` to the `Literal` of the field `lang`. Check that `mypy --strict` does not complain and that a news item from `/eng/` gets `lang="en"`.

    ??? question "Think: what happens if you change only `LANGS` and leave the `Literal` in the field as it is?"
        `mypy` will remind you of the second half: the annotation `dict[str, Literal["uk", "ru"]]` does not let the new value in.

        ```text
        news_hub/models.py:21: error: Dict entry 2 has incompatible type "str": "Literal['en']"; expected "str": "Literal['uk', 'ru']"  [dict-item]
        ```

        That is what the annotation on `LANGS` is for: it ties the dictionary to the field, and you cannot forget one of the two places.

2. A headline in capital letters only is clickbait. Add a `field_validator("title")` that rejects a headline where `title.isupper()`. Add a test to `tests/test_models.py`: the error must be in the field `title`.

### Try It Yourself: A Model of the Parsing Report { #scrape-report }

Describe a model `ParseReport` — a report about parsing one page:

- `source: HttpUrl` — which page was parsed;
- `scraped_at: datetime` — when; by default now (`Field(default_factory=…)`);
- `items: list[NewsItem]`, `rejected: list[Rejected]`;
- a `@computed_field` `total` — how many news items there are in all (checked + rejected).

**Acceptance criteria:** `ParseReport(source=…, items=valid, rejected=rejected).model_dump()` contains `total` (`168` for the snapshot); a wrong `source` gives a `ValidationError`; `mypy --strict` is clean.

??? question "Think: why does `scraped_at` need `default_factory` and not just `= datetime.now()`?"
    `= datetime.now()` is computed **once**, when Python reads the class. Then all reports would get the same time. `default_factory` is a function that Pydantic calls again for every new object.

!!! note "`@computed_field` and mypy"
    mypy does not understand `@computed_field` over `@property`: `error: Decorators on top of @property are not supported  [prop-decorator]`. Pydantic advises silencing exactly this code: `@computed_field  # type: ignore[prop-decorator]`. More about `computed_field` is [in the theory](../../02_typing_and_pydantic/validators.md).

In the `api.py` of this step, `POST /api/scrape` returns a `ScrapeReport` — with counters, the collection time and only five rejection reasons instead of full lists ([FastAPI with Pydantic Models: Replace dict in Your API](newsitem_in_api.md#report)). Compare it with your model: which is more convenient for an API client, and why does the report not return all the news?

### Find the Bug { #find-bug }

This is how someone determines the category of a news item, parsing the URL as a string:

```python
url = "https://auto.rbc.ua/rus/news/speka-pislya-holodiv-ryatuemo-vid-rizikiv-1778085857.html"

url_parts = [p for p in url.replace("https://www.rbc.ua", "").split("/") if p]
category_map = {"news": "Новини", "economic": "Економіка", "politics": "Політика"}
raw_cat = url_parts[1] if len(url_parts) > 1 else (url_parts[0] if url_parts else "")
print(url_parts[:3], "→", category_map.get(raw_cat, raw_cat.capitalize() or "Загальні"))
```

??? question "Think: go through the code in your head. What will `replace` remove for this address, and what ends up in `url_parts[1]`?"
    ```text
    ['https:', 'auto.rbc.ua', 'rus'] → Auto.rbc.ua
    ```

The URL is real, from the snapshot. Why is the category `Auto.rbc.ua`?

??? success "Answer"

    `url.replace("https://www.rbc.ua", "")` parses the URL **as a string**: it works only for one exact domain. For the subdomain `auto.rbc.ua` the replacement removes nothing, `split("/")` gives `['https:', 'auto.rbc.ua', 'rus', …]`, and the domain becomes the "category". The error is silent: no exception, only wrong data in the dashboard.

    `NewsItem` parses a URL as a URL: `urlsplit` gives `hostname` and `path` separately, so the subdomain affects nothing — see the [worked example](#worked-example): `auto.rbc.ua ru Новини`. The test `test_subdomain_is_parsed_not_replaced` pins this behaviour down.

    The rule: parse structured data (URLs, dates, JSON) with a library, not with `replace`/`split`.

## Summary { #summary }

The main ideas of the step:

1. `mypy` checks **code** before the run, Pydantic checks **data** at run time. You need both.
2. How precise `mypy` is depends on the description: `TypedDict`, `X | None` and `Literal` give it something to check.
3. A Pydantic model is either created checked or not created; a `ValidationError` names all violations together.
4. Data from outside is checked once, at the trust boundary; what is rejected is not lost but returned with reasons.

All the concepts of the step in one table:

| Concept | What to remember |
|---|---|
| Type annotations | hints: `def f(x: int) -> str`; Python does not check them at run time |
| `mypy` | checks types **before the run**; `--strict` is the strictest |
| <code>X &#124; None</code> | forces you to handle `None` |
| `Literal[...]` | only the allowed values |
| `TypedDict` | a dictionary with known keys: mypy catches typos; on Python < 3.12 from `typing_extensions` |
| Pydantic `BaseModel` | checks and converts data **at run time**; the error is a `ValidationError` with all fields |
| `Field(...)` | constraints: `min_length`, `max_length`, `ge`, `le`, `default_factory` |
| `field_validator` / `model_validator` | a rule for a field / for the whole object; `mode="before"` runs before the fields are checked |
| `model_config` | `str_strip_whitespace`, `frozen` |
| `model_dump()` / `model_dump(mode="json")` / `model_dump_json()` | model → a dictionary with Python objects / with JSON types / a JSON string |
| `model_json_schema()` | a description of the model for other programs, the basis of `/docs` in FastAPI |
| `response_model=list[NewsItem]` | FastAPI checks and filters the response with the model, and `/docs` shows its fields |
| `list[HttpUrl]` + `field_validator` in the body | an address error is a standard `422` with `loc`, not a hand-made `HTTPException` |
| `TypeAdapter` | a type check without a model: `list[RawNews]` |
| `validate_news` + `Rejected` | checked ones apart, rejected ones with reasons — nothing is lost silently |
| Trust boundary | data from outside is "raw"; check once at the entrance, after that only models |

## Self-Check { #self-check }

1. How does the check by `mypy` differ from the check by Pydantic? Can you manage with only one of them?
2. What does `TypedDict` give compared with `dict`?
3. Why `published_time: time | None` and not `time`?
4. Why is there a `model_validator(mode="before")` in `NewsItem` and not `mode="after"`?
5. Why does `validate_news` return the rejected news instead of just skipping them?
6. Why is parsing a URL with `replace`/`split` dangerous?
7. Why is it `except ValidationError` in `validate_news` and not just `except Exception`?

??? success "Answers"

    1. `mypy` checks **code** before the run; Pydantic checks **data** at run time. The code may be typed flawlessly while the data from the internet is anything at all, and the other way round, so you need both.
    2. mypy knows the keys and the types of the values: the typo `"titel"` is an error before the run (`TypedDict "RawNews" has no key "titel"`), not a `KeyError` in production.
    3. 31 news items of the snapshot have no time. `time | None` describes this honestly, and mypy forces you to handle `None`.
    4. `source`, `lang`, `category` do not come from the HTML — they have to be derived from the URL **before** the fields are checked, otherwise the model will not be created without its required fields.
    5. So that nothing is lost silently: the rejected ones can be counted and shown, and the parser can be fixed.
    6. It works only for an exact string match: a subdomain, `http://` instead of `https://`, query parameters, and the result quietly becomes wrong. `urlsplit` parses a URL by the standard.
    7. A `ValidationError` is an expected event: bad data. Any other exception is a bug in our code; `except Exception` would hide it among the "rejected news".

## What Pydantic Will Not Solve { #limits }

The step closed the five pains of step 1. But a model is not a magic wand, and saying honestly where its limit is matters as much as showing what it can do:

| Pydantic can | What Pydantic cannot do |
|---|---|
| check the shape and rules of **one** news item | find duplicates between news items or between runs — that is the job of the store (a unique `url` in the database, [step 3](../03_sqlalchemy_alembic/index.md)) |
| reject `25:99` and a headline of 7 characters | understand that a Russian headline lies under `/ukr/`: the model faithfully follows the rule "the language comes from the URL", even when the site is wrong. An LLM will detect the language from the text ([step 7](../07_llm_api/index.md)) |
| check that the domain ends with `rbc.ua` | know where the address really leads: `fakerbc.ua` passes, and DNS may point to an internal network. Protection against SSRF: [step 8](../08_security/index.md) |
| check the data **now** | keep it: after a restart the store is empty again — [step 3](../03_sqlalchemy_alembic/index.md) |
| say that a rule is broken | say that the rule is **right**: `min_length=10` is our decision, and tests (step 5) have to pin it down |

A model is a trust boundary, not the whole security and not the whole logic of an application.

## What Next { #next }

**Growth point.** Now the service trusts only checked data, and `/docs` describes a news item down to the field. One weakness from step 1 remains: after a restart all the news disappears. [Step 3. The Database: SQLAlchemy and Alembic](../03_sqlalchemy_alembic/index.md) will replace `NewsStore` with a database that has the same methods — and the same `NewsItem` will stand between the database and the API response.

**Official documentation:** [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — validation and serialization; [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/) — the response type and field filtering.
