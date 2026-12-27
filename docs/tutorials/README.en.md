---
title: "FastAPI Project from Scratch: News Aggregator in 15 Steps"
description: "A step-by-step FastAPI project: a news aggregator from a parser to a server. Pydantic, PostgreSQL, Redis, tests, an LLM, a Telegram bot, Docker and CI."
---

# FastAPI Project from Scratch: News Aggregator in 15 Steps

**In short.** Here you build a real FastAPI project, the news aggregator News Hub. First a script becomes an API, then come data checks, a database, a cache, tests, a language model, a Telegram bot and Docker. Every step has a folder with working code, so you can run and compare.

An introductory step 0 and 15 steps from a parser to production. Each step is a `steps/NN_*` folder with a complete working project;
the step's page explains what changed compared with the previous one, and why.

## The story of the route { #story }

In the [notes route](../notes_tutorial/index.md) Dmytro learned FastAPI on the simplest thing there is: a notes API for his friend Taras's app. Along the way he got an idea for a Telegram bot that would collect news from several sites in one place, and in [chapter 24](../notes_tutorial/next.md) he thought through an architecture for it.

Then came 24 February 2022. The news became endless: dozens of channels, the same alarming headline going round and round, a feed you refresh again and again at night. Doomscrolling was tearing him apart, and he knew no more for it. So the bot turned from a "handy aggregator" into a **filter**: less news, no duplicates, from known sources, and only when he decides to read it himself.

In this route Dmytro builds that filter, News Hub. Every step covers one human need; it is in the "What hurts" column of the table below. The bot does not replace the official air raid alert apps: they take care of safety, and the filter only reduces information noise.

> **Seeing FastAPI for the first time?** Start with the simpler route [Zero to Hero: Notes](../notes_tutorial/index.md): the same structure (endpoints, models, dependencies, storage, database, migrations) on notes, one new idea per step. How what you know from the notes maps to a news step is shown in [chapter 24](../notes_tutorial/next.md).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    subgraph A["data"]
        direction LR
        S0["0 · what is an API"] --> S1["1 · FastAPI"] --> S2["2 · types<br>and Pydantic"] --> S3["3 · SQLAlchemy<br>and Alembic"] --> S4["4 · middleware<br>and Redis"]
    end
    subgraph B["quality and features"]
        direction LR
        S5["5 · tests"] --> S6["6 · AI tools"] --> S7["7 · LLM API"] --> S8["8 · security"] --> S9["9 · Telegram bot"]
    end
    subgraph C["production"]
        direction LR
        S10["10 · Docker"] --> S11["11 · Compose<br>and deploy"] --> S12["12 · CI/CD"]
    end
    subgraph D["going further"]
        direction LR
        S13["13 · streams"] --> S14["14 · telemetry"] --> S15["15 · cloud"]
    end
    A --> B --> C --> D

    class S0,S1,S2,S3,S4,S5,S6,S7,S8,S9,S10,S11,S12,S13,S14 step
    class S15 success
```

| Step | What hurts | What is added | Tests |
|---|---|---|---|
| [0. What Is an API](00_first_api/index.md) | Taras's bot broke because of a new site design: what is needed is an API, not HTML | client and server, a first API in 13 lines, a knowledge check | — |
| [1. The First API with FastAPI](01_fastapi_basics/index.md) | the news lives only in a script, while the bot and the app can only speak HTTP | `GET /api/news`, a BeautifulSoup parser, `POST /api/scrape`, `Depends`, `/docs`, Postman, all over dictionaries; what hurts | 15 |
| [2. Types and Pydantic](02_typing_pydantic/index.md) | garbage comes from the parser, so the filter adds noise itself | type annotations, `NewsItem`, `validate_news`, a model in the API response | 25 |
| [3. SQLAlchemy and Alembic](03_sqlalchemy_alembic/index.md) | the news disappears after a restart, and the same news item arrives again and again | database, repository, CRUD, migrations | 32 |
| [4. Middleware, Cache and Redis](04_middleware_redis/index.md) | the feed is refreshed a hundred times in a row: doomscrolling in the form of requests | middleware, cache, rate limit, background collection | 47 |
| [5. Testing an API](05_api_testing/index.md) | the filter has no right to break silently: to miss something important or bury you in duplicates | unit / integration, fixtures, mocks, fakes, coverage | 92 |
| [6. AI Tools](06_ai_dev_tools/index.md) | one source is not enough; an AI agent writes the new code, and tests check it | Claude Code, an RSS source written by AI against tests | 113 |
| [7. LLM API](07_llm_api/index.md) | you cannot read 168 headlines at night: you need a summary, not a wall of panic | news analysis with Gemini / Anthropic, circuit breaker | 193 |
| [8. Security](08_security/index.md) | your family uses the filter: nobody must be able to break or deceive it | admin JWT, SSRF, signed webhooks | 322 |
| [9. Telegram Bot](09_telegram_bot/index.md) | the heart of the filter: news matching your own words arrives by itself, with no refreshing at night | aiogram, subscriptions, polling and webhook | 600 |
| [10. Docker](10_docker/index.md) | the filter has to work every day for family and friends, not only on a laptop | image, HEALTHCHECK, `/health/ready` | 606 |
| [11. Compose and Deploy](11_compose_deploy/index.md) | the server, database, cache and bot have to live together on a real server | nginx, PostgreSQL, Redis, migrations, backup | 609 |
| [12. CI/CD](12_ci_cd/index.md) | every change to the filter must be checked and rolled out without manual work | GitHub Actions, mypy, smoke, ghcr.io | 609 |
| [13. Streams](13_streams/index.md) | Mum looks at an empty screen while the model writes a summary | JSON Lines, Server-Sent Events, disconnect and recovery | 635 |
| [14. Telemetry](14_telemetry/index.md) | the feed "sometimes" takes two seconds to load, and the log does not say where exactly | OpenTelemetry, Jaeger, spans, privacy | 651 |
| [15. Cloud](15_cloud/index.md) | the copy for Taras lives until Dmytro closes the laptop lid | FastAPI Cloud, `.fastapicloudignore`, an external schedule, migrations without downtime | 662 |

"Tests" is how many `pytest -q` passes in the step's folder (without the tests that need Docker or a real LLM).

Next is [step 0](00_first_api/index.md), which starts with the story of Taras's bot. Never written an API? It explains in simple words what a client, a server and an API are, you will run your first server of 13 lines and [What to Know: 14 Questions](00_first_api/readiness.md) before step 1. If you came from the notes route, read the story of step 0, take the self-check and move on to step 1. Before you start: [Install FastAPI in a Virtual Environment and Run a Project](../00_getting_started/local_setup.md).

**Official documentation:** [Tutorial — User Guide](https://fastapi.tiangolo.com/tutorial/): the official order of topics.
