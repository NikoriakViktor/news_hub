---
title: "API Testing in Python: pytest and FastAPI from Scratch"
description: "API testing in Python in order: a first pytest test, fixtures, mock and fake, TestClient for FastAPI, tests with a database, coverage and test quality."
---

# API Testing in Python: pytest and FastAPI from Scratch

**In short.** An API test sends a request and checks the status code and the data. In Python `pytest` is used for this, and in FastAPI also `TestClient`, which calls the application without a running server. Start with a check of one function, then add fixtures, test doubles and tests with a database.

This part is about how to make sure that an API works, and how to keep making sure after every change. The story is the same in every chapter: Dmytro writes the backend of News Hub, Taras writes the mobile app for it, and every time something breaks in a way you cannot notice "by hand".

Every chapter starts with **plain Python**: first we do the same check with the standard library: `assert`, `try/finally`, a homemade class instead of the mail service, a direct call of the endpoint function, `sqlite3` with `ROLLBACK`, `sys.settrace`. Once we see where this way hurts, we move on to the tool that takes the pain away: pytest, fixtures, `unittest.mock`, `TestClient`, `dependency_overrides`, a transaction per test, coverage and mutations. Along the way there are "Think" questions: answer on your own first, then open the hint.

## Chapters, in Reading Order

| Chapter | Plain Python at the start | Tool |
|---|---|---|
| [pytest Basics](pytest_basics.md) | checks with `assert` and `print`: the first failure stops everything | a test, the failure report, `parametrize`, markers |
| [Fixtures](fixtures.md) | a global variable and `try/finally`: checks break one another | fixtures, `yield`, scope, `conftest.py`, `tmp_path`, `monkeypatch` |
| [Python Mock patch Explained: Mock vs Stub vs Fake](test_doubles.md) | real mail in a test, a homemade fake and a call recorder | dummy, stub, mock, spy, fake; `patch`, `autospec` |
| [Testing FastAPI](testing_fastapi.md) | an endpoint as an ordinary function: validation and statuses are not visible | `TestClient`, `dependency_overrides`, lifespan dependencies, `AsyncClient` |
| [Tests with a Database](test_databases.md) | `sqlite3`: a shared table, `ROLLBACK`, `COMMIT` in the code, `SAVEPOINT` | a transaction per test, SQLite versus PostgreSQL, `pytest -n` |
| [Coverage and Test Quality](quality.md) | a line tracer and a mutant made by hand | branch coverage, `mutmut`, Hypothesis, minimum versions, review of AI code |

All the examples are in [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing): a small `newsapp` application (FastAPI + SQLAlchemy), its tests, and a `demos/` folder with simple scripts and tests that are red on purpose. Run them from the example folder:

```bash
pip install -r requirements.txt
pytest -q                          # the application's tests
python demos/plain_setup.py        # any "plain Python" script
pytest -q demos/test_scope_leak.py # any example that is red on purpose
```

!!! tip "Interactive diagram"
    [CI/CD: from a PR to an image in ghcr.io](../interactive/ci_cd_flow.html){ target=_blank }

## In Practice: Zero to Hero

- [Step 1. Storage through `Depends` and a lifespan dependency](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests): the first `TestClient` and the first dependency override.
- [Step 5. Testing the API](../tutorials/05_api_testing/index.md), `steps/05_api_testing`: test layers, mocking the network, a fake server, `AsyncClient`, coverage, minimum versions.
- The notes route, [chapter 17](../notes_tutorial/17_testing.md): test layers, `dependency_overrides`, coverage and CI on the notes.

Next: [pytest Basics](pytest_basics.md): how pytest finds and runs the checks you have already written with a plain `assert`.

**Official documentation:** [Testing](https://fastapi.tiangolo.com/uk/tutorial/testing/): `TestClient`; [pytest: Get Started](https://docs.pytest.org/en/stable/getting-started.html): the first test.
