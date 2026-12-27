---
title: "FastAPI Server-Sent Events Example: Task Progress"
description: "A Server-Sent Events example in FastAPI: EventSourceResponse, progress and done events, Last-Event-ID after a break, a ping, nginx and SSE limits."
---

# FastAPI Server-Sent Events Example: Task Progress

**In short.** So that the client does not ask every second whether a task is ready, give it a Server-Sent Events stream: an endpoint with `EventSourceResponse` sends an event when the state changes. Give every event an `id`: after a break the client sends it back in `Last-Event-ID`. FastAPI keeps the connection alive in silence with a short `ping`.

> **Why this page.** You will replace polling with Server-Sent Events, understand why an event needs an `id`, and see what keeps the connection alive when there is nothing to say.

## The Story { #story }

News piled up overnight, and Dmytro runs its analysis in the background. Since [step 4](../04_middleware_redis/background_jobs.md) it works like this: the server answers `202` and a task number at once, and the client asks about the state.

"My admin screen is like a child in a car," says Taras. "'Are we there yet? Now? Now?'"

A request every second, and almost always the same answer.

??? question "Think: if you ask less often, once every ten seconds, there are ten times fewer requests. What gets worse?"
    The state on the screen will lag by up to ten seconds. Polling always makes you choose between extra requests and delay. Events remove that choice: the one who knows that something changed is the one who speaks.

## The Solution { #solution }

Server-Sent Events is a response that does not end while the server has something to say. Each event has a name (`event`), data (`data`) and, if you wish, an `id`.

```python
async def job_events(job_id: str, redis: Redis, last_seen: str | None = None,
                     poll: float = JOB_POLL, limit: float = JOB_STREAM_LIMIT) -> AsyncGenerator[ServerSentEvent]:
    jobs, deadline = JobStore(redis), time.monotonic() + limit
    while time.monotonic() < deadline:
        job = await jobs.get(job_id)
        if job is None:
            yield ServerSentEvent(data=StreamError(detail=f"задачі {job_id} вже немає"), event="error")
            return
        if job.status in ("done", "failed"):
            yield ServerSentEvent(data=job, event="done", id=job_mark(job))
            return
        if (mark := job_mark(job)) != last_seen:
            last_seen = mark
            yield ServerSentEvent(data=job, event="progress", id=mark)
        await asyncio.sleep(poll)
```

The polling did not disappear. It moved from the phone into the server: now the server itself reads Redis twice a second, close by, with no network. And the client hears only the changes:

```text
$ python examples/streams_client.py job <токен>
  0.05 с  progress id=running:0: 0 з 0
  0.55 с  progress id=running:1: 1 з 5
  1.05 с  progress id=running:3: 3 з 5
  1.55 с  progress id=running:4: 4 з 5
  2.05 с  done id=done:5: 5 з 5
```

There is no "2 of 5" news item in the output: in half a second the task managed to do two. This is not a loss, because each event carries the **full** state, not "plus one".

The endpoint is almost empty:

```python
@app.get("/api/jobs/{job_id}/events", response_class=EventSourceResponse, dependencies=[AdminDep], ...)
async def stream_job(job_id: Annotated[str, Depends(get_job_or_404)], redis: RedisDep,
                     last_event_id: Annotated[str | None, Header()] = None) -> AsyncIterable[ServerSentEvent]:
    async for event in job_events(job_id, redis, last_event_id):
        yield event
```

`get_job_or_404` is a dependency. It runs before the stream, so a task that does not exist gets an honest `404`:

```text
HTTP/1.1 404 Not Found
{"detail":"задачі nope немає"}
```

## Why an `id` { #event-id }

Taras drives into a tunnel, and the connection breaks. The app connects again and passes the last `id` it saw in the `Last-Event-ID` header, for example `running:3`. The server sees that this state has already been shown and stays silent until the next change.

Here the `id` is not a sequence number but a **description of the state**: the status and how many news items are behind. So the server keeps no history of events. It only needs to compare two strings.

## When There Is Nothing to Say { #ping }

??? question "Think: nginx from step 11 closes a connection after 65 seconds of silence. Analysing one news item may take longer. Why does the stream not break?"
    Because there is no silence. FastAPI itself sends the comment `: ping` into an SSE stream when there have been no events for a long time. A client skips such lines, and nginx sees that the connection is alive.

An experiment: the endpoint is silent for 40 seconds.

```text
  0.0 'event: start\n'
 15.0 ': ping\n'
 32.7 ': ping\n'
 42.7 'event: done\n'
```

A ping comes roughly every 15 seconds. FastAPI also adds two headers to SSE: `Cache-Control: no-cache` (do not store) and `X-Accel-Buffering: no` (nginx, do not gather the chunks together). JSON Lines has **neither** these headers nor pings: if there are long pauses between lines, use SSE.

## What the Application Does along the Way { #proxy }

Between the server and Taras stand nginx and maybe compression. Will they not gather the stream back into a whole response? Dmytro put an endpoint that gives one line a second behind the `nginx.conf` of step 11 and behind `GZipMiddleware`:

| Path | Lines arrived |
|---|---|
| directly | at seconds 0, 1, 2, 3, 4 |
| through nginx of step 11 | at seconds 0, 1, 2, 3, 4 |
| through `GZipMiddleware` | at seconds 0, 1, 2, 3, 4 |

With these settings nothing is delayed. Check another proxy or a CDN the same way before you trust it with a stream.

## What This Does Not Solve { #limits }

- Every viewer keeps a connection open. For an admin screen it is a trifle, for thousands of viewers it is a separate task.
- If the process that ran the task crashed, the state stays `running` forever. So the stream closes itself after 15 minutes.
- The browser `EventSource` cannot send an `Authorization` header. Taras's app reads the stream with an ordinary HTTP client, so this does not concern it.

Next: [FastAPI LLM Streaming: Show the Answer Word by Word](summary_words.md).

**Official documentation:** [Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/): `ServerSentEvent`, `Last-Event-ID`, ping; [MDN: Using server-sent events](https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events/Using_server-sent_events): the event format and `EventSource`.
