---
title: "FastAPI Project for Beginners: Build a Notes API Step by Step"
description: "A FastAPI project for beginners: a notes API from the first endpoint to a database, migrations, token login, tests and deployment. 35 steps with ready code."
---

# FastAPI Project for Beginners: Build a Notes API Step by Step { #notes-route }

**In short.** In this project you build a notes API with FastAPI: first one endpoint, then CRUD, a database through SQLAlchemy, migrations, a cache, token login, tests and deployment. Every step lives in its own folder, runs and has tests.

> Code for this route: [`examples/notes_api`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api) — 35 steps, each in its own folder, each with tests, plus a Django version for comparison (`django_mw`).
> The next level: [Zero to Hero: the news aggregator](../tutorials/README.md).

> **What you will take away from this route.** You will build a notes API with FastAPI from scratch: from a single "Hello" line to a project with several files, where the notes live in a database and survive a server restart. Along the way you will see how FastAPI takes data from the address and the request body, how Pydantic checks it, how dependencies work, and then how the same notes move from a dictionary to SQLite: first with raw SQL, then with SQLAlchemy and Alembic migrations. After that come middleware, a cache and login with a token. You will prove that all of it works with tests that run in CI, hand part of the work to an AI agent (in such a way that tests check its code too), and build a language model into the application itself, learning to write and compare prompts. At the end you will compare FastAPI with Django, honestly.

## Story: there is a site, but no app { #story }

Late 2021. Dmytro has built a notes site with Django. Everything is as it should be: models in `models.py`, forms, templates, the admin, login. The users are happy.

Then Taras showed up. He is writing a mobile app and wants to show the same notes in it. "Give me an API," he says. "I don't need your HTML pages, I need JSON: a list of notes, one note, create, change, delete."

??? question "Think: why don't the site's pages work for Taras, even though they show the same notes?"
    A page of the site is HTML for a human: headings, buttons, styles. An app on a phone needs none of that, it draws the screen itself. What it needs is **data**: `{"id": 1, "title": "Купити молоко", "done": false}` (the title means "Buy milk"). Cutting the data out of HTML is fragile: the layout changes, and the app breaks.

    So the server has to offer separate addresses that answer with clean data in JSON format. Such a set of addresses and rules is an **API**.

Dmytro could add an API to Django with the DRF library. But he decides to try FastAPI, a framework made specifically for APIs. And we will walk this path together with him, on the same familiar notes.

Dmytro has a second idea too, one for later. He reads the news from a dozen sites and channels: every morning he opens them one by one, and every time he runs into the same story from different sources. What if a Telegram bot collected everything in one place? That is no longer notes: a bot that visits the sites by itself has to put the news into one database and serve it to other clients, and Taras will immediately want the same feed in his app. Dmytro writes the idea down and puts it aside.

## Why notes and not news right away { #why-notes }

Dmytro could start on the bot right away. But he does it differently, and on purpose: first he learns FastAPI on notes, where everything is familiar, and leaves the news until he has a firm grip on the basics.

The book has a big project that runs all the way through it: the [news aggregator](../tutorials/README.md). There, a page parser, asynchronous requests and data snapshots appear from the very first steps. It is a real project, but at the start it has too many new things at once.

Notes are the simplest subject there is, and everyone understands it: a text, "done or not", a number. Nothing has to be downloaded from the internet. So each step of this route adds **one** new FastAPI idea, and everything else stays familiar. And when the route is over, in [chapter 24](next.md) Dmytro will take the news bot apart into the very same pieces.

| | Notes (this route) | News aggregator |
|---|---|---|
| data | three notes you write yourself | news from a site, a parser, a snapshot |
| first API | one "Hello" line | an API on top of a ready-made parser |
| database | SQLite: first raw SQL, then SQLAlchemy | async SQLAlchemy, PostgreSQL from the first database step |
| who it is for | you are seeing FastAPI for the first time; you know Django | you have finished the notes or have already written an API |

## The route { #route }

The numbers in the diagram are chapter numbers, the same as in the table below and in the menu. The code of each chapter lives in folders with their own numbering (`api_01`…`api_13`, `db_01`…`db_04` and so on); you will find them in the "Code" column.

```mermaid
flowchart TD
    subgraph api["Part 1. A notes API in memory"]
        direction LR
        a1["1<br>first API"] --> a2["2<br>reading"] --> a3["3–4<br>writing, CRUD"] --> a5["5–6<br>rules,<br>dependencies"] --> a7["7, 7+<br>a project of files,<br>uv"]
    end
    subgraph db["Part 2. Notes in a database"]
        direction LR
        d1["8<br>raw SQL"] --> d2["9<br>engine"] --> d3["10<br>ORM"] --> d4["11, 11+<br>migrations,<br>the whole project"]
    end
    subgraph mw["Part 3. Around every request"]
        direction LR
        m1["12<br>middleware"] --> m3["13<br>Redis cache"] --> m4["14<br>rate limit"]
    end
    subgraph auth["Part 4. Who is making the request"]
        direction LR
        u1["15<br>passwords, JWT"] --> u3["16<br>your own notes"]
    end
    subgraph tst["Part 5. Tested"]
        direction LR
        t1["17<br>layers, overrides,<br>coverage, CI"]
    end
    subgraph ai["Part 6. The assistant"]
        direction LR
        i1["18<br>AI agent<br>in the project"] --> i2["19<br>LLM API<br>in the app"]
    end
    subgraph web["Part 7. A page for the browser"]
        direction LR
        w1["20<br>a page,<br>CORS"] --> w2["21<br>a client<br>from OpenAPI"] --> w3["22<br>an address<br>on the internet"]
    end
    api --> db --> mw --> auth --> tst --> ai --> web
    web --> next["23 Django or FastAPI?<br>24 what's next: news"]
    class a1,a2,a3,a5,a7,d1,d2,d3,d4,m1,m3,m4,u1,u3,t1,i1,i2,w1 step;
    class w2 step;
    class w3 success;
    class next decision;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| Chapter | What was missing | What's new | Code |
|---|---|---|---|
| [1. The First API: Running It](01_first_api.md) | there is nothing yet, only an HTML site | `FastAPI()`, an endpoint, `/docs`, several addresses | `api_01_hello`, `api_02_more_endpoints` |
| [2. GET: One Item, 404 and Search](02_reading.md) | there is a list, but one note is needed | path parameter, `404`, query string parameters `?search=` | `api_03`–`api_05` |
| [3. POST: Creating an Item](03_writing.md) | notes can be read but not created | `POST`, JSON body, the `NoteCreate` model, response model, a `requests` client | `api_06`, `api_07`, `client` |
| [4. CRUD: PATCH and DELETE](04_crud.md) | "done" cannot be ticked, a mistake cannot be deleted | `PATCH`, `DELETE`, `204` | `api_08_crud` |
| [5. Validation: Field and Query](05_rules_docs.md) | the server accepts an empty title and `limit=-1` | `Field`, `Query`, `summary`, `tags` | `api_09_validation_docs` |
| [6. Depends: Shared Checks](06_dependencies.md) | the same search for a note is repeated three times | `Depends`, a parameter model, a chain, `yield` | `api_10`, `api_11` |
| [7. A Project of Several Files](07_project.md) | everything is in one file of a hundred and fifty lines | `APIRouter`, storage with `scope="lifespan"`, `-> Note` | `api_12_project` |
| [7+. uv and pyproject.toml](07b_uv_project.md) | on another person's machine the project does not start or has other library versions | `uv add`, `uv run`, `pyproject.toml`, `uv.lock`, `.python-version` | `api_13_uv` |
| [8. SQLite: Data in a Database](08_raw_sql.md) | notes vanish after a restart | SQLite, raw SQL, a connection per request, SQL injection | `db_01_sqlite_raw` |
| [9. SQLAlchemy: Engine and Pool](09_engine.md) | the SQL is tied to SQLite | `engine`, connection pool, `text()`, `:name` | `db_02_engine_text` |
| [10. SQLAlchemy ORM: Models and Session](10_orm.md) | a person writes every line of SQL | `NoteRow`, `select()`, session, `from_attributes` | `db_03_orm` |
| [11. Alembic: Database Migrations](11_migrations.md) | a new field means losing the database | Alembic, a new field without losing data | `db_04_alembic` |
| [11+. Django ORM and SQLAlchemy](11b_whole_project.md) | one table, and the project has twelve | all the tables of the Django notes project in SQLAlchemy; the five sublanguages of SQL (DDL, DML, DQL, TCL, DCL) on PostgreSQL; migrations Django ↔ Alembic | `orm_compare` |
| [12. Middleware: Code Around a Request](12_middleware.md) | nobody sees how long a request takes or who sent it | code before and after every request, the "onion", CORS, GZip; the same middleware in Django | `mw_01_middleware`, `mw_02_builtin`, `django_mw` |
| [13. Redis: Cache](13_cache.md) | the server goes to the database for the same list every time | Redis, a repeated request without SQL, resetting the cache with a version | `mw_03_redis_cache` |
| [14. Rate Limiting: Error 429](14_rate_limit.md) | a script with a bug creates notes without end | no more than N changes per minute, `429`, `Retry-After` | `mw_04_rate_limit` |
| [15. JWT: Login and Passwords](15_auth.md) | the API does not know who is asking | users, Argon2 password hash, login with `POST /token`, JWT, `401` | `auth_01_users`, `auth_02_token` |
| [16. Permissions: Only Your Own Data](16_owner.md) | there is a login, but the notes are shared | a note's owner, someone else's note → `404`, a cache per user, a limit on login attempts | `auth_03_owner`, `auth_04_login_limit` |
| [17. Tests: pytest and CI](17_testing.md) | everything was checked by hand, once | unit and integration, markers, `dependency_overrides`, `parametrize`, branch coverage, a real Redis, CI | `test_01_layers` … `test_04_ci` |
| [18. Claude Code in the Project](18_ai_agent.md) | there is more work than time | `CLAUDE.md`, `allow`/`ask`/`deny` permissions, a hook after every edit, a skill; two runs of the agent: plain words versus tests as a specification, a review | `ai_01_agent_setup`, `ai_02_spec_review`, `ai_experiment` |
| [19. LLM API in the App](19_llm.md) | free text has to be copied into fields by hand | Claude behind an interface, `FakeLLM` in tests, the model's answer through Pydantic, a limit; seven prompt variants and an eval on real answers | `llm_01_claude_client`, `llm_02_prompt_variants` |
| [20. Frontend: a Page and CORS](20_frontend.md) | everything is visible only in the app or in `/docs` | a page from the same server: `app.frontend()`, CORS, login in the browser | `web_01_frontend` |
| [21. TypeScript Client from OpenAPI](21_client.md) | a renamed field silently broke the page | a TypeScript client generated from OpenAPI, a contract test | `web_02_client` |
| [22. FastAPI Cloud: Deployment](22_cloud.md) | everything lives on a laptop | `fastapi login`, `fastapi deploy`, `.fastapicloudignore`, what to check before strangers come | `examples/dto_api` |
| [23. Django or FastAPI](django_or_fastapi.md) | two frameworks, and a choice to make | what each one gives you, which one to choose | — |
| [24. What's Next: a News Aggregator](next.md) | the news is scattered over a dozen sites | how to read the news aggregator after the notes | — |

## How to work { #how-to-work }

1. **Read the chapter.** It tells the story of the step: what the problem is, what the idea is, what changed in the code.
2. **Open the step's folder** from the table. Each step is a separate project: its own `main.py` (from step 12 on, a `notes_app/` package), `requirements.txt`, tests.
3. **Run it** from the step's folder:

    ```bash
    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    fastapi dev                        # → http://127.0.0.1:8000/docs
    ```

    Or with one command through [`uv`](07b_uv_project.md), which the FastAPI documentation recommends:

    ```bash
    uv run --with-requirements requirements.txt fastapi dev
    ```

4. **Watch the server's terminal.** Every step prints what came in, which functions were called and what went back, and in part 2 every SQL query as well:

    ```text
    ──► GET /notes/2                         запит прийшов на сервер
        ендпоінт get_note(note_id=2)         яку нашу функцію викликав FastAPI і з якими значеннями
    ◄── 200 GET /notes/2 · 1.2 мс            що сервер відповів і скільки це тривало
    ```

    The notes on the right say, line by line: the request reached the server; which of our functions FastAPI called and with what values (`ендпоінт` means "endpoint"); what the server answered and how long it took (`мс` is "ms").

    If there is not a single line between `──►` and `◄──`, FastAPI answered by itself and our code was not called.

5. **Compare with the previous step:** one thing changes, the rest stays the same.

    ```bash
    git diff --no-index examples/notes_api/api_05_query_params/main.py examples/notes_api/api_06_create/main.py
    ```

6. **Break it on purpose:** send the wrong number, an empty field, an id that does not exist. See who answered: FastAPI or your code.

Before you start you will need Python 3.10+ and basic Python: functions, dictionaries, classes. Types and Pydantic are explained along the way; for the details see [Part III](../02_typing_and_pydantic/README.md). If you know Django, every chapter has a small "How Django does it" table. The Django version of the notes itself is in the book [Notes Chat App](https://nikoriak.dev/notes_chat_app/en/).

Next: [chapter 1. The First API](01_first_api.md). Taras is waiting for at least one address that answers, and that is where it all begins.

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/) — the official order of topics.
