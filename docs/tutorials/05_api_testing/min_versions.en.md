---
title: "Python requirements.txt Minimum Versions: Test with uv"
description: "Does a project work on the versions requirements.txt allows: running tests with uv lowest-direct on an old Python, and a bug an old library revealed."
---

# Python requirements.txt Minimum Versions: Test with uv

**In short.** The line `beautifulsoup4>=4.12` promises that the code works on version 4.12 too, but `pip` installs the newest one, so nobody checks it. Create a separate environment with `uv pip install --resolution lowest-direct -r requirements.txt` and run the tests in it. If they fail, fix the code or raise the limit.

> Step 5 · chapter 7 of 7. Code: [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/requirements.txt), [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/parser.py).
> Theory: [Test quality: coverage, mutations, properties](../../07_testing/quality.md); uv: [resolution strategies](https://docs.astral.sh/uv/concepts/resolution/#resolution-strategy).
> Examples for this chapter: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`min_bounds.py`, `bs4_attr_list.py`).

> **What you will take away from this chapter.** You will understand that the line `beautifulsoup4>=4.12` in `requirements.txt` is a promise, and it has to be checked too. You will build a separate environment with the **lowest** allowed versions of all dependencies on the oldest supported Python and run the tests in it. This run will find the fourth bug of the step: the parser failed on beautifulsoup4 4.12, which `requirements.txt` allows, and on fresh versions the bug does not show at all.

## The task { #task }

Coverage is 99%, 92 tests are green. But they are green **on your computer**, that is, on the versions of the libraries that `pip` installed today.

Look at `requirements.txt`:

```text title="requirements.txt (фрагмент)"
pydantic>=2.14
beautifulsoup4>=4.12
fastapi[standard]>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
aiohttp>=3.10
sqlalchemy[asyncio]>=2.1.10  # 2.1.10: закрито SQL-ін'єкцію через назви колонок і мітки
```

(The last comment says: "2.1.10: an SQL injection through column names and labels is fixed".)

`>=4.12` means: "the project works with beautifulsoup4 4.12 and newer". But `pip install -r requirements.txt` installs the **newest** versions, and so far all the tests have run only on those.

??? question "Think: who would install `news_hub` with exactly beautifulsoup4 4.12, and when, if `pip` always takes the newest one?"
    Anyone who has in the same environment another package with an upper limit. Say, an old internal company tool requires `beautifulsoup4<4.13`. `pip` looks for a version that satisfies **both** packages and installs 4.12, because `news_hub` said it works with it. The same happens with a Docker image where the library was installed by the system package manager, or with a `requirements.txt` pinned (`==`) several months ago.

    So the lower bound is not theory. It is a combination that someone will get, and nobody has checked it.

## The idea: the label on the box { #idea }

A children's construction set says on the box "for children aged 6 and up". The manufacturer tests the set with eight-year-olds, and they find it easy. But the promise on the box is about six-year-olds. If the pieces turn out to be too small for them, parents have every right to say: "you promised".

| Construction set | `news_hub` |
|---|---|
| "6 and up" on the box | `beautifulsoup4>=4.12` in `requirements.txt` |
| tested with eight-year-olds | tests on the newest versions |
| check with six-year-olds | a run on the lowest allowed versions |
| found a problem: change the pieces or the label | fix the code or raise the lower bound |

## First, plain Python { #plain-python }

First let us just look at what is promised and what is installed. The standard library can read the versions of installed packages: `importlib.metadata.version("name")`. A script parses `requirements.txt` and compares (`examples/testing/step05/min_bounds.py`, from the step folder: `python ../../examples/testing/step05/min_bounds.py`):

```python
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def same(a: str, b: str) -> bool:
    """5 == 5.0 == 5.0.0: we compare numbers padded with zeros."""
    if not re.fullmatch(r"[0-9.]+", a):
        return False
    x, y = [int(n) for n in a.split(".")], [int(n) for n in b.split(".")]
    size = max(len(x), len(y))
    return x + [0] * (size - len(x)) == y + [0] * (size - len(y))


for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines():
    match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?>=([0-9.]+)", line.strip())
    if not match:
        continue
    name, lower = match.groups()
    try:
        installed = version(name)
    except PackageNotFoundError:
        installed = "—"
    mark = "=" if same(installed, lower) else "↑"
    print(f"{name:18} обіцяно >= {lower:8} встановлено {installed:8} {mark}")
```

```text title="звичайне середовище: pip install -r requirements.txt"
pydantic           обіцяно >= 2.14     встановлено 2.14.4   ↑
beautifulsoup4     обіцяно >= 4.12     встановлено 4.15.0   ↑
typing-extensions  обіцяно >= 4.16     встановлено 4.16.0   =
fastapi            обіцяно >= 0.166    встановлено 0.168.1  ↑
uvicorn            обіцяно >= 0.30     встановлено 0.58.0   ↑
aiohttp            обіцяно >= 3.10     встановлено 3.14.5   ↑
sqlalchemy         обіцяно >= 2.1.10   встановлено 2.1.10   =
asyncpg            обіцяно >= 0.29     встановлено 0.32.0   ↑
aiosqlite          обіцяно >= 0.20     встановлено 0.22.1   ↑
alembic            обіцяно >= 1.13     встановлено 1.20.1   ↑
redis              обіцяно >= 5.0.1    встановлено 8.2.1    ↑
fakeredis          обіцяно >= 2.26     встановлено 2.41.0   ↑
httpx              обіцяно >= 0.27     встановлено 0.29.0   ↑
httpx2             обіцяно >= 2.0      встановлено 2.18.1   ↑
pytest             обіцяно >= 8        встановлено 9.2.0    ↑
pytest-asyncio     обіцяно >= 0.24     встановлено 1.5.0    ↑
pytest-cov         обіцяно >= 5        встановлено 7.1.0    ↑
mypy               обіцяно >= 1.10     встановлено 2.4.1    ↑
```

(This is the usual environment; `обіцяно` means "promised", `встановлено` "installed".)

Almost everywhere there is `↑`: what is installed is newer than promised (your numbers will be your own, the ones released by the day of installation). The promise "works with 4.12" has been checked only for 4.15. And for redis, on 8.2 instead of 5.0.1: there are three major versions between them.

??? question "Think: why not simply install the old versions by hand, `pip install beautifulsoup4==4.12.0 aiohttp==3.10.0 …`?"
    You can, but it is long and fragile. There are 18 packages, and each has its own dependencies: `pip install fastapi==0.166.0` will pull its own `starlette`, and `pydantic==2.14.0` requires a certain `typing-extensions`. By hand it is easy to put together a combination that `pip` rejects as incompatible, or to forget one package. And this list has to be updated every time `requirements.txt` changes. We need a tool that reads all the lower bounds itself and resolves the dependencies.

## The change: a separate environment with the lowest versions { #lowest-env }

`pip` cannot "install the lowest allowed versions". [`uv`](https://docs.astral.sh/uv/) can: a fast Python package manager compatible with `pip`. The flag `--resolution lowest-direct` takes the minimum versions for the **direct** dependencies from `requirements.txt` (the ones written there), and resolves their own dependencies as usual.

??? question "Think: why `lowest-direct` and not `lowest`, the lowest versions of absolutely everything, including the dependencies of dependencies?"
    Because it is not `news_hub` that answers for indirect dependencies but the libraries that require them. FastAPI itself says which `starlette` it works with, and nobody has tested the lowest `starlette` it allows together with the lowest `pydantic`. `lowest` often puts together combinations that break not because of your code but because of other people's inaccurate bounds. `lowest-direct` checks exactly what **you** promised: the lines of your `requirements.txt`.

The oldest Python the project must support is 3.11 here (`fastapi>=0.166` requires Python 3.11+). From the folder `steps/05_api_testing`:

```bash
uv venv -p 3.11 ~/venvs/news_hub_min
VIRTUAL_ENV=~/venvs/news_hub_min uv pip install --resolution lowest-direct -r requirements.txt
~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider
```

We create the environment outside the repository: the project's `.gitignore` ignores `.venv` and `venv/`, but not any other name.

What got installed (`uv pip list`, shortened):

```text
aiohttp           3.10.0
aiosqlite         0.20.0
alembic           1.13.0
beautifulsoup4    4.12.0
fakeredis         2.26.0
fastapi           0.166.0
httpx             0.27.0
httpx2            2.0.0
mypy              1.10.0
pydantic          2.14.0
pytest            8.2.0
pytest-asyncio    0.24.0
pytest-cov        5.0.0
redis             5.0.1
sqlalchemy        2.1.10
starlette         1.10.0
typing-extensions 4.16.0
uvicorn           0.30.0
```

And the same `min_bounds.py` in this environment shows `=` almost everywhere:

```text title="середовище lowest-direct (фрагмент)"
fastapi            обіцяно >= 0.166    встановлено 0.166.0  =
pytest             обіцяно >= 8        встановлено 8.2.0    ↑
pytest-asyncio     обіцяно >= 0.24     встановлено 0.24.0   =
pytest-cov         обіцяно >= 5        встановлено 5.0.0    =
```

(A fragment of the `lowest-direct` environment.) The exception is `pytest 8.2.0` instead of `8`: `pytest-asyncio 0.24` itself requires `pytest<9,>=8.2`. So the real lower bound of pytest in this project is 8.2, although the file says `pytest>=8`. And `starlette` is an indirect dependency (through FastAPI), so FastAPI 0.166 chose its version. Likewise `typing-extensions` is 4.16, although the file once said `>=4.12`: Pydantic 2.14 requires it, and the bound in the file was raised to the truth.

## The result: the fourth finding { #finding }

The tests of step 5 on the parser of step 4 (Python 3.11, beautifulsoup4 4.12.0):

```text
$ ~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_parser.py
E       TypeError: sequence item 0: expected str instance, NoneType found
E       TypeError: sequence item 0: expected str instance, NoneType found
FAILED tests/unit/test_parser.py::test_containers_strategy - TypeError: seque...
FAILED tests/unit/test_parser.py::test_description_equal_to_title_is_dropped_time_from_class
2 failed, 7 passed in 0.40s
```

On the newest beautifulsoup4 the same tests are green. So the difference is in the library. Let us narrow it down to the one method that `_classes` calls (`examples/testing/step05/bs4_attr_list.py`):

```python
import bs4
from bs4 import BeautifulSoup

tag = BeautifulSoup("<p>x</p>", "html.parser").p
values = tag.get_attribute_list("class")
print("bs4", bs4.__version__, values)
try:
    print("join:", repr(" ".join(values)))
except TypeError as error:
    print("join: TypeError:", error)
print("join з if cls:", repr(" ".join(cls for cls in values if cls)))
```

??? question "Think: a `<p>` tag without a `class` attribute. What should `get_attribute_list("class")` return, an empty list or something else?"
    It depends on the version, and that is the whole problem. The same script in two environments:

    ```text title="beautifulsoup4 4.12.0"
    bs4 4.12.0 [None]
    join: TypeError: sequence item 0: expected str instance, NoneType found
    join з if cls: ''
    ```

    ```text title="beautifulsoup4 4.15.0"
    bs4 4.15.0 []
    join: ''
    join з if cls: ''
    ```

    (`join з if cls` means "join with if cls".)

    beautifulsoup4 4.12 returns `[None]`, a list with one `None`, while 4.15 returns `[]`. `" ".join([None])` fails, because `join` can glue only strings. `_classes` is called for every tag inside a news container, so on a real page with a `<p>` tag without a class the parser would fail on bs4 4.12, a version that `requirements.txt` explicitly allows.

Step by step, what happens with a tag without a class in different versions:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. a tag inside newsline__item"]
        direction LR
        A1["p without a class attribute"]
    end
    subgraph S2 ["2. get_attribute_list('class')"]
        direction LR
        B1{"bs4 version"} -- "4.12" --> B2["[None]"]
        B1 -- "4.15" --> B3["[]"]
    end
    subgraph S3 ["3. step 4: ' '.join(...)"]
        direction LR
        C1["[None] → TypeError"] ~~~ C2["[] → ''"]
    end
    subgraph S4 ["3'. step 5: join with if cls"]
        direction LR
        D1["[None] → ''"] ~~~ D2["[] → ''"]
    end
    S1 --> S2 --> S3
    S2 --> S4

    class A1 step
    class B1 decision
    class B2 warning
    class B3 step
    class C1 error
    class C2,D1,D2 success
```

There are two ways to keep the promise: fix the code or change the promise (raise the lower bound to a version where everything works).

??? question "Think: which is better here, `beautifulsoup4>=4.13` in `requirements.txt` or a fix in `_classes`?"
    A fix in the code: it is tiny (skip empty values), does not depend on the version and does not narrow the choice for those who need 4.12. It is worth raising the bound when the fix is complicated or the old version has a known vulnerability, like `sqlalchemy>=2.1.10` in the same file, where the lower bound was raised precisely because of a fixed SQL injection.

The fix that works at both ends of the range:

```diff title="news_hub/parser.py"
 def _classes(tag: Tag) -> str:
-    return " ".join(tag.get_attribute_list("class"))
+    # A tag without class: beautifulsoup4 4.12 gives [None] (join failed with TypeError), newer ones [] (step 5)
+    return " ".join(cls for cls in tag.get_attribute_list("class") if cls)
```

With the fix the whole suite is green on the minimum versions:

```text
$ ~/venvs/news_hub_min/bin/python --version
Python 3.11.17
$ ~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider
...
92 passed in 4.21s
```

There are no warnings: on older lower bounds (FastAPI 0.121, Pydantic 2.9) there were two `PydanticDeprecatedSince20` warnings here from libraries while building `/openapi.json`. Raising the bounds to 0.166 and 2.14 removed them too.

## Which sets to check { #matrix }

Now we have three sets, and each one catches its own thing:

| Set | What it catches | Checked for step 5 |
|---|---|---|
| Python 3.12, newest versions | normal work | `92 passed` |
| Python 3.11, `--resolution lowest-direct` | the `>=` promises in `requirements.txt`, syntax of newer Python | `92 passed` |
| PostgreSQL 16 + Redis 7 (`TEST_DATABASE_URL`, `TEST_REDIS_URL`) | SQL of a specific database, races ([the limit of a fake](fake_server.md#fakeredis-limit)) | `92 passed` |

??? question "Think: why Python 3.11 in the set with minimum versions if you write on 3.12?"
    Because the project promises to work on 3.11: this is a lower bound too, only for the language itself. On 3.12 it is easy to write by accident something that 3.11 does not understand: for example, the new generics syntax `def first[T](items: list[T]) -> T` or the statement `type Alias = ...` appeared only in 3.12. On your computer everything is green, and whoever installs the project on 3.11 gets a `SyntaxError` before the first test.

Nobody will run three sets by hand after every change. In [step 12](../12_ci_cd/index.md) these sets will become a CI matrix, and every push will be checked on all of them.

## The rule { #rule }

!!! tip "The rule"
    A lower version bound in `requirements.txt` is as much a promise as the code: check it by running the tests on the lowest versions and the oldest supported Python. If you find an incompatibility, fix the code so that it works at both ends of the range, or raise the lower bound.

## Summary { #summary }

1. **`>=` is a promise**, and it will be received by anyone whose other package limits the version from above.
2. **`pip` installs the newest versions**, so a usual run does not check the lower bounds.
3. **`uv pip install --resolution lowest-direct`** installs the lowest versions for the lines of your `requirements.txt`; a separate environment on the oldest supported Python.
4. **The fourth finding:** beautifulsoup4 4.12 returns `[None]` for a tag without `class`, and `_classes` failed with `TypeError`. The fix does not depend on the version.
5. **Three sets** (newest versions, lowest versions, real PostgreSQL and Redis), each catches its own thing; in step 12 they will become a CI matrix.

## Check yourself { #check }

1. How can it happen that somebody gets exactly the lower bound from `requirements.txt` installed?
2. How does `--resolution lowest-direct` differ from `lowest`?
3. Why is `pytest` 8.2.0 in the environment with the lowest versions, although the file says `pytest>=8`?
4. What does `get_attribute_list("class")` return for a tag without a class in beautifulsoup4 4.12 and 4.15?
5. When is it better to raise the lower bound than to fix the code?

??? success "Answers"

    1. Another package in the same environment limits the version from above (`<4.13`), and `pip` takes the highest version that satisfies both, the lower bound of `news_hub`. Or the environment was pinned long ago, or the library was installed by the system package manager.
    2. `lowest-direct` takes the lowest versions only for direct dependencies (the lines of your `requirements.txt`) and resolves indirect ones as usual. `lowest` lowers everything, including other people's dependencies, and often puts together combinations that break not because of your code.
    3. `pytest-asyncio 0.24` requires `pytest>=8.2`. The real lower bound is determined by all the constraints together, not by one line.
    4. 4.12 gives `[None]`, 4.15 gives `[]`.
    5. When the fix is complicated or the old version has a known bug or vulnerability that your code cannot work around (like `sqlalchemy>=2.1.10`).

**Next:** [Checkpoint](checkpoint.md): verifying the step, practice, self-check. Four findings, 92 tests, three sets of runs. It is time to check that all of this works for you and to make it stick with a test of your own.

**Official documentation:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax), `on`, `jobs`, `needs`, `permissions`; [Release Notes](https://fastapi.tiangolo.com/release-notes/), changes between versions.
