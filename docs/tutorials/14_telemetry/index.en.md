---
title: "Why Is My API Slow? FastAPI Tracing with OpenTelemetry"
description: "How to find where a FastAPI request loses seconds: what a trace and a span are, why timing with print does not help, and what OpenTelemetry gives."
---

# Why Is My API Slow? FastAPI Tracing with OpenTelemetry

**In short.** A log says how long a request took but not where the time went. A trace shows this: a record of one request split into spans with a start and a duration, such as the database, Redis and the model. FastAPI writes it by itself in the OpenTelemetry format, and you can view it in Jaeger.

> **Step code:** [`steps/14_telemetry`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/14_telemetry).
>
> **Before you start:** [Step 13. Streams](../13_streams/index.md). [Step 4](../04_middleware_redis/cache.md) (the cache in Redis) and [step 11](../11_compose_deploy/index.md) (Compose) will come in useful.

## Where We Are Now { #where }

The summary appears at once, the feed travels with Taras on the underground. And then he writes:

"The feed sometimes takes two seconds to load. Not always. Right now it is fine."

Dmytro opens the log. The middleware from [step 4](../04_middleware_redis/middleware.md) measures every request, and there really is a slow one:

```text
21:06:40 INFO news_hub: bd763201 GET /api/news → 200 2023.7 ms
```

Two seconds. But what did they go on? The request checked the token, looked into the cache, went to the database, built JSON. The line says only **how much**, not **where**.

??? question "Think: which step of the request do you suspect first? How will you prove it?"
    Almost everyone says "the database": it has a reputation for being slow. Dmytro also started with it and spent half an evening thinking about indexes. A reputation is not proof. To stop guessing, you need to know the time of each step **of the slow request itself**.

## The First Attempt: a Stopwatch by Hand { #naive }

```python
start = time.perf_counter()
key = await cache.key("list", {...})
print("ключ", time.perf_counter() - start)

start = time.perf_counter()
cached = await cache.get(key)
print("кеш", time.perf_counter() - start)
...
```

Five such pairs, and the console is a mess. Ten requests go at once, their lines are mixed, and you cannot tell whose "cache 0.002" this is. To untangle it you need a request number in every line. To see what was inside what, you need indentation. And when everything is found, you have to remove it from everywhere.

Dmytro stops: he has just started writing his own tracing system. It already exists.

## The Idea: a Bill with Times on Every Dish { #idea }

Imagine a bill where next to every dish it says when they started cooking it and when they served it. The guest waited forty minutes, and the bill shows: the salad 5 minutes, the soup 5, and the duck stood half an hour in the queue for the oven. There is nothing to argue about.

- A **trace** is the whole bill, one request.
- A **span** is one line: a name, a start, a duration. Spans are nested in one another.
- **OpenTelemetry** is a common format for such bills. Dozens of viewers understand it, and FastAPI writes in it itself.

## What We Add { #what }

| What | Where | Section |
|---|---|---|
| request tracing without a line of code | environment variables | [FastAPI OpenTelemetry Example with Jaeger and Docker](first_trace.md) |
| spans for the database, Redis and the model | `news_hub/telemetry.py` | [OpenTelemetry Spans in Python: SQLAlchemy and Redis](own_spans.md) |
| a pause after a Redis failure | `news_hub/cache.py` | [Custom Spans: Database and Redis](own_spans.md#fix) |
| tracing without other people's data | `hide_personal`, `logs=False` | [Sensitive Data in OpenTelemetry Traces: How to Hide It](privacy.md) |
| the Jaeger viewer | `docker-compose.yml`, the `tracing` profile | [OpenTelemetry and Jaeger](first_trace.md#jaeger) |

## Before → After { #architecture }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B["Before"]
        direction LR
        A1["request"] --> A2["API"] --> A3["log:<br>2023.7 ms"]
    end
    subgraph C["After"]
        direction LR
        C1["request"] --> C2["API"] --> C3["log:<br>2023.7 ms, trace=…"]
        C2 -. "in the background" .-> C4["Jaeger: spans<br>of this request"]
        C3 -. "by trace" .-> C4
    end
    B --> C

    class A1,A2,C1,C2 step
    class A3 warning
    class C3,C4 success
```

The application does not wait for the viewer: spans are sent in batches in the background. Jaeger switched off means the API works as it did.

Next: [FastAPI OpenTelemetry Example with Jaeger and Docker](first_trace.md).

**Official documentation:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/): what exactly is recorded and how to turn it on; [OpenTelemetry: Traces](https://opentelemetry.io/docs/concepts/signals/traces/): traces and spans.
