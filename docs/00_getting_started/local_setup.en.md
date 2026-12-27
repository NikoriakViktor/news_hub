---
title: "Install FastAPI in a Virtual Environment and Run a Project"
description: "How to prepare a computer for FastAPI: clone the project, create a venv on Windows, macOS and Linux, install packages, run tests, the API, PostgreSQL, Redis."
---

# Install FastAPI in a Virtual Environment and Run a Project { #setup }

**In short.** Clone the repository, create an environment with `python3 -m venv .venv` (`py -m venv .venv` on Windows), activate it and run `pip install -r requirements.txt` in the folder of a step. Then `pytest -q` shows that everything works, and `fastapi dev` starts the API at `http://127.0.0.1:8000/docs`.

## 1. Clone the repository

```bash
git clone https://github.com/NikoriakViktor/news_hub.git
cd news_hub
```

## 2. A separate environment for a step { #venv }

Each step has its own `requirements.txt` (from step 10 on, also `requirements-dev.txt` for tests and mypy).
The simplest way is one venv in the root, and reinstalling the dependencies when you move to a new step:

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    cd steps/01_fastapi_basics
    pip install -r requirements.txt
    ```

=== "Windows"

    ```bat
    py -m venv .venv
    .venv\Scripts\activate
    cd steps\01_fastapi_basics
    pip install -r requirements.txt
    ```

Do you have [`uv`](../notes_tutorial/07b_uv_project.md)? Then you do not need to create and activate an environment: run `uv run --with-requirements requirements.txt fastapi dev` in the folder of the step.

Steps 10–15: `pip install -r requirements-dev.txt` (it pulls in `requirements.txt` by itself).

## 3. Check that the step works { #check }

```bash
pytest -q
```

The tests need no PostgreSQL, no Redis and no network: the database is SQLite in memory, Redis is `fakeredis`,
the LLM is `FakeLLM`, Telegram is a stand-in for its API. The step's README and the step's page say how many tests to expect.

## 4. Running the API { #run }

```bash
fastapi dev                             # → http://127.0.0.1:8000/docs
```

| Steps | What you need to run it |
|---|---|
| 1–2 | nothing: the news is in the process memory |
| 3 | nothing: without `DATABASE_URL` it is the SQLite file `news_hub.db`; run `alembic upgrade head` first |
| 4–9 | + Redis; without it, `REDIS_URL=fakeredis://` |
| 10–15 | Docker; from step 11 on, the whole stack through `docker compose up` (see the step's README) |

## 5. PostgreSQL and Redis in Docker (optional) { #services }

From step 3 on, the step's folder has a `docker-compose.yml`. For steps 3–9 it starts only the services, and you run the API yourself:

```bash
docker compose up -d db redis          # step 3: only db
export DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub   # Windows: set DATABASE_URL=...
export REDIS_URL=redis://localhost:6379/0
alembic upgrade head
fastapi dev
```

The exact commands for each step are in the "Run" section (`Запуск`) on its page.

**Official documentation:** [Virtual Environments](https://fastapi.tiangolo.com/virtual-environments/) — a separate environment for a project; [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/) — `fastapi dev` and `fastapi run`.
