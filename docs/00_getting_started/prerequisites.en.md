---
title: "FastAPI Prerequisites: Python, HTTP, SQL and Git You Need"
description: "What to know before starting FastAPI: Python topics, the terminal, Git, venv, HTTP and SQL with the level that is enough, what is optional, and versions."
---

# FastAPI Prerequisites: Python, HTTP, SQL and Git You Need

**In short.** For FastAPI the basics of Python are enough: functions, classes, exceptions, modules and `with`. You will also need the terminal, basic Git, `venv` and `pip`, and from the third step simple SQL queries. You do not have to know Django, `asyncio` or Docker in advance: they are explained on the way.

Not sure whether you know enough? Take the [check with answers](../tutorials/00_first_api/readiness.md): 14 questions on the topics below, and for each topic a place to catch up.

## Required

| Topic | What it is for | Level that is enough |
|---|---|---|
| Python | all the code | functions, classes, exceptions, modules and packages, `with`, list comprehensions |
| Terminal | running, tests, Docker | `cd`, `ls`/`dir`, environment variables, running a script |
| Git | steps, comparing, CI | `clone`, `status`, `diff`, `commit`, branches |
| venv and pip | the dependencies of each step | create and activate an environment, `pip install -r` |
| HTTP | API | method, URL, headers, body, status code — [Part I](../01_http_and_rest/README.md) explains the rest |
| SQL | step 3 and later | `SELECT`, `INSERT`, `WHERE`, primary key and unique key |

## Useful, but not required

- **Django and DRF** — then ["FastAPI and DRF"](../03_fastapi_core/README.md) will show you that the same things are done differently.
- **`asyncio`** — `async def`, `await`, `asyncio.gather`; [Part IV](../04_async/README.md) explains it from scratch.
- **Docker** — needed from step 10 on; for steps 3–4 it is a handy way to start PostgreSQL and Redis.

## Versions

| What | Version |
|---|---|
| Python | 3.11+ (the CI of the final step uses 3.11 and 3.13) |
| FastAPI, Pydantic, SQLAlchemy… | the lower bounds are in the step's `requirements.txt`; the CI of the final step checks exactly those |
| Docker | Docker Desktop, or Docker Engine with the Compose v2 plugin (`docker compose`) |

**Official documentation:** [Python Types Intro](https://fastapi.tiangolo.com/python-types/) — type annotations; [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics.
