---
title: "FastAPI Reference: Cheat Sheets, Commands, Codes, Errors"
description: "A FastAPI reference: FastAPI and Pydantic cheat sheets, run commands, status codes, environment variables, common errors and a glossary of terms."
---

# FastAPI Reference: Cheat Sheets, Commands, Codes, Errors

**In short.** Here is what is handy to have nearby when working with FastAPI. Forgot the syntax: open a cheat sheet. See an error: look for its text in the list of errors. Do not remember how to run something: look at the commands. There is no need to read everything in order.

Pages for a quick search: tables, short code snippets that run, and links to the section where the topic is
covered in full. There is no need to read the reference in order: open it when you need to recall the syntax, a response code,
an environment variable or the cause of an error.

## Sections { #pages }

| Page | What is there | Where the data comes from |
|---|---|---|
| [FastAPI Cheat Sheet: Routes, Depends, Responses, Tests](fastapi_cheatsheet.md) | routes, parameters, responses, `Depends`, `lifespan`, middleware, exception handlers, `APIRouter`, `BackgroundTasks`, tests | [`examples/reference/cheatsheet_check.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/reference/cheatsheet_check.py) |
| [Pydantic v2 Cheat Sheet: Field, Validators, ConfigDict](pydantic_cheatsheet.md) | `Field`, validators, `ConfigDict`, serialization, types, settings | the same script |
| [Production Checklist](architecture.md) | ASGI and WSGI, three kinds of endpoints, blocking code, the connection pool, Repository, Unit of Work, microservices, a checklist before deployment | measurements on FastAPI 0.162 and PostgreSQL 16 |
| [Django to FastAPI: What Maps to What for DRF Developers](django_to_fastapi.md) | what in Django/DRF corresponds to what in FastAPI, SQLAlchemy and Pydantic | the code in `steps/12_ci_cd`, `examples/fastapi_vs_drf` |
| [News Hub Response Codes](http_status_codes.md) | every code the API returns, and exactly when | `steps/12_ci_cd/news_hub/api.py`, the OpenAPI schema, a run |
| [FastAPI Environment Variables: a Full List for a Project](env_vars.md) | all the variables of the final version: default values, who reads them, from which step | `grep` over `steps/` |
| [FastAPI Commands: fastapi dev, pytest, Alembic, Docker](commands.md) | running, tests, markers, mypy, Alembic, Docker, Compose, scripts | the steps' READMEs, CI |
| [Backend Terms Explained: a FastAPI and API Glossary](glossary.md) | the book's terms with links | — |
| [FastAPI Errors List: Message, Cause and How to Fix](troubleshooting.md) | message → cause → what to do → where it is covered | the "common errors" sections of the steps and parts |
| [Claude Code](claude_code.md) | what each thing is for, commands and keys, where the files are, permissions, hooks, skills, MCP, a starter set | the Claude Code documentation (December 2026), `steps/12_ci_cd/.claude/` |
| [What's New in the Versions](whats_new.md) | Python 3.11+, FastAPI 0.163–0.166, Pydantic 2.14, SQLAlchemy 2.1.10, httpx2, google-genai 3: what changed, what News Hub took | `examples/versions`, `examples/fastapi_limits`, release notes |


## Versions { #versions }

The cheat sheet snippets were checked on 2026-12-09 on FastAPI 0.166, Starlette 1.10, Pydantic 2.14, pydantic-settings 2.16;
the News Hub steps also on SQLAlchemy 2.1.10 and uvicorn 0.56 (Python 3.11 and 3.13). The lowest versions News Hub itself works with are in
[`steps/12_ci_cd/requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.txt);
CI checks them ([minimum versions, step 5](../tutorials/05_api_testing/min_versions.md)).

## External documentation { #external }

- [FastAPI](https://fastapi.tiangolo.com/) · [Starlette](https://starlette.dev/) · [Pydantic](https://docs.pydantic.dev/latest/) · [pydantic-settings](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [SQLAlchemy 2](https://docs.sqlalchemy.org/en/20/) · [Alembic](https://alembic.sqlalchemy.org/) · [uvicorn](https://uvicorn.dev/)
- [Redis](https://redis.io/docs/latest/) · [aiogram](https://docs.aiogram.dev/) · [pytest](https://docs.pytest.org/) · [HTTPX](https://www.python-httpx.org/)
- [Docker](https://docs.docker.com/) · [GitHub Actions](https://docs.github.com/en/actions)
- The Django book [Notes Chat App](https://nikoriak.dev/notes_chat_app/en/): the same topics on Django and DRF
