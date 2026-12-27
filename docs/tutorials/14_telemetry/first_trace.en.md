---
title: "FastAPI OpenTelemetry Example with Jaeger and Docker"
description: "How to turn on OpenTelemetry in FastAPI with three environment variables, see the first trace in the terminal or Jaeger, and find a request by its id."
---

# FastAPI OpenTelemetry Example with Jaeger and Docker

**In short.** Install `fastapi[opentelemetry]` and set three variables: `FASTAPI_OTEL_AUTO_CONFIGURE=true`, `OTEL_SERVICE_NAME` and `OTEL_EXPORTER_OTLP_ENDPOINT`. The code does not change: FastAPI records the request, the dependencies and the endpoint itself. View them in Jaeger on port `16686`, but do not open this port to the outside.

> **Why this page.** You will get a trace of a request without changing a single line of code, and learn to read it.

## Three Variables { #three }

FastAPI can record spans itself. You need two things: the packages for sending and the address to send to.

```text
# requirements.txt
fastapi[opentelemetry]>=0.166
```

```bash
export FASTAPI_OTEL_AUTO_CONFIGURE=true                       # allow sending
export OTEL_SERVICE_NAME=news-hub                             # what to call us
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318      # where to
```

For local development the packages are already there: `fastapi[standard]` includes the same.

??? question "Think: why is the address in environment variables and not in the code?"
    The same application works on your machine, in CI and on the server. At home the trace goes to the terminal, on the server to Jaeger, in tests nowhere. The code is the same, only the environment changes. `DATABASE_URL` has lived the same way since step 3.

## Look without Docker { #print }

`examples/print_trace.py` is a receiver of a few dozen lines: it listens on port 4318 and prints every request as a tree.

```bash
python examples/print_trace.py          # first terminal
```

In the second terminal, the application with the three variables above. Here is a slow feed request: only the three lines that FastAPI writes itself.

```text
GET /api/news                      +    0.0 мс    2010.9 мс  limit=50
  fastapi.dependencies             +    0.8 мс       2.0 мс
  fastapi.endpoint                 +    2.9 мс    2005.9 мс
```

The first number (`мс` means "ms") is when the span started, the second is how long it lasted. The indentation shows what is inside what.

Without a single line of code it is already clear: the tokens and the database session, that is the dependencies, have nothing to do with it: 2 milliseconds. The two seconds disappeared **inside the endpoint**. But what exactly happened there FastAPI does not know: for it this is just our function.

## The Jaeger Viewer { #jaeger }

For a server Jaeger is handier: a list of requests, search by duration, a chart. In `docker-compose.yml` it is behind a profile, so it does not start unless needed:

```yaml
  jaeger:
    image: jaegertracing/jaeger:2.23.0
    profiles: [tracing]
    ports:
      - "127.0.0.1:16686:16686"
```

```bash
# in .env: FASTAPI_OTEL_AUTO_CONFIGURE=true
docker compose --profile tracing up -d --wait
```

Open `http://localhost:16686` and choose the service `news-hub`.

The port is open only for the machine itself: Jaeger has no password login. To look at the traces of a server, forward the port over SSH: `ssh -L 16686:localhost:16686 сервер` (where `сервер` is your server).

One more variable in Compose is `OTEL_METRICS_EXPORTER=none`. FastAPI can send metrics too, but Jaeger accepts only traces.

## From a Log Line to a Trace { #from-log }

There are few slow requests, and there are hundreds in the list. How do you find exactly the one Taras complains about? The middleware now adds the trace number to the log:

```text
21:15:21 INFO news_hub: 8be23a02 GET /api/news → 200 2009.9 ms trace=4b9be405f0b48ec1b43a00c717cdbf3c
```

Copy the number into the Jaeger search and you see exactly this request. When tracing is off, the line is as it was.

## The Stream from Step 13 { #stream }

In [step 13](../13_streams/summary_words.md#client-left) the log said only the time until the **start** of the response for a summary. A trace sees the whole stream:

```text
21:26:28 INFO news_hub: 519b8fd1 POST /api/analytics/summary/stream → 200 54.3 ms trace=bb9d9b05…

POST /api/analytics/summary/stream +    0.0 мс   10613.9 мс
  fastapi.dependencies             +    3.6 мс      43.0 мс
    …
  llm stream                       +   47.7 мс   10563.8 мс  slow-demo
```

54 milliseconds and ten seconds are the same request. Both numbers are right, they are just about different things.

Next: [OpenTelemetry Spans in Python: SQLAlchemy and Redis](own_spans.md).

**Official documentation:** [FastAPI: OpenTelemetry](https://fastapi.tiangolo.com/advanced/opentelemetry/): the variables and the `telemetry` parameter; [Jaeger: Getting Started](https://www.jaegertracing.io/docs/2.23/getting-started/): running and ports.
