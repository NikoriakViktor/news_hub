---
title: "pytest Coverage: Why 100% Is Not Enough, mutmut, Hypothesis"
description: "How to check the quality of tests: pytest-cov and branch coverage, mutation testing with mutmut, Hypothesis, minimum versions, and reviewing AI code."
---

# pytest Coverage: Why 100% Is Not Enough, mutmut, Hypothesis

**In short.** Coverage shows which lines ran during the tests, but not whether the result was checked. Run `pytest --cov --cov-branch` to see missed branches. To check the tests themselves, break the code on purpose or run `mutmut`: if the tests stay green, they do not catch it.

> **What you will take away from this chapter.** First you will check the tests themselves without any libraries: you will record which lines of a function ran during a check (this is how coverage works), and break the code by hand to see whether the checks notice (this is how mutation testing works). You will see that "the line ran" and "the result was checked" are different things. Then tools will do the same: `pytest-cov` with branch coverage, `mutmut`, Hypothesis property tests and a run on the minimum versions of the dependencies through `uv`. And finally, how to use these tools to check code that you did not write, including code from an AI assistant.
>
> Code: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): [`newsapp/text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/text.py), [`tests/test_text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_text.py), [`tests/test_properties.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_properties.py), [`setup.cfg`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/setup.cfg), [`demos/plain_quality.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_quality.py) and the other examples in [`demos/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/demos). Timings, plugin versions and paths depend on the machine. The program output is in Ukrainian, so the text around it explains what you see.
>
> **How to read.** The chapter has "Think" questions. Answer each one yourself first, even by guessing, and only then open the hint.

## Story: "95% coverage" { #story }

News Hub got a coverage report: 95% of the lines run during the tests. Dmytro is pleased: almost everything is checked.

The same week Taras sends a screenshot: the title of a news item sticks out of its card, although the `shorten` function was supposed to cut it to 40 characters. An AI assistant wrote the function, together with its test. The test is green, and the function's lines are 100% covered.

And Taras, an honest critic, replaced the condition `wpm <= 0` with `wpm <= 1` in `reading_time` to "stress test" it, and not a single test turned red. Although that same test checked that `wpm=0` is an error.

??? question "Think: how can a test of a buggy function be green if all of its lines ran during the test?"
    "The line ran" only means that the interpreter passed through it. Coverage does not know whether anyone checked the **result**. A test may call a function and check nothing, check the wrong boundary, or compare the result with the very same wrong formula as in the code. So a green suite with high coverage answers "what ran", not "what was checked". Let us see how to tell these two apart by hand.

## First, plain Python { #plain-python }

The two ideas behind the tools on this page can be reproduced with the standard library.

**Line coverage.** Python can call our function on every line that runs: `sys.settrace`. Let us record the line numbers of the `page_count` function while one `assert` checks it:

```python title="demos/plain_quality.py (fragment)"
SOURCE = '''\
def page_count(total, size):
    pages = total // size
    if total % size:
        pages += 1
    return pages
'''
...
def tracer(frame, event, arg):
    if frame.f_code.co_filename == "pages" and event == "line":
        if executed:
            arcs.append((max(executed) if not arcs else arcs[-1][1], frame.f_lineno))
        executed.add(frame.f_lineno)
    return tracer


sys.settrace(tracer)
assert namespace["page_count"](25, 10) == 3             # the only check
sys.settrace(None)
```

`executed` is the set of lines that ran, and `arcs` holds the transitions "from a line to a line". `page_count(total, size)` counts how many pages of `size` news items are needed for `total` items: 25 items by 10 make 3 pages.

??? question "Think: which lines will `page_count(25, 10)` run? Is there a path in the function that this call did not take?"
    ```text
    $ python demos/plain_quality.py
    1. покриття рядків page_count після page_count(25, 10)
       1  оголошення   def page_count(total, size):
       2  виконано         pages = total // size
       3  виконано         if total % size:
       4  виконано             pages += 1
       5  виконано         return pages
       переходи: 2->3, 3->4, 4->5
       перехід 3->5 (остачі немає, if не виконався) був: False
    ```

    In this output, "оголошення" marks the definition line, "виконано" means "ran", "переходи" are the transitions, and the last line says the transition `3->5` (no remainder, the `if` body did not run) never happened. All lines ran, so there is "100% coverage". But there is a path that was not taken: from the `if` straight to `return` (`3->5`), that is, the "exactly full pages" case, `page_count(20, 10)`. There is no "red" line for it: an `if` without `else` simply has no such line. You can see this gap only in the **transitions**.

**A mutant by hand.** Now let us break `reading_time` the way Taras did, `wpm <= 0` into `wpm <= 1`, and run the same checks on the original and on the broken copy:

```python title="demos/plain_quality.py (fragment)"
def mutant(text: str, wpm: int = 200) -> int:
    if wpm <= 1:                                           # ← the mutation
        raise ValueError("wpm має бути додатним")
    return math.ceil(len(text.split()) / wpm)


def checks(fn, with_wpm_one: bool) -> str:
    try:
        assert fn("слово " * 200) == 1
        try:
            fn("текст", wpm=0)
            return "впала: wpm=0 без помилки"
        except ValueError:
            pass
        if with_wpm_one:
            assert fn("слово " * 3, wpm=1) == 3
        return "усі пройшли"
    except (AssertionError, ValueError) as error:
        return f"впала: {type(error).__name__}"
```

??? question "Think: will the checks "200 words → 1 min" and "`wpm=0` → error" notice the mutant? And if you add "`wpm=1` → works"?"
    ```text
    2. ті самі перевірки на оригіналі й на мутанті
       без перевірки wpm=1:
         оригінал → усі пройшли
         мутант   → усі пройшли  (ВИЖИВ)
       з перевіркою wpm=1:
         оригінал → усі пройшли
         мутант   → впала: ValueError  (вбито)
    ```

    The output compares the original ("оригінал") and the mutant ("мутант"): without the `wpm=1` check both pass everything ("усі пройшли") and the mutant survived ("ВИЖИВ"); with it, the mutant fails with `ValueError` and is killed ("вбито"). The checks looked at the boundary from one side only: that `0` is forbidden. Nobody checked that `1` is **allowed**. One new check, and the mutant is "killed".

??? question "Think: what is awkward about this manual approach when there are hundreds of functions?"
    1. **The tracer is home-made.** For a whole application you need to filter out libraries, build a report per file, keep it between runs and merge it from parallel processes.
    2. **We invented the mutant.** Where else in the code could you break `<`, `+`, `True` or a message string, and would the tests notice? By hand there are hundreds of such changes.
    3. **Every mutant is a separate test run.** Without automation nobody will do this for every line.

    `coverage.py` (through `pytest-cov`) and `mutmut` remove these three pains.

## The problem { #problem }

All tests are green, coverage is 95%. Does that mean the code is correct? No, and here are three ways a green suite lies:

- **a test runs a line but checks nothing.** The line `reading_time(text) == 1` without `assert` gives coverage and catches zero errors;
- **a test checks the wrong boundary.** `wpm=0` fails, and that is checked; that `wpm=1` works is not, and changing `<= 0` to `<= 1` will pass unnoticed. We have just seen this by hand;
- **a test repeats the implementation.** An AI assistant wrote a function and a test for it with the same formula. A mistake in the formula ends up in the expected value too.

There is one more lie outside the code: `requirements.txt` promises `fastapi>=0.121`, while the tests ran only on the latest version. This page is about tools that check the tests themselves: line and branch coverage, mutation testing, property tests, a run on minimum versions, and how to use them to check code you did not write.

## How the tools solve it { #solution }

Each tool answers its own question, and none replaces another:

| Tool | Question | What it will **not** tell you |
|---|---|---|
| line coverage | which line never ran | whether the result was checked |
| branch coverage | which decision (`if`, `for`) was taken only one way | the same |
| mutation testing | whether at least one test notices a change in the code | whether the requirement itself is right |
| property tests | whether a rule holds for any input | you have to state the rule yourself |
| minimum versions | whether what `requirements.txt` promises is true | — |

Coverage is our tracer, but for the whole project, with a report and transitions. Mutation testing is our hand-made mutant, but hundreds of mutants, automatically. Property tests and minimum versions answer questions that we have not yet asked in the plain script.

## How it works inside { #mental-model }

Mutation testing shows the difference between "ran" and "checked" best of all. Here is the path of one mutant in `reading_time`, which has 100% line and branch coverage:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. the mutant"]
        direction LR
        A1["if wpm <= 0:"] --> A2["if wpm <= 1:"]
    end
    subgraph S2 ["2. tests that call reading_time"]
        direction LR
        B1["test_reading_time_table<br>wpm=200"] ~~~ B2["test_wpm_must_be_positive<br>wpm=0 → ValueError"]
    end
    subgraph S3 ["3. the result"]
        direction LR
        C1{"at least one<br>red?"} -- no --> C2["survived<br>the boundary wpm=1 is not checked"]
        C1 -- yes --> C3["killed"]
    end
    subgraph S4 ["4. a new test"]
        direction LR
        D1["reading_time(words(3),<br>wpm=1) == 3"] --> D2["on the mutant: ValueError<br>killed"]
    end
    S1 --> S2 --> S3
    C2 --> S4

    class A1,B1,B2 step
    class A2 warning
    class C1 decision
    class C2 error
    class C3,D1,D2 success
```

## Coverage: lines and branches { #coverage }

`pytest-cov` (a wrapper around coverage.py) shows which lines ran during the tests:

```text
$ pytest -q --cov=newsapp --cov-branch --cov-report=term-missing
Name                  Stmts   Miss Branch BrPart  Cover   Missing
-----------------------------------------------------------------
newsapp/__init__.py       0      0      0      0   100%
newsapp/alerts.py         4      0      0      0   100%
newsapp/api.py           77      1      2      0    99%   60
newsapp/digest.py        18      0      4      0   100%
newsapp/mail.py          19      7      0      0    63%   23-28, 33
newsapp/storage.py       39      1      2      1    95%   27
newsapp/text.py          18      0      8      0   100%
-----------------------------------------------------------------
TOTAL                   175      9     16      1    95%
```

| Column | What it means |
|---|---|
| `Stmts` / `Miss` | statements in total / never executed |
| `Branch` / `BrPart` | transitions (exits from `if`, `for`, `while`) in total / only partly taken |
| `Missing` | the numbers of lines (`23-28`) and transitions (`7->9`) that did not happen |

??? question "Think: `mail.py` is only 63% covered. Is that bad? What should you do?"
    First answer **why** the lines did not run. `mail.py 23-28, 33` is the real SMTP send. It is deliberately replaced in all tests ([Mock, Stub and Fake](test_doubles.md)): a test with a real SMTP server is a separate integration test. Here the answer is "that is intended", and there is nothing to do. A red line is a reason to ask a question, not a task to "color it in".

Every red line is a **question**, not a task "cover it":

- `mail.py 23-28, 33`: "intended", as above.
- `api.py 60`: the real `get_mailer` (`return request.app.state.mailer`): the mailing tests replace it, and the test without replacements does not call `/digest`. Here the answer is "a gap": no test checks the real chain `lifespan → app.state.mailer → get_mailer` ([Testing FastAPI, real dependencies](testing_fastapi.md#real-dependencies)).
- `storage.py 27`: the non-SQLite branch in `make_engine`; the run with `TEST_DATABASE_URL` on PostgreSQL executes it ([Tests with a Database](test_databases.md#sqlite-vs-postgres)).

In the same way, in [step 5](../tutorials/05_api_testing/coverage.md#red-lines) red lines turned into five new tests, and one of them found a bug in the code: `fakerbc.ua` passed the domain check. The same page explains why async SQLAlchemy needs `concurrency = thread,greenlet` in `.coveragerc`, otherwise the report is too low.

### Why branches and not just lines { #branch }

This is the function from our tracer, now in a file:

```python title="demos/pages.py"
def page_count(total: int, size: int) -> int:
    """How many pages of size news items are needed for total news items."""
    pages = total // size
    if total % size:
        pages += 1                      # an incomplete last page
    return pages
```

One test, `page_count(25, 10) == 3`, runs **every** line. What will coverage.py say with `--cov-branch` and without it?

```text
$ pytest -q demos/test_pages.py --cov=demos.pages --cov-report=term-missing
Name             Stmts   Miss  Cover   Missing
demos/pages.py       5      0   100%
$ pytest -q demos/test_pages.py --cov=demos.pages --cov-branch --cov-report=term-missing
Name             Stmts   Miss Branch BrPart  Cover   Missing
demos/pages.py       5      0      2      1    86%   7->9
```

`7->9` is the transition from the `if` straight to `return`, that is, the "exactly full pages" case (`total=20`). It is the same `3->5` from our tracer, only with the line numbers of the file. It never ran. Line coverage does not see it: an `if` without `else` has no line that could stay red. So `branch = true` is a default setting for any project.

### 100% is not the goal { #not-a-goal }

??? question "Think: can you get 100% of lines and branches in `text.py` without checking a single result?"
    Yes. A line counts as covered if it **ran**, even when no `assert` checked the result:

    ```python title="demos/test_no_asserts.py"
    def test_calls_everything() -> None:
        reading_time("слово " * 201)
        slugify("Уряд ухвалив бюджет")
        shorten("Коротко", 10)
        shorten("Уряд ухвалив бюджет", 6)
        for broken in (lambda: reading_time("x", wpm=0), lambda: slugify("?!"), lambda: shorten("x", 0)):
            with contextlib.suppress(ValueError):
                broken()
    ```

    ```text
    $ pytest -q demos/test_no_asserts.py --cov=newsapp.text --cov-branch --cov-report=term-missing
    Name              Stmts   Miss Branch BrPart  Cover   Missing
    newsapp/text.py      18      0      8      0   100%
    ```

    100% of lines and branches, and not one check. When coverage becomes the goal (a `--cov-fail-under=100` threshold in CI), exactly such tests appear. A threshold is useful in another way: as protection against a **drop** in coverage (`--cov-fail-under=90`, not lower than what you have), while lines that are deliberately not tested are marked explicitly (`# pragma: no cover`, `exclude_also` in `.coveragerc`), so that every exception is visible in the code.

## Mutation testing { #mutation }

Coverage answers "what ran". Mutation testing answers "would the tests **notice** an error". The tool makes small changes in the code, **mutants**: `<` into `<=`, `1` into `2`, `True` into `False`, a message string into `None`, and for each one runs the tests that execute the changed code. If at least one test fails, the mutant is **killed**. If all are green, the mutant has **survived**, and this is a place where nobody would have noticed an error. This is our hand-made mutant from the script, only there are hundreds of them and the tool creates them.

```ini title="setup.cfg"
[mutmut]
source_paths = newsapp/
```

```bash
pip install mutmut
mutmut run            # a copy of the code is in mutants/ (in the example's .gitignore)
mutmut results        # the list of surviving mutants
mutmut show newsapp.text.x_shorten__mutmut_3
```

The first run, on the tests without three boundary tests (`wpm=1`, `limit=1`, the message for `limit=0`):

```text
⠸ 212/212  🎉 148 🫥 32  ⏰ 0  🤔 0  🙁 32  🔇 0  🧙 0
$ mutmut results | grep text
    newsapp.text.x_reading_time__mutmut_2: survived
    newsapp.text.x_shorten__mutmut_3: survived
```

`🎉` means killed, `🙁` survived, `🫥` no test runs this code (`mail.py`, real SMTP), `⏰` the tests hung (also counted as detected). The two mutants that survived in `text.py`:

```diff
 def reading_time(text: str, wpm: int = WORDS_PER_MINUTE) -> int:
-    if wpm <= 0:
+    if wpm <= 1:
         raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
```

```diff
     if limit < 1:
-        raise ValueError(f"limit має бути щонайменше 1, а маємо {limit}")
+        raise ValueError(None)
```

??? question "Think: the second mutant has a test `pytest.raises(ValueError)` around `shorten("x", 0)`. Why did it not kill `raise ValueError(None)`?"
    Because `ValueError(None)` is still a `ValueError`. The test checked only the **type** of the exception, not the message. The mutant suggests what the test should be: `pytest.raises(ValueError, match="щонайменше 1, а маємо 0")` (the message says "at least 1, but we have 0"). Then an empty message no longer passes.

Both are real gaps:

- **`reading_time`**: a gap that coverage does not show: all lines and branches of the function ran. But only "`wpm=0` is an error" was checked, not that `wpm=1` is **allowed**. The boundary from the other side;
- **`shorten`**: no test ran the `limit < 1` branch, and coverage showed this too: line 26 of `text.py` was red (`92%` in the report with branches). mutmut treats code as covered if a test calls the **function**, so the mutant is marked `survived`, not "no tests". It also suggests what the test should look like: `pytest.raises(ValueError)` without `match` would not have killed it.

Three new tests in [`tests/test_text.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_text.py), namely `test_wpm_one_is_allowed`, the `limit-1` case in the `test_shorten` table and `test_shorten_rejects_zero_limit` with `match="щонайменше 1, а маємо 0"`, and `text.py` has no surviving mutant left (25 of 25 killed):

```text
⠏ 212/212  🎉 150 🫥 32  ⏰ 0  🤔 0  🙁 30  🔇 0  🧙 0
```

For comparison, the same `mutmut` with the test without checks from the [previous section](#not-a-goal) instead of the real tests: 14 of the 25 mutants in `text.py` survived, although coverage was 100%.

### How to read surviving mutants { #survivors }

??? question "Think: a mutant replaced `encoding="utf-8"` with `encoding="UTF-8"` in `write_digest` and survived. Should you write a test that kills it?"
    No. Python treats both spellings as the same encoding, so the behavior did not change. Such a mutant is **equivalent**: no correct test can kill it. The first question about every surviving mutant is "did the behavior change?"

Not every mutant is a mistake in the tests. Among the 30 mutants that survived in the rest of the example code:

| Mutant | What it is |
|---|---|
| `encoding="utf-8"` → `encoding="UTF-8"` in `write_digest` | **equivalent**: behavior did not change, and the test was not supposed to notice |
| `mkdir(parents=True)` → `parents=None` | a gap: the test writes into `tmp_path / "out"`, where the parent folder already exists; deeper nesting is not checked |
| `order_by(Article.id)` → `order_by(None)` in `search` | a gap or luck: SQLite returns rows in insertion order even without `ORDER BY` |
| `isolation_level = None` → `""` in SQLite | a subtle spot of the `SAVEPOINT` recipe; worth a separate test if you change the recipe |

Mutation testing is slow (every mutant is a test run) and noisy with equivalent mutants. So it is not run on every commit but on critical code (money, permissions, boundaries) or before a refactoring, to know which tests you can trust. The main value is **the specific lines** where the tests are blind.

## Property tests { #properties }

An ordinary test is an example: "for the input `("Уряд ухвалив бюджет", 10)` the output is `"Уряд ухва…"`" (the title means "The government passed the budget"). We invent the examples ourselves, so we check the cases we thought of.

??? question "Think: what rule must hold for `shorten(title, limit)` for **any** title and any `limit >= 1`?"
    At least two: the result is **no longer** than `limit`; if the title is short enough already, it **does not change**, and if it was cut, it ends with "…" and begins with the start of the title. These rules do not depend on particular words, so you can check them on hundreds of random inputs.

A property test states a **rule** for any input, and the Hypothesis library generates hundreds of inputs itself and, once it finds a violation, **shrinks** it to the smallest example:

```python title="tests/test_properties.py (fragment)"
titles = st.text(min_size=0, max_size=120)
limits = st.integers(min_value=1, max_value=150)


@given(titles, limits)
def test_shorten_never_exceeds_limit(title: str, limit: int) -> None:
    assert len(shorten(title, limit)) <= limit


@given(titles, limits)
def test_shorten_keeps_short_titles_and_marks_cut_ones(title: str, limit: int) -> None:
    result = shorten(title, limit)
    if len(title) <= limit:
        assert result == title
    else:
        assert result.endswith("…") and title.startswith(result[:-1])
```

`st.text(...)` and `st.integers(...)` are **strategies**: descriptions of which values to generate. `@given` runs the test many times, each time with new values.

Properties worth looking for: **a boundary** (the length is no greater than `limit`), **preservation** (a short title does not change), **idempotence** (`slugify(slugify(t)) == slugify(t)`), **reversibility** (`loads(dumps(x)) == x`), **comparison with a simple implementation** (a fast algorithm gives the same as a slow obvious one). Hypothesis saves the examples it found in `.hypothesis/` and checks them first next time.

## Reviewing AI code with tests { #ai-code }

AI assistants write code quickly and confidently, and they are just as confidently wrong: on boundaries, empty data, rounding. Code from an AI is like code from a new colleague: **you accept it only after checking**. Here is the function from the story. The assistant was asked to "cut the title to `limit` characters and add an ellipsis":

```python title="demos/ai_shorten.py"
def shorten(title: str, limit: int) -> str:
    if len(title) > limit:
        return title[:limit] + "…"
    return title
```

Ask the same assistant for a test, and you get this:

```python title="demos/test_ai_shorten.py (fragment)"
def test_written_by_ai_repeats_the_implementation() -> None:
    """A "test" generated by the same assistant: the expected value is computed with the same formula."""
    title, limit = "Уряд ухвалив бюджет", 10
    assert shorten(title, limit) == title[:limit] + "…"
```

??? question "Think: the test is green. How long is the result of `shorten("Уряд ухвалив бюджет", 10)`? And why did the test not notice?"
    11 characters: 10 characters of the title plus "…". The test did not notice because it **repeats the implementation**: the expected value `title[:limit] + "…"` is computed with the same formula as in the code. If the formula is wrong, the expected value is wrong in the same way. That is why the card on Taras's screen "stuck out".

Expectations must come from the **requirements**, not from the code. The requirement here is "no longer than `limit`". The same property tests against the assistant's code:

```text
$ pytest demos/test_ai_shorten.py
demos/test_ai_shorten.py .FF                                             [100%]

title = '00', limit = 1

    @given(st.text(max_size=120), st.integers(min_value=1, max_value=150))
    def test_never_exceeds_limit(title: str, limit: int) -> None:
>       assert len(shorten(title, limit)) <= limit
E       AssertionError: assert 2 <= 1
E        +  where 2 = len('0…')
E        +    where '0…' = shorten('00', 1)
E       Failing test case: test_never_exceeds_limit(
E           title='00',
E           limit=1,
E       )
E       Explanation:
E           This is the first line which was always and only run by failing test cases:
E               .../examples/testing/demos/ai_shorten.py:6
...
>       with pytest.raises(ValueError):
E       Failed: DID NOT RAISE ValueError
================================== Hypothesis ==================================
`git apply .hypothesis/patches/2026-12-16--2d006c37.patch` to add failing test cases to your code.
=========================== short test summary info ============================
FAILED demos/test_ai_shorten.py::test_never_exceeds_limit - AssertionError: a...
FAILED demos/test_ai_shorten.py::test_zero_limit_is_rejected - Failed: DID NO...
========================= 2 failed, 1 passed in 2.46s ==========================
```

Hypothesis found an example and shrank it to the smallest: a title of two characters, `limit=1`, and the result `'0…'` of length 2. The assistant's code adds "…" **on top of** the limit, and for `limit=0` it silently returns `"…"` instead of an error. The assistant's test did not see this because it checked the formula, not the promise. New versions of Hypothesis also show the line that only the inputs breaking the property executed (`ai_shorten.py:6`, `return title[:limit] + "…"`), and offer a patch that adds the found example to the test.

!!! tip "Checklist: tests for someone else's code"
    1. **The specification first**: what the function promises, which inputs are allowed, what to do with the disallowed ones. Write it down as tests before reading the code.
    2. **Boundaries**: 0, 1, empty, negative, very large, exactly on the boundary, the smallest allowed.
    3. **Properties** that must hold for any input: length, sum, count, order, idempotence.
    4. **A test must fail on broken code**: break a line and run it. A test that passes on any code is not a test. Mutation testing does this automatically.
    5. **Expected values come from the requirements**, not from the implementation.
    6. **The assistant's tests are code to review too**: do they lock in a bug as correct behavior (`assert parse("не xml") == []`)?
    7. **Code you cannot explain does not go into `main`**, whoever wrote it.

To see this on a whole news source written by an AI agent, with two runs, a specification that cannot be bypassed and a review that found three cases outside it, go to [step 6](../tutorials/06_ai_dev_tools/review_with_tests.md).

## Minimum versions of dependencies { #min-versions }

`fastapi>=0.121` in `requirements.txt` is a promise: "works with 0.121 and newer".

??? question "Think: the tests are green after `pip install -r requirements.txt`. Does that prove the application works with FastAPI 0.121?"
    No. `pip` installs the **newest** versions that satisfy `>=`, so the tests ran only on those. A user who already has FastAPI 0.121 in the environment gets a version on which nobody has run anything. The lower bound has to be checked just like the code.

`pip` cannot install the lowest allowed versions, but [`uv`](https://docs.astral.sh/uv/) can:

```bash
uv venv -p 3.10 ~/venvs/testing_min
VIRTUAL_ENV=~/venvs/testing_min uv pip install --resolution lowest-direct -r requirements.txt
~/venvs/testing_min/bin/python -m pytest -q
```

```text
fastapi           0.121.0
httpx             0.28.0
httpx2            2.0.0
hypothesis        6.100.0
pydantic          2.14.3
pytest            8.2.0
pytest-asyncio    0.24.0
pytest-cov        5.0.0
pytest-xdist      3.5.0
sqlalchemy        2.0.30
starlette         0.49.3
Python 3.10.19
.........................s...........................................    [100%]
  .../starlette/testclient.py:51: DeprecationWarning: The anyio.abc.BlockingPortal alias is deprecated, use anyio.from_thread.BlockingPortal instead.
68 passed, 1 skipped, 1 deselected, 1 warning in 1.36s
```

- `--resolution lowest-direct` takes the lowest versions of the **direct** dependencies from `requirements.txt`; indirect ones (`starlette`, `pydantic`, `anyio`) are resolved as usual. That is why `pydantic 2.14.3`: its version was chosen not by the file but by FastAPI.
- Python is the oldest one the project promises to support. The syntax of newer versions (`match`, `type X = ...`, `except*`) would fail on it at once.
- The warning comes from the old Starlette, not from the example code: it does not appear on the newest versions.

Here the lower bounds are truthful. When they are not, the run finds an error that fresh versions do not show at all: in [step 5](../tutorials/05_api_testing/min_versions.md#finding) the News Hub parser failed with `TypeError` on beautifulsoup4 4.12, which `requirements.txt` allowed. If you find an incompatibility, fix the code so that it works at both ends of the range, or raise the lower bound.

## The test suite: what to check and where { #what-to-test }

Many fast tests of single functions, fewer integration tests, even fewer slow end-to-end ones (the test pyramid, explained in the [Django book](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/testing_foundations_full/)). For an API it looks like this:

| What | Level | How | Page |
|---|---|---|---|
| pure functions: `reading_time`, `slugify`, `shorten` | unit | `parametrize` over boundaries, `pytest.raises`, properties | [pytest Basics](pytest_basics.md) |
| Pydantic models, validators | unit | valid and invalid data, the error `loc` | [Part III](../02_typing_and_pydantic/README.md) |
| mail, network, LLM, time | system boundary | a fake or mock through a parameter; `patch` where it is used | [Mock, Stub and Fake](test_doubles.md) |
| the repository and database constraints | integration | a real database, a transaction per test, PostgreSQL in CI | [Tests with a Database](test_databases.md) |
| endpoints, middleware, errors | integration | `TestClient`, `dependency_overrides`, `422`/`404`/`409`/`500` | [Testing FastAPI](testing_fastapi.md) |
| someone else's and AI code | unit + properties | specification → boundaries → the test fails on broken code | [above](#ai-code) |
| the promises of `requirements.txt` | the whole suite | `--resolution lowest-direct`, the oldest Python | [above](#min-versions) |

## In News Hub { #news-hub }

- **Branch coverage with `.coveragerc`** (`branch = true`, `concurrency = thread,greenlet`): after step 5 it is 99%, and the uncovered branch in `ScrapeRequest` found the `endswith("rbc.ua")` bug ([step 5, coverage](../tutorials/05_api_testing/coverage.md)).
- **Minimum versions in CI.** The job `pytest · мінімальні версії (Python 3.11)` (pytest, minimum versions) in [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) runs `uv pip install --resolution lowest-direct -r requirements-dev.txt` on every push ([step 12, minimum versions](../tutorials/12_ci_cd/what_to_check.md#min-versions)).
- **Reviewing AI code with tests.** An AI agent wrote the second news source; the specification is tests written before the code, and `tests/unit/test_pravda_review.py` holds three cases that a review found: "the test failed on the assistant's code, and passes after the fix" ([step 6](../tutorials/06_ai_dev_tools/review_with_tests.md)).
- **A test that fails on broken code is the rule for checking.** The rate limit test on concurrent requests was checked by substituting a "naive" counter: on fakeredis it is green even with the bug, so only a run against a real Redis counts as proof of atomicity ([step 5, the limits of a fake](../tutorials/05_api_testing/fake_server.md#fakeredis-limit)).
- **Mutation testing and Hypothesis** are not used in News Hub: they are the tools from this page that you can add to critical spots (the domain check, rate limit, date parsers).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| a `--cov-fail-under=100` threshold as the goal | tests without `assert`, just to "color in" lines | a threshold only against a drop; an exception is `# pragma: no cover` with a reason |
| coverage without `--cov-branch` | untaken decisions in an `if` without `else` are invisible | `branch = true` in `.coveragerc` |
| the expected value computed with the formula from the code | the mistake in the formula is in the test too | a value from the requirements, computed by hand |
| the test was never seen red | unknown whether it checks anything at all | break the code and run it; mutation testing |
| `raises(ValueError)` without `match` | a mutant with an empty message survives | `match="part of the message"` |
| every surviving mutant is "a bug in the tests" | wasted work on equivalent mutants | first ask "did the behavior change?" |
| `>=` in `requirements.txt` without a run on the lower bound | a user with an older version gets `TypeError` | `uv pip install --resolution lowest-direct` in CI |
| the assistant's tests accepted without review | a bug is locked in ("broken XML → `[]`") | tests are code to review too |

## Debugging { #debugging }

- **Which tests run a line:** `pytest --cov=newsapp --cov-context=test` + `coverage html --show-contexts`: the HTML report shows next to every line which tests executed it.
- **The HTML coverage report:** `--cov-report=html` → `htmlcov/index.html`; red is lines, yellow is partly taken branches.
- **Mutant details:** `mutmut show <name>` gives the diff; `mutmut browse` is an interactive viewer; `mutmut apply <name>` applies the mutant to the code so you can run tests by hand (then `git checkout`).
- **Hypothesis found an example:** it prints a `Failing test case` with the arguments. Copy them into an ordinary test (`@example(title="00", limit=1)` or a separate `parametrize` row) so that the regression is always checked.
- **What is installed on minimum versions:** `uv pip list` in that environment; a version above the lower bound was raised by another dependency (like `pytest 8.2.0` through `pytest-asyncio 0.24` in [step 5](../tutorials/05_api_testing/min_versions.md#lowest-env)).

## Check yourself { #questions }

1. What did the home-made tracer record in the plain script, and which transition was missing in `page_count(25, 10)`?
2. How is branch coverage different from line coverage? Give an example where lines are 100% and branches are not.
3. Why does 100% coverage not guarantee good tests?
4. What does "the mutant survived" mean? Is it always a gap in the tests?
5. Why did the mutant `wpm <= 1` survive although a `wpm=0` test existed?
6. Why is a test that repeats the formula of the implementation dangerous?
7. What does Hypothesis do after it finds an input that breaks a property?
8. What does `--resolution lowest-direct` check, and why is `pydantic` not the lowest version in that run?
9. Why should you see your test red at least once?

??? success "Answers"

    1. The numbers of the lines that ran and the transitions between them. The transition `3->5` (from the `if` straight to `return` when there is no remainder) did not happen, although all lines ran.
    2. Branches also count transitions: both exits of every `if`/`for`. `page_count(25, 10)` runs all lines but not the "no remainder" branch (`7->9`).
    3. Coverage counts executed lines, not checked results; a test without `assert` gives the same 100%.
    4. No test failed on the changed code. Not always: a mutant can be equivalent (`"utf-8"` → `"UTF-8"`).
    5. The test only checked that `0` is an error; there was no "`1` is allowed" case, so nobody noticed the shifted boundary.
    6. A mistake in the formula ends up in the expected value: the test passes on wrong code.
    7. It shrinks it to the smallest example (`title='00', limit=1`) and prints it as a `Failing test case`; it saves it in `.hypothesis/` for later runs.
    8. That the lower bounds of the direct dependencies in `requirements.txt` are true. `pydantic` is an indirect dependency, and FastAPI resolved its version.
    9. A test that was never seen red could pass on any code and check nothing.

## What's next { #next }

Part VIII is [API Security](../08_security/README.md). The tests from this part are a tool there too: every access rule has a test that checks a refusal (`401`, `403`), not only success.

**Sources:** [coverage.py](https://coverage.readthedocs.io/): [Branch coverage measurement](https://coverage.readthedocs.io/en/latest/branch.html), [Excluding code from coverage](https://coverage.readthedocs.io/en/latest/excluding.html), [Measurement contexts](https://coverage.readthedocs.io/en/latest/contexts.html); Python: [`sys.settrace`](https://docs.python.org/3/library/sys.html#sys.settrace); [pytest-cov](https://pytest-cov.readthedocs.io/); [mutmut](https://mutmut.readthedocs.io/); [Hypothesis](https://hypothesis.readthedocs.io/): [What you can generate and how](https://hypothesis.readthedocs.io/en/latest/reference/strategies.html); uv: [Resolution strategy](https://docs.astral.sh/uv/concepts/resolution/#resolution-strategy); Martin Fowler: [Test Pyramid](https://martinfowler.com/bliki/TestPyramid.html), [Test Coverage](https://martinfowler.com/bliki/TestCoverage.html); the Django book: [testing foundations](https://nikoriak.dev/notes_chat_app/en/08_testing_and_quality/testing_foundations_full/).
