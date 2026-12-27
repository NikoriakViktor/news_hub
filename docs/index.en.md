---
title: "FastAPI Tutorial for Beginners: Free Online Book"
description: "A free FastAPI tutorial for beginners: from the first endpoint to Pydantic, SQLAlchemy, JWT, tests, Docker and deployment. Two apps built step by step."
---

# FastAPI Tutorial for Beginners: Free Online Book

**In short.** News Hub is a free FastAPI book in English and Ukrainian. First you build a simple notes API, then a news aggregator in 15 steps: a database, login, tests, Docker and deployment. To start, it is enough to know Python: functions, dictionaries, classes.

![The Python and FastAPI logos with the line Modern APIs, built fast](assets/img/fastapi-modern-apis.webp){ width="1536" height="1024" style="height:auto;border-radius:12px" }

**Author:** Viktor Nikoriak · text — [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.uk), code — MIT

A news aggregator on FastAPI, built in 15 steps: from a parser with type annotations to an
nginx → API → PostgreSQL + Redis stack in Docker Compose with CI/CD on GitHub Actions.

<!-- en-only -->
!!! note "Output in Ukrainian"
    Program output is shown exactly as the examples print it, so some of it is in Ukrainian.
<!-- /en-only -->

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    subgraph G1["First API and database"]
        direction LR
        S1["1 · FastAPI"] --> S2["2 · types<br>and Pydantic"] --> S3["3 · SQLAlchemy<br>and Alembic"] --> S4["4 · middleware<br>and Redis"]
    end
    subgraph G2["Tests, AI and security"]
        direction LR
        S5["5 · tests"] --> S6["6 · AI tools"] --> S7["7 · LLM API"] --> S8["8 · security"]
    end
    subgraph G3["Bot, Docker and deployment"]
        direction LR
        S9["9 · Telegram bot"] --> S10["10 · Docker"] --> S11["11 · Compose<br>and deployment"] --> S12["12 · CI/CD"]
    end
    subgraph G4["Cloud and monitoring"]
        direction LR
        S13["13 · streams"] --> S14["14 · telemetry"] --> S15["15 · cloud"]
    end
    G1 --> G2 --> G3 --> G4

    class S1,S2,S3,S4,S5,S6,S7,S8,S9,S10,S11,S12,S13,S14 step
    class S15 success
```

## The story of the book { #story }

Late 2021. Dmytro knows Django and is learning FastAPI on the simplest thing at hand: a notes API for the mobile app of his friend Taras ([Zero to Hero: Notes](notes_tutorial/index.md)). Every day he reads the news on a dozen sites and channels, so along the way an idea appears: a Telegram bot that gathers it all in one place. At the end of the notes route he sits down to think through the architecture of such a service. And then comes February 24, 2022. There is no end to the news: the same alarming headlines going round and round from different sources, a feed refreshed again and again through the night. Doomscrolling tears him apart, and he knows no more because of it. That is when Dmytro understands that he does not need more news, he needs a **filter**: no duplicates, verified sources, a short summary instead of a wall of headlines, and at a time he chooses himself. The "aggregator" bot becomes a filter, and his mum Olena, who also reads the news at night, becomes its first user ([Zero to Hero: the news aggregator](tutorials/README.md)). Later the filter's database shows Dmytro how the tone of the news changes from topic to topic, a barometer of sorts. But the book is honest about its limits: the tone of the news measures the media, not how people feel.

## What you will build

- **A parser and data validation** — rbc.ua HTML ([BeautifulSoup](01_http_and_rest/html_parsing.md)) and RSS → `NewsItem` (Pydantic); invalid items go to `rejected`.
- **A REST API** — a feed, statistics, full CRUD, background collection, `/docs` documentation.
- **A database and a cache** — SQLAlchemy 2 async, Alembic, Redis: cache, rate limit, job status.
- **LLM analysis** — summary, topic and sentiment from Gemini or Anthropic, with response validation and a circuit breaker.
- **Security** — an admin JWT, bcrypt, SSRF protection, signed webhooks.
- **A Telegram bot** — commands, keyword subscriptions, notifications.
- **Production** — a Docker image, Compose with nginx, backups, CI on every PR, an image in ghcr.io.

## Where to start

| Who you are | Route |
|---|---|
| You have never written an API | [Step 0. What an API Is and What We Will Build](tutorials/00_first_api/index.md): client and server, a first API in 13 lines, a self-check |
| You are starting FastAPI and want the simplest way in | [Zero to Hero: Notes](notes_tutorial/index.md): a notes API from scratch, from "Hello" to a database with migrations, one new idea per step |
| You are starting FastAPI | [Getting Started](00_getting_started/README.md) → [Zero to Hero](tutorials/README.md), step by step; take the theory from the parts of the book each step points to |
| You know Django | [Zero to Hero: Notes](notes_tutorial/index.md) — the same notes as in Django, compared at every step; or [FastAPI Basics: Endpoints, Parameters, Pydantic, Depends](03_fastapi_core/README.md) → [Zero to Hero](tutorials/README.md) from step 2 |
| You are looking for a specific topic | [The FastAPI book](01_http_and_rest/README.md) — Parts I–X |
| You need a reference | [Reference](reference/README.md) |

## Structure

| Section | What is inside |
|---|---|
| [Getting Started](00_getting_started/README.md) | prerequisites, setup, repository structure |
| [Zero to Hero: Notes](notes_tutorial/index.md) | **a simple start**: 34 steps of a notes API — 12 in memory, 4 with a database (raw SQL → SQLAlchemy → Alembic), 4 around the request (middleware, Redis cache, rate limit), 4 about logging in (passwords, JWT, your own notes), 4 about tests (layers, dependency overrides, coverage, CI), 2 about an AI agent (`CLAUDE.md`, permissions, hook; a spec and a review of the agent's code), 2 about an LLM in the app (Claude behind an interface; seven prompt variants and an eval), 2 about a page for the browser (`app.frontend()`; a generated client); code in `examples/notes_api` |
| [Zero to Hero](tutorials/README.md) | **the main route**: a step-by-step tutorial, 15 steps, one per `steps/NN` folder |
| The FastAPI book | theory for the steps: HTTP and REST → types → FastAPI → async → databases → middleware and cache → tests → security → integrations → Docker and CI. Read the part your step points to |
| [News Hub Deep Dive](deep_dive/README.md) | the final version: architecture, modules, a request from start to finish |
| [Practice](labs/README.md) | labs for the steps and a final lab |
| [Reference](reference/README.md) | a FastAPI reference, "From Django to FastAPI", Claude Code |

The code is in the [NikoriakViktor/news_hub](https://github.com/NikoriakViktor/news_hub) repository.
The Django version of the same idea is the book [Notes Chat App](https://nikoriak.dev/notes_chat_app/en/).

The official tutorial this book is checked against: [FastAPI Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/). Links to the documentation of other libraries are at the end of the pages.

## License and citation

The text is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/deed.uk): you may use it with credit to the author (Viktor Nikoriak) and the book. The code is MIT.

```text
Nikoriak, V. (2026). News Hub — книга про FastAPI. https://nikoriak.dev/news_hub/
```
