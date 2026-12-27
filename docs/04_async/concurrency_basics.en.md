---
title: "Python async vs Threading vs Multiprocessing: GIL Explained"
description: "Python async vs threading vs multiprocessing with measurements: IO-bound and CPU-bound work, the GIL, race conditions, and which one to choose for an API."
---

# Python async vs Threading vs Multiprocessing: GIL Explained

**In short.** If the program waits for the network or a database, take `asyncio` or threads. If it computes, take processes: because of the GIL threads do not speed up pure Python computation. `asyncio` handles thousands of waits in one thread, but it needs async libraries and `await` in the code.

> **What you will take away from this chapter.** You will learn to tell apart the two kinds of work that every server is made of: when the program **waits** (for the database, the network, someone else's site) and when it **computes** (parses HTML, checks a password). Then you will see three Python tools that do several things at once (threads, processes and `asyncio`), and real measurements will show which of them speeds up what, and which only makes the code more complex. Finally, two traps that show up in every API: race conditions and variables that another process "cannot see". Everything is plain Python, without FastAPI. Code: [`examples/async_concurrency/basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/basics_demo.py) and [`coroutine_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/coroutine_demo.py).

## Story: five news sources { #story }

Dmytro is writing News Hub, a news aggregator. The server collects headlines from five sites: rbc, ukrinform, suspilne, pravda, unian. Each site answers in 0.2 s.

Taras, who is building the mobile app, complains: "Updating the feed takes a whole second. The sites answer in 0.2 s, so where does a second come from?"

??? question "Think: the server asks five sites one after another, and each answers in 0.2 s. How long does the whole collection take? And what is the server's processor busy with all this time?"
    `5 × 0.2 = 1` second, hence Taras's complaint.

    And the processor spends almost all that time **doing nothing**. It sent a request and is waiting for the answer to arrive over the network. Then it sends the next request and waits again. The processor's work is a few milliseconds; the rest is waiting.

This is the main idea of the chapter: a server has two completely different kinds of work, and they are sped up in different ways.

## Two kinds of work { #problem }

An API server spends time on two different kinds of work.

Most of the time it **waits**: for an answer from the database, Redis, an LLM, someone else's site. The processor is idle meanwhile. Such work is called **I/O-bound**, "limited by input/output" (I/O, input/output, is the exchange of data with a disk, the network, other programs).

Sometimes it **computes**: parses HTML, checks a bcrypt password hash, serializes a large JSON. Then the processor is 100% busy. Such work is called **CPU-bound**, "limited by the processor".

A kitchen analogy. A cook put water on the stove and is **waiting** for it to boil. There is no need to stand by the pot: while the water heats, the cook can slice bread for another dish. But **chopping** ten kilograms of vegetables can be sped up in only one way: by calling in more cooks with knives.

| | Work that **waits** (I/O-bound) | Work that **computes** (CPU-bound) |
|---|---|---|
| in an API | database, Redis, HTTP to other services, LLM, disk | HTML parsing, bcrypt, compression, image processing |
| what the processor does | mostly idles | is 100% busy |
| what speeds it up | waiting **at the same time**: threads or `asyncio` | computing **on several cores**: processes |

Python has three ways to do several things at once: **threads** (`threading`), **processes** (`multiprocessing`) and **asynchrony** (`asyncio`). Each one speeds up only one kind of work, and a bad choice only makes the code more complex. Next: what each of them does, where the limits are (the GIL, shared memory, the cost of one worker) and which of them you pick for an API.

## First, plain Python { #plain-python }

Let's start with how a beginner would write it: a function that "downloads" one source, and a loop over all five. So that the experiment does not depend on the internet, `time.sleep(0.2)` imitates the network: it waits just like `requests.get` does:

```python title="basics_demo.py (fragment)"
SOURCES = ["rbc", "ukrinform", "suspilne", "pravda", "unian"]
WAIT = 0.2                         # the "network response"


def fetch(name: str) -> str:
    time.sleep(WAIT)               # blocking wait, as in requests.get
    return f"{name}: ok"


[fetch(s) for s in SOURCES]        # one after another
```

```text
--- 1. робота, що ЧЕКАЄ: 5 джерел по 0.2 с
   послідовно                             1.00 с
```

The output says: "work that WAITS: 5 sources, 0.2 s each; sequentially 1.00 s" (`с` means "s", seconds).

Now the second task: real computation. `count_primes` counts the prime numbers up to 200,000 by trying divisors: pure processor work, no waiting at all. Four identical computations one after another:

```python title="basics_demo.py (fragment)"
def count_primes(limit: int) -> int:   # pure CPU: trial division
    count = 0
    for n in range(2, limit):
        for d in range(2, int(n ** 0.5) + 1):
            if n % d == 0:
                break
        else:
            count += 1
    return count
```

```text
--- 2. робота, що РАХУЄ: count_primes(200000) × 4
   послідовно                             1.07 с
```

("Work that COMPUTES; sequentially 1.07 s".)

??? question "Think: what hurts in these two "sequentially" cases? And is the cure the same for both?"
    In the first case the server **waits** for a second, although it could send all five requests at once and wait for them together: 0.2 s instead of 1 s.

    In the second one the processor is **busy** for the whole second. There is nothing to wait for: the work has to be split between several cores. The machine where the demo ran has 16 cores, and only one of them is working.

    The cures are different. That is why next we will run **both** tasks through **all three** tools and see what works.

## Concurrency and parallelism { #mental-model }

Two words that are often confused:

- **Concurrency**: one worker and several jobs. At each moment the worker does one action, but no job stands still while another one is waiting. Like a cook who slices bread while the water is coming to a boil. This is how one uvicorn process serves hundreds of requests.
- **Parallelism**: several workers really working at the same time, each on its own core. Like three cooks with three knives.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph C ["concurrency: one worker switches between jobs"]
        direction LR
        C1["request 1<br>sent SQL"] --> C2["request 2<br>while the database thinks"] --> C3["request 1<br>the answer arrived"] --> C4["request 3<br>while Redis is awaited"]
    end
    subgraph P ["parallelism: several workers at the same time"]
        direction LR
        P1["core 1: request 1"] ~~~ P2["core 2: request 2"] ~~~ P3["core 3: request 3"]
    end
    C ~~~ P

    class C1,C3 warning
    class C2,C4 step
    class P1,P2,P3 success
```

For work that waits, concurrency is enough: while one job is waiting, the worker takes up another. Work that computes needs parallelism: there is nothing to wait for, so switching gains nothing.

## Experiment: two kinds of work, four ways { #experiment }

[`examples/async_concurrency/basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/basics_demo.py) runs the same work in four ways: sequentially, with threads, with processes and with `asyncio`. How each way works is explained below; for now, only the launch code:

```python title="basics_demo.py (fragment)"
def fetch(name: str) -> str:
    time.sleep(WAIT)               # blocking wait, as in requests.get
    return f"{name}: ok"


async def fetch_async(name: str) -> str:
    await asyncio.sleep(WAIT)      # a wait that hands control to the event loop
    return f"{name}: ok"


def count_primes(limit: int) -> int:   # pure CPU: trial division
    ...

with ThreadPoolExecutor() as pool:
    list(pool.map(fetch, SOURCES))
with ProcessPoolExecutor(max_workers=4) as pool:
    list(pool.map(count_primes, LIMITS))
await asyncio.gather(*(fetch_async(s) for s in SOURCES))
```

Run it with `python basics_demo.py`.

??? question "Think before you look: which of the three tools will speed up the **waiting**, and which the **computing**?"
    A run on 2026-11-12, WSL2, 16 logical cores. The times on another machine will differ, the ratios will be the same:

    ```text
    Python 3.12.3, ядер: 16, збірка без GIL: False

    --- 1. робота, що ЧЕКАЄ: 5 джерел по 0.2 с
       послідовно                             1.00 с
       потоки (ThreadPoolExecutor)            0.20 с
       процеси (ProcessPoolExecutor)          0.21 с
       asyncio.gather                         0.20 с
       результат asyncio.gather: rbc: ok … unian: ok

    --- 2. робота, що РАХУЄ: count_primes(200000) × 4
       послідовно                             1.07 с
       потоки (GIL: по одному)                1.27 с
       процеси (по ядру на процес)            0.36 с
       asyncio.gather (корутини без await)    1.16 с
       простих чисел: 17984
    ```

    In the output, `ядер` is "cores", `збірка без GIL` is "build without the GIL", `послідовно` is "sequentially", `потоки` is "threads", `процеси` is "processes", `по одному` is "one at a time", `по ядру на процес` is "a core per process", `корутини без await` is "coroutines without await", `простих чисел` is "prime numbers".

    A repeated run on 2026-12-16 on the same machine gave 0.47 / 0.50 / 0.17 / 0.48 s for the computations: the numbers are smaller, but the picture is the same, only processes are faster.

What we see:

- All three can **wait** at the same time. Five waits of 0.2 s each take 0.2 s, not 1 s. Processes managed it too, but that is the most expensive way to wait (the section on [the cost of one worker](#cost) explains why).
- Only processes can **compute** faster: 0.36 s instead of 1.07 s. Threads are not faster, they are even a bit slower. `asyncio` is the same as sequential: a coroutine without `await` never gives up control, so the four coroutines simply compute one after another.
- `pool.map` and `asyncio.gather` return the results **in the order of the arguments**, not in the order in which they finish: `rbc: ok … unian: ok`, as in the `SOURCES` list.

Now let's look at each tool separately: what it does and why it behaves this way.

## Threads and the GIL { #gil }

A **thread** is a separate line of execution inside a process. All the threads of a process see the same variables. The most convenient way to start them is a pool, `ThreadPoolExecutor`. A pool is a set of already created threads that take up work in turn. `pool.map(function, data)` hands the calls out to the threads and collects the results; `with` waits for all of them and closes the pool.

??? question "Think: threads made the waiting five times faster. So why did they not speed up `count_primes`, although there are 16 cores?"
    Because of the **GIL** (Global Interpreter Lock). In standard CPython **only one thread** of a process executes bytecode at any moment. The threads take turns, they do not compute together.

You can picture the GIL as the only knife in the kitchen: there can be as many cooks (threads) as you like, but only the one holding the knife can chop.

For work that waits this is no obstacle: during `time.sleep`, while reading a socket or a file, a thread releases the GIL and the others run. A cook waiting for the water does not hold the knife. The same is done by C/Rust libraries that compute without Python objects: `bcrypt`, `hashlib`, `zlib` compression release the GIL while they compute. For pure Python code that computes, taking turns only adds the cost of switching, hence 1.27 s instead of 1.07 s.

!!! note "Python without the GIL"
    Since Python 3.13 there is a separate build of the interpreter without the GIL ([PEP 703](https://peps.python.org/pep-0703/)), in which threads can compute in parallel. The ordinary Python, the one installed by default and shipped in the `python:3.x` images, has the GIL. To check: `sysconfig.get_config_var("Py_GIL_DISABLED")`; in the demo it is `збірка без GIL: False` ("build without the GIL: False").

## Processes { #processes }

A **process** is a separate copy of the program with its own interpreter, its own memory and its own GIL. The operating system spreads processes over the cores, so they compute in parallel. The interface is the same as for threads: `ProcessPoolExecutor`. Back to the kitchen: processes are several separate kitchens, each with its own knife.

Separate memory is not only a plus. The demo runs the `remember` function in a worker process:

```python title="basics_demo.py (fragment)"
seen: list[str] = []


def remember(name: str) -> int:
    seen.append(name)
    return len(seen)


with ProcessPoolExecutor(max_workers=1) as pool:
    print("результати процесу:", list(pool.map(remember, ["a", "b", "c"])))
print("seen у головному процесі:", seen)
```

The two printed labels mean "results from the process" and "seen in the main process".

??? question "Think: `remember` appended to `seen` three times. What will the main process print?"
    ```text
    --- 4. процеси не діляться пам'яттю
       результати процесу: [1, 2, 3]
       seen у головному процесі: []
    ```

    (The header says "processes do not share memory".) The worker process appended three times to **its own** list (hence `1, 2, 3`), while the list of the main process stayed empty. Data travels between processes only as arguments and results: Python packs them with `pickle` and sends them over, and that takes time too.

!!! warning "`if __name__ == "__main__":` is required"
    On Windows and macOS every worker process **imports the file again** to find the function. Without the `__name__` check, the worker would create a pool again. That is why code that creates processes sits under `if __name__ == "__main__":`, and the functions for processes are defined at module level.

For an API this means: **several uvicorn processes (`--workers`) or several containers have no shared memory**. A dictionary in memory, a request counter, a cache in a variable: every process has its own. That is why the rate limit counter and the cache in News Hub live in Redis ([step 4](../tutorials/04_middleware_redis/index.md)), not in a module variable.

## `asyncio`: one thread, many waits { #asyncio }

The third tool creates neither threads nor processes. It does several things **in one thread** and switches between them at the places where a job is waiting.

Three new words:

- `async def` declares a **coroutine**, a function that can pause.
- `await` makes the pause: "here I am going to wait; while I wait, do something else".
- The **event loop** is the dispatcher that runs coroutines. It runs a coroutine up to the first `await`, and while that one is waiting, it starts the next.

```python title="coroutine_demo.py (fragment)"
async def fetch_async(name: str, wait: float) -> str:
    log(f"{name}: надіслав запит, чекаю {wait} с (await)")
    await asyncio.sleep(wait)          # pause: the event loop moves on to another coroutine
    log(f"{name}: прийшла відповідь")
    return f"{name}: ok"
```

The first log line means "sent the request, waiting … s (await)", the second "the answer arrived".

??? question "Think: what happens if you just call `fetch_async("rbc", 0.1)`, without `await`? Will `надіслав запит` (sent the request) be printed?"
    No. A run of [`coroutine_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/async_concurrency/coroutine_demo.py) on 2026-12-16:

    ```text
    --- 1. виклик async-функції без await
       fetch_async('rbc', 0.1) повернув: coroutine
       тіло функції виконалось? рядків «надіслав запит» вище немає — ні
    ```

    The output says: "calling an async function without await; `fetch_async('rbc', 0.1)` returned: coroutine; did the function body run? there are no "sent the request" lines above, so no".

    Calling a coroutine **does not run** its body. It only returns a coroutine object, a "recipe" that still has to be handed to the event loop: with `await`, `asyncio.run` or `asyncio.gather`. If you don't, Python will later warn you: `RuntimeWarning: coroutine '...' was never awaited`.

Now two coroutines together: a "database query" of 0.2 s and a "Redis request" of 0.1 s.

```python title="coroutine_demo.py (fragment)"
async def two_requests() -> list[str]:
    return await asyncio.gather(fetch_async("A (база)", 0.2), fetch_async("B (Redis)", 0.1))

asyncio.run(two_requests())
```

(`база` means "database".)

??? question "Think: in what order will the four log lines appear? And how long will it all take together, 0.3 s or 0.2 s?"
    ```text
    --- 2. дві корутини в одному циклі подій
       0.00 с  A (база): надіслав запит, чекаю 0.2 с (await)
       0.00 с  B (Redis): надіслав запит, чекаю 0.1 с (await)
       0.10 с  B (Redis): прийшла відповідь
       0.20 с  A (база): прийшла відповідь
       0.20 с  gather повернув: ['A (база): ok', 'B (Redis): ok']
    ```

    (The header says "two coroutines in one event loop"; `gather повернув` is "gather returned".)

    A reached `await` and paused, and the loop started B right away. Both waited **together**, so everything took 0.2 s (the longest wait), not 0.3 s (the sum). B finished first because it waited less. And `gather` still returned the results in the order of the arguments: A first, then B.

The same, step by step:

```mermaid
sequenceDiagram
    participant L as event loop
    participant A as request A: SELECT (0.2 s)
    participant B as request B: Redis (0.1 s)
    L->>A: start
    A-->>L: sent SQL, await — pause
    L->>B: start
    B-->>L: sent GET, await — pause
    Note over L: both wait for the network, the loop waits for events from the OS
    L->>B: Redis answered — resume
    B-->>L: response to the client, done
    L->>A: the database answered — resume
    A-->>L: response to the client, done
```

Three rules that you will need in every following chapter:

- `asyncio.run(main())` creates an event loop, runs the coroutine and closes the loop. In a FastAPI application you do not write this: uvicorn creates the loop ([ASGI and WSGI](asgi_vs_wsgi.md)). Trying to call `asyncio.run` inside an already running loop is an error:

    ```text
    --- 3. asyncio.run() усередині запущеного циклу
       RuntimeError: asyncio.run() cannot be called from a running event loop
    ```

    (The header says "`asyncio.run()` inside a running loop".)

- You can write `await` only inside `async def`.
- Coroutines switch **only at `await`**. The code between two `await`s occupies the whole event loop. That is why `asyncio.gather` for `count_primes` gave nothing in the experiment: a coroutine without `await` has no place to switch. Hence the main trap of a web server: a blocking call inside `async def` ([Why the Server Freezes](blocking_code.md)).

## Race condition { #race }

Concurrency has a price. Threads share variables, and that is dangerous. Four workers do "read the counter → write the counter + 1" 1000 times each:

```python title="basics_demo.py (fragment)"
def add_unsafe(times: int) -> None:
    global counter
    for _ in range(times):
        current = counter
        time.sleep(0)              # the thread releases the GIL between "read" and "write"
        counter = current + 1


async def add_async(times: int) -> None:
    global counter
    for _ in range(times):
        current = counter
        await asyncio.sleep(0)     # await between "read" and "write": the loop switches here
        counter = current + 1
```

The demo has three more variants: threads with `threading.Lock` (a lock: while one worker is inside `with lock:`, the others wait), coroutines with `asyncio.Lock`, and coroutines without an `await` between "read" and "write".

??? question "Think: 4 × 1000 = 4000. How much will you really get in each of the five variants?"
    ```text
    --- 3. стан гонитви: 4 виконавці × 1000 додавань, очікуємо 4000
       потоки без Lock:                   1001
       потоки з threading.Lock:           4000
       корутини, await між кроками:       1000
       корутини з asyncio.Lock:           4000
       корутини без await між кроками:    4000
    ```

    The output reads: "race condition: 4 workers × 1000 additions, we expect 4000; threads without Lock; threads with `threading.Lock`; coroutines, await between the steps; coroutines with `asyncio.Lock`; coroutines without await between the steps".

    A repeated run on 2026-12-16 gave `1002` for threads without a lock: the number is slightly different every time.

Three quarters of the additions disappeared. This is a **race condition**. "Read and write" are two steps, and between them another worker manages to take its own. `time.sleep(0)` only makes switching more frequent. Without it the race happens more rarely, and that makes it even more dangerous: the code works for months and then loses data.

Step by step, two workers and a counter that holds 0:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1 ["step 1"]
        direction LR
        A1["worker 1<br>current = 0"] ~~~ B1["counter = 0"]
    end
    subgraph K2 ["step 2: a switch (GIL or await)"]
        direction LR
        A2["worker 2<br>current = 0"] ~~~ B2["counter = 0"]
    end
    subgraph K3 ["step 3"]
        direction LR
        A3["worker 1 writes<br>0 + 1"] ~~~ B3["counter = 1"]
    end
    subgraph K4 ["step 4"]
        direction LR
        A4["worker 2 writes<br>0 + 1"] ~~~ B4["counter = 1<br>one addition is lost"]
    end
    K1 --> K2 --> K3 --> K4

    class A1,A3 step
    class A2,A4 warning
    class B1,B2,B3 decision
    class B4 error
```

Two conclusions for an API:

- **`asyncio` does not free you from races.** Coroutines switch only at `await`, so nobody interrupts the code **between** two `await`s (the line "without await between the steps" gives 4000). But as soon as there is an `await` between "read" and "write" (a query to the database or to Redis), the race is the same as with threads. This is exactly how "check, then insert" in the database broke in News Hub ([step 3](../tutorials/03_sqlalchemy_alembic/checkpoint.md#find-bug-race)), and so did the "read, increment, write" counter in Redis ([step 5](../tutorials/05_api_testing/fake_server.md#fakeredis-limit)).
- **A lock is the last resort.** `threading.Lock` / `asyncio.Lock` give 4000, but only within **one process**. Between uvicorn processes and containers a lock in memory does not work. There the storage provides atomicity (indivisibility: "read and write" as one action): `INSERT … ON CONFLICT`, `INCR`, a Redis transaction. Best of all is not to share variables at all: a function receives data as arguments and **returns** the result, as in `pool.map` and `gather`.

## The cost of one worker { #cost }

Then why not start a thread or a process for every job? Because each worker costs memory. The demo creates 1000 threads and 10,000 `asyncio` tasks that just wait, and divides the memory growth by their number.

??? question "Think: what is cheaper, a sleeping thread or a waiting `asyncio` task? How many times cheaper?"
    ```text
    --- 5. ціна одного виконавця
       потік:  RSS +16 КБ, віртуальна пам'ять +16177 КБ (стек; ulimit -s)
       задача asyncio: +905 Б (tracemalloc)
    ```

    The output reads: "the cost of one worker; thread: RSS +16 KB, virtual memory +16177 KB (stack; `ulimit -s`); asyncio task: +905 B".

    A task is about 18 times cheaper than the memory a thread really occupies, and thousands of times cheaper than the memory reserved for it.

What these numbers mean:

- **RSS** (resident set size) is the memory the process really occupies. **Virtual memory** is the addresses the process has reserved for itself but has not necessarily used yet.
- **A thread**: the operating system reserves virtual memory for its stack (on this machine `ulimit -s` = 8192 KB, and together with the service areas it came to ≈ 16 MB per thread). Really occupied: ≈ 16 KB while the thread sleeps. A thousand threads means tens of MB of memory, switching done by the OS and a limit on the number of threads in a process.
- **An `asyncio` task** is an ordinary Python object: ≈ 0.9 KB per waiting task. Ten thousand simultaneous waits are a few megabytes.
- **A process** is the most expensive: a new interpreter (tens of MB), the startup, `pickle` of the arguments. It pays off only when each task computes for a noticeable time.

Hence the choice for a server that holds thousands of connections: `asyncio` for waiting, not a thread per connection.

## What to choose for an API { #choose }

Now we can put it all together. The order of questions when an endpoint is slow:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q["the endpoint is slow"] --> M{"measured where<br>the time goes?"}
    M -- no --> ME["measure first:<br>perf_counter, loop lag"]
    M -- yes --> K{"is the code waiting<br>or computing?"}
    K -- waiting --> LIB{"is there an async library?<br>httpx, asyncpg, redis.asyncio"}
    LIB -- yes --> AS["async def + await"]
    LIB -- no --> TH["def endpoint<br>or run_in_threadpool"]
    K -- computing --> ALG{"is there a faster algorithm<br>or an index?"}
    ALG -- yes --> A["the algorithm first"]
    ALG -- no --> LONG{"longer than<br>seconds?"}
    LONG -- no --> PR["ProcessPoolExecutor<br>or a C library in a thread"]
    LONG -- yes --> Q2["a background task<br>in a separate worker"]

    class Q step
    class M,K,LIB,ALG,LONG decision
    class ME,A warning
    class AS,TH,PR,Q2 success
```

The `def` endpoint, `run_in_threadpool` and loop lag are the subjects of the next chapters: [async def or def](endpoint_types.md) and [Why the Server Freezes](blocking_code.md#lag).

The three tools compared in one table:

| | Threads | Processes | `asyncio` |
|---|---|---|---|
| for work that | waits | computes | waits (thousands at once) |
| parallel computation | no (GIL), except C libraries that release the GIL | yes, a core per process | no, one thread |
| shared memory | yes → races, `Lock` | no → only arguments and results | yes, switching only at `await` |
| cost of a worker (measured above) | ≈ 16 KB RSS, ≈ 16 MB virtual | a separate interpreter | ≈ 0.9 KB |
| what the code needs | nothing special | module-level functions, `__main__` | `async def` and async libraries **all the way down** |
| in FastAPI | `def` endpoints, `def` dependencies, `run_in_threadpool` | `--workers`, containers, `ProcessPoolExecutor` | `async def` endpoints |

"All the way down" means: for `async def` to really not block, every call inside that waits must be an `await` of an asynchronous library: the database driver, the HTTP client, the Redis client.

## In News Hub { #news-hub }

| Tool | Where | Why |
|---|---|---|
| `asyncio` | all `async def` endpoints; `aiohttp` in `scraper.py`, `redis.asyncio`, SQLAlchemy with `asyncpg`/`aiosqlite`, the async Gemini and Anthropic clients | almost all the work is waiting for the network |
| threads | `def` dependencies (`get_repo`, `get_cache`…): FastAPI runs them in the thread pool; `bcrypt` in the admin login uses `run_in_threadpool` ([step 8](../tutorials/08_security/admin_jwt.md#threadpool)); DNS in `aiohttp` (`ThreadedResolver`, `safe_fetch.py`) | short synchronous calls that have no `await` |
| processes | one uvicorn process per container; you scale by the number of containers (`Dockerfile`, the `WEB_CONCURRENCY` variable) | shared state lives in PostgreSQL and Redis, not in memory |

The "async versus blocking" measurements on a separate demo application are in [step 1: async or blocking](../tutorials/01_fastapi_basics/async_measurements.md). What FastAPI does with each kind of endpoint is in [async def or def](endpoint_types.md).

## Common mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| threads for computations in pure Python | no faster than sequential (GIL) | processes or a C library that releases the GIL |
| processes for tiny tasks | startup and `pickle` cost more than the work | processes only for noticeable computations |
| "there are no races in asyncio" | lost updates when there is an `await` between the read and the write | an atomic operation in the storage, or `asyncio.Lock` within a process |
| `threading.Lock` against a race between processes | does not work: each process has its own lock | atomicity in the database or Redis |
| state in a module variable with `--workers N` | each process has its own copy, the data "jumps" between requests | Redis or a database |
| `async def` without a single `await` inside | the coroutine runs like an ordinary function, but in the event loop | `await` asynchronous libraries, or use `def` |
| calling an `async def` function without `await` | the body does not run; `RuntimeWarning: coroutine '...' was never awaited` | `await f()`, `gather` or `create_task` |
| `ProcessPoolExecutor` without `if __name__ == "__main__":` | `RuntimeError` on Windows and macOS | the pool goes in `main()` under the `__name__` check |

## Debugging { #debugging }

- **First find out the kind of work.** `top`/`htop` under load: the uvicorn process at 100% of one core means it is computing; almost 0% with slow responses means it is waiting (for the database, the network, the connection pool).
- **Races are caught with load, not with one request.** `asyncio.gather` with 10–20 identical requests (as in the tests of step 5) reveals what you cannot see in Swagger.
- **`threading.enumerate()`** shows how many threads are in the process right now and what they are called: `AnyIO worker thread` is FastAPI's pool.

## Check yourself { #questions }

1. Polling a weather API for 50 cities and compressing 50 photos: which work waits and which computes? How would you speed up each?
2. Why did four threads not speed up `count_primes`, while four processes did?
3. Is a race between coroutines possible? Under what condition?
4. Why does a request counter in a module variable show different numbers if you start uvicorn with `--workers 2`?
5. How much memory does a thread cost, and how much does an `asyncio` task, according to the measurements above? Why is "8 MB per thread" not about memory that is really occupied?
6. What does a call of an `async def` function without `await` return?

??? success "Answers"

    1. The weather waits: `asyncio` (or threads). Compression computes: processes.
    2. The GIL: threads take turns executing the bytecode of one interpreter. Each process has its own interpreter and its own GIL, so they compute on different cores.
    3. Yes, if there is an `await` between "read" and "write" of shared state: there the event loop switches to another coroutine. The code between two `await`s is not interrupted.
    4. Each process has its own memory and its own copy of the variable; the requests are spread between the processes.
    5. A thread: ≈ 16 KB of really occupied memory and ≈ 16 MB of reserved virtual memory (the stack according to `ulimit -s`); a task: ≈ 0.9 KB. The 8 MB is address space reserved for the stack, not occupied memory.
    6. A coroutine object; the body has not run yet. It is started by `await`, `asyncio.run` or the event loop.

## What's next { #next }

[ASGI vs WSGI in Python: the Difference and uvicorn](asgi_vs_wsgi.md). In a script, `asyncio.run` creates the event loop. So who creates it in a web application, and why can FastAPI wait for hundreds of requests at once, while a classic WSGI application cannot?

**Sources:** Python — [`concurrent.futures`](https://docs.python.org/3/library/concurrent.futures.html), [`threading`](https://docs.python.org/3/library/threading.html), [`multiprocessing`](https://docs.python.org/3/library/multiprocessing.html) (the "Programming guidelines" section), [Coroutines and Tasks](https://docs.python.org/3/library/asyncio-task.html), [Glossary: global interpreter lock](https://docs.python.org/3/glossary.html#term-global-interpreter-lock); [PEP 703 — Making the Global Interpreter Lock Optional](https://peps.python.org/pep-0703/); [PEP 492 — Coroutines with async and await syntax](https://peps.python.org/pep-0492/); FastAPI — [Concurrency and async / await](https://fastapi.tiangolo.com/async/).
