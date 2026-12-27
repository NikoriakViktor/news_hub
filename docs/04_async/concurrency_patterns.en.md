---
title: "asyncio gather vs TaskGroup, Semaphore and Timeouts"
description: "Run many requests at once in Python: asyncio gather vs TaskGroup, limiting concurrency with a Semaphore, timeouts, one failed request and cancellation."
---

# asyncio gather vs TaskGroup, Semaphore and Timeouts

**In short.** `asyncio.gather` starts several coroutines together and returns the results in order. `TaskGroup` does the same, but on the first error it cancels the rest. `Semaphore(10)` does not let more than ten requests run at once, and `asyncio.timeout(5)` limits the waiting time.

> **What you will take away from this chapter.** You will learn to make many requests **at the same time** and still answer four awkward questions: what to do when one source fails; how not to open a thousand connections at once; how long to wait for a source that hangs; what happens to tasks that nobody needs anymore. First, in pure `asyncio` without any network: we will build concurrency "by hand" and see where it breaks. Then the standard library tools for each question (`gather`, `TaskGroup`, `Semaphore`, `asyncio.timeout`, cancellation, `as_completed`), measured on real HTTP requests to a local server, and how the News Hub scraper uses them. Code: [`patterns_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/patterns_plain_demo.py) (pure asyncio), [`patterns_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/patterns_demo.py) (httpx and a local "source"). Versions: Python 3.12, httpx 0.29, uvicorn 0.58; run on 2026-12-16.

## Story: seven pages and one that failed { #story }

Do you remember Taras's complaint from the [first chapter of this part](concurrency_basics.md#story)? A feed refresh took a whole second, because the server asked the sources one by one. Dmytro already knows the cure: wait **at the same time**. The News Hub scraper takes seven pages of rbc.ua, and now they are fetched together: the whole scrape lasts as long as the slowest page.

For a week everything works. Then Taras writes: "This morning the feed is empty. Completely. But there is news on the site."

Dmytro looks at the log: one of the seven pages returned `503`, because the source had a failure for a few minutes. Just one.

??? question "Think: one page out of seven failed. Why did the news from all seven disappear, and not only from one?"
    Because Dmytro did the "wait at the same time" in the simplest way: he started all the requests and waited for them together, as **one whole**. When one part of the whole raised an exception, the exception flew up and took the whole result with it, although the other six pages had arrived fine.

    Concurrency is not only "faster". It is also a decision about **what to do when one of the parts did not succeed**. And you need four such decisions.

A news aggregator, a BFF (a server that collects one response for a mobile app from three internal services), a check of a dozen sources: all of these are one task, "make N requests and collect the results". One after another, it takes the sum of all the request times; at the same time, it takes the time of the slowest one. But concurrency brings four questions:

- one page failed: what happens to the other results?
- there are a thousand sources: can you open a thousand connections at once?
- one source hangs: how long do you wait?
- the client left or a timeout fired: what happens to the tasks that are still running?

## Idea: an editor and couriers { #idea }

Imagine an editor who needs seven articles from seven reporters for the morning issue. They can call one after another and wait for each article, and they will sit there all night. Or they can send out seven couriers at once and wait for all of them together.

But couriers come with rules of their own, and each rule is a separate `asyncio` tool:

| What the editor decides | Tool |
|---|---|
| send them all and wait for all, put the articles in the order they were sent out | `asyncio.gather` |
| one courier came back with nothing: print what the others brought | `gather(..., return_exceptions=True)` |
| without one article the issue makes no sense: call everyone back as soon as one fails | `asyncio.TaskGroup` |
| the pass office has only three places: no more than three couriers at a time | `asyncio.Semaphore(3)` |
| the issue goes out at six in the morning, whatever happens with the couriers | `asyncio.timeout`, `asyncio.wait_for` |
| lay out the articles in the order they are brought in | `asyncio.as_completed` |
| call a courier back and let them tidy up | cancellation, `CancelledError` |

## First, plain Python { #plain-python }

Let's start without tools, from what we already know from the [chapter about asyncio](concurrency_basics.md#asyncio): `asyncio.create_task` starts a coroutine and does not wait for it. A "source" is a coroutine that waits 0.1 s (`asyncio.sleep`) and returns a headline or raises an exception. The `active` counter counts how many "requests" are inside the source at the same time. There is no network at all:

```python title="patterns_plain_demo.py (fragment)"
async def fetch(n: int, delay: float = 0.1, fail: bool = False) -> str:
    active["now"] += 1
    active["max"] = max(active["max"], active["now"])
    try:
        await asyncio.sleep(delay)
        if fail:
            raise SourceDown(f"сторінка {n}: 503")
        return f"Новина {n}"
    finally:
        active["now"] -= 1
```

First, two ways to fetch seven pages: `await` in a loop, and "home-made concurrency", where you first start all the tasks and then collect the results:

```python title="patterns_plain_demo.py (fragment)"
titles = [await fetch(n) for n in range(1, 8)]                      # await in a loop

tasks = [asyncio.create_task(fetch(n)) for n in range(1, 8)]        # first start them all
titles = [await task for task in tasks]                             # then collect the results
```

??? question "Think: both variants are `async`, both use `await`. How long will each take?"
    ```text
    --- 1. 7 сторінок по 0.1 с
       await у циклі:                       0.70 с
       create_task усім, потім await кожної: 0.10 с, ['Новина 1', 'Новина 2'] …
    ```

    In the output, `await у циклі` is "await in a loop", the second line is "create_task for all, then await each one", and `Новина` means "News item".

    `await` in a loop is **one by one**, even in an `async def`: the next page does not start until the previous one has arrived. `create_task` starts all seven at once, and while we wait for the first one, the others are already working.

Home-made concurrency works. Now let's try it on three unpleasant cases: page 3 fails, there are a thousand sources, one page hangs for 2 s:

```text
--- 2. сторінка 3 відповідає помилкою
   виняток: сторінка 3: 503; зібрано до нього: ['Новина 1', 'Новина 2']
   ще 4 задачі завершились успішно, але їхні результати ніхто не забрав
--- 3. 1000 джерел разом
   найбільше одночасно в джерелі: 1000
--- 4. одна сторінка «зависла» на 2 с
   усі 7 сторінок отримано через 2.00 с — чекали найповільнішу
```

In English: case 2, "page 3 answers with an error": the exception, what was collected before it, and "4 more tasks finished successfully, but nobody picked up their results". Case 3, "1000 sources at once": "the most at the same time in the source". Case 4, "one page hung for 2 s": "all 7 pages received after 2.00 s, we waited for the slowest".

??? question "Think: what hurts in each of the three cases?"
    - **One failure.** The `await` loop stopped at page 3, and we have only two news items. Meanwhile pages 4–7 finished successfully, but their results sit in tasks that nobody will ever read. We both lost data and wasted work. This is exactly what happened to Taras's feed.
    - **A thousand sources.** A thousand requests at one moment. Against a real site that is a thousand connections at once: the process's file descriptor limit, a ban from someone else's server, an overloaded database.
    - **A hung page.** Six pages are ready after 0.1 s, but the response waits another 1.9 s for the seventh. If it hangs for a minute, we will wait a minute.

    You can patch each case with your own code: `try/except` in a loop, a counter, a timer. But the standard library has ready, tested tools for each.

## The problem { #problem }

Home-made concurrency with `create_task` + `await` in a loop is fast, but it answers none of the four questions of the story: a failure in one task loses the results of the others and leaves "orphaned" tasks; the number of concurrent requests is not limited by anything; a slow source holds up the whole scrape; and what happens to tasks that are no longer needed is not visible at all.

`asyncio` answers each question with a separate tool:

| Task | Tool | Python |
|---|---|---|
| all results, in the order of the requests | `asyncio.gather(*aws)` | 3.7+ |
| all results, even if some failed | `gather(..., return_exceptions=True)` | 3.7+ |
| all or nothing: one failure cancels the rest | `async with asyncio.TaskGroup()` | 3.11+ |
| no more than N at a time | `asyncio.Semaphore(N)` or the client's connection limit | 3.7+ |
| no longer than T seconds | `async with asyncio.timeout(T)`, `asyncio.wait_for(aw, T)`, the HTTP client's timeout | `timeout`: 3.11+ |
| process in the order they finish | `asyncio.as_completed(aws)` | 3.7+ |
| start and do not wait now | `asyncio.create_task(coro)` + keep a reference | 3.7+ |

Next comes each tool on real HTTP requests. The pages are served by [`upstream_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/upstream_app.py), run by a real uvicorn: `/page/{n}?delay=` answers after `delay` seconds, `/fail/{n}` gives `503`, `/stats` shows how many requests there were at the same time. The client is `httpx.AsyncClient`, **one** for all the requests of the demo, so connections are reused.

## `gather`: everything together { #gather }

`gather` does the same as our home-made concurrency, in one call:

```python title="patterns_demo.py (fragment)"
async def fetch(client: httpx.AsyncClient, n: int, delay: float = DELAY) -> str:
    response = await client.get(f"/page/{n}", params={"delay": delay})
    response.raise_for_status()
    return response.json()["title"]

titles = [await fetch(client, n) for n in PAGES]                    # one by one
titles = await asyncio.gather(*(fetch(client, n) for n in PAGES))   # together
```

```text
--- 1. 7 сторінок по 0.3 с
   по черзі (await у циклі):   2.12 с
   asyncio.gather:             0.31 с  порядок: ['Новина 1', 'Новина 2', 'Новина 3'] …
```

In the output, `по черзі` is "one by one" and `порядок` is "order".

- `gather` wraps each coroutine in a task (`create_task`), starts them all and waits for them all. The results come **in the order of the arguments**, not in the order they finished.
- One `httpx.AsyncClient` for all requests: connections are reused, and the [connection limit](#semaphore) applies to all of them together.

The same technique assembles an API response from several internal services (BFF). This is only an outline: `fetch_*` and `HttpDep` here are made up for the example:

```python title="BFF outline"
@app.get("/mobile/dashboard/{user_id}")
async def mobile_dashboard(user_id: int, http: HttpDep) -> Dashboard:
    user, orders, balance = await asyncio.gather(
        fetch_user(http, user_id), fetch_orders(http, user_id), fetch_balance(http, user_id),
    )
    return Dashboard(user=user, orders=orders, balance=balance)
```

## One page failed { #failure }

Now the case of Taras's feed. Page 3 of seven answers `503` after 0.1 s, the others after 0.3 s.

??? question "Think: `gather` is the "home-made concurrency", only ready-made. What will it do with the failure of page 3: wait for the rest or not? And what happens to the six other requests?"
    ```text
    --- 2. одна сторінка з 7 відповідає 503
       gather: виняток через 0.10 с: 503; результатів решти сторінок немає
       клієнт отримав сторінок одразу після винятку: 0
       … і через 0.5 с: 6 — решта задач працювала далі, але результати загублено
       gather(return_exceptions=True): 0.30 с, успішних 6, винятків ['HTTPStatusError']
    ```

    In English: case 2, "one page of 7 answers 503". `gather`: the exception after 0.10 s, "there are no results of the other pages". "The client received pages right after the exception: 0", "and after 0.5 s: 6, the other tasks kept working, but the results are lost". With `return_exceptions=True`: 6 successful (`успішних`), one exception.

    It will not wait. The exception goes up at once, after 0.1 s, and the results of the six other pages are lost. And the six tasks themselves are **not cancelled**: they keep working and finish, but nobody needs their results.

- **`gather` without `return_exceptions`** passes the first exception on at once, and the results of the others are lost. Exactly what Taras saw.
- **The other tasks are not cancelled.** In an app these are "background" requests that hold connections and quotas after the response to the client has already gone.
- **`return_exceptions=True`** returns a list in which the failed place holds the exception object. The code then decides itself what to do with each one (`isinstance(r, BaseException)`). For an aggregator this is exactly what you need: "show what succeeded".

## `TaskGroup`: all or nothing { #taskgroup }

Sometimes it is the other way round: the parts are pieces of **one whole**. A profile page without the user's balance makes no sense; if the balance is unavailable, it is better to stop the other requests at once than to wait for nothing. For this there is `asyncio.TaskGroup` (Python 3.11+):

```python title="patterns_demo.py (fragment)"
try:
    async with asyncio.TaskGroup() as group:
        tasks = [group.create_task(fetch_or_fail(client, n)) for n in PAGES]
except* httpx.HTTPStatusError as errors:
    print([e.response.status_code for e in errors.exceptions])
```

Two new constructs here:

- **`async with asyncio.TaskGroup() as group`** is a block that will not let you go further until all the tasks created in it (`group.create_task`) have finished.
- **`except*`** catches exceptions from a **group** (`ExceptionGroup`). There are many tasks, and several may fail at once, so TaskGroup returns them all together, not only the first one.

??? question "Think: the same failure of page 3. What will TaskGroup do with the six other tasks? And will the source server notice?"
    ```text
    --- 3. те саме через asyncio.TaskGroup
       ExceptionGroup через 0.11 с: [503]
       скасовано задач: 6 з 7; клієнт отримав сторінок: 0
       а джерело все одно відпрацювало запитів: 6 — сервер не помітив, що клієнт пішов
    ```

    In English: case 3, "the same with asyncio.TaskGroup": `ExceptionGroup` after 0.11 s; "tasks cancelled: 6 of 7; the client received pages: 0"; "but the source still processed requests: 6, the server did not notice that the client had left".

    The six other tasks are cancelled, so there are no "orphans". But the source still processed all six requests: our client closed the connection, and the handler on the source server never found out.

- A failure in one task **cancels the others** and waits until they have really finished. No "orphaned" tasks leave the `async with` block.
- Exceptions come as a **group** (`ExceptionGroup`): if several failed, you see them all. You catch them with `except*`.
- **Cancellation happens only on our side.** It saves our resources (connections, memory, the client's quota), not someone else's.

Step by step, how `gather` and `TaskGroup` behave with the same failure:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T0 ["t = 0 s: 7 tasks started"]
        direction LR
        s0["pages 1–7<br>wait for the source"]
    end
    subgraph T1 ["t = 0.1 s: page 3 → 503"]
        direction LR
        g1["gather: exception<br>goes up at once"] ~~~ k1["TaskGroup: cancel()<br>for the other six"]
    end
    subgraph T2 ["t = 0.3 s"]
        direction LR
        g2["gather: 6 tasks<br>finished without us"] ~~~ k2["TaskGroup: 6 cancelled,<br>ExceptionGroup"]
    end
    subgraph T3 ["return_exceptions=True"]
        direction LR
        r3["6 titles + 1 exception<br>in the list, 0.3 s"]
    end
    T0 --> T1 --> T2
    T0 --> T3

    class s0 step
    class g1,g2 warning
    class k1 decision
    class k2 error
    class r3 success
```

How to choose between the three options:

| | `gather` | `gather(return_exceptions=True)` | `TaskGroup` |
|---|---|---|---|
| one task fails | the exception goes up, the others keep working | the exception becomes an element of the list | the others are cancelled |
| results of the successful ones | lost | available | lost |
| "orphaned" tasks | yes | no | no |
| when to use | rarely: only if a failure of any one is a failure of everything, and leaked tasks do not matter | collecting from independent sources: "what succeeded" | parts of one whole: without one the response makes no sense |

## `Semaphore`: no more than N at a time { #semaphore }

The second question of the story is a thousand sources. `gather` over a thousand URLs is a thousand connections at once: file descriptor limits, a ban from someone else's site, an overloaded database. You need a "turnstile" that lets no more than N tasks through at a time and keeps the rest in a queue. This is a **semaphore**, a counter of free places:

```python title="patterns_demo.py (fragment)"
sem = asyncio.Semaphore(3)

async def limited(n: int) -> str:
    async with sem:                             # the 4th task waits until one of the three leaves
        return await fetch(client, n)

await asyncio.gather(*(limited(n) for n in range(1, 13)))
```

`async with sem` takes one place (the counter goes 3 → 2 → 1 → 0); if there are no places, the task waits on this line. Leaving the block gives the place back, and the next one comes in.

??? question "Think: 12 pages of 0.3 s each, a semaphore of 3. How long will the whole collection take, and how many requests will the source see at the same time?"
    ```text
    --- 4. обмежити одночасність: 12 сторінок, не більше 3 разом
       без обмеження                    0.31 с, найбільше одночасно на джерелі: 12
       asyncio.Semaphore(3)             1.21 с, найбільше одночасно на джерелі: 3
       httpx.Limits(max_connections=3)  1.21 с, найбільше одночасно на джерелі: 3
    ```

    In English: case 4, "limit concurrency: 12 pages, no more than 3 together". `без обмеження` is "without a limit"; `найбільше одночасно на джерелі` is "the most at the same time on the source".

    1.2 s is four waves of three pages: `ceil(12 / 3) × 0.3`. The source never saw more than three requests at once. This is the price of protecting the source: slower for us, safer for it.

Step by step: 12 tasks, a semaphore of 3, each page takes 0.3 s:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph W1 ["t = 0 s: counter 3 → 0"]
        direction LR
        a1["tasks 1–3<br>inside"] ~~~ b1["tasks 4–12<br>wait at async with"]
    end
    subgraph W2 ["t = 0.3 s: three left, three came in"]
        direction LR
        a2["1–3 done"] ~~~ c2["4–6 inside"] ~~~ b2["7–12 waiting"]
    end
    subgraph W3 ["t = 0.6 s and 0.9 s"]
        direction LR
        c3["7–9, then 10–12"]
    end
    subgraph W4 ["t = 1.2 s: 4 waves × 0.3 s"]
        direction LR
        d4["all 12 done,<br>never more than 3 on the source"]
    end
    W1 --> W2 --> W3 --> W4

    class a1,c2,c3 step
    class b1,b2 warning
    class a2,d4 success
```

The third line of the output is the **client's connection limit**: `httpx.Limits(max_connections=3)`, in `aiohttp` it is `TCPConnector(limit=...)`. For one client it gives the same result. By default both limit you to a hundred connections (`httpx`: `max_connections=100`; `aiohttp`: `limit=100`). You need a semaphore when you limit not connections but **work**: LLM calls, database writes, several different clients together.

## Timeouts { #timeouts }

The third question is a hung source. Three pages answer after 0.2, 0.4 and 3 s, and we are ready to wait 1 s. You can limit the time in three places:

```python title="patterns_demo.py (fragment)"
async with asyncio.timeout(1):                                          # one limit for everything
    await asyncio.gather(*(fetch(client, i, d) for i, d in enumerate(delays)))

async def page_or_none(i: int, d: float) -> str | None:                 # a limit for each
    try:
        return await asyncio.wait_for(fetch(client, i, d), timeout=1)
    except TimeoutError:
        return None

await client.get("/page/9", params={"delay": 3}, timeout=1)             # the client's own timeout
```

- **`async with asyncio.timeout(1)`** (Python 3.11+) is a budget for the whole block: everything that did not finish within a second is cancelled.
- **`asyncio.wait_for(aw, timeout=1)`** is a budget for one coroutine.
- **`timeout=1` on the HTTP client** is a limit at the level of the request itself.

??? question "Think: a timeout on the whole `gather` or on each page separately: in which case will we get the two fast pages?"
    ```text
    --- 5. тайм-аути: сторінки по 0.2, 0.4 і 3 с
       asyncio.timeout(1) на весь gather: TimeoutError через 1.00 с, дві готові сторінки втрачено
       wait_for(1) на кожну сторінку:     1.00 с, ['Новина 0', 'Новина 1', None]
       тайм-аут httpx (timeout=1):         ReadTimeout через 1.00 с
    ```

    In English: case 5, "timeouts: pages of 0.2, 0.4 and 3 s". The first line says that with `asyncio.timeout(1)` on the whole `gather` the two ready pages are lost; the second is `wait_for(1)` on each page; the third is the httpx timeout.

    Only with a timeout on each page. A common timeout cancels everything unfinished at once, and `gather` does not return the results of the two ready pages, although they arrived long ago.

- **A timeout on the whole `gather`** cancels everything that has not finished, and the results of the two ready pages are lost together with the slow one.
- **A timeout on each task** + `None` (or `return_exceptions`): the slow page does not take the others with it. The total time is no more than the longest timeout.
- **The HTTP client's timeout** is the first line of defense, always. `httpx` waits 5 s by default, `aiohttp` waits 300 s for the whole request. `asyncio.timeout` on top is a budget for the whole operation: "answer the API client in 2 s at the latest, whatever happens with the sources".
- `asyncio.timeout` and `TaskGroup` exist since Python 3.11. On 3.10 you have `asyncio.wait_for` and the client timeout, and there you must catch `asyncio.TimeoutError`: before 3.11 it is still a separate class, and since 3.11 it is simply another name for the built-in `TimeoutError`.

## Cancellation { #cancellation }

The fourth question is what happens to tasks that nobody needs anymore. Timeouts, `TaskGroup` and `task.cancel()` work the same way: an `asyncio.CancelledError` exception "flies into" the task at its current `await`. The task can tidy up (`finally`, `async with`), but it must let the exception go further:

```python title="patterns_demo.py (fragment)"
async def worker() -> None:
    try:
        await fetch(client, 1, 3)
    except asyncio.CancelledError:
        log.append("CancelledError на await")
        raise                                       # re-raise it: this is required
    finally:
        log.append("finally: прибирання виконано")


async def swallows() -> str:
    try:
        await fetch(client, 2, 3)
        return "сторінка"
    except asyncio.CancelledError:
        return "нічого"                             # a mistake: the cancellation is "eaten"
```

??? question "Think: `swallows` is wrapped in `asyncio.timeout(0.5)`. The task catches `CancelledError` and returns the string `'нічого'` ("nothing"). Will the one who was waiting get a `TimeoutError`?"
    ```text
    --- 6. скасування
       CancelledError на await → finally: прибирання виконано → той, хто чекав, теж отримав CancelledError | task.cancelled() = True
       CancelledError проковтнуто: тайм-аут не спрацював, результат 'нічого' через 0.50 с
    ```

    In English: case 6, "cancellation". The first line: `CancelledError` at await → the `finally` cleanup ran → the one who was waiting also got `CancelledError`. The second: "`CancelledError` was swallowed: the timeout did not work, result 'нічого' after 0.50 s".

    No. `asyncio.timeout` turns a **cancellation** into a `TimeoutError`, but the cancellation never reached it: the task "ate" it and returned `'нічого'` as an ordinary result. The code that follows thinks everything is fine.

- `finally` and `async with` run on cancellation: connections, sessions and files get closed. So always handle resources with `async with`, not with "I will close it after the `await`".
- **Do not swallow `CancelledError`.** `CancelledError` is a subclass of `BaseException`, so `except Exception` does not catch it, while `except BaseException:` and `except asyncio.CancelledError:` without `raise` do.

## `as_completed`: in the order they finish { #as-completed }

`gather` gives the results in the order of the arguments. But sometimes you need to process a result as soon as it arrives: show progress, stream a response, take the first N answers. For this there is `asyncio.as_completed`: an iterator that yields the tasks in the order they finish.

??? question "Think: three pages of 0.6, 0.2 and 0.4 s are passed to `as_completed` in exactly this order. In what order will they arrive?"
    ```text
    --- 7. asyncio.as_completed: у порядку готовності
       0.20 с: Новина 2
       0.40 с: Новина 3
       0.60 с: Новина 1
    ```

    Page 1 is the slowest (0.6 s), and `as_completed` gave it last, although it is first in the list.

## Background tasks: `create_task` { #create-task }

In [plain Python](#plain-python) we started tasks with `asyncio.create_task(coro)` and waited for them right away. But you can also choose not to wait for `create_task` now: "fire and forget". There is a trap here: the event loop keeps only a **weak** reference to a task, so a task with no saved reference can be removed by the garbage collector in the middle of its work, and its exception is lost. Keep the references (in a list of tasks, in `app.state`), and on shutdown cancel the tasks and wait for them.

This is exactly what News Hub does in `lifespan`: background tasks (the Redis listener, the scheduler) live in a list, and on shutdown they are cancelled and awaited with the familiar `gather(..., return_exceptions=True)`, so that the `CancelledError` of one does not interrupt the shutdown of the others:

```python title="steps/12_ci_cd/news_hub/api.py (fragment)"
    background = [asyncio.create_task(live.listen(app.state.redis, app.state.live))]
    ...
    yield
    for task in background:                                 # the scheduler and the Redis listener stop with the app
        task.cancel()
    await asyncio.gather(*background, return_exceptions=True)
```

These tasks share resources (Redis, the bot, the LLM client) with endpoints and middleware, so the same `lifespan` creates the resources and puts them into `app.state`, not a lifespan dependency like the storage in [step 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md#depends): a dependency is available to endpoints, but a background task that starts together with the process does not get it.

In a FastAPI app "start and do not wait" has three forms, and all of them are in other parts of the book:

- `create_task` in `lifespan` for work that lasts the whole life of the process, as above, and also the registration of the Telegram bot with retries ([step 11](../tutorials/11_compose_deploy/external_services.md));
- `BackgroundTasks`: work after the response to the client, in the same process ([step 4](../tutorials/04_middleware_redis/background_jobs.md#limits));
- a separate worker with a queue: for tasks that must survive a restart ([Part VI](../06_middleware_cache_jobs/README.md)).

## In News Hub { #news-hub }

The scraper of rbc.ua pages is [`steps/12_ci_cd/news_hub/scraper.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/scraper.py):

```python title="scraper.py (fragment)"
async def fetch_one(session: aiohttp.ClientSession, url: str, t0: float) -> tuple[PageResult, list[RawNews]]:
    ...
    try:
        async with session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            resp.raise_for_status()
            html = await resp.text(errors="replace")   # one broken byte ≠ a lost page
        items = parse_rbc_news(html)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        error = f"{type(e).__name__}: {e}"
    ...


async def scrape_all_async(pages: list[str] | None = None) -> ScrapeOutcome:
    """All pages at once: total time ≈ the time of the slowest one."""
    t0 = time.perf_counter()
    async with aiohttp.ClientSession() as session:
        results = await asyncio.gather(*(fetch_one(session, url, t0) for url in pages or PAGES))
    return _outcome(list(results), t0)
```

- **`gather` without `return_exceptions`, but `fetch_one` itself turns the expected failures into a result**: `PageResult(error=...)`. This is the same "what succeeded" approach as `return_exceptions=True`, but with a type: the report shows which page failed and why ([step 1: live scraping](../tutorials/01_fastapi_basics/scrape_endpoint.md#live)). This is how the `503` of one page from Taras's story becomes a line in the report and not an empty feed.
- **The limit of the approach:** an exception that `fetch_one` does not catch brings down the whole `gather`. That is what happened with a `UnicodeDecodeError` on a page with a broken byte: the news of the other pages was lost until a test against a fake server found it ([step 5](../tutorials/05_api_testing/fake_server.md#finding)). Hence `errors="replace"` in `resp.text`.
- **The timeout is per page** (`ClientTimeout(total=15)`), not for the whole scrape: a slow page does not take the others with it.
- **`gather`, not `TaskGroup`.** CI checks step 12 on Python 3.11 and 3.13, so `TaskGroup` is available. But the pages are independent, and "all or nothing" would do harm here: one failed page would cancel six healthy ones. Hence also `asyncio.TimeoutError` next to `aiohttp.ClientError`: on 3.11+ it is the same class as `TimeoutError`.
- **`Semaphore` is for article pages.** The seven feed pages are a fixed list, and the `aiohttp` limit (100 connections) does not touch them. But the short descriptions of news items ("leads") from [step 9](../tutorials/09_telegram_bot/index.md) are loaded from the pages of the articles themselves, and there can be many of them. So [`lead.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/lead.py) limits both the number and the concurrency:

    ```python title="steps/12_ci_cd/news_hub/lead.py (fragment)"
    LEAD_FETCH = 10                    # rbc.ua article pages per scrape, at most
    FETCH_CONCURRENCY = 4              # concurrent requests to the site, at most
    ...
        chosen = list(dict.fromkeys(urls))[:limit]
        gate = asyncio.Semaphore(FETCH_CONCURRENCY)

        async def one(url: str) -> tuple[str, str]:
            async with gate:
                try:
                    return url, meta_description(await fetch_text(url)) or ""
                except (FetchError, UnsafeURL, ValueError) as error:
                    logger.info("лід %s не завантажено: %s", url, error)
                    return url, ""
        return dict(await asyncio.gather(*(one(url) for url in chosen)))
    ```

    All three techniques of this chapter together: `Semaphore(4)` means someone else's site sees no more than four requests; each task catches its own errors and returns `""`, "what succeeded"; `gather` does everything at once.

- **Deliberately one by one**: the Telegram mailing in `notify.py` sends messages one after another with a pause of `SEND_PAUSE = 0.05` s (≈ 20 per second, below the Telegram limit). Concurrency would do harm here: `429` from Telegram.

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| `await` in a `for` loop | one by one, the sum of the times | `gather` / `TaskGroup` |
| `gather` without `return_exceptions` for independent sources | one error and there is no result at all; the other tasks run "orphaned" | `return_exceptions=True` or catching inside the task |
| `gather` over a thousand URLs | a thousand connections at once; a ban, exhausted descriptors | `Semaphore(N)` or the client's connection limit |
| a new `ClientSession` / `AsyncClient` for each page | a new connection every time, the connection limit does not work | one client for the whole scrape |
| a timeout only on the whole `gather` | a slow source takes away the results of the fast ones | a timeout on each task + a budget for everything |
| no timeout at all | a hung site holds the API request for minutes (`aiohttp` up to 300 s) | always a client timeout |
| `except asyncio.CancelledError:` without `raise` | timeouts and cancellations silently do not work | tidy up and `raise` |
| `asyncio.create_task(...)` with no saved reference | the garbage collector may remove the task; exceptions are lost | keep it, cancel and await it on shutdown |
| `TaskGroup` on Python 3.10 | `AttributeError: module 'asyncio' has no attribute 'TaskGroup'` | `gather`, `wait_for`, or require Python ≥ 3.11 |

## Debugging { #debugging }

- **Is it really concurrent?** For each task, record the start and end time relative to a common `t0`, like `PageResult.start`/`end` in News Hub: with concurrency they all start near zero.
- **Who is still running?** `asyncio.all_tasks()` gives all unfinished tasks of the loop; `task.get_name()` and `create_task(..., name="page-3")` make them recognizable.
- **How many at once on the source?** A counter on the source side (like `/stats` in `upstream_app.py` or `active` in plain Python) or a log of request times: this is how you check that the semaphore really limits.
- **"Task exception was never retrieved"** in the log: a task was started, it failed, and nobody picked up the result. Look for a `create_task` without `await`, or a `gather` that failed earlier than this task.

## Security { #security }

- **Request amplification.** An endpoint that makes N outgoing requests for one incoming request is a multiplier for an attacker. Limit N (`Semaphore`, a limit on the list length in the request schema, like `LEAD_FETCH`) and how often the endpoint itself can be called.
- **Check other people's URL addresses.** Collecting in parallel from a list of addresses given by a user is SSRF in N copies. In News Hub outside addresses go only through `safe_fetch` ([step 8: SSRF](../tutorials/08_security/ssrf.md)), and so do the leads from `lead.py`.
- **A timeout is part of the protection**, not only a convenience: without it a slow source holds a connection and the process's memory for as long as it likes.

## Check yourself { #questions }

1. Why does `[await fetch(n) for n in pages]` in an `async def` run one by one?
2. What happens to the other tasks when one task in `gather` (without `return_exceptions`) raises an exception? And in `TaskGroup`?
3. Why did the source still process six requests after `TaskGroup` was cancelled?
4. How do you limit the collection to three concurrent requests, and how long will 12 pages of 0.3 s then take?
5. Why is a timeout on the whole `gather` worse than a timeout on each page for an aggregator?
6. What breaks if a task catches `CancelledError` and does not pass it on?
7. Why does News Hub use `gather` and not `TaskGroup`, although it runs on Python 3.11+?

??? success "Answers"

    1. Each iteration waits for the `await` of the previous one; the tasks are not created in advance.
    2. In `gather` the exception goes up at once, the other tasks keep working, and their results are lost. In `TaskGroup` the other tasks are cancelled, and the exceptions come as a group.
    3. Cancellation works only on our side: the client closed the connection, but the handler on the source server did not learn that the response was not needed.
    4. `asyncio.Semaphore(3)` around the request (or `httpx.Limits(max_connections=3)`); ≈ 1.2 s, four waves of 0.3 s.
    5. A common timeout cancels everything unfinished at once, and the results of fast pages are lost because of one slow page.
    6. Cancellation stops working: the timeout does not turn into a `TimeoutError`, `TaskGroup` does not finish waiting properly, and the code carries on with a wrong result.
    7. The pages are independent: we need "what succeeded", not "all or nothing". `TaskGroup` would cancel six healthy pages because of one sick one; `fetch_one` itself returns an error as part of the result.

## What's next { #next }

[Part V. Databases: async SQLAlchemy and Alembic](../05_databases/README.md): the async session, the connection pool and a transaction per request, which in this part was the line "synchronous database driver" in the [table of replacements](blocking_code.md#replacements).

**Sources:** Python: [Coroutines and Tasks](https://docs.python.org/3/library/asyncio-task.html) (sections "Running Tasks Concurrently", "Task Groups", "Timeouts", "Task Cancellation", and "Creating Tasks" about keeping a reference), [Synchronization Primitives: Semaphore](https://docs.python.org/3/library/asyncio-sync.html#asyncio.Semaphore), [`except*` and ExceptionGroup](https://docs.python.org/3/tutorial/errors.html#raising-and-handling-multiple-unrelated-exceptions); HTTPX: [Resource Limits](https://www.python-httpx.org/advanced/resource-limits/), [Timeouts](https://www.python-httpx.org/advanced/timeouts/); aiohttp: [Client Reference: TCPConnector, ClientTimeout](https://docs.aiohttp.org/en/stable/client_reference.html).
