---
title: "pytest Tutorial for Beginners: assert and parametrize"
description: "A pytest tutorial for beginners: the first test, reading a failure, pytest.raises, approx, parametrize with examples, markers and running chosen tests."
---

# pytest Tutorial for Beginners: assert and parametrize

**In short.** Create a file `test_name.py` with a function `test_...`, write `assert result == expected` inside and run the `pytest` command. If the check fails, pytest shows both values. Describe many cases of the same check as a table with `@pytest.mark.parametrize`.

> **What you will take away from this chapter.** First you will check a function in the simplest way: with an ordinary `assert` in an ordinary script, without any libraries. You will see where this way hurts: the first failure stops everything, and you cannot see which values did not match. Then the same checks will become pytest tests. You will learn to read a failure report, to check boundaries, exceptions and floating-point numbers, to describe a table of cases with `parametrize`, to mark tests with markers and to choose which of them to run.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): the `newsapp` application and its tests. Here we use [`newsapp/text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/text.py), [`tests/test_text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_text.py) and [`demos/plain_checks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_checks.py). The time in the reports depends on the machine.
>
> **How to read.** The chapter has "Think" questions. Answer on your own first, even if it is a guess, and only then open the hint.

## Story: "0 Min Read" { #story }

Dmytro writes the backend of News Hub, a news aggregator. Taras makes a mobile app for it. On the card of every news item Taras shows the "reading time": how many minutes the text will take. It is calculated by Dmytro's function `reading_time`: the number of words is divided by 200 words per minute and **rounded up**. One word is already 1 minute, 201 words are 2 minutes.

One evening Dmytro "simplified the function a little": instead of rounding up he used an ordinary `round`. The application started. An article of 400 words showed the same "2 min". The change stayed.

A week later Taras writes: "Short news items say «0 хв читання» (0 min read) on the card. Is this a bug on your side or mine?"

??? question "Think: Dmytro ran the application and saw the correct "2 min". Why did he not notice the mistake?"
    Because he checked the case he was already sure about: 400 words. `round(400 / 200)` and rounding up give the same `2`. The mistake hides near the rounding **boundary**: one word gives `round(0.005) == 0`.

    And second: nobody repeats a manual check after every change. It was done today, and tomorrow somebody "simplifies" the code again, and nobody checks.

## First, Plain Python { #plain-python }

How can you check a function without any libraries? Write the checks as code and run them after every change. Python has the `assert` statement for this: `assert condition` does nothing if the condition is true, and raises an `AssertionError` exception if it is false.

```python title="demos/plain_checks.py (fragment)"
def reading_time(text: str, wpm: int = 200) -> int:
    """Reading minutes, rounded up."""
    if wpm <= 0:
        raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
    return math.ceil(len(text.split()) / wpm)


def reading_time_round(text: str, wpm: int = 200) -> int:
    """The "simplification": round instead of rounding up."""
    return round(len(text.split()) / wpm)


def words(n: int) -> str:
    return "слово " * n


def check(fn) -> None:
    assert fn(words(200)) == 1
    print("  200 слів  → 1 хв: ok")
    assert fn(words(400)) == 2
    print("  400 слів  → 2 хв: ok")
    assert fn(words(1)) == 1
    print("  1 слово   → 1 хв: ok")
    assert fn(words(201)) == 2
    print("  201 слово → 2 хв: ok")


fn = reading_time_round if "broken" in sys.argv else reading_time
print(f"перевіряю {fn.__name__}")
check(fn)
print("усі перевірки пройшли")
```

The correct function (the output below is in Ukrainian: "checking `reading_time`", "200 words → 1 min: ok", and at the end "all checks passed"):

```text
$ python demos/plain_checks.py
перевіряю reading_time
  200 слів  → 1 хв: ok
  400 слів  → 2 хв: ok
  1 слово   → 1 хв: ok
  201 слово → 2 хв: ok
усі перевірки пройшли
```

??? question "Think: what will the same script print for the "simplified" function with `round`? How many `ok` lines will you see?"
    Two, and then a traceback:

    ```text
    $ python demos/plain_checks.py broken
    перевіряю reading_time_round
      200 слів  → 1 хв: ok
      400 слів  → 2 хв: ok
    Traceback (most recent call last):
      File ".../examples/testing/demos/plain_checks.py", line 39, in <module>
        check(fn)
      File ".../examples/testing/demos/plain_checks.py", line 31, in check
        assert fn(words(1)) == 1
               ^^^^^^^^^^^^^^^^^
    AssertionError
    ```

    The mistake is caught: the check for one word failed. This is already better than a complaint from Taras a week later.

??? question "Think: what is inconvenient in this output? Find at least three things."
    1. **The values are not visible.** `AssertionError` says that `fn(words(1)) == 1` is false, but it does not say what the function returned. `0`? `-1`? `None`? You have to add a `print` or start a debugger.
    2. **The first failure stops everything.** The check for 201 words never ran. It would have failed too, but we do not know that. You fix one thing and learn about the second only at the next run.
    3. **Everything is manual.** You have to call every check yourself (`check(fn)`), print "ok" yourself, and to run just one of them you comment out the rest.

    And more: ten files with checks mean ten `python ...` commands, and no common summary of "how many passed, how many failed".

## The Problem { #problem }

A manual check is not repeated after every change, and it checks the case we were already sure about. `assert` checks in a script can be repeated, but they hurt in three places: the values are not visible, the first failure stops the rest, and you have to collect, run and summarize the checks by hand.

A **test** is a check written as code: it is run after every change, in a second, a thousand times. Tests do not prove that there are no mistakes (there are infinitely many cases), but they give something else: **the confidence to change code**. Without them every edit is scary, people stop cleaning the code, and it rots. A test is also living documentation: it shows how to call a function and what the function promises, and an outdated test, unlike a comment, fails. A mistake that comes back after it was fixed is called a **regression**; the most valuable test is the one that appeared together with a bug fix.

## How pytest Solves It { #solution }

**pytest** is a library that takes over all the manual work of the script:

| Pain of a simple script | What pytest does |
|---|---|
| you have to call every check yourself | it finds `test_*.py` files and the `test_*` functions in them on its own |
| the first failure stops everything | every test is separate: one failed, the rest still run |
| `AssertionError` without values | shows both values and where they came from |
| there is no summary | prints `.` or `F` for every test and a summary: how many passed, how many failed |
| to run one check, we comment out the rest | choosing tests from the command line: `-k`, `-m`, `--lf` |

You install it with `pip install pytest` and run it with the `pytest` command in the project folder. No test registration and no `main()`: it is enough to name the file and the function by the rule. The check is the same ordinary `assert` as in the script.

## The First Test: Arrange, Act, Assert { #first-test }

The function we test is the same as in the script, only now it lives in the application code:

```python title="newsapp/text.py (fragment)"
def reading_time(text: str, wpm: int = WORDS_PER_MINUTE) -> int:
    """Reading minutes, rounded up: 1 word is 1 min, 201 words at 200 wpm are 2 min, empty is 0."""
    if wpm <= 0:
        raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
    return math.ceil(len(text.split()) / wpm)
```

The first check of the script becomes the first test. The only difference is that it is a separate function whose name starts with `test_`:

```python title="tests/test_text.py (fragment)"
def words(n: int) -> str:
    return "слово " * n


def test_two_hundred_words_take_one_minute() -> None:
    # Arrange: prepare the data
    text = words(200)
    # Act: perform one action
    minutes = reading_time(text)
    # Assert: check the result
    assert minutes == 1
```

The three parts of a test, **Arrange, Act, Assert** (AAA: "prepare, perform, check"), are worth keeping even without comments: one action and a check of its result. A test that performs five actions and checks everything at once will not tell you, when it fails, what exactly broke.

```text
$ pytest -v tests/test_text.py
collecting ... collected 20 items / 1 deselected / 19 selected

tests/test_text.py::test_two_hundred_words_take_one_minute PASSED        [  5%]
tests/test_text.py::test_reading_time_table[empty] PASSED                [ 10%]
tests/test_text.py::test_reading_time_table[one-word] PASSED             [ 15%]
...
======================= 19 passed, 1 deselected in 0.08s =======================
```

`-v` (verbose) prints the name of every test. `1 deselected` is the test with the `slow` marker, which is switched off by `addopts` in `pytest.ini` ([below](#markers)). Here and further on, the time in the reports depends on the machine.

??? question "Think: the file `tests/test_text.py` has not a single call of the test functions. Who called `test_two_hundred_words_take_one_minute`?"
    pytest. It imported the file `test_text.py`, found in it the functions whose names start with `test_` and called each of them. If a function finished without an exception, the test passed (`PASSED`). If it raised `AssertionError` or another exception, the test failed (`FAILED`). That is why the name matters: pytest will not call a function named `check_minutes`.

## Reading a Failure { #reading-failures }

Let us bring back the "simplification" from the story, `round(len(text.split()) / wpm)` instead of `math.ceil(...)`, and run the same tests.

??? question "Think: the file has tests for 0, 1, 200, 201 and 400 words. Which of them will fail with `round`?"
    Count `round(n / 200)` for each one: `round(0) = 0` (correct), `round(0.005) = 0` (it should be `1`), `round(1.0) = 1` (correct), `round(1.005) = 1` (it should be `2`), `round(2.0) = 2` (correct). Two will fail: one word and 201 words. Check yourself against the report below.

```text
$ pytest tests/test_text.py
tests/test_text.py ..F.F..............                                   [100%]

=================================== FAILURES ===================================
______________________ test_reading_time_table[one-word] _______________________

n = 1, minutes = 1

    @pytest.mark.parametrize(("n", "minutes"), [
    ...
    def test_reading_time_table(n: int, minutes: int) -> None:
>       assert reading_time(words(n)) == minutes
E       AssertionError: assert 0 == 1
E        +  where 0 = reading_time('слово ')
E        +    where 'слово ' = words(1)

tests/test_text.py:28: AssertionError
_____________________ test_reading_time_table[just-above] ______________________

n = 201, minutes = 2
...
E       AssertionError: assert 1 == 2
E        +  where 1 = reading_time('слово слово слово … слово ')
...
=========================== short test summary info ============================
FAILED tests/test_text.py::test_reading_time_table[one-word] - AssertionError...
FAILED tests/test_text.py::test_reading_time_table[just-above] - AssertionErr...
================== 2 failed, 17 passed, 1 deselected in 0.09s ==================
```

Let us read the report from top to bottom:

- `..F.F....` is the progress line: `.` means the test passed, `F` means it failed. After the first `F` pytest **did not stop**: all 19 tests ran.
- `n = 1, minutes = 1` are the parameter values of this very case.
- `>` marks the line where it failed.
- `assert 0 == 1` and the `where` lines: pytest **took apart** an ordinary `assert`. It showed both values and where the `0` came from (`reading_time('слово ')`, and `'слово '` (the word "word") is `words(1)`). This is exactly what the simple script was missing.
- The last block is a short list: which test and why.

The main point: `test_two_hundred_words_take_one_minute` and the 400-word case **passed** on the broken code, because `round(1.0)` and `round(2.0)` give the same numbers. The bug was caught by the tests **at the boundaries**: one word and 201 words.

### How pytest Shows the Difference { #assert-rewriting }

How does pytest know the intermediate values if `assert` is an ordinary Python statement? It **rewrites** the bytecode of `assert` in test modules and `conftest.py` at import time: before the check it remembers every intermediate value. For collections it shows exactly the difference. From [`demos/test_failures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_failures.py), examples that are red on purpose:

```text
$ pytest demos/test_failures.py
>       assert article == {"slug": "уряд-ухвалив-бюджет", "source": "rbc.ua", "minutes": 2}
E       AssertionError: assert {'slug': 'уря... 'minutes': 1} == {'slug': 'уря... 'minutes': 2}
E         Omitting 2 identical items, use -vv to show
E         Differing items:
E         {'minutes': 1} != {'minutes': 2}

>       assert [slugify(t) for t in ("Перша новина", "Друга новина")] == ["перша-новина", "друга"]
E       AssertionError: assert ['перша-новин...друга-новина'] == ['перша-новина', 'друга']
E         At index 1 diff: 'друга-новина' != 'друга'
```

In a dictionary with three keys pytest hid the two equal ones (`Omitting 2 identical items`) and showed only the different one. In a list it showed the index of the element where the difference starts.

This analysis works only for `assert` in the files that pytest collects. An `assert` in a helper module (`tests/helpers.py`) that a test imports stays ordinary: an `AssertionError` without values, like in our simple script. You register such a module with `pytest.register_assert_rewrite("tests.helpers")` in `conftest.py`, or you keep the checks in tests and fixtures.

!!! warning "`python -O` switches `assert` off"
    With the `-O` flag Python throws away every `assert`. For tests this is not a problem (nobody runs pytest like that), but in application code an `assert` instead of a check of input data is a mistake: in production it may not be there.

### How It Works Inside { #mental-model }

Now that you have seen both a green and a red report, here is the path of one test, `test_reading_time_table[one-word]`, from the `pytest` command to a line in the report:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. collection"]
        direction LR
        A1["testpaths = tests<br>files test_*.py"] --> A2["functions test_*<br>parametrize → 5 tests"]
    end
    subgraph S2 ["2. selection"]
        direction LR
        B1{"-k, -m, --lf<br>matches?"} -- no --> B2["deselected"]
    end
    subgraph S3 ["3. fixtures and call"]
        direction LR
        C1["n=1, minutes=1"] --> C2["reading_time('слово ')"]
    end
    subgraph S4 ["4. assert"]
        direction LR
        D1{"0 == 1?"} -- no --> D2["AssertionError<br>with both values"]
        D1 -- yes --> D3["PASSED"]
    end
    subgraph S5 ["5. report"]
        direction LR
        E1["F in the progress line<br>FAILED … [one-word]"]
    end
    S1 --> S2
    B1 -- yes --> S3
    S3 --> S4 --> S5

    class A1,A2,C1,C2 step
    class B1,D1 decision
    class B2 warning
    class D2,E1 error
    class D3 success
```

The rules by which pytest looks for and counts tests:

| What | The pytest rule |
|---|---|
| where to look | `testpaths` in `pytest.ini`, otherwise from the current folder |
| files | `test_*.py` or `*_test.py` |
| tests | `test_*` functions and `test_*` methods in `Test*` classes (without `__init__`) |
| the check | an ordinary `assert`; pytest rewrites it to show the values |
| the result | `.` passed, `F` failed, `E` an error in a fixture, `s` skipped, `x` failed as expected |

## Boundaries, Exceptions, Floating-Point Numbers { #boundaries }

The story with `round` teaches the main thing: mistakes live at the **boundaries**. A boundary is a value near which the behavior of a function changes: zero, empty, exactly on the limit, one more than the limit.

??? question "Think: which cases are worth checking for `reading_time`, if the boundary is 200 words per minute?"
    Here is the list we check:

    | Case | Why it matters |
    |---|---|
    | 0 words → 0 | the smallest value |
    | 1 word → 1 | the smallest non-empty text: this is exactly where rounding up shows |
    | 200 → 1 | exactly on the boundary |
    | 201 → 2 | one word more |
    | `wpm=0` → `ValueError` | an impossible value: an exception |
    | `wpm=1` → works | the smallest **allowed** value: the boundary from the other side |

The last row is easy to miss. It was found by [mutation testing](quality.md#mutation): the test checked only that `wpm=0` fails, and did not notice that `wpm=1` could start failing too.

### `pytest.raises` { #raises }

How do you check that a function **raises** an exception? A simple `assert` will not help here: the exception stops the test before the check is reached. For this there is the `pytest.raises` context manager: the test passes only if an exception of the needed type happens inside the `with`.

```python title="tests/test_text.py (fragment)"
def test_wpm_must_be_positive() -> None:
    with pytest.raises(ValueError, match="додатним"):
        reading_time("текст", wpm=0)


def test_slugify_rejects_title_without_words() -> None:
    with pytest.raises(ValueError, match="немає слів") as error:
        slugify("?!…")
    assert "'?!…'" in str(error.value)          # the message holds the title itself
```

- `match` is a regular expression that is **searched for** (`re.search`) in the text of the exception; special characters (`.`, `(`, `?`) are escaped with `re.escape(...)`.
- `as error` gives an `ExceptionInfo`: `error.value` is the exception itself, `error.type` is its class.

??? question "Think: and what if there is no exception at all? For example, `pytest.raises(ValueError)` around `reading_time("текст", wpm=1)`?"
    The test fails, because the promise "there will be an exception here" did not come true:

    ```text
    >       with pytest.raises(ValueError):
    E       Failed: DID NOT RAISE ValueError
    ```

A `with pytest.raises` should contain **one** line: the one that must raise the exception. Otherwise the test passes even if the exception came from another line:

```python title="demos/test_failures.py (fragment): зелений, але перевіряє не те"
def test_raises_around_two_lines_hides_the_bug() -> None:
    with pytest.raises(ValueError):
        slug = slugify("?!")                          # ← the exception is here
        reading_time(slug, wpm=0)                     # this line does not run
```

`slugify("?!")` raised `ValueError` first, and the `with` ended there. The line with `reading_time` did not run, and yet the test is green.

### Floating-Point Numbers: `pytest.approx` { #approx }

??? question "Think: will the test `assert 0.1 + 0.2 == 0.3` pass?"
    No:

    ```text
    E       assert (0.1 + 0.2) == 0.3
    ```

    The binary representation has no exact `0.1` and `0.2`, so `0.1 + 0.2` is `0.30000000000000004`.

Floating-point numbers are compared with a tolerance:

```python
def test_words_per_second_is_approximate() -> None:
    assert WORDS_PER_MINUTE / 60 == pytest.approx(3.333, abs=0.001)
```

By default `approx` takes a relative tolerance of `1e-6` (a millionth of the value); `abs=` sets an absolute one. It also works for lists and dictionaries of numbers: `[0.1 + 0.2] == pytest.approx([0.3])`.

## `parametrize`: a Table of Cases { #parametrize }

Now we have five cases for `reading_time`. Five almost identical tests that differ only in numbers are copy-paste. `@pytest.mark.parametrize` describes the cases as a **table**, and every row becomes a separate test:

```python title="tests/test_text.py (fragment)"
@pytest.mark.parametrize(("n", "minutes"), [
    (0, 0),          # empty text
    (1, 1),          # one word is already a minute
    (200, 1),        # exactly on the boundary
    (201, 2),        # one word over the boundary
    (400, 2),
], ids=["empty", "one-word", "exactly-200", "just-above", "400"])
def test_reading_time_table(n: int, minutes: int) -> None:
    assert reading_time(words(n)) == minutes
```

- The first argument is the names of the parameters, the second is the rows of the table. pytest calls the test five times, each time putting in `n` and `minutes` from one row.
- The failure of one row does not stop the rest: in the report above only `[one-word]` and `[just-above]` failed. This is the same pain "the first failure stops everything" that we saw in the simple script, and here it is gone.
- A new case is a new row of the table, not a new test.
- `ids` are the names of the cases. Without them pytest builds a name from the values and **escapes** non-ASCII characters. This is what the same file looked like before we added `ids` to the `slugify` table:

```text
tests/test_text.py::test_slugify[Уряд ухвалив …] PASSED
```

Such a test is hard both to read and to choose with `-k`. So for Cyrillic data `ids` are a must.

??? question "Think: a test has two `parametrize` decorators, one with three values, the other with four. How many tests will pytest run?"
    Twelve. Several `parametrize` decorators on one test give a Cartesian product, every value of the first with every value of the second: 3 × 4 = 12 tests.

A single case of the table can be marked: `pytest.param(0, 0, marks=pytest.mark.xfail(reason="…"), id="…")`.

## Markers { #markers }

`parametrize` is one of the **markers**. A marker is a label on a test, by which the test is selected or its behavior is changed:

| Marker | What it does |
|---|---|
| `@pytest.mark.skip(reason=…)` | do not run; `s` in the report |
| `@pytest.mark.skipif(condition, reason=…)` | do not run if the condition is true (`sys.platform == "win32"`, no Docker) |
| `@pytest.mark.xfail(reason=…, strict=True)` | expected to fail (a known bug); with `strict=True`, if it suddenly passes, that is an error |
| `@pytest.mark.parametrize` | a table of cases |
| `@pytest.mark.asyncio` | an async test (the `pytest-asyncio` plugin) |
| your own: `slow`, `postgres` | only a label; `pytest.ini` and `conftest.py` decide what it means |

The example has a long test: the reading time of a text of two million words. You do not want to run it every time, so it has its own label:

```python title="tests/test_text.py (fragment)"
@pytest.mark.slow
def test_reading_time_of_a_huge_text() -> None:
    assert reading_time(words(2_000_000)) == 10_000
```

The settings file decides what `slow` means:

```ini title="pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    slow: довгі тести — лише pytest -m slow
    postgres: лише на PostgreSQL (TEST_DATABASE_URL), на SQLite — skip
addopts = --strict-markers -m "not slow"
asyncio_default_fixture_loop_scope = function
```

- `markers` registers your own markers (here `slow` is described as "long tests, only `pytest -m slow`", and `postgres` as "only on PostgreSQL, skipped on SQLite"); `pytest --markers` shows them with their descriptions.
- `addopts` is added to every run: `-m "not slow"` switches off the long tests, and an explicit `pytest -m slow` overrides it (the last `-m` wins).
- `--strict-markers` turns a typo into an error.

??? question "Think: somebody wrote `@pytest.mark.slwo` instead of `slow`. What happens without `--strict-markers`?"
    Only a warning, and the test silently will not get into `-m slow`, while with the default `-m "not slow"` it will run every time. With `--strict-markers` the typo stops the collection:

    ```text
    $ pytest -q -o addopts="" demos/test_typo_marker.py
      demos/test_typo_marker.py:8: PytestUnknownMarkWarning: Unknown pytest.mark.slwo - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    1 passed, 1 warning in 0.13s

    $ pytest -q demos/test_typo_marker.py
    ERROR demos/test_typo_marker.py - Failed: 'slwo' not found in `markers` confi...
    !!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!
    ```

    `-o addopts=""` in the first command removes `addopts` from `pytest.ini`, and `--strict-markers` with it.

A marker can not only filter, but also control skipping. In [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py) `postgres` turns into a `skip` with a reason if there is no PostgreSQL database:

```python title="tests/conftest.py (fragment)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """@pytest.mark.postgres without PostgreSQL: a skip with a reason, not a red test."""
    if TEST_DATABASE_URL.startswith("sqlite"):
        skip = pytest.mark.skip(reason="потрібен PostgreSQL: задай TEST_DATABASE_URL")
        for item in items:
            if "postgres" in item.keywords:
                item.add_marker(skip)
```

`pytest_collection_modifyitems` is a **hook**: a function with a special name that pytest itself calls after collecting the tests. Here it adds the `skip` marker to every test labeled `postgres`.

```text
$ pytest -q -rs tests/test_db.py
......s                                                                  [100%]
=========================== short test summary info ============================
SKIPPED [1] tests/test_db.py:53: потрібен PostgreSQL: задай TEST_DATABASE_URL
6 passed, 1 skipped in 0.08s
```

`-rs` prints the reasons for skips (here: "PostgreSQL is needed: set TEST_DATABASE_URL"). A skipped test is not green: CI must have at least one run where it is executed.

## Choosing Tests and Running Again { #selection }

In the simple script, to run one check, we commented out the rest. In pytest the command line does this:

| Command | What it runs |
|---|---|
| `pytest tests/test_text.py` | one file |
| `pytest tests/test_text.py::test_shorten` | one test (with all its cases) |
| `pytest "tests/test_text.py::test_shorten[cut]"` | one `parametrize` case |
| `pytest -k "slugify and not rejects"` | tests whose name has `slugify` but not `rejects` |
| `pytest -m slow` | tests with the marker |
| `pytest -x` | stop at the first failure |
| `pytest --lf` | only those that failed last time (`--last-failed`) |
| `pytest --ff` | first those that failed, then the rest |
| `pytest --co -q` | only show what will be collected (`--collect-only`) |
| `pytest --durations=5` | the five slowest |
| `pytest -s` | do not capture `print` |

The same commands on the broken `reading_time`:

```text
$ pytest -q -x tests
FAILED tests/test_text.py::test_reading_time_table[one-word] - AssertionError...
!!!!!!!!!!!!!!!!!!!!!!!!!! stopping after 1 failures !!!!!!!!!!!!!!!!!!!!!!!!!!!
1 failed, 49 passed, 1 skipped, 1 deselected in 0.47s
$ pytest -q --lf
FAILED tests/test_text.py::test_reading_time_table[just-above] - AssertionErr...
2 failed in 0.09s
```

??? question "Think: `-x` stopped at the first failure, `[one-word]`. Why then did `--lf` run two tests and not one?"
    Because pytest remembers all the failures from previous runs until the test passes. `[just-above]` failed earlier, in the full run, and the run with `-x` simply never reached it. So `--lf` ran both tests that had failed in previous runs.

After the fix, `pytest -q --lf` runs only these two: `2 passed in 0.06s`. pytest keeps the list of failures in `.pytest_cache/` (it is in `.gitignore`). `-p no:cacheprovider` switches the cache off completely, and then `--lf` remembers nothing.

```text
$ pytest -q -k "slugify and not rejects"
4 passed, 66 deselected in 0.19s
```

`-k` looks for a substring in the name of a test, together with the name of the module, the class and the `ids` of the case; it supports `and`, `or`, `not` and brackets.

## Tests in the `unittest` Style { #unittest }

pytest is not the only way. The standard library has `unittest`: tests are methods of a subclass of `TestCase`, and checks are done with `assert…` methods:

```python title="tests/test_unittest_style.py"
class ReadingTimeTest(unittest.TestCase):
    def setUp(self) -> None:                 # before every test, like a fixture
        self.text = "слово " * 201

    def test_rounds_up(self) -> None:
        self.assertEqual(reading_time(self.text), 2)

    def test_wpm_must_be_positive(self) -> None:
        with self.assertRaises(ValueError):
            reading_time(self.text, wpm=-1)
```

| pytest | unittest |
|---|---|
| `assert a == b` | `self.assertEqual(a, b)` |
| `assert x` / `assert not x` | `self.assertTrue(x)` / `self.assertFalse(x)` |
| `assert a in b` | `self.assertIn(a, b)` |
| `pytest.raises(E, match=…)` | `self.assertRaises(E)`, `self.assertRaisesRegex(E, …)` |
| `pytest.approx` | `self.assertAlmostEqual(a, b, places=…)` |
| a fixture | `setUp` / `tearDown`, `setUpClass` |

??? question "Think: why does `unittest` have a separate method for every kind of check, `assertEqual`, `assertIn`, if Python has `assert`?"
    To show the values on failure. An ordinary `assert` without pytest gives a bare `AssertionError`, as we saw in the simple script. `assertEqual(a, b)` knows both values and prints them. pytest solved the same task in another way: it rewrites `assert` itself, so separate methods are not needed.

pytest runs such tests too, so you do not have to choose: you will meet this style in old projects and in Django (`django.test.TestCase` is a subclass of `unittest.TestCase`). pytest fixtures are not passed into `TestCase` methods. For new code pytest is more convenient: an ordinary `assert`, fixtures by name, `parametrize`.

## Test Layout { #layout }

```text
examples/testing/
├── pytest.ini              ← testpaths, pythonpath, markers, addopts
├── newsapp/                ← код застосунку
├── tests/
│   ├── __init__.py         ← tests — пакет: from tests.fakes import FakeMailer
│   ├── conftest.py         ← фікстури для всіх тестів папки
│   ├── fakes.py            ← допоміжний код (не test_*.py — pytest його не збирає)
│   └── test_*.py
└── demos/                  ← поза testpaths: запускається лише явно
```

- **`pythonpath = .`** in `pytest.ini` makes `import newsapp` work without `pip install -e .` and from any folder you run from.
- **`testpaths`** is what to collect when you run just `pytest`. pytest does not touch anything outside it (`demos/`, scripts), but an explicit path `pytest demos/test_failures.py` works.
- **The name of a test module must be unique** if the folders have no `__init__.py`: two `test_api.py` files in different folders give the collection error `import file mismatch`.
- Bigger projects split `tests/` into layers, `unit/` and `integration/`, and set a marker by the folder name ([this is how News Hub does it](#news-hub)).

## In News Hub { #news-hub }

- **Layers and markers by folder.** `tests/unit/` and `tests/integration/`, and the marker is set by the `pytest_collection_modifyitems` hook from the folder name: [step 5, "Unit and Integration Tests"](../tutorials/05_api_testing/test_layers.md#marker-hook). `pytest -m unit` in [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd) runs only the unit layer out of several hundred tests; the current numbers are in the [step 12 checkpoint](../tutorials/12_ci_cd/checkpoint.md#check).
- **`addopts` switches off expensive tests.** In step 12 `addopts = -m "not llm and not docker"`: real LLM calls ([step 7](../tutorials/07_llm_api/index.md)) and the image build ([step 10](../tutorials/10_docker/index.md)) do not start by accident. An ordinary run passes hundreds of tests and skips a few marked ones; those are run separately: `pytest -m llm` and `pytest -m docker` ([step 12 checkpoint](../tutorials/12_ci_cd/checkpoint.md#check)).
- **`skipif` by environment.** The Docker tests have `pytestmark = pytest.mark.skipif(not docker_available(), reason="немає Docker")` (the reason says "no Docker") for the whole module ([`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/docker/test_image.py)).
- **`parametrize` with `ids`** is used in the tests of network errors: `ids=["403", "timeout", "connection-reset"]` ([step 5, "Mocking aiohttp"](../tutorials/05_api_testing/mock_network.md#network-errors)).
- **The order in CI**: first `pytest -m unit -q` (it fails within seconds), then `pytest -q` ([`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml)).

Unlike the example, the `pytest.ini` of News Hub has no `--strict-markers`: an unknown marker there gives only a warning ([step 5, "markers are declared in `pytest.ini`"](../tutorials/05_api_testing/test_layers.md#pytest-ini)).

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a test without `assert`: `reading_time(text) == 1` | the comparison is computed and thrown away; the test is always green | `assert reading_time(text) == 1` |
| several lines inside `with pytest.raises` | the test passes if the wrong line raised the exception | inside `with` only the line that must raise |
| `pytest.raises(ValueError)` without `match` | passes with any `ValueError`, even from somebody else's code | `match="part of the message"` |
| `==` for `float` | `0.1 + 0.2 == 0.3` is `False` | `pytest.approx` |
| only the "convenient" case is checked | a bug at the boundary is not visible | 0, 1, exactly on the boundary, ±1, the smallest allowed |
| Cyrillic in `parametrize` without `ids` | names like `Ур…`, awkward for `-k` | `ids=[...]` |
| a marker is not registered | a warning; with `--strict-markers` a collection error | `markers =` in `pytest.ini` |
| a file `tests_text.py` or `check_text.py` | pytest does not collect it, the tests "disappeared" | `test_*.py`; check with `pytest --co -q` |
| a `TestSomething` class with `__init__` | pytest skips the class with a warning | no `__init__`; do the setup in fixtures |
| `assert` in a helper module | `AssertionError` without values | `pytest.register_assert_rewrite` or the check in the test |

## Debugging { #debugging }

- **A test did not run.** `pytest --co -q` shows what was collected. Not in the list? Check the name of the file and of the function, `testpaths`, `-k`/`-m`/`addopts` (`deselected` in the summary).
- **`ModuleNotFoundError: newsapp`.** There is no `pythonpath = .` in `pytest.ini`, or pytest was not run from the project folder (`rootdir:` in the header of the report says where it took the settings from).
- **You need more details of the difference.** `-vv` gives the full diff without `...` cuts; `-l` (`--showlocals`) shows local variables in the traceback; `--tb=short` or `--tb=line` are shorter.
- **Stop at the place of the failure.** `pytest --pdb` opens the debugger at the first failure; `breakpoint()` in a test stops where you need it (no `-s` needed: pytest turns off output capture by itself).
- **`print` is not visible.** pytest captures the output and shows it only for failed tests; `-s` switches capturing off.
- **A test "fails sometimes".** Run it alone (`-k`), then the whole file, then everything: if it is green alone and red together, the tests share state ([fixtures, scope](fixtures.md#scope)).

## Check Yourself { #questions }

1. What is inconvenient about `assert` checks in an ordinary script? Name three things.
2. Why did the 400-word test pass on the broken `reading_time`, but the one-word test did not?
3. What do the `where` lines in a failure report show?
4. Why should there be only one line inside `with pytest.raises(...)`?
5. Why use `ids` in `parametrize`, if pytest gives names to the cases anyway?
6. What happens to `@pytest.mark.slwo` without `--strict-markers` and with it?
7. How do you run only the tests that failed last time? Where does pytest remember this?
8. Why is the case `wpm=1` important if there is already a test for `wpm=0`?
9. Can you mix `unittest.TestCase` tests and pytest tests in one project?

??? success "Answers"

    1. The values are not visible (`AssertionError` without details); the first failure stops the remaining checks; you have to collect, run and summarize the checks by hand.
    2. `round(2.0)` and `math.ceil(2.0)` are the same, but for one word `round(0.005)` gives `0` and `ceil` gives `1`. The bug shows only near the rounding boundary.
    3. Where a value came from: the function call with arguments that returned it (`0 = reading_time('слово ')`).
    4. Otherwise the test passes even if another line raised the exception, and the line under test did not run at all.
    5. Without `ids` pytest escapes Cyrillic (`У…`), and the names become unreadable and awkward for `-k`.
    6. Without it: a `PytestUnknownMarkWarning`, the test runs but does not get into `-m slow`. With it: a collection error.
    7. `pytest --lf`; the list of failures is in `.pytest_cache/`.
    8. It is the boundary from the other side: the smallest allowed value. Without this test a change from `<= 0` to `<= 1` would go unnoticed.
    9. Yes: pytest runs `TestCase` too. But pytest fixtures are not passed into `TestCase` methods.

## What's Next { #next }

[pytest Fixtures Explained: scope, yield and conftest.py](fixtures.md): where a test gets data and resources from and how to clean up after it.

**Sources:** pytest: [Get Started](https://docs.pytest.org/en/stable/getting-started.html), [How to write and report assertions](https://docs.pytest.org/en/stable/how-to/assert.html) (the sections "Assertions about expected exceptions" and "Assertion introspection details"), [How to parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html), [How to mark test functions](https://docs.pytest.org/en/stable/how-to/mark.html), [How to use skip and xfail](https://docs.pytest.org/en/stable/how-to/skipping.html), [Good Integration Practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html), [Usage and Invocations](https://docs.pytest.org/en/stable/how-to/usage.html), [`pytest.approx`](https://docs.pytest.org/en/stable/reference/reference.html#pytest-approx); Python: [`unittest`](https://docs.python.org/3/library/unittest.html); the Django book: [pytest](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/pytest_basics_full/), [testing foundations](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/testing_foundations_full/).
