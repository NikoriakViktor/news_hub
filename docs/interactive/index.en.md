---
title: "How FastAPI Works: Interactive Diagrams Step by Step"
description: "Interactive FastAPI diagrams: the request path, a database session, Redis cache, rate limit, JWT, webhooks, a Telegram bot, Docker Compose and CI with code."
---

# How FastAPI Works: Interactive Diagrams Step by Step

**In short.** These diagrams show where data goes inside a FastAPI application. Choose a scenario, press ‹ › and watch what happens at every step; click a block to see the real code. Start with the diagram of one request in FastAPI: it shows the whole way from the address to the response.

Clickable data flow diagrams: you pick a scenario at the top, step with the ‹ › buttons and see where the data goes at each step.
In the flow diagrams, click a block to read what happens there and to see real code from a book step (the file and function are named under the code).
In the SQLAlchemy lab, instead of blocks you choose an action and compare the state of the object with the SQL log. Each diagram opens in a new tab.

## Request, data, cache (steps 2–4)

| Diagram | What it shows | Book section |
|---|---|---|
| [SQLAlchemy: was the news item saved?](session_lab.html){ target=_blank } | Three recorded runs on SQLite. Compare the state of the object, the SQL and a read from another session after commit, rollback and a repeated URL | [Lab](../05_databases/session_lab.md) |
| [The path of one request in FastAPI](fastapi_request_flow.html){ target=_blank } | `GET /api/news` with query filters (`category`, `lang`, `limit`) and `POST /api/news` with a JSON body: Pydantic on the way in (query → types, body → `NewsCreate` → `NewsItem`), the Redis cache, SQL, Pydantic on the way out (`NewsOut`); 200 MISS / HIT, 422 query, 201, 422 body, 409 | [The FastAPI Core](../03_fastapi_core/README.md) |
| [From HTML to NewsItem](parser_validation_flow.html){ target=_blank } | parser → RawNews → validate_news → NewsItem or rejected; 422 for a request body | [Input Validation in Python: Where to Check External Data](../02_typing_and_pydantic/trust_boundary.md) |
| [A database session per request](db_session_flow.html){ target=_blank } | get_db → repository → flush → COMMIT / ROLLBACK → pool; an Alembic migration | [SQLAlchemy Transactions: Rollback and Unit of Work](../05_databases/transactions_and_uow.md) |
| [The feed cache in Redis](cache_flow.html){ target=_blank } | cache-aside: HIT, MISS → SET EX 60, invalidation by version, Redis unavailable | [Redis Cache Strategies: Cache-Aside and Invalidation](../06_middleware_cache_jobs/caching.md) |
| [Rate limit in middleware](rate_limit_flow.html){ target=_blank } | INCR + EXPIRE NX in a transaction, a fixed window, 429 + Retry-After | [Rate limit](../06_middleware_cache_jobs/rate_limiting.md) |
| [Background scraping: 202 and task status](background_jobs_flow.html){ target=_blank } | BackgroundTasks, status in Redis queued → running → done / failed, a session of its own | [Background Tasks](../06_middleware_cache_jobs/background_jobs.md) |

## Integrations, security, production (steps 7–12)

| Diagram | What it shows | Book section |
|---|---|---|
| [LLM analysis of a news item: provider, validation, circuit breaker](llm_analysis_flow.html){ target=_blank } | POST /api/news/{id}/analyze: make_llm, GuardedLLM, cache, prompt, the Gemini pool, NewsAnalysis with a retry, 502/503 | [Step 7 · Circuit breaker](../tutorials/07_llm_api/circuit_breaker.md) |
| [Admin login: bcrypt → JWT → a protected endpoint](jwt_admin_flow.html){ target=_blank } | POST /api/admin/token, login limits, create_access_token, require_admin; 401/429/WWW-Authenticate | [Step 8 · Admin Login](../tutorials/08_security/admin_jwt.md) |
| [SSRF and signed webhooks](ssrf_and_webhook_flow.html){ target=_blank } | check_url, PolicyResolver, redirects; verify_signature, claim_delivery; 400/401/202 | [Step 8 · SSRF](../tutorials/08_security/ssrf.md) |
| [Telegram bot: subscription and notifications](telegram_bot_flow.html){ target=_blank } | /subscribe → webhook → aiogram → API → subscriptions; scraper → insert_new → sending; 401/403 | [Step 9 · Subscriptions and Broadcast](../tutorials/09_telegram_bot/subscriptions_notify.md) |
| [A request in production: nginx → api → PostgreSQL / Redis](compose_request_flow.html){ target=_blank } | Compose services, ports, X-Cache HIT/MISS, /health/ready, the depends_on order | [Step 11 · Docker Compose and deployment](../tutorials/11_compose_deploy/index.md) |
| [CI/CD: from a PR to an image in ghcr.io](ci_cd_flow.html){ target=_blank } | events, parallel jobs, needs/if, publish to ghcr.io, a manual deployment | [Step 12 · CI/CD](../tutorials/12_ci_cd/index.md) |

**Official documentation:** [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/), [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/), [Security](https://fastapi.tiangolo.com/tutorial/security/): the same parts of the flow in the official tutorial; [Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html) for the SQLAlchemy lab.
