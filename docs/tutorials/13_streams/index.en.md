---
title: "FastAPI Streaming Response: JSON Lines, SSE or WebSocket"
description: "How to send a response in parts with FastAPI: yield instead of return, when to use JSON Lines, SSE or WebSocket, and why to check errors before the stream."
---

# FastAPI Streaming Response: JSON Lines, SSE or WebSocket

**In short.** To make FastAPI send a response in parts, write `yield` instead of `return`. Use JSON Lines for many similar records, Server-Sent Events for different kinds of events, and WebSocket only when both sides talk. Check errors before the first piece: after it the code `200` cannot be changed.

> **Step code:** [`steps/13_streams`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/13_streams).
>
> **Before you start:** [Step 12. CI/CD on GitHub Actions](../12_ci_cd/index.md): the system runs on a server, CI checks every change. [Step 7](../07_llm_api/index.md) (the model, the breaker) and [step 4](../04_middleware_redis/background_jobs.md) (background tasks) will come in useful.

## Where We Are Now { #where }

News Hub lives on a server. Olena reads summaries through the bot, Taras shows the feed in his app. In the evening Taras calls:

"Your mum is complaining. She taps 'Summary of the day', sees an empty screen and taps again. And again."

"But the model is writing," Dmytro answers. "Eight seconds, no more."

"You know that. She sees that nothing is happening."

Dmytro adds "Please wait…" to the app's code. Olena taps a second time all the same: the message does not change, so it is unclear whether anything is working. Then he increases the timeout. The empty screen did not go away, you can just look at it longer now.

??? question "Think: the model writes the summary word by word. At which second does the first word already exist, and at which does Olena see it?"
    The first word is ready almost at once. But Olena sees it only when the last one is ready: an ordinary response goes only as a whole. So for almost the whole waiting time the first word lies on the server, shown to nobody.

## The Idea: a Waiter Who Brings Dishes at Once { #idea }

In a bad restaurant the waiter waits until the kitchen has cooked all five dishes and brings them together. The soup went cold long ago, and the guests are hungry. In a good one they bring each dish as soon as it is ready.

The cooking takes the same time. The only difference is **when the first thing appears**.

Dmytro runs both variants on the same text. The model here is `FakeLLM`, which "writes" one word every 0.15 seconds, with no key and no payment:

| | First word | The whole text |
|---|---|---|
| ordinary response (we wait for the end) | not earlier than 7.89 s | 7.89 s |
| stream | **0.21 s** | 7.89 s |

The stream sped nothing up. But instead of eight seconds of emptiness, Olena sees the text appear.

## The Problem { #problem }

In News Hub there are three places where a response makes you wait for the end, and in each something different hurts:

1. **Exporting the feed for Taras.** The server puts all the news into one huge JSON. Memory grows, and the first news item arrives last.
2. **The progress of the analysis.** The app asks "done yet?" every second and almost always hears "not yet".
3. **The summary of the day.** The same eight seconds of empty screen.

## Two Formats { #formats }

FastAPI can do streams itself: a function that does `yield` instead of `return` gives out values one by one. We choose the format by who reads it.

| | JSON Lines | Server-Sent Events (SSE) |
|---|---|---|
| What it is | each line is a separate JSON | events with a name, data and `id` |
| `Content-Type` | `application/jsonl` | `text/event-stream` |
| How to write it | `-> AsyncIterable[Model]` and `yield` | the same + `response_class=EventSourceResponse` |
| When to use it | many records of the same kind: export, log | events of different kinds: started, chunk, done, error |
| In News Hub | feed export | task progress, summary of the day |

And why not WebSocket? You need it when **both** sides talk. Here only the server talks, and ordinary HTTP is enough: the same tokens, the same middleware and the same nginx work.

## What We Add { #what }

| Endpoint | Format | Section |
|---|---|---|
| `GET /api/news/export` | JSON Lines | [FastAPI: Export Large Data as a JSON Lines Stream](jsonl_export.md) |
| `GET /api/jobs/{job_id}/events` | SSE | [FastAPI Server-Sent Events Example: Task Progress](job_events.md) |
| `POST /api/analytics/summary/stream` | SSE | [FastAPI LLM Streaming: Show the Answer Word by Word](summary_words.md) |

All the new logic is in `news_hub/streams.py`. The model clients in `llm.py` got a second method, `stream`. The old endpoints did not change: whoever wants to wait for the whole response still does.

## The Main Rule of the Step { #rule }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    A["request"] --> B{"dependencies:<br>all fine?"}
    B -- "no" --> C["401, 404, 503:<br>ordinary error"]
    B -- "yes" --> D["200 and the first<br>chunk"]
    D --> E["next<br>chunks"]
    E --> F{"something<br>broke?"}
    F -- "no" --> G["last event:<br>done or end"]
    F -- "yes" --> H["error event;<br>code stays 200"]

    class A,D,E step
    class B,F decision
    class G success
    class C,H error
```

The status code is sent **before** the first chunk. After that you cannot change it. So everything that can end in an error is checked before the stream, and a failure in the middle is reported by the stream itself. Each of the three sections leads to this rule.

Next: [FastAPI: Export Large Data as a JSON Lines Stream](jsonl_export.md).

**Official documentation:** [Stream JSON Lines](https://fastapi.tiangolo.com/tutorial/stream-json-lines/): a stream through `yield` and the `AsyncIterable` type; [Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/): `EventSourceResponse` and `ServerSentEvent`.
