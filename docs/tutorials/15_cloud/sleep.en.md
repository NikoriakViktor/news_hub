---
title: "Python Cold Start: Scheduled Tasks When an App Sleeps"
description: "Why scheduled tasks stop in a cloud where the app sleeps without requests: a call from GitHub Actions cron, a signed request and measured start times."
---

# Python Cold Start: Scheduled Tasks When an App Sleeps

**In short.** When there are no requests, the cloud stops the application, and the schedule inside it stops too. Move it outside: let a scheduler, for example cron in GitHub Actions, send a signed request. The first request after sleep is slow: in a test with one processor the start took more than 8 seconds.

> **Why this page.** You will understand why news stops being collected by itself in the cloud, measure how long the application takes to wake up, and move the schedule outside.

## The Light Goes Out { #zero }

The cooks in the rented kitchen go home when there are no orders. In FastAPI Cloud this is on from the start: without requests the number of application copies drops to zero. The next request brings a copy up again. On the Hobby plan you cannot turn this off; on Pro you can always keep at least one copy.

For a feed that Taras opens once an evening this is great. Now remember what News Hub does when **nobody** opens anything.

??? question "Think: what exactly stops working while the application sleeps?"
    Everything that does not start with a request. The news collector and the morning digest live in the `run_schedule` loop inside the process. No process, no loop. Olena will wake up, and no "Good morning" will come. There will be no error in the log either: there is nobody to write it.

This is the most unpleasant kind of breakage. In the daytime, while Taras scrolls the feed, everything is collected. At night it quietly stops.

## The Schedule Goes Outside { #tick }

The alarm clock must ring from outside. [Step 8](../08_security/webhooks.md) already has a signed request `POST /api/webhooks/scrape`. The first thought is to call it. But it starts only the collection and knows nothing about the morning digest. Besides, it answers `202` at once and works **after** the response.

??? question "Think: what is wrong with work after the response where copies appear and disappear with requests?"
    The response has gone, there are no more requests, and from outside the application looks free. The documentation does not promise that the copy will live until the collection ends. It is safer to keep the request open until the work is done.

So Dmytro takes one turn of the loop into a separate function:

```python
async def run_due(tasks: Sequence[Task]) -> dict[str, bool]:
    done: dict[str, bool] = {}
    for task in tasks:
        name = type(task).__name__
        try:
            await task()
            done[name] = True
        except Exception:
            logger.exception("розклад: задача %s впала", name)
            done[name] = False
    return done
```

On your own server it is called by `run_schedule` every minute, as before. In the cloud there is a new endpoint with the same signature:

```python
@app.post("/api/webhooks/tick", response_model=TickReport, tags=["webhooks"], …)
async def tick(request: Request, redis: RedisDep, secret: Annotated[bytes, Depends(get_webhook_secret)]) -> TickReport:
    try:
        delivery = verify_signature(secret, request.headers, await request.body())
    except WebhookRejected as error:
        raise HTTPException(error.status_code, detail=str(error)) from error
    if await claim_delivery(redis, delivery, "tick") is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="цю доставку вже прийнято")
    return TickReport(tasks=await run_due(request.app.state.schedule))
```

Old work made the code short. Each task decides for itself whether it is time: the collector takes a slot in Redis, the digest marks the chat in the database. So you can ring more often than needed.

## Who Rings { #caller }

Any scheduler that can run a script. `scripts/tick.py` has only the standard library. It signs the request, waits and says how it went.

Dmytro checks the worst case: **two** copies are running, and both were rung at once. A rehearsal with two containers and a real collection (the output says `гаразд`, "fine"):

```text
[8212]  0.0 с · Collector: гаразд
[8211]  4.8 с · Collector: гаразд
```

One collected 214 news items, the other saw the slot taken and did nothing. A wrong secret and an application that does not answer are also visible at once, and the exit code is `1` (the message means "the server answered 401: the signature does not match…"):

```text
сервер відповів 401: {"detail":"підпис не збігається"}
не вдалося дістатися сервера: <urlopen error [Errno 111] Connection refused>
```

GitHub Actions can do the ringing. The file `.github/workflows/tick.yml`:

```yaml
name: tick
on:
  schedule:
    - cron: "7,27,47 * * * *"
  workflow_dispatch:
jobs:
  tick:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v5
      - run: python3 scripts/tick.py
        env:
          NEWS_HUB_URL: ${{ vars.NEWS_HUB_URL }}
          WEBHOOK_SECRET: ${{ secrets.WEBHOOK_SECRET }}
```

Minutes 7, 27 and 47 are not a whim. GitHub warns that at the start of the hour the queue is longest, a run may be late, and some tasks may be dropped altogether. Three times an hour, so that a digest tied to an hour survives one miss. And one more thing: in a public repository the schedule switches itself off if there have been no changes for 60 days.

!!! note "Why the script names itself"
    The FastAPI Cloud documentation describes that a request with the standard `User-Agent` of the `urllib` library may be rejected by the protection with code 403 before it reaches the application. So `tick.py` sends its own: `news-hub-tick/1.0`.

## How Long It Takes to Wake Up { #cold }

The documentation says: "the first request may take a few seconds". Dmytro wants numbers for **his** application, with its two model clients and a bot. There is no cloud at hand, but you can limit a container: 500 MB of memory and a fraction of a processor. A fraction of 0.1 is the smallest size in the documentation, and on the Hobby plan it is the only one available.

| Processor | From container start to the first response |
|---|---|
| 1 | 8.2–8.8 s |
| 0.5 | 17.0–17.6 s |
| 0.1 | 100 s |

A hundred seconds. Taras would have written twice in that time.

??? question "Think: a request to `/health` computes nothing. What do the seconds go on?"
    On imports. Before it can answer, Python reads and runs all the libraries: on Dmytro's machine that is 4 seconds, of which 1.8 is aiogram and another 1.3 the model clients. And in a new container it first also translates every `.py` file into bytecode.

The second part can be done in advance, during the build (`UV_COMPILE_BYTECODE=1`). The same measurements:

| Processor | Without bytecode | With ready bytecode |
|---|---|---|
| 1 | 8.2–8.8 s | 4.6–5.1 s |
| 0.5 | 17.0–17.6 s | 9.1–9.7 s |
| 0.1 | 100 s | 55 s |

!!! warning "This is not a measurement of the cloud"
    This is your future application under Docker limits on Dmytro's laptop. The 0.1 row is one run, the others three each. The documentation does not say whether FastAPI Cloud prepares bytecode and whether it gives more processor at start. There is one conclusion: waking up depends on **how much you import**, and you should measure it right after the first deployment.

The application used from 290 to 325 MB of memory out of 500. There is a margin, but a second such application next to it would not fit.

## And the Bot? { #bot }

A bot in polling mode keeps asking Telegram: "is there anything new?". A sleeping application does not ask. Only the webhook from [step 9](../09_telegram_bot/polling_webhook.md) works: Telegram sends the request itself, and the request wakes a copy. The first answer comes with a delay.

And one trap just for the copy "for one evening". A bot can have only **one** webhook address. If the test copy starts with Mum's `BOT_TOKEN`, it takes the address for itself, and Olena's bot goes silent. The copy needs a separate bot or an empty `BOT_TOKEN`.

## Check Yourself { #self-check }

1. Why is there no error in the log when the schedule does not work?
2. Why does `tick` answer after the work and `scrape` before it?
3. What happens if you ring three times in a row?

??? success "Answers"

    1. A process writes the error, and at that time there is none.
    2. While the request is open, the copy is busy. After the response nobody promises that it will live until the end of the work.
    3. The first ring does the work, the others see the slot taken.

Next: [asyncpg sslmode Error: Cloud PostgreSQL URL, Migrations](database.md).

**Official documentation:** [FastAPI Cloud: Autoscaling](https://fastapicloud.com/docs/advanced-features/autoscaling/): zero copies and limits; [Instance Sizes](https://fastapicloud.com/docs/advanced-features/instance-sizes/): processor and memory; [Common Issues](https://fastapicloud.com/docs/troubleshooting-and-faqs/common-issues/): the 403 refusal because of `User-Agent`; [GitHub Actions: schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule): delays and switching off.
