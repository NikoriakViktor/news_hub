---
title: "FastAPI LLM Streaming: Show the Answer Word by Word"
description: "How to show a language model answer while it is being written: start, delta and done events in FastAPI, checking the final text, errors after 200."
---

# FastAPI LLM Streaming: Show the Answer Word by Word

**In short.** Pass pieces of the model's text as `delta` events, and at the end send `done` with the full checked text that replaces the draft. Check what can fail right away in a dependency before the stream. If the person closed the screen, stop the request to the model too, otherwise you pay for text that nobody reads.

> **Why this page.** You will deliver the model's answer while it is still being written, and solve what makes this hard: checking text that has already been shown, and a failure after code `200`.

## The Story { #story }

We return to Olena and the empty screen. The model writes word by word, so Dmytro simply passes the words on. In half an hour everything works, and he shows it to Taras.

"Nice," says Taras. "But what is this 'there are 47 percent more alarming headlines'?"

Dmytro goes cold. There is no number "47" in the data, the model invented it. In an ordinary summary such sentences are thrown out by the check from [step 9](../09_telegram_bot/index.md): it compares every number with the data. But it checks the **finished** text. And here the sentence is already on Mum's screen.

??? question "Think: you could check every word before showing it. Why will that not help?"
    Because a single word means nothing. "47" can be both true and invented: you see that from the sentence and from the data. You could hold a sentence until the full stop and show it already checked; then the text would appear sentence by sentence, not word by word. Dmytro chooses something else: to honestly call what is shown a draft.

## Draft and Final Copy { #draft }

```python
yield ServerSentEvent(data={}, event="start")
async with aclosing(llm.stream(prompt, system=DAY_TEXT_SYSTEM)) as pieces:
    async for piece in pieces:
        parts.append(piece)
        yield ServerSentEvent(data=SummaryDelta(text=piece), event="delta")
text, dropped = assist.keep_known_numbers("".join(parts), assist._numbers(data))
...
yield ServerSentEvent(data=DayText(text=text, dropped=dropped), event="done")
```

The events tell a story: `start` means clear the screen, `delta` is the next chunk of the **draft**, `done` is the checked text, replace the draft with it.

```text
$ python examples/streams_client.py summary <токен>
  0.06 с  200 text/event-stream; charset=utf-8
  0.06 с  start: {}
  0.21 с  delta: {"text": "За "}
  0.36 с  delta: {"text": "сьогодні "}
  0.51 с  delta: {"text": "зібрано "}
  …
  7.89 с  delta: {"text": "завтра."}
  7.89 с  done: {"text": "За сьогодні зібрано 168 новин, …", "dropped": 1}
```

`dropped: 1` is that very sentence about 47 percent. It stayed on the screen for a few seconds and disappeared. This is the price of a stream, and Dmytro pays it knowingly: in the app the draft is grey and the final copy is black.

Only the final copy goes into the cache. The next person who opens the summary gets it as one `done` event in 0.05 s, without the model.

## An Error after `200` { #late-error }

The first version checked whether the model is enabled at the start of the generator:

```python
async def late_error() -> AsyncIterable[ServerSentEvent]:
    if not model_is_on():
        raise HTTPException(503, "модель вимкнено")
```

```text
$ curl -i localhost:8010/late-error
HTTP/1.1 200 OK
content-type: text/event-stream; charset=utf-8
```

Code `200`, an empty body. The `503` reached nobody: by the time the generator started working, the response had already left. The same check in a dependency:

```text
$ curl -i localhost:8010/early-error
HTTP/1.1 503 Service Unavailable
{"detail":"модель вимкнено"}
```

So before the stream there is a dependency `plan_summary`. It gathers everything that may fail: is there a model, has the breaker tripped, is there any news. And only then does it give the generator a ready plan.

```python
@app.post("/api/analytics/summary/stream", response_class=EventSourceResponse, dependencies=[ReaderDep], ...)
async def stream_summary(plan: Annotated[SummaryPlan, Depends(plan_summary)], redis: RedisDep
                         ) -> AsyncIterable[ServerSentEvent]:
```

And if the model broke at the tenth word? The code is already `200`, so all that is left is to say it with an event:

```python
except LLMError as error:
    yield ServerSentEvent(data=StreamError(detail=str(error)), event="error")
```

Now the rule from the [overview](index.md#rule) is complete: **known errors before the stream, unexpected ones as an event, and a stream without the last event is considered broken off**.

## Olena Closed the App { #client-left }

??? question "Think: Olena closed the screen at the second second. Who pays for the rest of the text?"
    Dmytro, if the model goes on writing. So the broken connection must reach the model itself.

When the client leaves, the generator is closed, and `aclosing(...)` closes the nested stream from the model too. A line in `finally` leaves a trace (the log says the summary stream was interrupted):

```text
20:55:34 INFO news_hub: fd653dde POST /api/analytics/summary/stream → 200 38.6 ms
20:55:36 INFO news_hub: підсумок потоком: обірвано, шматків 16, 2.5 с
```

Compare the two lines. The middleware from [step 4](../04_middleware_redis/middleware.md) says "200, 38.6 ms": it measures the time until the **start** of the response. How long the stream itself lasted and how it ended, only the second line knows. Without it a broken summary would look like a perfect request in the log.

## Deeper: Another Model in the Middle of a Sentence { #fallback }

In [step 7](../07_llm_api/gemini_pool.md) a failure of one Gemini model meant "try the next one". In a stream this works only **until the first word**. After it Olena is already reading the beginning, and a new model would write a completely different text from the middle of someone else's sentence. So from there on: an honest error and an "Again" button.

Next: [Checkpoint](checkpoint.md).

**Official documentation:** [Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/): events over `POST`; [Claude: Streaming Messages](https://platform.claude.com/docs/en/build-with-claude/streaming): how a model delivers text in parts; [`contextlib.aclosing`](https://docs.python.org/3/library/contextlib.html#contextlib.aclosing): close a generator even after a break.
