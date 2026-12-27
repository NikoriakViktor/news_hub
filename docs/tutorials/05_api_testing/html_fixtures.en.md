---
title: "How to Test a Web Scraper in Python with Saved HTML Pages"
description: "Testing a Python web scraper without the network: HTML files in tests/fixtures, a reading fixture, a test data factory, and parser plus model checks."
---

# How to Test a Web Scraper in Python with Saved HTML Pages

**In short.** Save a real page of the site to a file `tests/fixtures/name.html` and give it to the parser in a test: no network is needed, and the markup is real. Be sure to add a test in which the parser's result goes into the Pydantic model: it finds bugs that are invisible when the parts are tested separately.

> Step 5 · chapter 2 of 7. Code: [`tests/fixtures/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/05_api_testing/tests/fixtures), [`tests/factories.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/factories.py), [`tests/unit/test_pipeline.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/unit/test_pipeline.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/models.py).
> Theory: [Fixtures and test data](../../07_testing/fixtures.md); [Python BeautifulSoup Tutorial: find_all and CSS Selectors](../../01_http_and_rest/html_parsing.md); [test data and fixtures](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/test_data_and_fixtures_full/) in the Django book.

> **What you will take away from this chapter.** You will move HTML out of strings in the test code into real saved pages and make a factory that gives a correct test news item with one field changed. Most importantly, you will write a test that joins the parser and the model on one page, and it will find a bug that both the parser tests and the model tests missed. Then you will fix it with a Pydantic validator.

## The task { #task }

The parser tests in steps 1–4 contained HTML right in the code: strings that the author of the test made up. Such a string checks that the parser understands **the author's idea** of the page, not the page itself. When rbc.ua changes its markup, the test will not notice: the string in the test stays old.

??? question "Think: tomorrow rbc.ua renames the class `newsline__item` to `feed-item`. What will a parser test with the string `<div class="newsline__item">…</div>` in its code show?"
    It will stay green. Nobody changed the string in the test, and the parser works on it as before. But on the real site the parser no longer finds anything.

    The test checks a string, not the site. To notice a change on the site, the test must work on a **copy of the real page**, and that copy has to be updated when the site changes.

The second inconvenience is in the model tests. Every test repeated the same dictionary with five fields, although it checked only one:

```python
NewsItem.from_raw({"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
                   "category": "", "description": "", "datetime": "14:19"})
```

What is being checked here: the short title? A wrong `url`? To understand, you have to compare the dictionary with those in other tests field by field. (The title `Коротко` means "Briefly": it is too short.)

## The idea: samples in a laboratory { #idea }

A laboratory that tests water does not describe a sample with the words "clear, a little salty". It keeps **the sample itself** in a numbered test tube. Anyone can take it and check it again. When the source changes, a new sample is taken.

And for training lab assistants there is a **reference solution**: a known composition, into which one impurity is added on purpose. You see at once what exactly is being checked.

| Laboratory | News Hub tests |
|---|---|
| a sample in a test tube | a saved page in `tests/fixtures/*.html` |
| a new sample when the source has changed | a new file when the site markup has changed |
| a reference solution with one impurity | the factory `make_raw(title="Коротко")`: a correct news item with one field changed |
| checking that a sample passes the whole analysis | a pipeline test: page → parser → model |

## Change 1: markup in files { #fixture-files }

The markup now lives in `tests/fixtures/`:

| File | What is there | Parser strategy |
|---|---|---|
| `rbc_newsline_item.html` | a **real** fragment of the rbc.ua feed, copied from the browser inspector: `div.item > a > span.time` | links (`_parse_links`): there are no `newsline__item` containers |
| `demo_newsline.html` | demo markup with `newsline__item` containers, the time in the `<time datetime="…">` attribute | containers |

A reminder: the parser from step 1 has two **strategies**. If the page has `newsline__item` blocks, it reads them ("containers"). If not, it takes all links to news ("links"). That is why there are two fixtures, one for each strategy.

```html title="tests/fixtures/rbc_newsline_item.html (скорочено)"
<!-- Фрагмент стрічки rbc.ua: розмітка скопійована з інспектора браузера.
     Шлях у DOM: #app > div > div.left-col > div.newsline > div > div.nano-content > div.item -->
<div class="item">
    <a href="https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html">
        <span class="time">02:06</span>
        США хочуть підкупити кубинців безплатним інтернетом, - AP          </a>
</div>
```

The file is shown shortened. The comment at the start of the file says where the markup comes from and where it was on the page: "A fragment of the rbc.ua feed: the markup is copied from the browser inspector. Path in the DOM: …". Without it, in half a year nobody will remember whether this is a real page or an invented one.

The file can be viewed in a browser. When the site changes its markup, the file is replaced with a freshly saved page, and the tests show what exactly broke. And one file can be read by different tests: the parser tests, the pipeline test and the [fake HTTP server](fake_server.md).

A fixture returns the content by name:

```python title="tests/conftest.py (fragment)"
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def html() -> Callable[[str], str]:
    """html("demo_newsline") → the content of tests/fixtures/demo_newsline.html."""
    return lambda name: (FIXTURES / f"{name}.html").read_text(encoding="utf-8")
```

Let us read it:

- `Path(__file__).parent` is the folder where `conftest.py` itself lies, that is `tests/`. We add `fixtures` to it.
- the `html` fixture returns not a string but a **function** (`lambda name: …`). The test calls it with the file name without the extension.
- `.read_text(encoding="utf-8")` sets the encoding explicitly: on Windows the default is different, and Cyrillic text would be damaged.

```python title="tests/unit/test_parser.py (fragment)"
def test_real_rbc_markup_links_strategy(html: Callable[[str], str]) -> None:
    """A real fragment of the feed: div.item > a > span.time, there are no newsline__item containers."""
    assert parse_rbc_news(html("rbc_newsline_item")) == [{
        "title": "США хочуть підкупити кубинців безплатним інтернетом, - AP",
        "url": "https://www.rbc.ua/rus/news/ssha-hochut-pidkupiti-kubintsiv-bezpaltnim-1778194920.html",
        "category": "", "description": "", "datetime": "02:06"}]
```

??? question "Think: why count the path from `conftest.py` (`Path(__file__).parent`) instead of simply writing `Path("tests/fixtures")`?"
    `Path("tests/fixtures")` is a path relative to the **current folder** from which pytest was started. From the step folder it works. But if you run the tests from `tests/`, or your IDE runs them from its own working folder, the path points nowhere: `FileNotFoundError`.

    `Path(__file__).parent` is counted from the location of the file itself, so `pytest` works the same way from the step folder, from `tests/` or from an IDE.

The fixture returns a function, not a string: this way one test can read several pages.

Strings in the test code have not disappeared completely. For tiny cases ("a card without a title or link", "the same `url` twice") a short string in `parametrize` reads better than a separate file:

```python title="tests/unit/test_parser.py (fragment)"
@pytest.mark.parametrize(("html_page", "titles"), [
    (item("<span>без посилання й заголовка</span>") + item("<h3>Заголовок картки без посилання</h3>") + GOOD,
     ["Уряд затвердив новий бюджет"]),                                          # a card without <a href> too
    (item('<a class="title" href="/ukr/news/s.html">Коротко</a>') + GOOD, ["Уряд затвердив новий бюджет"]),
    (GOOD + GOOD, ["Уряд затвердив новий бюджет"]),                              # the same url twice
    ...
], ids=["no-title-or-link", "short-title", "duplicate-url", "links-skip-rules"])
def test_what_parser_skips(html_page: str, titles: list[str]) -> None:
```

`item(...)` is a small helper function in the same file: it wraps a piece of HTML in `<div class="newsline__item">…</div>`. `GOOD` is one correct news item. `ids=[...]` are the names of the cases that pytest shows in the report instead of `html_page0`, `html_page1`.

The line is simple: a **real page** goes into a file, an **artificial edge case** is a string next to the test.

## Change 2: a test data factory { #factory }

```python title="tests/factories.py"
def make_raw(**overrides: str) -> RawNews:
    """make_raw(title="Коротко"): a raw news item as the parser gives it, with one field changed."""
    item: RawNews = {"title": "Уряд затвердив новий бюджет", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
                     "category": "", "description": "", "datetime": "14:19"}
    return {**item, **overrides}  # type: ignore[typeddict-item]
```

How it works:

- `**overrides` collects all keyword arguments into a dictionary: `make_raw(title="Коротко")` → `overrides == {"title": "Коротко"}`.
- `{**item, **overrides}` is a new dictionary: first all the default fields, then the changed ones on top of them. For equal keys it takes the value from `overrides`.
- `# type: ignore[typeddict-item]`: mypy cannot prove that `overrides` holds only fields of `RawNews`; the test is responsible for that itself.

A real call:

```python
from tests.factories import make_raw

print(make_raw())
print(make_raw(title="Коротко"))
```

```text
{'title': 'Уряд затвердив новий бюджет', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'category': '', 'description': '', 'datetime': '14:19'}
{'title': 'Коротко', 'url': 'https://www.rbc.ua/ukr/news/budget-1.html', 'category': '', 'description': '', 'datetime': '14:19'}
```

(The default title means "The government approved a new budget".)

By default the factory gives a **correct** news item. The test changes only the field it checks, and the reader sees at once what the test is about:

```python title="tests/unit/test_models.py (fragment)"
@pytest.mark.parametrize(("field", "value", "loc"), [
    ("title", "Коротко", "title"),
    ("url", "https://example.com/ukr/news/x.html", "url"),
    ("url", "https://www.fakerbc.ua/ukr/news/x.html", "url"),       # step 5: endswith("rbc.ua") let it through
    ("url", "не посилання", "url"),
    ("datetime", "25:99", "published_time"),
])
def test_invalid_values(field, value, loc):
    with pytest.raises(ValidationError) as error:
        NewsItem.from_raw(make_raw(**{field: value}))
    assert loc in {e["loc"][0] for e in error.value.errors()}
```

`make_raw(**{field: value})` is the same factory, but the field name is taken from a variable: `**{"title": "Коротко"}` turns into `title="Коротко"`. The last line checks that the error is in the expected field (`loc`, "location", is where the error is). The string `"не посилання"` means "not a link".

??? question "Think: why does it matter that by default the factory gives a **correct** news item and not an empty dictionary?"
    The test `("title", "Коротко", "title")` wants to prove: "a short title is rejected". If the other fields were wrong too, the model would reject the item anyway, because of the `url` or the time. The test would be green but would prove nothing.

    When everything else is correct, the rejection can happen **only** because of the changed field. A real call:

    ```python
    NewsItem.from_raw(make_raw(title="Коротко"))
    ```

    ```text
    [(('title',), 'String should have at least 10 characters')]
    ```

    One error, exactly in the `title` field.

`factories.py` is an ordinary module, not a fixture: you import it (`from tests.factories import make_raw`) and call it with different arguments within one test. Both the model tests and the scraper tests use it.

## Change 3: a pipeline test { #pipeline }

A **pipeline** is a chain in which the output of one step becomes the input of the next. In News Hub: page → `parse_rbc_news` → raw `RawNews` → `validate_news` → `NewsItem`.

This is the most important new test. The parser tests check only the parser, the model tests only the model, each on its own data. The pipeline test joins them on a saved page: **whatever the parser gives, the model must accept**.

```python title="tests/unit/test_pipeline.py"
@pytest.mark.parametrize(("page", "expected"), [
    ("rbc_newsline_item", [("США хочуть підкупити кубинців безплатним інтернетом, - AP", "ru", "02:06:00")]),
    ("demo_newsline", [("Уряд затвердив новий бюджет на 2024 рік", "uk", "10:30:00"),
                       ("Збірна України перемогла у фіналі", "uk", "09:15:00")]),
])
def test_every_parsed_item_passes_the_model(html: Callable[[str], str], page: str,
                                            expected: list[tuple[str, str, str]]) -> None:
    valid, rejected = validate_news(parse_rbc_news(html(page)))
    assert rejected == []
    assert [(n.title, n.lang, n.published_time.isoformat() if n.published_time else "") for n in valid] == expected
```

Line by line:

- `parse_rbc_news(html(page))` is the real parser on a real saved page;
- `validate_news(...)` is the real model; it returns two lists: accepted and rejected;
- `assert rejected == []`: **not one** news item given by the parser may be rejected;
- the last line checks what exactly came out: the title, the language, the time.

It is still a unit test: there is no database, Redis or network, only two pure functions. "Unit" means "without external resources", not necessarily "one function".

## The result: the first finding { #finding }

??? question "Think: the parser tests are green, the model tests are green. Can a test that joins two checked parts fail?"
    It can. On the code of step 4 this test fails, although the parser tests and the model tests are green:

    ```text
    FAILED tests/unit/test_pipeline.py::test_every_parsed_item_passes_the_model[demo_newsline-expected1]
    E       AssertionError: assert [Rejected(raw...pected `:`'])] == []
    E         Left contains 2 more items, first extra item: Rejected(raw={'title': 'Уряд затвердив новий бюджет на 2024 рік', 'url': 'https://www.rbc.ua/ukr/news/2024/1234/', 'ca...08T10:30:00'},
    ```

    Each part is correct **on its own data**. But the data that one hands to the other was never checked by anyone.

The model **rejected** both news items from `demo_newsline`. The parser takes the time from the attribute `<time datetime="2024-05-08T10:30:00">`, which is a date and a time, while the field `published_time: time` accepts only a time:

```text
'2024-05-08T10:30:00' → Input should be in a valid time format, invalid time separator, expected `:`
'2024-05-08T09:15:00' → Input should be in a valid time format, invalid time separator, expected `:`
```

Pydantic reads the string as a time `HH:MM:SS`. After `2024` it expects a colon and sees `-`, hence "invalid time separator, expected `:`".

The path of one time string through the pipeline, before and after the fix:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. demo_newsline.html"]
        direction LR
        H1["time datetime=<br>2024-05-08T10:30:00"]
    end
    subgraph S2 ["2. parse_rbc_news"]
        direction LR
        P1["datetime:<br>'2024-05-08T10:30:00'"]
    end
    subgraph S3 ["3a. NewsItem of step 4"]
        direction LR
        M1{"published_time: time<br>is this a time?"} -- no --> M2["ValidationError<br>→ rejected"]
    end
    subgraph S4 ["3b. NewsItem of step 5"]
        direction LR
        N1{"a string with 'T'?"} -- yes --> N2["datetime.fromisoformat<br>.time() → 10:30"] --> N3["published_time<br>10:30:00"]
    end
    S1 --> S2 --> S3
    S2 --> S4

    class H1,P1 step
    class M1,N1 decision
    class M2 error
    class N2 step
    class N3 success
```

`validate_news` does not silently lose such an item, it puts it into `rejected` with a reason. But on a site with `newsline__item` containers the report of `POST /api/scrape` would show "N found, 0 saved".

## The fix: a `mode="before"` validator { #fix }

We need the model to accept both formats: "14:19" from the feed and "2024-05-08T10:30:00" from the attribute. For this Pydantic gives a **field validator**, a function that it calls for a particular field.

```python title="news_hub/models.py (fragment)"
@field_validator("published_time", mode="before")
@classmethod
def time_from_iso_datetime(cls, value: Any) -> Any:
    """The feed gives "14:19", the <time datetime> attribute gives "2024-05-08T10:30:00": we take the time."""
    if isinstance(value, str) and "T" in value:
        try:
            return datetime.fromisoformat(value).time()
        except ValueError:
            return value                    # let the field check itself word the error
    return value
```

Let us read it:

- `@field_validator("published_time", mode="before")` means "call this function for the `published_time` field **before** the usual type check";
- `isinstance(value, str) and "T" in value`: only a string with the letter `T` between the date and the time (this is what the ISO 8601 format looks like);
- `datetime.fromisoformat(value).time()` parses the date and time and takes only the time;
- everything else is returned as it is, and Pydantic then checks it the usual way.

| Decision | Why |
|---|---|
| `mode="before"` | the validator receives the raw string **before** Pydantic tries to turn it into a `time` |
| `"T" in value` | "14:19" goes on unchanged; only an ISO string with a date is changed |
| `except ValueError: return value` | a broken ISO string is not hidden: the field check returns the usual `published_time` error |

??? question "Think: what happens if you write `mode="after"` instead of `mode="before"`?"
    An `after` validator is called **after** the type check. But the type check on the string `"2024-05-08T10:30:00"` will already fail with "invalid time separator". Our function will never be reached. That is why raw data must be converted **before** the check.

Tests for both formats and for a broken string:

```python title="tests/unit/test_models.py (fragment)"
@pytest.mark.parametrize(("value", "expected"), [
    ("14:19", "14:19:00"),
    ("2024-05-08T10:30:00", "10:30:00"),       # the <time datetime> attribute, found by the pipeline test (step 5)
    ("", None),
])
def test_published_time_formats(value, expected): ...


def test_broken_iso_datetime_is_rejected():
    with pytest.raises(ValidationError) as error:
        NewsItem.from_raw(make_raw(datetime="2024-13-45T99:99:00"))
    assert error.value.errors()[0]["loc"] == ("published_time",)
```

The second test guards `except ValueError: return value`. A thirteenth month and 99 minutes make a broken ISO string. It must not quietly turn into "no time": the model must reject the item with an error exactly in `published_time`.

Why the separate parser and model tests missed this bug is examined in the [checkpoint](checkpoint.md#find-bug).

## The rule { #rule }

!!! tip "The rule"
    Keep real markup in files in `tests/fixtures/`, not in test strings, and update it when the site changes. When two parts are connected by data (parser → model), you need at least one test in which the output of the first really goes into the input of the second.

## Summary { #summary }

1. **A real page goes into a file** `tests/fixtures/*.html`, with a comment saying where it comes from. An artificial edge case is a short string in `parametrize`.
2. **The `html("name")` fixture** reads the file by a path counted from `conftest.py`, so it works from whatever folder you run it.
3. **The factory `make_raw(**overrides)`** gives a correct news item; the test changes one field, and a rejection is possible only because of it.
4. **The pipeline test** feeds the parser output into the model. It found that the model rejected every item with `<time datetime="…">`.
5. **`field_validator(..., mode="before")`** converts raw data before the type check; a broken string is still rejected.

## Check yourself { #check }

1. When is it better to keep HTML in a file, and when as a string in the test?
2. What does `make_raw(url="не посилання")` return, and what will `NewsItem.from_raw` do with it?
3. Why is the pipeline test a unit test, although it checks two parts?
4. Why does `time_from_iso_datetime` have the branch `except ValueError: return value` and not `return None`?

??? success "Answers"

    1. Real markup of a site goes into a file: you can view it in a browser, it gets updated, several tests read it. A tiny artificial case ("a link without a title") is a string next to the test, because it is easier to read that way.
    2. A correct news item in which `url` is the string `"не посилання"` and the other fields are the defaults. `from_raw` raises `ValidationError` with an error in the `url` field.
    3. Because it has no external resources: no database, no Redis, no network, only two pure functions on a file from disk.
    4. `return None` would turn a broken time into "no time", and a news item with damaged data would pass silently. `return value` hands the string to the usual field check, which rejects the item with an error in `published_time`.

**Next:** [How to Mock aiohttp in pytest: AsyncMock and patch](mock_network.md): `fetch_one` without the internet. The parser and the model are now checked together. But the code that **downloads** pages from rbc.ua is still not run by any test.

**Official documentation:** [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html), preparing data; [pytest: Parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html), one test with many sets of data.
