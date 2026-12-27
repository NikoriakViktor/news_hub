---
title: "FastAPI Streaming Exercises: Export, SSE and curl"
description: "FastAPI streaming practice: checking JSON Lines and SSE with curl without a model key, common errors, an export filter and an event for each sentence."
---

# FastAPI Streaming Exercises: Export, SSE and curl

**In short.** To practise streams in FastAPI, run the application with a fake model, read the export and the events with `curl`, break the stream and find the trace of it in the log. Then add a language filter to the export and a new event for a finished sentence.

> **Why this page.** You will run all three streams on your own machine, with no key and no payment, and see what arrives when. Then: typical mistakes, practice and self-check.

## Check That the Step Works { #check }

From the folder `steps/13_streams`:

```text
$ pytest -q
635 passed, 8 deselected
$ mypy --strict news_hub
Success: no issues found in 44 source files
```

Now a live server. It holds the real application, and the model is `FakeLLM`, which "writes" word by word:

```bash
DATABASE_URL=sqlite+aiosqlite:///demo.db alembic upgrade head
DATABASE_URL=sqlite+aiosqlite:///demo.db REDIS_URL=fakeredis:// python examples/streams_server.py
```

The first line of output is the admin token. In a second terminal, collect the news and read the streams:

```bash
TOKEN=...   # the token value from the first line
curl -X POST localhost:8000/api/scrape -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"source": "snapshot"}'
python examples/streams_client.py export $TOKEN
python examples/streams_client.py summary $TOKEN
python examples/streams_client.py job $TOKEN
```

```text
  0.11 с  200 application/jsonl
  0.13 с  {"end":true,"count":168,"skipped":0,"last_id":168}
  0.13 с  усе
```

- [ ] `export` ends with the line `"end": true`.
- [ ] `summary` prints words one by one, and a second run gives `done` at once.
- [ ] Interrupt `summary` with Ctrl+C. The server log shows `підсумок потоком: обірвано` ("streamed summary: interrupted").
- [ ] `curl` without a token on `/api/news/export` gives `401`, not an empty stream.

## Typical Mistakes { #mistakes }

| What you see | Cause | What to do |
|---|---|---|
| `curl` is silent and then prints everything at once | `curl` buffers the output itself | `curl -N` |
| code `200` and an empty body | an error happened inside the generator | move the check into a dependency |
| the client took half of the feed for the whole one | there is no last line | send `end` or `done` and check for them |
| fewer and fewer database connections | a session lives as long as the stream, or is closed too early | a separate session for each database query |
| `async def` gives everything at the end | a blocking call inside, for example `time.sleep` | `await asyncio.sleep`, an async client |

## Practice { #practice }

**1.** Taras asks for an export of one language only. Add a `lang` parameter to `GET /api/news/export`. Check: `last_id` stays correct, and a page of 500 rows does not "finish" the stream too early.

??? success "Hint"

    The filter must be in SQL (`page_after`), not in the loop. If you throw rows away in Python, the loop will still work, because the end condition looks at the number of rows **from the database**. But the server will read more than needed.

**2.** Add a `sentence` event: as soon as a sentence ends in the draft, check its numbers and send it as verified. Do you then need the `done` event?

??? success "Answer"

    You do. Without it the client cannot tell the end of the text from a break.

## Self-Check { #self-check }

1. A streamed export took 12.96 s, and a list 3.77 s. Why have the stream then?
2. Why is the `404` for an unknown task checked by a dependency and not by the generator?
3. Why does `progress` hold the full state and not "+1 news item"?
4. Why can you not switch to another model after the first word?
5. The log says `200, 38.6 ms`. Does that mean Olena has read the summary?

??? success "Answers"

    1. For memory (plus 6 MB instead of 550) and the first news item in 0.02 s. For a short response an ordinary list is better.
    2. A dependency runs before the response, so the code can still be chosen. In the generator `200` has already gone.
    3. A missed event breaks nothing: the next one brings everything. With "+1" the client would count wrongly after a break.
    4. The beginning is already on the screen. Another model writes different text, and you cannot glue them together.
    5. No. This is the time until the response starts. A separate line from `finally` says how the stream ended.

## What Next { #next }

The summary appears at once, the feed travels on the underground. The streams work in your code; on the server of step 11 the same nginx lets them through. CI of step 12 still builds the image from `steps/12_ci_cd`. To check step 13 fully, change the `PROJECT` path in your copy of the workflow.

- [Step 14. Telemetry](../14_telemetry/index.md): the feed "sometimes" takes two seconds to load. Where are they?
- [News Hub Deep Dive](../../deep_dive/README.md): how the whole system works (the step 12 version is taken apart).
- [Practice](../../labs/README.md): labs for the steps.
- [The FastAPI book: theory](../../01_http_and_rest/README.md): answers to "why exactly this way?".

The previous step: [Step 12. CI/CD on GitHub Actions](../12_ci_cd/index.md).

**Official documentation:** [Testing](https://fastapi.tiangolo.com/tutorial/testing/): tests of an application; [Stream JSON Lines](https://fastapi.tiangolo.com/tutorial/stream-json-lines/) and [Server-Sent Events](https://fastapi.tiangolo.com/tutorial/server-sent-events/): both formats of this step.
