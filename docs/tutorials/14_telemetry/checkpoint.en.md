---
title: "OpenTelemetry Exercises: Find the Slow Request"
description: "OpenTelemetry practice in FastAPI: break Redis on purpose, find the cause of a slow request in a trace, common errors and your own spans without private data."
---

# OpenTelemetry Exercises: Find the Slow Request

**In short.** To practise tracing, make Redis unavailable on purpose, send a request and find in the tree of spans who took the two seconds. Docker is not needed for this. Then add your own spans for the rate limit and for downloading pages and decide what may be recorded in them.

> **Why this page.** You will cause a slow request yourself, find its cause in a trace and check that there is no other people's data in it.

## Check That the Step Works { #check }

From the folder `steps/14_telemetry`:

```text
$ pytest -q
651 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 45 source files
```

Now break Redis on purpose. You need three terminals, no Docker:

```bash
# 1. trace receiver
python examples/print_trace.py
```

```bash
# 2. the application whose Redis "got lost somewhere"
export DATABASE_URL=sqlite+aiosqlite:///demo.db
alembic upgrade head
export REDIS_URL=redis://192.0.2.1:6379/0 REDIS_PAUSE=0
export FASTAPI_OTEL_AUTO_CONFIGURE=true OTEL_SERVICE_NAME=news-hub OTEL_METRICS_EXPORTER=none
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
python examples/streams_server.py
```

```bash
# 3. requests
curl -s -o /dev/null -w '%{time_total}\n' "localhost:8000/api/news?limit=5"
```

- [ ] `curl` shows a little over 2 seconds.
- [ ] A few seconds later the first terminal has a tree, and in it `redis GET … ✗ TimeoutError`.
- [ ] The `trace=` number in the log of the second terminal is the same.
- [ ] Restart the application without `REDIS_PAUSE=0`: only the first request is slow.

With Docker you see the same in Jaeger: `docker compose --profile tracing up -d --wait`, then `docker compose pause redis`. Do not forget `docker compose unpause redis`.

## Typical Mistakes { #mistakes }

| What you see | Cause | What to do |
|---|---|---|
| there are no traces, and no errors either | `FASTAPI_OTEL_AUTO_CONFIGURE=true` is not set | without it FastAPI sends nothing |
| `Automatic OpenTelemetry export requires fastapi[opentelemetry]` in the log | a bare `fastapi` is installed | add the extra to `requirements.txt` |
| Jaeger is empty, and the log has `/v1/metrics` errors | Jaeger does not accept metrics | `OTEL_METRICS_EXPORTER=none` |
| there is a slow request, but no cause is visible | an empty space between spans | add a span there |
| too many traces | every request is recorded | `OTEL_TRACES_SAMPLER_ARG=0.1`: every tenth |

The last line has a price: a rare slow request may not get into the sample.

## Practice { #practice }

**1.** Close the hole from [news collection](own_spans.md#gap): add a span around the Redis call in the rate limit (`news_hub/middleware.py`).

??? success "Hint"

    Find `pipe.incr(key)` and wrap the execution of the whole set of commands: `with outside("redis INCR", **{"db.system.name": "redis"}):`. The client address must not be in the name or the attributes: the key contains the IP.

**2.** Add a span around the page download in `safe_fetch.py`. What should you record and what not?

??? success "Answer"

    Recording the host and the response code is worth it. The full address is not: other people's addresses may carry tokens in their parameters.

## Self-Check { #self-check }

1. Why did five `print` calls with a stopwatch not help?
2. The feed worked without errors. Why was it still a problem?
3. Why is it not enough to reduce the Redis timeout?
4. Why does `invalidate()` ignore the pause?
5. Where in the telemetry can a chat number end up if nobody recorded it?

??? success "Answers"

    1. Requests go at the same time, the lines get mixed, and the nesting is not visible.
    2. Every request paid two seconds for a cache that was not there. There was no error, so nobody looked.
    3. Every request would still wait, and a short timeout also fires on a live but loaded Redis.
    4. Redis might already be back with the old feed, and another process would serve it as fresh.
    5. In the request address, in the error message and in its traceback.

## What Next { #next }

Now Dmytro answers the question "why is it slow?" not with a guess but with a line with a time.

- [Step 15. The Cloud](../15_cloud/index.md): Dmytro closes the laptop lid, and Taras has nothing.
- [News Hub Deep Dive](../../deep_dive/README.md): how the whole system works (the step 12 version is taken apart).
- [Practice](../../labs/README.md): labs for the steps.

The previous step: [Step 13. Streams](../13_streams/index.md).

**Official documentation:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/): all `telemetry` settings; [OpenTelemetry: SDK variables](https://opentelemetry.io/docs/languages/sdk-configuration/general/): `OTEL_SERVICE_NAME`, sampling.
