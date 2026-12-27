---
title: "OpenTelemetry Spans in Python: SQLAlchemy and Redis"
description: "How to add your own OpenTelemetry spans for Redis, SQLAlchemy and an LLM, find a two-second Redis timeout and fix it with a pause after a failure."
---

# OpenTelemetry Spans in Python: SQLAlchemy and Redis

**In short.** Add your own span where the code waits for someone else: the database, Redis, a language model. For SQLAlchemy it is enough to subscribe to command events once. In this project the database answered in 0.8 ms, and an unavailable Redis took the two seconds; a pause during which the cache is not asked helped.

> **Why this page.** You will add spans where the framework is blind, find the cause and prove that the fix worked.

## Where to Look Next { #where-next }

The two seconds are inside the endpoint. It goes outside three times: to Redis, to the database and sometimes to the model. These are the places worth measuring. Your own Python code between them usually takes milliseconds.

```python
@contextmanager
def outside(name: str, **attributes: str | int) -> Iterator[Span]:
    span = tracer.start_span(name, kind=SpanKind.CLIENT, attributes=attributes)
    try:
        yield span
    except Exception as error:
        span.set_status(Status(StatusCode.ERROR, type(error).__name__))
        raise
    finally:
        span.end()
```

Then we wrap a call in one line:

```python
with outside("redis GET", **REDIS_SPAN):
    version = _text(await self._redis.get(self.VERSION_KEY)) or "0"
```

With the database it is even simpler. There are dozens of queries, and there is no need to wrap each one: SQLAlchemy reports the start and end of every command. `trace_sql(engine)` listens to these events once, in `db.py`, and all repositories stay unchanged.

??? question "Think: you can make a span for every function. Why does Dmytro not do that?"
    Then there are hundreds of lines in the trace, and the one you need is lost among them. The rule is simple: a span where we wait for someone else: the network, the database, the model. If you lack detail, you add one more when you need it.

## Here They Are { #found }

The same slow request, now with our own spans:

```text
trace=4b9be405f0b48ec1b43a00c717cdbf3c
GET /api/news                      +    0.0 мс    2010.9 мс  limit=50
  fastapi.dependencies             +    0.8 мс       2.0 мс
  fastapi.endpoint                 +    2.9 мс    2005.9 мс
    redis GET                      +    3.0 мс    2000.5 мс  ✗ TimeoutError
    sql SELECT                     + 2004.9 мс       0.8 мс  SELECT news.id, news.url, news.title, …
```

The database that everyone suspected answered in **0.8 milliseconds**. The two seconds were eaten by Redis, the very thing that was meant to speed things up.

Exactly two seconds is a clue. `cache.py` has had this since step 4:

```python
REDIS_CONNECT_TIMEOUT = 2.0
```

Now it all fits. When Redis is unreachable, the cache behaves politely: it waits two seconds, writes a warning and goes to the database. The feed works, there is no error. There was a warning in the log too (it says "cache: Redis unavailable"):

```text
21:06:40 WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Timeout connecting to server
```

Dmytro saw such lines and read them as "all is well, we are working". The line said nothing about the **price**.

!!! note "How to reproduce"

    The address `192.0.2.1` is reserved for documentation, and nobody answers there. `REDIS_URL=redis://192.0.2.1:6379/0 REDIS_PAUSE=0` gives exactly this feed.

## The Fix: Do Not Ask the One Who Has Just Been Silent { #fix }

The first thought is to reduce the timeout to 0.2 seconds. It will be better, but **every** request will pay the same way, and at rush hour a short timeout will start firing on a live Redis too.

The second is to remember the model breaker from [step 7](../07_llm_api/circuit_breaker.md). If Redis has just not answered, it is unlikely to answer a moment later either. So after a failure we read straight from the database for ten seconds:

```python
def __init__(self, redis: "Redis") -> None:
    self._redis = redis
    self.available = time.monotonic() >= _paused_until.get(redis, 0.0)

def _down(self, action: str, error: RedisError) -> None:
    self.available = False
    _paused_until[self._redis] = time.monotonic() + REDIS_PAUSE
```

??? question "Think: during the pause somebody adds a news item. May we also skip clearing the cache?"
    No. Redis might already be back, and then the old version of the feed would stay in it: another process would serve it as fresh. So `invalidate()` always tries. A write is rare, and two seconds there are cheaper than wrong data.

## The Proof { #proof }

Four requests in a row, Redis unreachable:

| | 1st | 2nd | 3rd | 4th |
|---|---|---|---|---|
| without the pause | 2.21 s | 2.20 s | 2.19 s | 2.20 s |
| with the pause (the failure was just noticed by news collection) | 0.036 s | 0.020 s | 0.017 s | 0.034 s |

The second experiment: the full stack in Docker, and Redis is "frozen" with `docker pause`. The connection exists, there is no answer:

```text
paused 200 5.042435
paused 200 0.015269
paused 200 0.015483
```

The first request waits, the rest do not. Here it waited five seconds and not two: another timeout fired, the read one. In another run it even came out at 7.8 seconds, and Jaeger shows what they went on:

![A trace in Jaeger: the GET /api/news request took 7.8 s, almost all of the time was taken by the redis GET span with an error, and the database query took 10 ms](jaeger_redis.png)

So the pause did not remove the wait, it made it a one-time one.

## A Hole in the Trace { #gap }

Here is news collection during the same failure:

```text
POST /api/scrape                   +    0.0 мс    4127.9 мс
  fastapi.dependencies             + 2004.2 мс       4.2 мс
  fastapi.endpoint                 + 2008.5 мс      83.2 мс
    …
  redis INCR                       + 2126.7 мс    1999.9 мс  ✗ TimeoutError
```

The last two seconds are labelled: clearing the cache. And the first ones? Until `+ 2004.2 мс` (ms) nothing is recorded.

??? question "Think: what runs before the dependencies and also asks Redis?"
    The middleware, namely the rate limit from [step 4](../04_middleware_redis/rate_limit.md): it counts requests in Redis. There is no span there, so there is an empty space in the trace. An empty space is also a finding: it tells where a span is missing. You will add it in the practice.

Next: [Sensitive Data in OpenTelemetry Traces: How to Hide It](privacy.md).

**Official documentation:** [OpenTelemetry Python: Instrumentation](https://opentelemetry.io/docs/languages/python/instrumentation/): your own spans and attributes; [SQLAlchemy: Core Events](https://docs.sqlalchemy.org/en/21/core/events.html): the `before_cursor_execute` and `after_cursor_execute` events; [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/).
