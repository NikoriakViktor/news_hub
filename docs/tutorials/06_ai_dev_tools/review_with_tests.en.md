---
title: "How to Review AI-Generated Code: Tests and a Checklist"
description: "How to review AI-generated code: ask what happens if, write a test for every finding, three flaws behind green tests, another OS and a ready checklist."
---

# How to Review AI-Generated Code: Tests and a Checklist

**In short.** Check AI code with "what happens if" questions: the data is empty, a field is missing, the format is broken, the time zone or operating system is different. For every finding write a test that fails on the agent's code, and only then fix it. The worst AI bug does not crash; it gives a plausible untruth.

> Step 6 · section 3 of 3. Code: [`tests/unit/test_pravda_review.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda_review.py), [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/models.py), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/requirements.txt).
> Theory: [Part IX. An AI Agent in the Project](../../09_integrations/ai_dev_tools.md), [Part IX. Integrations: WebSocket, LLM, Telegram, AI Agent](../../09_integrations/README.md).

> **What you will take from this section.** You will learn to review code written by an agent not "by eye" but with tests: read it with the question "what happens if…" and write down each finding as a test that fails on the agent's code. You will find three flaws in code that passed the whole specification, imitate Windows on Linux with one line, and take away a review checklist. And at the end there is the case of a bigger AI project where ten flaws produced no error.

## The Task { #task }

Run B of the [experiment](two_prompts.md#run-b) made all 18 specification tests green, `mypy --strict` clean, and the tests were not changed. Can it be merged?

??? question "Think: the specification is green, the types are clean, the tests are unchanged. What else can be wrong?"
    Everything the specification did not ask about. Tests check only the cases written in them. The agent's code may behave however it likes on data that is not in the fixture, on another operating system, on other library versions. A green run says "the requirements we wrote down are met", not "the code is correct".

A green specification is not the end of the work. It checks what it was **asked** about. The reviewer looks for something else: what the code will do where the specification was silent. The method is to read the agent's code line by line with the question **"what happens if…"**, and to write down every answer you do not like as a test.

## The Idea: Accepting a Renovation { #idea }

Craftsmen have tiled a bathroom. You check: level, even joints, the colours in the contract. All according to the contract. But an experienced foreman does not stop there. They pour a bucket of water on the floor: will it run into the drain or go under the door? They open the hot water fully: does the joint leak? They tap the tiles: are there hollows? None of these points was in the contract. But they decide whether the renovation lasts a year or ten.

| Accepting a renovation | Reviewing the agent's code |
|---|---|
| points of the contract | specification tests |
| "what if you pour a bucket of water?" | "what happens if there is no `<category>`?" |
| tap the tiles | read the code line by line |
| a note in the acceptance report: "the drain does not work" | a reviewer's test that **fails** on the agent's code |
| fix + check again | fixed code + the same test, now green |

The idea of the section: **every finding of the reviewer becomes a test**. Without a test a fix is only an opinion; with a test it is a requirement that the next change will not break unnoticed.

## Three Cases outside the Specification { #findings }

| What happens if… | The agent's code | It should be |
|---|---|---|
| a news item has no `<category>` | category from the URL: `/news/2026/09/26/…` → **"2026"** (for rbc.ua the section is the second path segment, for pravda the first) | `«Новини»` ("News") |
| a news item has no `<pubDate>` or it is broken | `ValueError`, and the **whole feed** is lost because of one item | this item without a time, the rest as they are |
| Windows without the `tzdata` package | `ZoneInfoNotFoundError` on `import news_hub.rss`: Windows has no system time zone database | `tzdata` in `requirements.txt` |

None of the cases shows on the specification fixture: every news item there has a `<category>` and a correct `pubDate`, and the tests run on Linux with a system time zone database.

??? question "Think: a news item has no `<pubDate>`. What is better: to raise an error or to keep the item without a time? And if it is one item out of fifty?"
    For **one** item, keep it without a time: the `published_time` field in `NewsItem` is optional anyway, and an item without a time is legal. But an error that flies out of `parse_pravda_rss` cuts off the loop over **all** entries, and 49 good items vanish together with one incomplete one. Compare with broken XML: there the **whole** document is broken, and `ValueError` is the right reaction. The line is simple: if one item is broken, we handle it; if the whole feed is broken, we say so out loud.

## Change 1: the Reviewer's Tests { #review-tests }

Each finding is a test that **fails on the agent's code**. Without such a test a fix is only the reviewer's opinion; with it, it is a requirement that the next change (by a human or an agent) will not break unnoticed.

```python title="tests/unit/test_pravda_review.py"
ITEM = ('<item><title>Уряд оновив правила вступу до університетів</title>'
        '<link>https://www.pravda.com.ua/news/2026/09/26/7501001/</link>{extra}</item>')


def feed(*items: str) -> str:
    return "<rss><channel>" + "".join(items) + "</channel></rss>"


def test_item_without_category_is_not_named_after_year() -> None:
    """Without <category> the category was taken from the URL: /news/2026/09/26/… → «2026»."""
    valid, _ = validate_news(parse_pravda_rss(feed(ITEM.format(extra="<pubDate>Sat, 26 Sep 2026 21:40:00 +0300</pubDate>"))))
    assert [n.category for n in valid] == ["Новини"]


def test_item_without_pub_date_does_not_break_feed() -> None:
    """One item without <pubDate> raised ValueError — and the whole feed was lost."""
    news = parse_pravda_rss(feed(ITEM.format(extra="<category>Новини</category>"),
                                 ITEM.replace("7501001", "7501002").format(extra="<pubDate>garbage</pubDate>")))
    assert [n["datetime"] for n in news] == ["", ""]
    valid, rejected = validate_news(news)
    assert (len(valid), rejected, valid[0].published_time) == (2, [], None)


def test_rss_module_imports_without_system_tz_database() -> None:
    """Windows has no system time zone database: ZoneInfo("Europe/Kyiv") takes it from the tzdata package.

    We imitate this: PYTHONTZPATH points into nothing. Without tzdata in requirements.txt the import failed
    (ZoneInfoNotFoundError) — on Windows news_hub.rss would not import at all.
    """
    code = "import news_hub.rss as r; print(r.KYIV)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            env={"PYTHONTZPATH": "/nonexistent", "PATH": ""}, cwd=".")
    assert result.returncode == 0, result.stderr[-300:]
    assert result.stdout.strip() == "Europe/Kyiv"
```

- **A minimal feed inside the test itself.** `feed(ITEM…)` is one or two news items with exactly the defect we check. A big fixture would only hide what the test is about.
- **Two levels in the second test.** Raw `RawNews`: `datetime == ""`; after the model both items are valid, `rejected` is empty, `published_time is None`. An item without a time is legal, a lost feed is not.
- **Another OS without another OS.** The third test starts a separate Python process with `PYTHONTZPATH` pointing into nothing: this way Linux behaves like Windows without a system zone database. The database can then be found only in the `tzdata` package, if it is installed.

??? question "Think: why does the third test need a separate process (`subprocess.run`)? Why not change `PYTHONTZPATH` right in the test with `monkeypatch.setenv`?"
    Because `zoneinfo` reads `PYTHONTZPATH` once, at import time, and remembers the paths. By the time the test starts working, `news_hub.rss` is already imported (the neighbouring tests import it), and `ZoneInfo("Europe/Kyiv")` is already found and cached. An environment variable set later changes nothing. A run without the `tzdata` database:

    ```python
    import os, zoneinfo
    print("TZPATH до:", zoneinfo.TZPATH[:1])
    os.environ["PYTHONTZPATH"] = "/nonexistent"
    print("TZPATH після setenv:", zoneinfo.TZPATH[:1])
    print(zoneinfo.ZoneInfo("Europe/Kyiv"))
    ```

    The output labels `до` and `після` mean "before" and "after":

    ```text
    TZPATH до: ('/usr/share/zoneinfo',)
    TZPATH після setenv: ('/usr/share/zoneinfo',)
    Europe/Kyiv
    ```

    A fresh Python process starts from zero: it reads the variable, looks for the database and imports the module, just as it would on Windows.

### The Result: 3 failed on the Agent's Code { #before }

The agent's code before the review is restored in a copy of the step from the diff [below](#fix), and `tzdata` is not installed in that environment:

```text
$ pytest -q -p no:cacheprovider tests/unit/test_pravda.py tests/unit/test_pravda_review.py
…
FAILED tests/unit/test_pravda_review.py::test_item_without_category_is_not_named_after_year
FAILED tests/unit/test_pravda_review.py::test_item_without_pub_date_does_not_break_feed
FAILED tests/unit/test_pravda_review.py::test_rss_module_imports_without_system_tz_database
3 failed, 18 passed in 0.42s
```

The specification: 18 passed, as the agent reported. The reviewer's tests: all three red. The third shows the reason in the `stderr` of the child process:

```text
$ PYTHONTZPATH=/nonexistent python -c "import news_hub.rss"
…
  File "/usr/lib/python3.12/zoneinfo/_common.py", line 24, in load_tzdata
    raise ZoneInfoNotFoundError(f"No time zone found with key {key}")
zoneinfo._common.ZoneInfoNotFoundError: 'No time zone found with key Europe/Kyiv'
```

## Change 2: the Fix, a Few Lines { #fix }

In the step code the fix is marked with the comment «Рецензія» ("Review"):

```diff title="news_hub/rss.py і models.py: код агента → після рецензії"
 def _kyiv_datetime(pub_date: str) -> str:
-    parsed = parsedate_to_datetime(pub_date)
+    try:
+        parsed = parsedate_to_datetime(pub_date)
+    except (TypeError, ValueError):
+        return ""                                   # новина без часу, а не втрачена стрічка
+    if parsed.tzinfo is None:
+        parsed = parsed.replace(tzinfo=timezone.utc)  # «-0000» — це UTC, а не час сервера
     return parsed.astimezone(KYIV).replace(tzinfo=None).isoformat()
 ...
-        if len(path) > 1:
-            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
+        section = path[1] if is_rbc_host(parts.hostname) and len(path) > 1 else (path[0] if path else "")
+        if section:
+            derived["category"] = CATEGORIES.get(section, section.capitalize())
```

```text title="requirements.txt"
tzdata>=2024.1          # крок 6: ZoneInfo("Europe/Kyiv") у Windows (немає системної бази поясів)
```

??? question "Think: why the line `parsed.replace(tzinfo=timezone.utc)` if no specification test required it?"
    Because `parsedate_to_datetime` returns a datetime **without a zone** for `-0000`. If you pass such a "naive" datetime into `astimezone`, Python treats it as the local time of the **machine where the code runs**. On a server in UTC you get one thing, on a laptop in Kyiv another. Code whose result depends on the server clock is a quiet bug that you will not see on your own machine. The run is right below.

Why it is this way, on real calls ([`examples/ai_dev_tools/rss_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rss_demo.py), section 4):

```python
from email.utils import parsedate_to_datetime

no_tz = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 -0000")
print("-0000 → tzinfo:", no_tz.tzinfo)
for value in ["garbage", ""]:
    try:
        parsedate_to_datetime(value)
    except ValueError as error:
        print(repr(value), "→", type(error).__name__, error)
```

The last words of the output mean: "without `try` the whole feed would fail":

```text
-0000 → tzinfo: None
'garbage' → ValueError Invalid date value or format "garbage"
'' → ValueError Invalid date value or format ""
```

- **A broken or empty `pubDate` → `ValueError`.** Without `try` one such entry cuts off the whole loop in `parse_pravda_rss`, and the good items are lost too.
- **`-0000` gives a datetime without a zone.** By RFC 2822 this is UTC with an unknown local zone. `astimezone` on such a value would treat it as **server time**, and the result would depend on where the code runs. Hence `replace(tzinfo=timezone.utc)` before the conversion.
- **The URL section depends on the source.** rbc.ua: `/ukr/news/…`, the section is the second segment; pravda.com.ua: `/news/2026/09/26/…`, the first. The agent took the rbc.ua rule for all domains.

### The Result: after the Review { #after }

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 63%]
.........................................                                [100%]
113 passed in 3.19s
$ mypy --strict news_hub
Success: no issues found in 13 source files
```

92 tests of step 5 + 18 of the specification + 3 of the reviewer = 113. The time depends on the machine: another run gave `113 passed in 3.10s`.

??? question "Think: Linux has a system zone database. What happens to the third test if someone removes `tzdata` from the environment “as unnecessary on Linux”?"
    The test fails, on Linux too, because it turns off the system database itself with `PYTHONTZPATH`. A real run of the step in an environment without `tzdata`:

    ```text
    FAILED tests/unit/test_pravda_review.py::test_rss_module_imports_without_system_tz_database
    1 failed, 112 passed in 3.57s
    ```

    The test guards not the code but the **promise** of `requirements.txt`: "with these packages the project works everywhere". Whoever removes `tzdata` sees it at once, and not from a Windows user.

## The Whole Path: Specification → Agent → Review { #trace }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · before the agent: specification"]
        direction LR
        A1["test_pravda.py<br>18 tests"] --> A2["pytest: ImportError<br>no is_allowed_host yet"]
    end
    subgraph S2["2 · agent: 29 steps"]
        direction LR
        B1["Write rss.py,<br>Edit models.py"] --> B2["hook after every edit:<br>pytest -m unit"]
        B2 --> B3["pytest: 104 passed<br>mypy: clean"]
    end
    subgraph S3["3 · human review"]
        direction LR
        R1["“what happens if…”:<br>3 new tests"] --> R2["3 failed<br>on the agent's code"]
    end
    subgraph S4["4 · fix"]
        direction LR
        F1["rss.py, models.py,<br>requirements.txt"] --> F2["113 passed<br>mypy: clean"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,B1,R1,F1 step
    class A2,R2 error
    class B2 warning
    class B3 decision
    class F2 success
```

Who does what in this cycle, over time:

```mermaid
sequenceDiagram
    participant U as Human
    participant A as Claude Code
    participant P as permissions
    participant H as hook
    participant T as tests / mypy

    U->>U: specification: fixture + failing tests
    U->>A: task with a definition of done
    loop every action
        A->>P: Edit / Bash / Read
        P-->>A: allow · ask (the human) · deny
        A->>H: edit of .py
        H->>T: pytest -m unit
        T-->>A: code 2 + tail of the output, if failed
    end
    A->>T: pytest, mypy --strict
    A-->>U: diff + “decisions I made myself”
    U->>U: review: diff of tests, “what happens if…”, other OSes
    U->>T: reviewer's tests
```

The agent works inside the "action → check" loop, but a human stands **at the input** (what counts as done) and **at the output** (what the tests did not ask). No layer replaces another: the agent may not follow `CLAUDE.md`, `deny` knows nothing about logic, tests do not see what they were not asked about.

## A Checklist for Reviewing AI Code { #checklist }

1. **Specification first**: tests and a fixture before the code. Run them: they must fail.
2. **The diff of the tests separately.** Were existing tests changed? Does a new test lock in a "quiet" error (`== []` on broken data)?
3. **The agent's data is under suspicion.** Fixtures you did not give are invented. Is that marked?
4. **Check each of the "decisions I made myself"**: was access widened (domains, endpoints, addresses the server downloads), was a dependency added.
5. **"What happens if…"**: empty, missing, broken format, another time zone, another OS.
6. **Minimum versions and other platforms**: `requirements.txt` must tell the truth.
7. **Nothing disappears silently**: every refusal is visible: `rejected`, `422`, a log entry.

## A Case: an AI Project That "Worked" { #case }

The same method on a bigger project. An AI got role prompts ("You are a Senior Python Architect and Data Scientist…", 12 stages from EDA to Docker) and generated an analytics platform: a Flask API, a Streamlit dashboard, RandomForest, KMeans, IsolationForest, a 57-megabyte pickle of the model. The application started, all endpoints answered `200`, the dashboard drew charts. The prompts never asked for tests or acceptance criteria; data leakage was mentioned in one line, and it is in the code.

!!! warning "A sensitive topic"
    The application estimated students' risk of depression and asked about suicidal thoughts. Here it is a **code review case**, not a tool. A model on an open dataset is not a diagnosis. This project is not in the book's repository: below are review findings, not code to run.

The review was done with tests on synthetic data with the columns of the real dataset. Each test is one finding; on the generated code all of them failed.

### A Flaw You Cannot See in a Screenshot: the Order of JSON Keys { #json-order }

The service returned feature importances sorted in descending order, and the dashboard took the first 12.

??? question "Think: the service built the dictionary in the right order, from the most important feature. Python 3.7+ keeps the order of dictionary keys. What could go wrong on the way to the dashboard?"
    On the way the dictionary turns into JSON, and the order of keys in it is decided by the serialization library, not by Python. Flask's `jsonify` **sorts keys alphabetically** by default. The run is below.

Here is the same dictionary through `jsonify` ([`examples/ai_dev_tools/json_key_order.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/json_key_order.py)):

```python
from flask import Flask, jsonify

importance = {"Suicidal_enc": 0.27, "Risk_Score": 0.14, "Academic Pressure": 0.11, "Age": 0.03}   # as the service returns it
app = Flask("demo")
with app.app_context():
    print("Flask за замовчуванням:", jsonify(importance).get_data(as_text=True).strip())
    app.json.sort_keys = False
    print("sort_keys = False:     ", jsonify(importance).get_data(as_text=True).strip())
```

The first output line starts with "Flask by default:":

```text
Flask за замовчуванням: {"Academic Pressure":0.11,"Age":0.03,"Risk_Score":0.14,"Suicidal_enc":0.27}
sort_keys = False:      {"Suicidal_enc":0.27,"Risk_Score":0.14,"Academic Pressure":0.11,"Age":0.03}
```

(Flask 3.1.3.) The "Top Feature Importances" chart showed the first 12 features **in alphabetical order**. The block "Strongest positive predictors" was `Academic Pressure`, `Age`, `CGPA`. No error, no warning, a nice chart. The right way is `sort_keys = False` in your own JSON provider, and the UI sorts itself without relying on the order of keys.

For comparison, FastAPI does not reorder the keys of the same dictionary:

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()


@app.get("/importance")
async def importance() -> dict[str, float]:
    return {"Suicidal_enc": 0.27, "Risk_Score": 0.14, "Academic Pressure": 0.11, "Age": 0.03}


print(TestClient(app).get("/importance").text)
```

```text
{"Suicidal_enc":0.27,"Risk_Score":0.14,"Academic Pressure":0.11,"Age":0.03}
```

But the conclusion is not "FastAPI is safer". The order of keys of a JSON object is not part of the contract: an intermediate service, a cache or another library may change it. If the order matters, return a list `[{"name": …, "value": …}]` or sort on the client.

### All Findings { #case-findings }

| # | Finding | How it was proved | The right way |
|---|---|---|---|
| 1 | "top features" and "strongest predictors" in alphabetical order | a test of the order after `jsonify` | `sort_keys=False` in the JSON provider, sorting in the UI |
| 2 | cluster names hard-coded in the UI: "Sleep Deprived" is the cluster that sleeps **the most** (8.15 h), "Financially Stressed" is a cluster of 2 people | centroids of the generated model; a test "the name matches the profile" | the name comes from the cluster profile compared with the average |
| 3 | `/api/predict` accepted derived features from the client: `Risk_Score=-100` changed the prediction; `Age=-500` → `200`; a missing field → `500` with a pandas text | tests with bad data | a Pydantic profile model with `extra="forbid"` → `422`; the server computes derived features, one function for training and prediction |
| 4 | the CGPA slider had no effect: CGPA is not among the model features | the prediction with CGPA 0.1 and 10 is the same | the slider removed; an unknown field → `422` |
| 5 | unprotected `POST /api/train` overwrote the model | test: without a token → `403` | the `X-Admin-Token` header against `ADMIN_TOKEN` via `hmac.compare_digest`; without the variable the endpoint is off |
| 6 | data leakage: the imputer and scaler were fitted on all rows before `train_test_split` | test: imputer medians = training set medians | a `Pipeline` fitted only on the training part; the scaler for the forest removed |
| 7 | a 57 MB pickle read from disk on every request; overwritten in place | test: 3 predictions, 0 reads from disk | a cache in memory, atomic file replacement, the scikit-learn version in the file |
| 8 | `/api/groups` added a column to a cached DataFrame | test: after `/api/groups` there is a foreign column in `/api/summary` | `.copy()` |
| 9 | an unknown value in a column → `NaN` in the response, invalid JSON | a test with a strict JSON parser | `null`, `allow_nan=False` |
| 10 | the `ui/pages/` folder: Streamlit automatically adds 5 empty pages to the menu | Streamlit AppTest | `ui/views/` |

And more: the risk thresholds in the UI (0.3 / 0.5) did not match the backend (0.5 / 0.75); `delta="vs overall"` was a label without a comparison; `requirements.txt` with `==` for Python 3.11, with no wheels for 3.13.

Almost none of the ten flaws shows itself with an error: the exception is the `500` for a missing field. The rest give a **plausible untruth**: a chart sorted by the wrong thing, a confident cluster name, a prediction that reacts to a forged field. This is the main risk of AI code, and that is why a review writes tests instead of looking at a screenshot.

Findings 3 and 5 are topics of the book: validating input data with a model and `422` ([step 1](../01_fastapi_basics/index.md)) and protecting endpoints that change state ([step 8](../08_security/index.md)).

## The Rule { #rule }

!!! tip "Rule"
    A green specification is the start of a review, not its end. Read the agent's code with the question "what happens if…" (empty, missing, broken format, another zone, another OS) and write down each finding as a test that **fails on the agent's code** and passes after the fix. The main risk of AI code is not a crash but a plausible untruth.

## Summary { #summary }

1. **A green specification is the start of a review.** It checks only what it was asked.
2. **"What happens if…"**: empty, missing, broken format, another zone, another OS. Three such questions found three flaws in code that passed 18 tests.
3. **A finding = a test that fails on the agent's code.** `3 failed` before the fix, `113 passed` after; the reviewer's test guards `requirements.txt` too.
4. **One broken news item ≠ a broken feed.** We handle an incomplete entry; a broken document is a `ValueError`.
5. **The main risk of AI code is a plausible untruth.** A chart in alphabetical order, a confident cluster name, a prediction on a forged field, with no error at all.

## Check Yourself { #self-check }

1. Why turn a reviewer's finding into a test and not just fix the code?
2. Why does the test `test_rss_module_imports_without_system_tz_database` start a separate process?
3. `parsedate_to_datetime("… -0000")` returns a datetime without a zone. Why is that dangerous for `astimezone`?
4. Why did the category of an "Українська правда" news item without `<category>` become "2026"?
5. Flask sorts JSON keys, FastAPI does not. Does that mean you can rely on the order of keys with FastAPI?

??? success "Answers"

    1. Without a test the fix is only the reviewer's opinion: the next change (by a human or an agent) can quietly bring the flaw back. A test that failed on the agent's code and passes after the fix makes the finding a requirement.
    2. `zoneinfo` reads `PYTHONTZPATH` once, at import time, and `ZoneInfo` caches the zones it found. In the pytest process that has already happened. A fresh process starts from zero and behaves like Windows without a system database.
    3. `astimezone` treats a naive datetime as the machine's local time, so the result depends on where the code runs. Hence `replace(tzinfo=timezone.utc)` first: by RFC 2822 `-0000` is UTC.
    4. The agent took the rbc.ua rule (`/ukr/news/…`, the section is the second path segment) for all domains. For "Українська правда" the path is `/news/2026/09/26/…`, so the second segment was the year.
    5. No. The order of keys of a JSON object is not part of the contract: an intermediate service, a cache or another library may change it. If the order matters, return a list or sort on the client.

**Next:** [Checkpoint](checkpoint.md): checking the step, practice, self-check.

**Official documentation:** [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices): how to set a task; [pytest: Get Started](https://docs.pytest.org/en/stable/getting-started.html): the first test.
