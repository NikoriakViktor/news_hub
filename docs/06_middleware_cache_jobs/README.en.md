---
title: "FastAPI Middleware, Redis, Cache and Background Tasks"
description: "What to add to a FastAPI API after the database: middleware, CORS, Redis, a cache, rate limiting and background tasks, each explained with examples."
---

# FastAPI Middleware, Redis, Cache and Background Tasks

**In short.** Middleware runs code around every request, CORS lets a browser read a response from another address, Redis keeps shared data in memory, a cache speeds up repeated requests, a rate limit stops excessive ones, and background tasks do long work after the response.

Code around every request, CORS for the browser, Redis as memory shared by processes, a cache in Redis (cache-aside with a version), request rate limiting and background tasks with a status.

## One request through the whole part { #request-path }

Dmytro writes the News Hub backend, Taras writes a mobile app and a page in the browser. While the API runs in one process and two people use it, everything is simple. This part is about what appears when there are thousands of users, four processes, and some requests take a minute.

Let's follow one of Taras's requests from entry to response. Each stop is a separate chapter of this part:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    B["browser /<br>app"] --> M["middleware:<br>log, CORS"]
    M --> L{"rate limit:<br>not too many?"}
    L -- no --> E["429<br>Retry-After"]
    L -- yes --> C{"cache:<br>is there a ready one?"}
    C -- yes --> H["response<br>from Redis"]
    C -- no --> DB["database"] --> H2["response<br>+ into the cache"]
    L -- "long work" --> J["202 + job_id<br>background task"]
    R[("Redis<br>shared memory")] -.- L
    R -.- C
    R -.- J

    class B,M,DB step
    class L,C decision
    class E error
    class H,H2,J success
    class R warning
```

| Stop | The question it answers | Chapter |
|---|---|---|
| middleware | how to run code for **every** request, even for a `404`, and not forget it in a new endpoint? | [Middleware](middleware.md) |
| CORS | why does the browser not show a response that the server sent with `200`? | [FastAPI CORS Error: What It Means and How to Fix It](cors.md) |
| Redis | where to keep counters, caches and statuses so that all processes see them? | [Redis in Python: Data Types, TTL, Pipeline and FastAPI](redis_basics.md) |
| cache | how not to compute the same thing hundreds of times, and not return stale data? | [Redis Cache Strategies: Cache-Aside and Invalidation](caching.md) |
| rate limit | how not to let one client take over the whole server? | [Rate Limiting](rate_limiting.md) |
| background tasks | how to answer at once when the work takes a minute, and not lose it? | [FastAPI Background Tasks vs Celery: Which to Use](background_jobs.md) |

??? question "Think: why do the cache, the limit and the background tasks rely on Redis and not on a dictionary in the process's memory?"
    Because the API runs in several processes, and each has its own dictionary. A "5 per minute" limit in four processes lets through up to twenty, the cache is reset in only one of the four, and the status of a task is seen only by the process that started it. Redis is one memory for all. This is the first thing that [Redis in Python: Data Types, TTL, Pipeline and FastAPI](redis_basics.md#plain-python) shows, and each following chapter starts from the same plain Python and the same pain.

Each chapter of this part follows one plan: **story** → **plain Python first** (standard library, run it) → **the problem** → **how FastAPI or Redis solves it** → details with "Think" questions and real output → how it is built in News Hub. The demos are in [`examples/cache_jobs/`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/cache_jobs/README.md); most of them run on `fakeredis` without any server, while races and the network are visible only on a real Redis.

One detail runs through the whole part: in News Hub the Redis client is created by `lifespan` and put into `app.state`, not only into a dependency with `scope="lifespan"`, like the storage in step 1. It is needed not only by endpoints but also by middleware, background tasks and the schedule loop, which work outside `Depends`. Each chapter shows this on its own example.

## Chapters

| Chapter | Code | Status |
|---|---|---|
| [Middleware](middleware.md) | `steps/04_middleware_redis/news_hub/middleware.py` | done |
| [FastAPI CORS Error: What It Means and How to Fix It](cors.md) | `examples/cors/cors_app.py`, `cors_demo.py` | done |
| [Redis in Python: Data Types, TTL, Pipeline and FastAPI](redis_basics.md) | `examples/cache_jobs/redis_demo.py` | done |
| [Redis Cache Strategies: Cache-Aside and Invalidation](caching.md) | `steps/04_middleware_redis/news_hub/cache.py`, `examples/cache_jobs/cache_demo.py` | done |
| [Rate Limiting](rate_limiting.md) | `steps/04_middleware_redis/news_hub/middleware.py`, `examples/cache_jobs/rate_limit_demo.py` | done |
| [FastAPI Background Tasks vs Celery: Which to Use](background_jobs.md) | `steps/04_middleware_redis/news_hub/jobs.py`, `examples/cache_jobs/background_jobs_demo.py`, `background_deps_demo.py`, `arq_demo.py` | done |

## In practice: Zero to Hero

- [Step 4. Middleware, Cache and Redis](../tutorials/04_middleware_redis/index.md): `steps/04_middleware_redis`
- The notes route: [chapters 12–14](../notes_tutorial/12_middleware.md): middleware, a cache in Redis and a rate limit on notes.

Next: [Middleware](middleware.md), the first stop of a request, where the whole part begins.

**Official documentation:** [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/): code around every request; [Background Tasks](https://fastapi.tiangolo.com/tutorial/background-tasks/): work after the response; [Redis: Commands](https://redis.io/docs/latest/commands/): the command reference.
