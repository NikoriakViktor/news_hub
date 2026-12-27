---
title: "Python Data Validation: Keep Good Records, Report Bad Ones"
description: "How to validate a list of records with Pydantic without stopping at the first error: good ones kept, rejected ones with reasons, TypeAdapter for JSON."
---

# Python Data Validation: Keep Good Records, Report Bad Ones

**In short.** Check outside data once, at the entrance: pass every record through a Pydantic model, keep the correct ones and put the rejected ones aside with a reason. Catch only `ValidationError`, because other exceptions mean a bug in the code. After that the program works only with checked objects.

> Step 2 · chapter 3 of 4. Code: [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/models.py), [`news_hub/snapshot.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/snapshot.py), [`tests/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic/tests).
> Theory: [Pydantic ValidationError: loc, msg, type and How to Handle](../../02_typing_and_pydantic/validation_error.md), [Validators](../../02_typing_and_pydantic/validators.md).

> **What you will take away from this chapter.** You will check not one news item but a whole list, and you will lose nothing: good news goes on, bad news goes separately, with reasons. You will also check the snapshot file itself through `TypeAdapter`, see where the trust boundary still has a hole, and pin everything down with tests.

## Story: A Parser That Broke Unnoticed { #story }

Imagine: News Hub has been working for a month. Every morning the parser collects the feed, and the dashboard shows the news. One day rbc.ua changes the markup of the page. Now half of the links give `Читати далі` ("Read more") instead of a headline, and the time is in a new format.

What will the team see? It depends on how the code behaves with bad news. If it throws it away quietly, the dashboard just gets emptier. Nobody notices that the parser broke until someone asks: "Why has there been so little news for a week already?"

`NewsItem` can check **one** news item. But what about a whole list where some of the news is bad? At the end of the chapter you will see how `validate_news` [makes every rejected news item visible](#result), together with what exactly is wrong with it.

## The Idea: A Quality Control Department { #idea }

At a factory, a quality inspector stands at the end of the conveyor. When a part is defective, the inspector can do one of three things:

1. **Throw it in the bin** and tell nobody. The conveyor runs, but nobody knows that the machine has started to spoil every second part.
2. **Stop the whole conveyor** at the first defective part. The good parts behind it do not get to the warehouse either.
3. **Put it aside into a separate box with a tag**: "crack, wrong size". The good parts go on, and an engineer sees the box of defects and the reasons.

??? question "Think: which of the three options corresponds to the code `try: ... except: continue`, and which to code without any `try`?"
    `try: … except: continue` is option 1, the bin. The bad news item disappears without a trace.

    Code without `try` is option 2. The very first `ValidationError` stops the processing, and all the good news after it is lost too.

    We need option 3: a box with tags.

## The Task: No Bin and No Stop { #task }

`NewsItem` can check **one** news item. But the parser returns dozens of them, and some may be bad. What to do with them?

- Skip them silently (`try: … except: continue`), and nobody finds out that the parser broke when the site changed its markup.
- Crash on the first bad one, and lose all the good ones.

We need a third way: the checked ones separately, the rejected ones separately **with reasons**. A rejected item can be shown, written to a log or counted. And any source of "raw" news can be checked the same way, including the snapshot file.

Let's see what the "bin" looks like in practice. Two real news items from the snapshot and one broken one:

```python
from news_hub.models import NewsItem
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
kept = []
for raw in raw_news[:2] + [broken]:
    try:
        kept.append(NewsItem.from_raw(raw))
    except Exception:
        continue
print("збережено:", len(kept))
```

??? question "Think: what will this code print? And what will you learn from this output about the broken news item?"
    ```text
    збережено: 2
    ```

    The line `збережено: 2` means "saved: 2". And nothing else. Neither that the item existed, nor what was wrong with it. Three problems in one news item (headline, domain, time) disappeared without a trace. That is exactly what we have to fix.

## Change 1: `validate_news` and `Rejected` { #validate-news }

!!! tip "Interactive diagram"
    [From HTML to NewsItem: checked news and rejected](../../interactive/parser_validation_flow.html){ target=_blank }

The parser screens out only links that are definitely not news (text shorter than 10 characters: menu items like `Новини`, "News"). Everything else is checked by `NewsItem`, and `validate_news` splits the result into two piles.

The "tag" for a rejected news item is also a Pydantic model, `Rejected`. It has two fields: what arrived (`raw`) and why it was not accepted (`errors`).

```python title="news_hub/models.py — Rejected і validate_news"
class Rejected(BaseModel):
    """A news item that did not pass the check, and why."""
    raw: RawNews
    errors: list[str]


def validate_news(raw_items: list[RawNews]) -> tuple[list[NewsItem], list[Rejected]]:
    """Splits raw news into checked and rejected ones — nothing is lost silently."""
    valid: list[NewsItem] = []
    rejected: list[Rejected] = []
    for raw in raw_items:
        try:
            valid.append(NewsItem.from_raw(raw))
        except ValidationError as error:
            messages = [f"{'.'.join(map(str, e['loc'])) or 'item'}: {e['msg']}" for e in error.errors()]
            rejected.append(Rejected(raw=raw, errors=messages))
    return valid, rejected
```

Line by line:

1. **`valid` and `rejected`** are two empty piles at the start.
2. **`for raw in raw_items`** — we try to turn every raw news item into a `NewsItem`.
3. **`try: valid.append(...)`** — it worked: the item goes to the pile of checked ones.
4. **`except ValidationError as error`** — it did not work: we turn each error into a short string "field: explanation".
5. **`rejected.append(Rejected(...))`** — we put the raw item into the second pile together with the list of reasons.
6. **`return valid, rejected`** — we return both piles.

Each notation in detail:

| Notation | What it means |
|---|---|
| `-> tuple[list[NewsItem], list[Rejected]]` | the function always returns two parts; mypy will not let you forget the second one |
| `except ValidationError` | we catch **only** validation errors; another exception (a bug in the code) is not masked |
| `'.'.join(map(str, e['loc']))` | the path to the field: `title`, and for nested ones `raw.url`; an empty `loc` (an error of the whole model) → `item` |
| `Rejected(raw=raw, …)` | the raw data is kept as it is: you can see *what exactly* arrived |
| `raw: RawNews` in a Pydantic model | a `TypedDict` can be a field of a model: Pydantic checks its keys too |

??? question "Think: why `except ValidationError` and not just `except Exception`? What would change?"
    A `ValidationError` is an expected event: bad data arrived. Any other exception is a bug in our code, for example a typo in `from_raw`. With `except Exception` such a bug would land in the pile of "rejected news" and look like a problem with the data. But it has to fail loudly so that it gets fixed.

??? question "Think: `loc` is a tuple, for example `('title',)`. Why `'.'.join(map(str, ...))` and not simply `e['loc'][0]`?"
    Because `loc` can be longer. For nested data it is a path: `('raw', 'url')` becomes `raw.url`. For lists the path contains numbers (indexes), so `map(str, ...)` turns everything into strings first. And if `loc` is empty (an error of the whole model, not of one field), `or 'item'` gives at least some name.

Step by step, on two real news items from the snapshot and one broken one:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. input: list of RawNews"]
        direction LR
        I1["Реформа ЗСУ"] ~~~ I2["У Путіна заявили…"] ~~~ I3["Коротко<br>example.com · 25:99"]
    end
    subgraph S2 ["2. for each: NewsItem.from_raw"]
        direction LR
        T1["ValidationError?"]
    end
    subgraph S3 ["3. sorting"]
        direction LR
        Y1["no → valid<br>2 NewsItem"] ~~~ N1["yes → Rejected<br>raw + 3 reasons"]
    end
    subgraph S4 ["4. result"]
        direction LR
        R1["tuple: valid, rejected<br>2 and 1"]
    end
    S1 --> S2 --> S3 --> S4

    class I1,I2,I3 step
    class T1 decision
    class Y1 success
    class N1 error
    class R1 warning
```

## The Solution: The Whole Snapshot and Broken Data { #result }

Now let's run the whole snapshot through `validate_news`, and then the same three news items that disappeared in the "bin":

```python
from collections import Counter

from news_hub.models import validate_news
from news_hub.snapshot import load_snapshot

raw_news = load_snapshot()
valid, rejected = validate_news(raw_news)
print("перевірених:", len(valid), "| відхилених:", len(rejected))
print(Counter((n.source, n.lang, n.category) for n in valid))
print("без часу публікації:", sum(n.published_time is None for n in valid))

broken = {"title": "Коротко", "url": "https://example.com/ukr/news/x.html",
          "category": "", "description": "", "datetime": "25:99"}
valid, rejected = validate_news(raw_news[:2] + [broken])
print(len(valid), "перевірених;", rejected[0].errors)
```

??? question "Think: the starting parser worked for months. How many news items of the snapshot will the check reject? And what is visible now about the broken item?"
    ```text
    перевірених: 168 | відхилених: 0
    Counter({('rbc.ua', 'ru', 'Новини'): 137, ('rbc.ua', 'uk', 'Новини'): 30, ('auto.rbc.ua', 'ru', 'Новини'): 1})
    без часу публікації: 31
    2 перевірених; ['title: String should have at least 10 characters', 'url: Value error, очікуємо новину з rbc.ua', 'published_time: Input should be in a valid time format, hour value is outside expected range of 0-23']
    ```

    In this output, `перевірених` means "checked", `відхилених` "rejected", `без часу публікації` "without publication time", and `очікуємо новину з rbc.ua` "we expect a news item from rbc.ua".

    None. And the broken item has not disappeared now: it lies in `rejected` with all three reasons.

The whole snapshot passed the check: the starting parser collected correct news. But now this is **proven** by code and by the test `test_snapshot_is_valid`, not assumed. And the 31 news items without a time are the same 31 with an empty `datetime` from [chapter 1](type_hints_typeddict.md#task): now it is `None`, and `mypy` forces you to handle it.

That is the solution of the story. When rbc.ua changes its markup, dozens of records with the same reason will appear in `rejected`, and that is visible at once. The dashboard will not get empty silently any more.

`Rejected` is a model too, so you can return it as JSON:

```python
_, rejected = validate_news([{"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/x.html",
                              "category": "", "description": "", "datetime": ""}])
print(rejected[0].model_dump())
```

```text
{'raw': {'title': 'Коротко', 'url': 'https://www.rbc.ua/ukr/news/x.html', 'category': '', 'description': '', 'datetime': ''}, 'errors': ['title: String should have at least 10 characters']}
```

## Change 2: The Snapshot Is Checked Too — `TypeAdapter` { #type-adapter }

We agreed: everything that came from outside is "raw". And the snapshot file — is it from outside or not?

??? question "Think: the file `rbc_news_snapshot.json` is in our own repository. Can we trust it without a check?"
    Better not. The snapshot is also data from outside: the file can be edited by hand or saved by another version of the parser. If a key disappears from it or a number appears instead of a string, it is better to learn about it at load time, not somewhere far away in the code.

You can check a dictionary with described keys without a model, too. Pydantic can check a `TypedDict` through **`TypeAdapter`** — a wrapper that makes a check out of any type (not only of a model). This is how `snapshot.py` checks the structure of the file before passing it on:

```python title="news_hub/snapshot.py"
SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "rbc_news_snapshot.json"
_RAW_LIST = TypeAdapter(list[RawNews])       # a TypedDict can also be checked with Pydantic


def load_snapshot(path: Path = SNAPSHOT) -> list[RawNews]:
    """A JSON file → a list of RawNews; a wrong file structure gives a ValidationError."""
    return _RAW_LIST.validate_python(json.loads(path.read_text(encoding="utf-8")))
```

Two details of this code:

- `TypeAdapter(list[RawNews])` is created **once** at module level: building the validation schema is more expensive than the check itself.
- `SNAPSHOT` is computed from the file `snapshot.py`, not from the current folder: `load_snapshot()` works no matter where the code is run from.

Now let's spoil the file: remove the key `description` and write a number instead of a string into `datetime`.

```python
import json, tempfile
from pathlib import Path

from pydantic import ValidationError

from news_hub.snapshot import load_snapshot

bad = Path(tempfile.mkdtemp()) / "bad.json"
bad.write_text(json.dumps([{"title": "Заголовок новини", "url": "https://www.rbc.ua/ukr/news/a.html",
                            "category": "", "datetime": 1419}]), encoding="utf-8")
try:
    load_snapshot(bad)
except ValidationError as error:
    print(error.error_count(), "помилки")
    for e in error.errors():
        print("  ", e["loc"], "→", e["msg"])
```

??? question "Think: how many errors will there be? And what does `loc` start with if the error is in the first element of the list?"
    ```text
    2 помилки
       (0, 'description') → Field required
       (0, 'datetime') → Input should be a valid string
    ```

    The line `2 помилки` means "2 errors". `loc` now starts with the index in the list: `(0, 'description')` is record zero, key `description`.

??? question "Think: will `load_snapshot` reject a news item with the headline `Коротко` or from the domain example.com?"
    No. For `RawNews` only the **shape** and the types are checked: all keys are in place and all values are strings. The rules of a news item (headline length, domain) are the job of `NewsItem`. These are two different levels of checking: first "is this a record of the needed shape at all", then "is this a good news item".

## Architecture: The Trust Boundary { #architecture }

Let's put it all together. This is how data goes through the boundary and what happens to it further in the book:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph BEFORE ["step 1: dictionaries everywhere"]
        direction LR
        H0["HTML rbc.ua"] --> P0["parse_rbc_news<br>list of dict"] --> U0["NewsStore, GET /api/news<br>junk, KeyError"]
    end
    subgraph AFTER ["step 2: a check at the boundary"]
        direction LR
        H1["HTML or snapshot"] --> P1["parse_rbc_news<br>list of RawNews"] --> V["NewsItem<br>validate_news"]
        V -- "rejected + reasons" --> R["Rejected"]
        V -- "checked" --> OK["only NewsItem from here"]
    end
    subgraph NEXT ["next steps"]
        direction LR
        A["API, this step"] ~~~ D["database, step 3"] ~~~ G["LLM, step 7"] ~~~ B["bot, step 9"]
    end
    BEFORE --> AFTER --> NEXT

    class H0,H1,P1 step
    class P0,U0 error
    class V warning
    class R error
    class OK,A,D,G,B success
```

- **The trust boundary.** Everything that came from outside (HTML, a file, a request body) is "raw" (`RawNews`, only strings). The check happens **once**, in `NewsItem`. After that the code works with guarantees: `url` is a real URL from rbc.ua, `lang` is `"uk"` or `"ru"`, `published_time` is a `time` or `None`.
- **Two tools, two moments.** `mypy` catches errors in the *code* before the run; Pydantic catches errors in the *data* at run time. One does not replace the other.
- **The model is a contract.** The API ([next chapter](newsitem_in_api.md)), the database ([step 3](../03_sqlalchemy_alembic/index.md)), the LLM ([step 7](../07_llm_api/index.md)) and the bot ([step 9](../09_telegram_bot/index.md)) will receive a `NewsItem`, not a dictionary: change the model, and mypy and the tests will show all the places this touched.

## The Boundary Is Not Perfect Yet { #not-yet }

The `only_rbc` check is `url.host.endswith("rbc.ua")`: "the domain ends with rbc.ua". It lets subdomains through (`auto.rbc.ua`, as it should). And what else ends with these letters?

```python
NewsItem.model_validate({"title": "Заголовок для перевірки", "url": "https://fakerbc.ua/ukr/news/x.html"})
```

??? question "Think: the domain `fakerbc.ua` is a foreign one. Will the model reject it?"
    No, the news item is created without an error:

    ```text
    NewsItem(title='Заголовок для перевірки', url=HttpUrl('https://fakerbc.ua/ukr/news/x.html'), source='fakerbc.ua', lang='uk', category='Новини', published_time=None)
    ```

    `fakerbc.ua` ends with `rbc.ua`. The check looks at the letters, not at the boundary between the parts of the domain.

While the data comes only from our parser, this is not a disaster. But in the API the same rule guards `pages` in `POST /api/scrape`, and the client sends addresses there. Then it is already a hole — branch coverage of the tests will find it in [step 5](../05_api_testing/index.md).

## Tests and mypy { #tests }

Everything we checked by hand is pinned down with tests. A test is the same experiment that runs automatically after every change. If someone ever breaks the derivation of the category or `frozen`, a test will fail.

| Test | What it pins down |
|---|---|
| `test_fields_derived_from_url` | `source`, `lang`, `category` from the URL; `"14:19"` → `time` |
| `test_subdomain_is_parsed_not_replaced` | `auto.rbc.ua` → `source="auto.rbc.ua"`, and not a spoiled category |
| `test_empty_time_is_none` | `datetime=""` → `published_time is None` |
| `test_invalid_values` (4 cases) | a short headline, a foreign domain, not a URL, `25:99` — the error is exactly in the needed field |
| `test_model_is_frozen` | assignment → `ValidationError` |
| `test_validate_news_keeps_rejected` | one checked, one rejected with the reason `title:` |
| `test_snapshot_is_valid` | the whole snapshot: `(168, 0)` |
| `test_containers_strategy`, `test_links_strategy_splits_time` | both strategies of the parser on demo markup |

??? question "Think: `test_invalid_values` has 4 cases, and `fakerbc.ua` is not among them. Why are all tests green although the hole from the previous section exists?"
    Tests check only what is written in them. The case "a foreign domain that ends with rbc.ua" is not among them, so there is nothing to fail. Green tests mean "what is described works", not "there are no errors". That is why a measurement of branch coverage appears in step 5.

```text
$ pytest -q -p no:cacheprovider
.........................                                                [100%]
25 passed in 1.03s
$ mypy --strict news_hub
Success: no issues found in 7 source files
```

Twelve of the 25 tests are about the model and the parser; the rest check the API. The run time depends on the machine.

## Summary and Rule { #rule }

1. Bad data must neither be thrown away silently nor be allowed to stop the processing. `validate_news` separates: the checked ones apart, the rejected ones apart with reasons.
2. Catch only `ValidationError`: other exceptions are bugs in the code, and they must fail loudly.
3. The snapshot file is also data from outside. `TypeAdapter` checks the shape of any type, including `list[RawNews]`, without a separate model.
4. The trust boundary is the one place where "raw" becomes checked. Further on, only `NewsItem` travels through the project.
5. The boundary may have holes (`fakerbc.ua`), and green tests will not show them until you write a test for exactly that case.

!!! tip "Rule"
    Data from outside is "raw". Check it **once** at the entrance, and pass only models further. And do not throw away silently what did not pass the check: return it together with the reasons, so that it can be seen and fixed.

## Check Yourself { #questions }

1. What does `validate_news([])` return?
2. The parser returned 50 news items, and `validate_news` gave `(10, 40)`. What does this most likely mean, and where do you look for the cause?
3. Someone wrote `raw["titel"]` in `from_raw`. What happens to `validate_news`, and why is that good?
4. Why is `TypeAdapter(list[RawNews])` created at module level and not inside `load_snapshot`?

??? success "Answers"

    1. `([], [])` — two empty piles. The function always returns both parts.
    2. That the site changed its markup or format and the parser started to collect the wrong things. The reasons are in `rejected[i].errors`: if most of them have the same field, start with it.
    3. There will be a `KeyError`, not a `ValidationError`. `except ValidationError` does not catch it, so `validate_news` fails at once. This is good: a bug in the code will not hide among the "rejected news".
    4. Building the validation schema is more expensive than the check itself. At module level it happens once, not on every call.

## Reference { #reference }

Copies of the tables from the chapter for a quick search.

| Notation | What it means |
|---|---|
| `-> tuple[list[NewsItem], list[Rejected]]` | the function always returns two parts |
| `except ValidationError` | we catch **only** validation errors |
| `'.'.join(map(str, e['loc']))` | the path to the field; an empty `loc` → `item` |
| `Rejected(raw=raw, …)` | the raw data is kept as it is |
| `raw: RawNews` in a Pydantic model | a `TypedDict` can be a field of a model |
| `TypeAdapter(list[RawNews])` | a type check without a model; create it once at module level |

## What Next { #next }

Types guard the code, the model guards the data, and the trust boundary loses nothing. But so far all of this lives inside Python: Taras sees the same `GET /api/news` as in step 1. The next chapter is [FastAPI with Pydantic Models: Replace dict in Your API](newsitem_in_api.md): the model becomes the response of the service, and the pains of step 1 are closed one by one.

**Official documentation:** [Pydantic: Models](https://pydantic.dev/docs/validation/latest/concepts/models/) — validation and serialization; [Pydantic: Validators](https://pydantic.dev/docs/validation/latest/concepts/validators/) — your own rules.
