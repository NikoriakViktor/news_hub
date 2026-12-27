---
title: "FastAPI: Export Large Data as a JSON Lines Stream"
description: "How to return 100,000 database records from FastAPI without filling memory: a JSON Lines stream, reading in pages by id, an end line and the session."
---

# FastAPI: Export Large Data as a JSON Lines Stream

**In short.** Send a large export as a JSON Lines stream: read 500 rows at a time from the database and send each one with `yield`. In a test with 100,000 news items the stream added 6 MB of memory instead of 550, but took three times longer. Send an end mark as the last line so that the client can tell a full response from a broken one.

> **Why this page.** You will turn an "all at once" response into a JSON Lines stream, see the real price of both variants and teach the client to tell "that is all" from "it broke off".

## The Story { #story }

Taras wants the feed to work on the underground without the internet. The app needs all the news on the phone.

"Give me one request that returns everything," he asks.

Dmytro writes the first thing that comes to mind:

```python
@app.get("/naive")
async def naive(session: SessionDep) -> list[NewsOut]:
    return await NewsRepository(session).find(limit=1_000_000)
```

On 168 news items everything is great. But news is collected every day, so Dmytro checks what will happen at a hundred thousand.

??? question "Think: the server returns a list of a hundred thousand news items. How many times does this feed lie in its memory at once?"
    At least three times, in different forms: rows from the database (`NewsRow`), validated models (`NewsOut`) and the finished JSON text. And all of it is held until the last row is ready.

## Measurement { #measure }

`python examples/export_memory.py` creates a temporary database of 100,000 news items and starts the server separately for each way:

The two output lines are labelled "list" and "stream"; `перший байт` means "first byte", `усе` means "everything":

```text
список  перший байт   3.74 с · усе   3.77 с ·  59.2 МБ · пік пам'яті 295 → 845 МБ
потік   перший байт   0.02 с · усе  12.96 с ·  59.2 МБ · пік пам'яті 294 → 300 МБ
```

Look at both lines carefully:

- **Memory.** The list added 550 MB, the stream 6 MB. Two such requests at once on a server with a gigabyte of memory, and the system will stop the process.
- **First byte.** 3.74 s against 0.02 s.
- **Total time.** The stream is **slower**, more than three times. Each news item is validated separately, becomes JSON and goes into the network as its own chunk, and that costs more than doing everything in one go.

So a stream is not a "faster response". It is a trade: flat memory and an early start for a longer total time. For 50 news items per page an ordinary list is better.

## The Solution { #solution }

```python
@app.get("/api/news/export", tags=["news"], summary="Експорт стрічки потоком",
         dependencies=[ReaderDep], responses=READER_ONLY)
async def export_news(session_factory: SessionFactoryDep,
                      after_id: Annotated[int, Query(ge=0)] = 0
                      ) -> AsyncIterable[NewsOut | ExportEnd]:
    count = skipped = 0
    while True:
        async with session_factory() as session:          # a connection — for one page
            rows = await NewsRepository(session).page_after(after_id, EXPORT_PAGE)
        for row in rows:
            after_id = row.id
            try:
                news = NewsOut.model_validate(row)
            except ValidationError:
                skipped += 1
                continue
            count += 1
            yield news
        if len(rows) < EXPORT_PAGE:
            break
    yield ExportEnd(count=count, skipped=skipped, last_id=after_id)
```

Three things are new here:

1. **`yield` instead of `return`.** Each news item goes to the client at once.
2. **The type `AsyncIterable[...]`.** From it FastAPI understands that this is a stream: it chooses `application/jsonl`, validates every element and describes it in `/docs`.
3. **Reading in portions of 500.** `page_after` asks for "the next ones after this `id`", not `OFFSET`: the database does not have to count off the rows already sent every time.

The route stands in the file **before** `/api/news/{news_id}`. Otherwise the word `export` would be read as a news item number, and Taras would get `422`.

## One Broken News Item { #broken-row }

Dmytro checks the worst case: what if the third news item fails model validation? A small experiment in `examples/streams_traps.py`:

```text
$ curl -i localhost:8010/broken
HTTP/1.1 200 OK
content-type: application/jsonl
transfer-encoding: chunked

{"id":1,"title":"Бюджет"}
{"id":2,"title":"Курс"}
```

??? question "Think: code 200, two correct lines. How will Taras's app learn that there should have been four news items?"
    From the body, it cannot: it looks like a short feed. `curl` notices the broken connection and ends with code 18, but not every client pays attention to that. So the stream itself must report the end.

Hence two decisions in the code:

- we **skip a broken row** and count it in `skipped`, so that it does not take the rest with it;
- **`ExportEnd` goes last**. If it is missing, the response broke off.

```text
{"end":true,"count":168,"skipped":0,"last_id":168}
```

The same number `last_id` helps later too. Taras saves it, and tomorrow asks only for the new ones: `GET /api/news/export?after_id=168`.

## Deeper: a Database Session and a Stream { #session }

Why does the endpoint take a session factory and not the usual `SessionDep`? Dmytro first took the usual one and measured how many connections are busy while the stream runs.

| Dependency with a session | What happened |
|---|---|
| `scope="request"` (the ordinary one) | the session lives until the end of the stream. The client reads slowly, the connection is busy all that time, and there are thirty in the pool |
| `scope="function"` | the session is closed **before** the first line. But the generator goes on using it, SQLAlchemy silently takes a new connection, and nobody is left to return it |

The second case is sneaky: everything works, and after the response the connection stayed busy. The next request showed two already:

```text
/session/function  → {"row":2,"busy":1}
/session/request   → {"row":2,"busy":2}
```

So the rule is simple: **a stream opens a session itself, for one database query, and closes it at once**.

## The Django Version { #django }

Django has `StreamingHttpResponse` with a generator for this. You write the check of each row, the `Content-Type` and the description for the client yourself. Here the type `AsyncIterable[NewsOut | ExportEnd]` gives them.

Next: [FastAPI Server-Sent Events Example: Task Progress](job_events.md).

**Official documentation:** [Stream JSON Lines](https://fastapi.tiangolo.com/tutorial/stream-json-lines/): the response type and validation of elements; [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/): `scope` and when the code after `yield` runs.
