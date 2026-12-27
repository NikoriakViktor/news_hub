---
title: "Python TypedDict and mypy: TypedDict vs Pydantic"
description: "Python TypedDict by example: why a plain dict guarantees nothing, how mypy finds a typo in a key, what X | None gives, and TypedDict vs Pydantic."
---

# Python TypedDict and mypy: TypedDict vs Pydantic

**In short.** `TypedDict` describes a dictionary with known keys: which fields it has and of what type. Then `mypy` finds a typo in a key before the code runs. At run time `TypedDict` checks nothing, it is an ordinary `dict`. If the data comes from outside, you need a Pydantic model.

> Step 2 · chapter 1 of 4. Code: [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/02_typing_pydantic/news_hub/parser.py), [`examples/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/02_typing_pydantic/examples).
> Theory: [Python Type Hints: Optional, Annotated and Protocol](../../02_typing_and_pydantic/type_hints.md).

> **What you will take away from this chapter.** You will look at what the starting parser has really collected, and describe the shape of a news item with the type `RawNews`. After that `mypy` will find typos in keys and forgotten `None` by itself — before the run. And you will know exactly what annotations **cannot** do.

## Story: Two Functions That "Passed the Check" { #story }

The first task in News Hub is simple: show a news item on the dashboard as `14 — ЗАГОЛОВОК` ("14 — HEADLINE"). You need two small functions: `headline` gives the headline in capital letters, and `hour` gives the publication hour as a number. Here is how people write them on top of the dictionaries from the starting parser:

```python title="examples/before_dict.py"
def parse() -> list[dict]:
    return [{"title": "Реформа ЗСУ", "url": "https://www.rbc.ua/rus/news/reforma-zsu", "datetime": ""}]


def headline(item: dict) -> str:
    return item["titel"].upper()          # a typo in the key


def hour(item: dict) -> int:
    return int(item["datetime"][:2])      # "" → ValueError, but mypy says nothing
```

The code already has annotations (`item: dict`, `-> str`), and the program **mypy** checks them before the run. Its verdict:

```text
$ mypy examples/before_dict.py
Success: no issues found in 1 source file
```

"No issues". But both functions are broken: `headline` has a typo in the key, and `hour` will crash on a news item without a time. Why did the check see nothing? And what should change so that it does? By the end of the chapter you will make `mypy` find [both errors](#mypy). Let's start with what is in the data.

## Step 1. Look at the Data { #task }

Before typing anything, let's look at what the starting parser has **really** collected. Open a Python console in the folder `steps/02_typing_pydantic`:

```python
import json
from collections import Counter
from urllib.parse import urlsplit

news = json.loads(open("data/rbc_news_snapshot.json", encoding="utf-8").read())
print("новин:", len(news), "| ключі:", list(news[0]))
print("перша:", news[1])
print("порожніх category:", sum(not n["category"] for n in news),
      "| description:", sum(not n["description"] for n in news),
      "| datetime:", sum(not n["datetime"] for n in news))
print("формати datetime:", Counter(len(n["datetime"]) for n in news))
print("домени:", Counter(urlsplit(n["url"]).hostname for n in news))
print("шляхи:", Counter("/".join(urlsplit(n["url"]).path.split("/")[1:3]) for n in news))
```

What happens here, line by line:

- `json.loads(...)` reads the snapshot file into a list of dictionaries;
- `sum(not n["category"] for n in news)` counts the news items with an empty `category`: the empty string `""` counts as "false", so `not ""` gives `True`, and `True` counts as 1;
- `Counter(len(n["datetime"]) ...)` groups the news by the length of the time string;
- `urlsplit(url)` splits a URL into parts: `hostname` (the domain) and `path`.

??? question "Think: the starting parser worked and collected news. How many of the 168 news items do you think have a filled `category`?"
    None:

    ```text
    новин: 168 | ключі: ['title', 'url', 'category', 'description', 'datetime']
    перша: {'title': 'У Путіна заявили, що вихід на мирну угоду з Україною "займе багато часу"', 'url': 'https://www.rbc.ua/rus/news/putina-zayavili-shcho-vihid-mirnu-ugodu-ukrayinoyu-1778325455.html', 'category': '', 'description': '', 'datetime': '14:19'}
    порожніх category: 168 | description: 168 | datetime: 31
    формати datetime: Counter({5: 137, 0: 31})
    домени: Counter({'www.rbc.ua': 167, 'auto.rbc.ua': 1})
    шляхи: Counter({'rus/news': 138, 'ukr/news': 30})
    ```

    The labels in the output are Ukrainian: `новин` is "news items", `ключі` "keys", `перша` "first", `порожніх` "empty", `формати` "formats", `домени` "domains", `шляхи` "paths".

    `category` and `description` are **always empty**: the news feed simply does not contain them. The key is there, and the value is `""`.

??? question "Think: there are no categories in the HTML. So where are they still “hidden”? Look at the line with the paths."
    In the address of the news item: `https://www.rbc.ua/rus/news/…`. The first part of the path is the language (`rus` or `ukr`), the second is the section of the site (`news`). So the category and the language will have to be **derived from the URL**. The model in the [next chapter](newsitem_model.md) will do it.

??? question "Think: the `datetime` formats are `{5: 137, 0: 31}`. What happens to `int(item["datetime"][:2])` from our story on each of the two formats?"
    A string of length 5 is `"14:19"`. For it `[:2]` gives `"14"`, and `int` returns 14. There is no date there, only the time `"HH:MM"`.

    A string of length 0 is `""`. For it `[:2]` also gives `""`, and `int("")` fails:

    ```text
    ValueError: invalid literal for int() with base 10: ''
    ```

    There are 31 such news items. The function `hour` will break on each of them.

One more detail from the output: one news item came from the subdomain `auto.rbc.ua`, not from `www.rbc.ua`. Code that "cuts" a URL like a string will get it wrong. You will examine this case in ["Find the bug"](checkpoint.md#find-bug).

The result of this look around: with the dictionary `list[dict]`, all of this comes out only at run time. The task of the chapter is to describe the shape of a news item so that errors in the code that works with it are found **before** the run.

## Step 2. The Idea: A Label on the Box { #idea }

Imagine that every box in the warehouse has a label: "there are five strings here: title, url, category, description, datetime". A worker reads the instruction "take `titel` from the box". The proofreader, who compares instructions with labels, says at once: "a box never has such a thing".

But a label is only writing. It does not stop anyone from putting a stone into the box. To notice that, you have to open the box.

??? question "Think: if the label is a type annotation and the proofreader is `mypy`, what can `mypy` notice: a typo in a key, or a number instead of a string in real data?"
    Only the typo in a key. `mypy` reads the code and compares it with the "labels". It does not see the real data: that appears only while the program runs. Keep this boundary in mind — we will return to it [at the end of the chapter](#runtime).

## Step 3. Type Annotations { #annotations }

A **type annotation** is a hint in the code about the type of a variable, a parameter or the result of a function. For example, `def headline(item: RawNews) -> str` says: "the parameter `item` is a `RawNews`, the result is a string".

Python **does not check** this hint at run time. A separate program checks it: **mypy**. It runs before your program, like a linter, and looks for places where the code contradicts the annotations.

The simplest annotations are the names of types: `title: str`, `count: int`. For collections you write what is inside in square brackets: `list[str]` is a list of strings, `dict[str, str]` is a dictionary where both keys and values are strings.

Two annotations are especially important in this step:

- `X | None` means "either `X` or `None`". For example, `published_time: time | None` is the publication time, which may be missing.
- `Literal["uk", "ru"]` means "only one of these values". This is how we will describe the language of a news item.

??? question "Think: the field `published_time` has the type `time | None`. What does this force the code that reads `item.published_time.hour` to do?"
    First check that the value is not `None`. Otherwise `mypy` will say that `None` has no attribute `hour`. The annotation describes the data honestly: 31 news items have no time. And `mypy` will not let you forget it. You will see this in the [solution](#mypy).

Here are all the notations that appear in the aggregator. Read the table like this: on the left is how to write it, in the middle what it means, on the right where exactly it stands in the News Hub code.

| Notation | What it means | Example from the aggregator |
|---|---|---|
| `str`, `int`, `bool` | a simple type | `title: str` |
| `list[str]` | a list of strings | `ITEM_SELECTORS: list[tuple[str, str]]` |
| `dict[str, str]` | a dictionary: key → value | `CATEGORIES: dict[str, str]` |
| `set[str]` | a set | `seen_urls: set[str]` |
| <code>X &#124; None</code> | either `X` or `None` | <code>published_time: time &#124; None</code>, <code>_find_tag(...) -&gt; Tag &#124; None</code> |
| `Literal["uk", "ru"]` | only these values | `lang` |
| `TypedDict` | a dictionary with **known** keys and types | `RawNews` |
| `Callable[[Tag], bool]` | a function: arguments → result | the tag filter in `_find_tag` |

Two rows of the table deserve a separate explanation. `tuple[str, str]` is a tuple of exactly two strings: in `ITEM_SELECTORS` it is the pair "tag, CSS class". `Callable[[Tag], bool]` is "a function that takes a `Tag` and returns a `bool`". This is how `_find_tag` describes the search condition: you pass a small filter function, and `_find_tag` applies it to the tags.

## Step 4. `RawNews` Instead of `dict` { #rawnews }

A `dict` without details means "any keys, any values". We need a dictionary with **known** keys. That is what `TypedDict` is for: a class that describes which keys a dictionary has and what types their values have.

A news item from the parser stays a dictionary, but now with **described** keys:

```diff title="news_hub/parser.py (fragment)"
+class RawNews(TypedDict):
+    """One news item as the HTML gives it: only strings, not checked yet."""
+    title: str
+    url: str
+    category: str
+    description: str
+    datetime: str
+
+
-def parse_rbc_news(html: str) -> list[dict]:
+def parse_rbc_news(html: str) -> list[RawNews]:
     """HTML of an rbc.ua page → a list of raw news items."""
     soup = BeautifulSoup(html, "html.parser")
-    news_list = []
-    seen_urls = set()
+    seen_urls: set[str] = set()
+    # Strategy 2 — if there are no containers or they gave nothing
+    return _parse_containers(soup, seen_urls) or _parse_links(soup, seen_urls)
```

Let's read the changes:

1. **`class RawNews(TypedDict)`** is the description of a news item: five keys, and all values are strings. The word "Raw" reminds you: this is the data as the HTML gave it, not checked yet.
2. **`-> list[RawNews]`** means the function now promises a list of exactly such dictionaries, not of "some".
3. **`seen_urls: set[str]`** is the set of addresses already seen, so that a news item is not added twice. The annotation says there are only strings in it.
4. **The last line** chooses the strategy. First we try the containers (`_parse_containers`). If they return an empty list, the `or` operator takes the result of the second strategy (`_parse_links`).

Besides `RawNews`, a few more things changed in `parser.py`. The main one: the parsing logic **did not change**. We changed the signatures of functions, not what they do. That is why the 168 news items of the snapshot are the same.

| Change | Why |
|---|---|
| annotations for all functions and constants (`ITEM_SELECTORS: list[tuple[str, str]]`, `seen_urls: set[str]`) | `mypy --strict` checks the whole module |
| the two strategies are separate functions, `_parse_containers` and `_parse_links` | each is easier to read and test; `parse_rbc_news` only chooses |
| tag search is in <code>_find_tag(item, match) -&gt; Tag &#124; None</code> | `find()` in BeautifulSoup may return something that is not a `Tag`; one `isinstance` instead of one in every place |
| the parsing logic **did not change** | a refactoring of signatures, not of behaviour: the 168 news items of the snapshot are the same |

??? question "Think: why move the tag search into `_find_tag(item, match) -> Tag | None` instead of calling `item.find(...)` directly?"
    The `find()` method in BeautifulSoup may return not only a tag (`Tag`) but also other objects or `None`. For `mypy --strict` this means: before every use you have to check that a tag really came. `_find_tag` does this check (`isinstance`) **once**, and the rest of the code gets an honest `Tag | None`.

Let's see how the choice of strategy works. Take HTML with three links and no news containers:

```python
from news_hub.parser import parse_rbc_news

html = ('<a href="/rus/news/putina-1778325455.html">14:19 У Путіна заявили про мирну угоду</a>'
        '<a href="/ukr/news/">Новини</a>'
        '<a href="https://auto.rbc.ua/rus/news/speka-1.html">Спека після холодів: як уберегтися</a>')
for n in parse_rbc_news(html):
    print(n)
```

??? question "Think: how many news items will the parser return? Which link will it drop, and will it drop the item from the other subdomain `auto.rbc.ua`?"
    Two news items:

    ```text
    {'title': 'У Путіна заявили про мирну угоду', 'url': 'https://www.rbc.ua/rus/news/putina-1778325455.html', 'category': '', 'description': '', 'datetime': '14:19'}
    {'title': 'Спека після холодів: як уберегтися', 'url': 'https://auto.rbc.ua/rus/news/speka-1.html', 'category': '', 'description': '', 'datetime': ''}
    ```

    Only the menu item `Новини` ("News") was dropped: its text is shorter than 10 characters. The parser let the item from `auto.rbc.ua` through. It screens out only what is definitely not news. Checking the rest is the job of `NewsItem` from the [next chapter](newsitem_model.md).

    Notice two more things. The time `14:19` was cut off the headline and put into `datetime`. The relative link `/rus/news/…` became the full `https://www.rbc.ua/rus/news/…`.

Here is the same path as a diagram:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. strategy 1: _parse_containers"]
        direction LR
        C1["ITEM_SELECTORS<br>div.newsline__item, …"] --> C2["nothing found"] --> C3["returns []"]
    end
    subgraph S2 ["2. [] or …: strategy 2, _parse_links"]
        direction LR
        L1["all a with /news/ in href"] --> L2["3 links"]
    end
    subgraph S3 ["3. each link"]
        direction LR
        A1["14:19 У Путіна заявили…<br>time cut off"] ~~~ A2["Новини<br>shorter than 10 characters"] ~~~ A3["Спека після холодів…<br>auto.rbc.ua, no time"]
    end
    subgraph S4 ["4. result"]
        direction LR
        R1["list of RawNews<br>2 news items"]
    end
    S1 --> S2 --> S3 --> S4

    class C1,L1,L2 step
    class C2,C3 warning
    class A1,A3 decision
    class A2 error
    class R1 success
```

!!! warning "`TypedDict` and Pydantic on Python 3.10–3.11"
    `RawNews` is imported from `typing_extensions`, not from `typing`. Pydantic checks a `TypedDict` from `typing` only on Python 3.12+. On Python 3.10 the same class with `from typing import TypedDict` in `TypeAdapter(list[RawNews])` gives:

    ```text
    pydantic.errors.PydanticUserError: Please use `typing_extensions.TypedDict` instead of `typing.TypedDict` on Python < 3.12.
    ```

    `typing_extensions` is installed together with Pydantic and is in the `requirements.txt` of the step. With it, all 25 tests of the step pass both on 3.11 and on 3.12.

## The Solution: What `mypy` Sees { #mypy }

Let's return to the two broken functions from the story. Here they are again, but with new types: `headline` gets a `RawNews`, and `hour` gets the `NewsItem` model from the next chapter, where the time is `time | None`:

```python title="examples/after_typed.py"
from news_hub.models import NewsItem
from news_hub.parser import RawNews


def headline(item: RawNews) -> str:
    return item["titel"].upper()          # the same typo


def hour(item: NewsItem) -> int:
    return item.published_time.hour       # 31 news items have no time (None)
```

??? question "Think: what will `mypy` say now? How many errors will it find, and in which lines?"
    Both:

    ```text
    $ mypy examples/before_dict.py
    Success: no issues found in 1 source file
    $ mypy examples/after_typed.py
    examples/after_typed.py:7: error: TypedDict "RawNews" has no key "titel"  [typeddict-item]
    examples/after_typed.py:7: note: Did you mean "title"?
    examples/after_typed.py:11: error: Item "None" of "time | None" has no attribute "hour"  [union-attr]
    Found 2 errors in 1 file (checked 1 source file)
    ```

    - For a `dict` any key is "correct", so `mypy` kept silent, and the error waited for the run.
    - With `TypedDict`, `mypy` knows the keys and even suggests `Did you mean "title"?`.
    - `time | None` forces you to handle `None` — exactly the case that occurs 31 times in the real data.

That is the solution. `mypy` was not blind in the first version. It was simply **told nothing**: the annotation `dict` means "anything can be here". A check is only as precise as the description of the data.

The whole package is checked in the strictest mode:

```text
$ mypy --strict news_hub
Success: no issues found in 7 source files
```

`--strict` turns on the strictest checks: every function has annotations, and there is no implicit `Any`. `Any` is a special type meaning "anything": with it `mypy` stops checking.

??? question "Think: and what will `--strict` say about the same `before_dict.py`, which the normal mode had no complaints about?"
    Now it is no longer "clean":

    ```text
    $ mypy --strict examples/before_dict.py
    examples/before_dict.py:4: error: Missing type arguments for generic type "dict"  [type-arg]
    examples/before_dict.py:8: error: Missing type arguments for generic type "dict"  [type-arg]
    examples/before_dict.py:9: error: Returning Any from function declared to return "str"  [no-any-return]
    examples/before_dict.py:12: error: Missing type arguments for generic type "dict"  [type-arg]
    Found 4 errors in 1 file (checked 1 source file)
    ```

    `mypy` demands that you say what is in the `dict` (`Missing type arguments`). And it notices `Returning Any`: the function promises `str` but returns "anything" from the dictionary. So `--strict` says it directly: a `dict` without parameters guarantees nothing.

## The Trap: Annotations Are Not a Run-Time Check { #runtime }

We described a news item with a type. It seems that nothing extra can get into a `RawNews` now. Let's check. Put a number instead of a headline and `None` instead of an address into a `RawNews`. The comment `# type: ignore` asks `mypy` not to complain about this line: this way we imitate data that came from outside and that `mypy` never saw.

```python
from news_hub.parser import RawNews

item: RawNews = {"title": 42, "url": None, "category": "", "description": "", "datetime": ""}  # type: ignore
print(type(item), item["title"], item["url"])
```

??? question "Think: will Python raise an error or calmly create such a dictionary?"
    It will calmly create it:

    ```text
    <class 'dict'> 42 None
    ```

    At run time `RawNews` is an ordinary `dict`. Annotations are only hints, and Python does not check them.

**The rule from this case:** data from the internet has not read our code or our annotations. It has to be **checked at run time**. Pydantic does that, in the [next chapter](newsitem_model.md). For more on which annotations Python itself sees at run time and which only `mypy` sees, read [the theory](../../02_typing_and_pydantic/type_hints.md#runtime).

!!! tip "Going deeper"
    [typing — Support for type hints](https://docs.python.org/3/library/typing.html), [mypy: Type hints cheat sheet](https://mypy.readthedocs.io/en/stable/cheat_sheet_py3.html), [TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict), [PEP 604 (`X | None`)](https://peps.python.org/pep-0604/), [FastAPI: Python Types Intro](https://fastapi.tiangolo.com/python-types/) — why FastAPI needs annotations.

## Summary and Rule { #rule }

1. A type annotation is a hint about the shape of data. Python does not check it, while `mypy` checks the code before the run.
2. `mypy` is only as precise as your description. A bare `dict` means "anything", and `mypy` keeps silent.
3. `TypedDict` describes a dictionary with known keys. Then a typo in a key is visible before the run, with a suggestion too.
4. `X | None` says honestly "the value may be missing", and `mypy` forces you to handle that case.
5. Annotations check **code**, not **data**. Data needs a check at run time.

!!! tip "Rule"
    Describe the shape of data with a type (`TypedDict`, `X | None`, `Literal`) instead of keeping it in your head. Then `mypy` will find a typo in a key or a forgotten `None` before the run, and not a `KeyError` in production. But remember: annotations check **code**, not **data**.

## Check Yourself { #questions }

1. The function `def city(item: dict) -> str: return item["sity"]` has a typo. Will `mypy` find it in the normal mode? And if you replace `dict` with a `TypedDict` that has the key `city`?
2. The parser got HTML with the link `<a href="/ukr/news/x.html">Спорт</a>` (`Спорт` means "Sport"). Will it get into the result of `parse_rbc_news`? Why?
3. Why does `datetime` in `RawNews` have the type `str` and not `time`?
4. You write `print(item.published_time.hour)` and `mypy` complains about `union-attr`. How do you fix the code?

??? success "Answers"

    1. In the normal mode, no: for a `dict` any key is "correct". With `TypedDict`, yes, as with `titel` in `after_typed.py`: `has no key "sity"` and the hint `Did you mean "city"?`.
    2. No. The text `Спорт` is shorter than 10 characters, so the parser treats it as a menu item and not as news.
    3. `RawNews` describes the data as the HTML gave it: there are only strings there, often empty ones too. Turning a string into a real time (and dropping `"25:99"`) is the job of the check, that is, of `NewsItem`.
    4. Handle `None` first: `if item.published_time is not None: print(item.published_time.hour)`.

## Reference { #reference }

Copies of the tables from the chapter for a quick search.

| Notation | What it means | Example from the aggregator |
|---|---|---|
| `str`, `int`, `bool` | a simple type | `title: str` |
| `list[str]` | a list of strings | `ITEM_SELECTORS: list[tuple[str, str]]` |
| `dict[str, str]` | a dictionary: key → value | `CATEGORIES: dict[str, str]` |
| `set[str]` | a set | `seen_urls: set[str]` |
| <code>X &#124; None</code> | either `X` or `None` | <code>published_time: time &#124; None</code>, <code>_find_tag(...) -&gt; Tag &#124; None</code> |
| `Literal["uk", "ru"]` | only these values | `lang` |
| `TypedDict` | a dictionary with **known** keys and types | `RawNews` |
| `Callable[[Tag], bool]` | a function: arguments → result | the tag filter in `_find_tag` |

What changed in `parser.py` besides `RawNews`:

| Change | Why |
|---|---|
| annotations for all functions and constants (`ITEM_SELECTORS: list[tuple[str, str]]`, `seen_urls: set[str]`) | `mypy --strict` checks the whole module |
| the two strategies are separate functions, `_parse_containers` and `_parse_links` | each is easier to read and test; `parse_rbc_news` only chooses |
| tag search is in <code>_find_tag(item, match) -&gt; Tag &#124; None</code> | `find()` in BeautifulSoup may return something that is not a `Tag`; one `isinstance` instead of one in every place |
| the parsing logic **did not change** | a refactoring of signatures, not of behaviour: the 168 news items of the snapshot are the same |

**Going deeper:** [typing — Support for type hints](https://docs.python.org/3/library/typing.html), [mypy: Type hints cheat sheet](https://mypy.readthedocs.io/en/stable/cheat_sheet_py3.html), [TypedDict](https://docs.python.org/3/library/typing.html#typing.TypedDict), [PEP 604 (`X | None`)](https://peps.python.org/pep-0604/), [FastAPI: Python Types Intro](https://fastapi.tiangolo.com/python-types/) — why FastAPI needs annotations.

The output in this chapter was checked on 2026-12-09 with Pydantic 2.14 and mypy from the `requirements.txt` of the step.

## What Next { #next }

`mypy` now guards the code, but nobody checks the data at run time yet: `{"title": 42}` passes silently. The natural next question is how to make an object that is **either checked or not created at all**: [Pydantic Model Example: a News Item with Validators](newsitem_model.md).
