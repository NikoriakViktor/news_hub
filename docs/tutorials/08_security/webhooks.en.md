---
title: "FastAPI Webhook Example: HMAC Signature, Replay Protection"
description: "A FastAPI webhook example: HMAC-SHA256 over the time, delivery id and body, a time window, SET NX against replays and the Telegram secret header."
---

# FastAPI Webhook Example: HMAC Signature, Replay Protection

**In short.** Take the raw bytes of the request, check the HMAC-SHA256 signature and only then parse the JSON. So that an intercepted request is not sent again, sign the time and the delivery id together with the body, and remember the id in Redis with `SET NX`. Answer a repeated delivery with `200`, but do not run the work twice.

> Step 8 · chapter 3 of 4. Code: [`news_hub/webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/webhooks.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/news_hub/api.py).
> Example: [`examples/security_step/webhook_step_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/webhook_step_demo.py).
> Theory: [Part VIII. API Security](../../08_security/README.md): [Webhook Signature Verification in Python with HMAC](../../08_security/webhooks_and_signatures.md).

!!! tip "Interactive diagram"
    [SSRF and signed webhooks: an allowed and a private address, a correct and a foreign signature](../../interactive/ssrf_and_webhook_flow.html){ target=_blank }

> **What you will take away from this chapter.** You will learn to accept requests from another system without a JWT and without a password in the URL: the sender **signs** the request with a shared secret, and the server checks the signature, the time and the delivery number even before reading the body. You will see why a signature without a time can be replayed tomorrow, and why a replay key "by signature" starts a scrape twice.

## The task { #task }

Dmytro does not want to press "scrape" every morning: a filter that depends on whether he remembered is unreliable. Let a schedule do it: cron on another server or GitHub Actions. For it there is `POST /api/webhooks/scrape`. The body is the same as for `POST /api/scrape/jobs`, the response is `202` with a `job_id`, and the scrape runs in the background.

We do not issue a JWT to the scheduler: a token lives 30 minutes, while cron runs for years. Instead both sides know a **shared secret**, `WEBHOOK_SECRET`. The address is public, so a real request has to be told apart from a forged, changed or replayed one. And one more thing: the sender repeats a delivery itself if it did not get an answer in time (a network failure, a timeout), and the repeat must not start a second scrape.

Remember the [letter with a seal](index.md#idea): the seal (signature) proves who the letter is from and that it was not rewritten; the date, that the letter is not yesterday's; the number, that such a letter has already been carried out.

## Before: a secret in the path and in a header { #old }

The base is the Telegram webhook from the backend starter template:

```python title="backend/api/webhook.py (стартовий шаблон)"
@router.post(settings.WEBHOOK_PATH)                       # "/webhook/{WEBHOOK_SECRET}"
async def handle_webhook(request: Request) -> dict:
    secret_header = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
    if secret_header != settings.WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
```

(The title of the block says "starter template".) There are three problems:

1. **A secret in the path** of the URL ends up wherever paths end up: in the logs of the server, the proxy, the load balancer. The uvicorn log line for such a route:

    ```text
    INFO:     127.0.0.1:45976 - "POST /webhook/s3cr3t-from-env HTTP/1.1" 200 OK
    ```

2. **A secret in a header** is better, but it travels in **every** request: whoever intercepted one request knows the secret forever and can send anything.
3. **`!=`** compares up to the first difference, so the secret can be guessed one character at a time by the response time.

??? question "Think: someone intercepted one request with the secret in a header. What can they send after that?"
    Anything:

    ```text
    --- 1. Простий Python: секрет у заголовку, порівняння через ==
    перехоплений запит з іншим тілом: True — секрет той самий, тіло будь-яке
    ```

    The output says: an intercepted request with a different body passes, because the secret is the same and the body can be anything. The check looks only at the header, and the body is none of its business. An intercepted secret is a key to the door forever: you can start a scrape with `"source": "live"` as many times as you like, and the server cannot tell it from the real cron.

## First in plain Python: a signature instead of a secret { #plain }

The idea of HMAC: the secret is **not sent**. The sender computes `HMAC-SHA256(secret, body)` and sends only the result. The server computes the same and compares. Without the secret you cannot compute a correct signature for a different body.

```python title="examples/security_step/webhook_step_demo.py (fragment)"
KEY = secrets.token_bytes(32)
body = b'{"source": "snapshot"}'
sig = hmac.new(KEY, body, hashlib.sha256).hexdigest()
for label, data in [("те саме тіло", body), ("змінене тіло", b'{"source": "live"}'),
                    ("інші пробіли", b'{"source":"snapshot"}')]:
    ok = hmac.compare_digest(sig, hmac.new(KEY, data, hashlib.sha256).hexdigest())
```

??? question "Think: the signature of `{"source": "snapshot"}` is checked against the body `{"source":"snapshot"}` (without a space). Does it match? And the same request replayed a day later?"
    ```text
    --- 2. Простий Python: HMAC від тіла — секрет не передається
    підпис: 9bcfc984b2b7ff3e…
    те саме тіло   → True
    змінене тіло   → False
    інші пробіли   → False
    а повтор того самого запиту через добу: True
    ```

    The lines are: the same body, a changed body, different spaces, and a replay of the same request a day later. A space is another byte, so the signature is different, although for JSON it is "the same". A signature protects **bytes**, not meaning. And second: a signature of the body knows nothing about time. An intercepted request stays valid forever: you can send it tomorrow, in a year, a hundred times. So the signature has to include the **time** and the **number** of the delivery.

## After: an HMAC signature, a time and a delivery id { #change }

The secret is not sent at all. The sender gives every event a **delivery id** and computes a **signature** of the time, the id and the body:

```text
X-Webhook-Timestamp: <unix-час>
X-Webhook-Delivery: <id події, 8–64 символи A-Z a-z 0-9 _ ->     ← uuid4().hex
X-Webhook-Signature: sha256=<hex HMAC-SHA256(WEBHOOK_SECRET, "<час>.<id>." + тіло)>
```

In the scheme, `<unix-час>` is the Unix time, `<id події>` is the event id of 8–64 characters, and `тіло` is the body. GitHub (`X-GitHub-Delivery`) and Stripe do it this way: one event has one id, and a repeat of the same event has the same id, even if it is signed anew.

```python title="news_hub/webhooks.py"
SIGNATURE_HEADER = "X-Webhook-Signature"
TIMESTAMP_HEADER = "X-Webhook-Timestamp"
DELIVERY_HEADER = "X-Webhook-Delivery"
DELIVERY_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")       # uuid4().hex, secrets.token_urlsafe(16), …
TOLERANCE_SECONDS = 300
MIN_SECRET_LENGTH = 32


def sign(secret: bytes, timestamp: int, delivery: str, body: bytes) -> str:
    """What the sender computes: sha256=<hex>."""
    message = f"{timestamp}.{delivery}.".encode() + body
    return "sha256=" + hmac.new(secret, message, hashlib.sha256).hexdigest()


def verify_signature(secret: bytes, headers: Mapping[str, str], body: bytes, now: float | None = None) -> str:
    """Checks the time, id and signature; returns the delivery id (for replay protection). WebhookRejected — no."""
    signature, timestamp = headers.get(SIGNATURE_HEADER, ""), headers.get(TIMESTAMP_HEADER, "")
    delivery = headers.get(DELIVERY_HEADER, "")
    if not signature or not (timestamp.isascii() and timestamp.isdigit()):   # "²".isdigit() is True, int("²") is ValueError
        raise WebhookRejected(f"потрібні заголовки {SIGNATURE_HEADER}, {TIMESTAMP_HEADER} і {DELIVERY_HEADER}")
    if not DELIVERY_ID.fullmatch(delivery):
        raise WebhookRejected(f"{DELIVERY_HEADER}: 8–64 символи A-Z a-z 0-9 _ -")
    now = time.time() if now is None else now
    if abs(now - int(timestamp)) > TOLERANCE_SECONDS:
        raise WebhookRejected(f"запит старший за {TOLERANCE_SECONDS} с (або годинник відправника не той)")
    if not hmac.compare_digest(signature.encode(), sign(secret, int(timestamp), delivery, body).encode()):
        raise WebhookRejected("підпис не збігається")
    return delivery


async def claim_delivery(redis: Redis, delivery: str, job_id: str) -> str | None:
    """None — the delivery is new and now belongs to job_id. Otherwise — the job_id it was already accepted with.

    SET NX is atomic: of two identical simultaneous deliveries only one starts a scrape. The key lives twice
    as long as the time window: a later repeat is rejected by the time check anyway.
    """
    key = f"webhook:delivery:{delivery}"
    if await redis.set(key, job_id, nx=True, ex=2 * TOLERANCE_SECONDS):
        return None
    existing = await redis.get(key)
    return str(existing) if existing is not None else None      # the key has just gone — treat the delivery as new
```

The order of the checks in `verify_signature` goes from cheap to expensive: first whether the headers are there and look plausible, then the time window, and only then the HMAC.

Why not simply `timestamp.isdigit()`: for Unicode, `²`, `³`, `①` are also "digits", and `int("²")` fails with `ValueError`. The first version of the step had exactly `isdigit()`, and the header `X-Webhook-Timestamp: ²` (the byte `\xb2`, sent with a raw HTTP request) gave **`500` without any authentication**:

```text
old: HTTP/1.1 500 Internal Server Error
new: HTTP/1.1 401 Unauthorized
```

Anyone from outside could fill the log with `ValueError` tracebacks. `isascii()` lets through only `0`–`9`, and such a value becomes an ordinary `401` refusal. The test is the case "час не число" ("the time is not a number") in `tests/unit/test_webhooks.py` with the value `"²"`.

`WEBHOOK_SECRET` is read by `load_webhook_secret` at startup, just like the admin secrets: not set means the webhook is off (`503`), shorter than 32 characters means `RuntimeError` and the application does not start.

What each part gives:

| Part | Without it |
|---|---|
| a signature of the **body** | an intercepted request can be resent with a changed body (`"source": "live"` instead of `"snapshot"`) |
| a signature of the **raw bytes**, before JSON is parsed | `{"a":1}` and `{"a": 1}` are the same JSON but different bytes and a different signature; parsing foreign JSON before the check is an extra risk |
| the **time** in the signature + a window of 300 s both ways | an intercepted request can be replayed tomorrow |
| a **delivery id** in the signature + **`SET NX`** on the id, the key lives 600 s | within 5 minutes the same event can be started many times, both by someone else's intercepted request and by the sender's own repeat |
| `hmac.compare_digest` | `==` compares up to the first difference, so the signature can be guessed one character at a time by the response time |
| the secret is **not sent** | whoever intercepted a request does not know the secret |

??? question "Think: why both the time and `SET NX`? Would one of them not be enough?"
    `SET NX` without the time would have to remember ids **forever**: otherwise a week later, when the key is gone, an intercepted request would become "new" again. The time without `SET NX` allows you to repeat a request **many times within 5 minutes**: the window is not zero, because the clocks of the sender and the server differ and the network is not instant. Together: the time rejects the old, Redis rejects a fresh repeat, and the keys live only 10 minutes (twice as long as the window, because the window goes both ways from "now").

### Before: the replay key was the signature { #replay-key }

The first version of the step signed only the time and the body, and the replay key was the **signature** itself (`SET webhook:seen:<signature> NX`, a repeat → `409`). This stopped someone else's intercepted request.

??? question "Think: cron sent an event, did not get an answer in time (a timeout) and 30 s later sent it again, with a new time. What will the server see if the replay key is the signature?"
    A new time means a new signature, so for the server it is a **new** delivery, and the scrape starts a second time. The old version of the step, the same event twice, 30 s apart:

    ```text
    перша спроба      → 202 job_id=8c560531a69d
    повтор через 30 с → 202 job_id=5ca350033615
    ```

    (The first attempt and the repeat 30 s later.) Two jobs for one event. And if the repeat went with the same signature, the sender would get `409`, an error for an event the server had actually accepted, and would keep repeating.

Now the key is the delivery id, and a repeat answers **`200` with the same job**: the sender sees success and stops, and there is one scrape. `409` remains only for a rare race: two identical deliveries at once, and the second arrived before the first had created the job (`ця доставка ще обробляється`, "this delivery is still being processed").

## The endpoint: the signature first, then JSON { #endpoint }

```python title="news_hub/api.py (fragment)"
def get_webhook_secret(request: Request) -> bytes:
    secret: bytes | None = request.app.state.webhook_secret
    if secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="webhook вимкнено: задай WEBHOOK_SECRET")
    return secret


@app.post("/api/webhooks/scrape", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["webhooks"],
          summary="Збір за підписаним запитом", description=SCRAPE_WEBHOOK_DOC, ...)
async def scrape_webhook(request: Request, response: Response, background: BackgroundTasks, redis: RedisDep,
                         scrapers: ScrapersDep,
                         secret: Annotated[bytes, Depends(get_webhook_secret)],
                         session_factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
                         ) -> JobStatus:
    """The body is as in POST /api/scrape/jobs. First the signature of the raw bytes, only then parsing the JSON."""
    body = await request.body()
    try:
        delivery = verify_signature(secret, request.headers, body)
    except WebhookRejected as error:
        raise HTTPException(error.status_code, detail=str(error)) from error
    try:
        scrape_request = ScrapeRequest.model_validate_json(body or b"{}")
    except ValidationError as error:         # include_input=False: raw bytes cannot be serialized into a JSON response
        raise HTTPException(422, detail=error.errors(include_url=False, include_context=False,
                                                      include_input=False)) from error
    store, job_id = JobStore(redis), new_job_id()
    if (existing := await claim_delivery(redis, delivery, job_id)) is not None:
        previous = await store.get(existing)
        if previous is None:              # the first delivery has not yet managed to create the job
            raise HTTPException(status.HTTP_409_CONFLICT, detail="ця доставка ще обробляється")
        response.status_code = status.HTTP_200_OK
        return previous
    job = await store.create(scrape_request.source, scrape_request.mode, job_id=job_id)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(scrape_request, scrapers), redis, session_factory)
    return job
```

??? question "Think: why is the body `await request.body()` and not a parameter `body: ScrapeRequest`, as in all the other endpoints?"
    Because FastAPI parses model parameters **before** calling the function. With `body: ScrapeRequest`, unsigned garbage would get `422` (with a description of what is wrong in the JSON) even before the signature check: the server would parse foreign data from anyone. And the signature has to be computed over the **raw bytes**: after parsing and serializing again the bytes would be different. So first bytes → signature → only then `ScrapeRequest.model_validate_json(body)`. Unsigned garbage gets `401`, signed garbage gets `422`.

The `job_id` is created **before** `claim_delivery` (`new_job_id()` in `jobs.py`, and `JobStore.create` accepts a ready `job_id`): this way Redis, with one atomic `SET NX`, both "takes" the delivery and remembers which job belongs to it. A repeat reads this `job_id` and returns the status of the same job.

Redis and the secret come from `app.state`: the same Redis is used by the background scrape task, which runs after the response and has no `Depends` ([why it is so](index.md#app-state)).

```mermaid
sequenceDiagram
    participant C as cron (knows the secret)
    participant A as attacker
    participant S as news_hub
    participant R as Redis

    C->>S: POST /api/webhooks/scrape<br>Timestamp, Delivery d1, Signature
    S->>S: is the time within 300 s? does HMAC(time.d1.body) match?
    S->>R: SET webhook:delivery:d1 job1 NX EX 600
    R-->>S: OK (first time)
    S-->>C: 202 job1 — scrape in the background
    C->>S: repeat after a timeout: new time and signature, the same d1
    S->>R: SET webhook:delivery:d1 … NX
    R-->>S: nil — already job1
    S-->>C: 200 job1 (the same one, the scrape is not repeated)
    A->>S: intercepted request, d1 replaced with d2
    S-->>A: 401 the signature does not match
```

## The result { #result }

The sender is written the way the owner of a cron would write it, with the standard library only; `WEBHOOK_SECRET` is generated in the script, the application runs through `TestClient`:

```python title="examples/security_step/webhook_step_demo.py (fragment)"
def signed(body: bytes = BODY, secret: bytes = SECRET, ts: int | None = None,
           delivery: str | None = None) -> dict[str, str]:
    """The sender: one id per event; the signature is over the time, id and raw bytes of the body."""
    ts = int(time.time()) if ts is None else ts
    delivery = delivery or uuid.uuid4().hex
    message = f"{ts}.{delivery}.".encode() + body
    signature = "sha256=" + hmac.new(secret, message, hashlib.sha256).hexdigest()
    return {"X-Webhook-Signature": signature, "X-Webhook-Timestamp": str(ts),
            "X-Webhook-Delivery": delivery, "Content-Type": "application/json"}

BODY = json.dumps({"source": "snapshot"}).encode()
h = signed()
api.post("/api/webhooks/scrape", content=BODY, headers=h)                       # signed
api.post("/api/webhooks/scrape", content=BODY, headers=h)                       # the same one again
api.post("/api/webhooks/scrape", content=BODY,                                  # repeat: new time and signature
         headers=signed(ts=int(time.time()) + 5, delivery=h["X-Webhook-Delivery"]))
```

```text
--- 3. Крок 8: POST /api/webhooks/scrape
заголовки: X-Webhook-Signature = sha256=a10098c09… | X-Webhook-Timestamp = 1797420625 | X-Webhook-Delivery = b8bee37fed73404c89632ea45a7fa08f
підписаний                   → 202 queued job_id=f411b2b6c8d2
   news count: {'count': 168}
той самий ще раз             → 200 done job_id=f411b2b6c8d2
повтор: новий час і підпис   → 200 done job_id=f411b2b6c8d2
нова доставка                → 202 queued job_id=551cf538fb54
змінене тіло                 → 401 підпис не збігається
змінений id доставки         → 401 підпис не збігається
без id доставки              → 401 X-Webhook-Delivery: 8–64 символи A-Z a-z 0-9 _ -
id ../../etc/passwd          → 401 X-Webhook-Delivery: 8–64 символи A-Z a-z 0-9 _ -
інший порядок пробілів       → 401 підпис не збігається
без підпису                  → 401 потрібні заголовки X-Webhook-Signature, X-Webhook-Timestamp і X-Webhook-Delivery
чужий секрет                 → 401 підпис не збігається
годину тому                  → 401 запит старший за 300 с (або годинник відправника не той)
через 10 хв                  → 401 запит старший за 300 с (або годинник відправника не той)
підписане сміття             → 422 [{'type': 'json_invalid', 'loc': [], 'msg': 'Invalid JSON: key must be a string at line 1 column 2'}]
непідписане сміття           → 401 потрібні заголовки X-Webhook-Signature, X-Webhook-Timestamp і X-Webhook-Delivery
ключ доставки: webhook:delivery:b8bee37f… = f411b2b6c8d2 ttl 600
секрет не задано             → 503 webhook вимкнено: задай WEBHOOK_SECRET
```

The labels in the output, top to bottom: signed; the same one again; a repeat with a new time and signature; a new delivery; a changed body; a changed delivery id; without a delivery id; the id `../../etc/passwd`; spaces in a different order; without a signature; a foreign secret; an hour ago; in 10 minutes; signed garbage; unsigned garbage; the delivery key; the secret is not set.

- **`202` without a JWT.** The webhook has its own protection, the signature, so it is in the list of public routes (the [nothing was forgotten test](security_tests.md#public)).
- **A repeat gives `200`, the same `job_id`, the status already `done`.** The scrape did not start a second time: the response is the status of the first job (in `TestClient` the background task manages to finish before the next request). A new event (a new id) means a new job.
- **"A changed delivery id"** means the `X-Webhook-Delivery` header was replaced while the signature stayed old. The id is part of the signature, so someone else's intercepted request cannot be turned into a "new" delivery.
- **An id with `../`** is rejected even before the signature check: only `A-Z a-z 0-9 _ -` get into a Redis key.
- **"Spaces in a different order"** is the same JSON `{"source":"snapshot"}` but different bytes. The sender must sign exactly the bytes it sends.
- **`422` only for signed garbage**: unsigned garbage gets `401`, the signature check goes first, and a foreign request does not even reach JSON parsing.

The same sender in the shell, with `curl` and `openssl`; checked against `uvicorn news_hub.api:app` with `WEBHOOK_SECRET` in the environment:

```bash
body='{"source": "snapshot"}'
ts=$(date +%s)
delivery=$(python3 -c 'import uuid; print(uuid.uuid4().hex)')     # one id per event; a repeat uses the same one
sig="sha256=$(printf '%s.%s.%s' "$ts" "$delivery" "$body" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" -r | cut -d' ' -f1)"
send() { curl -s -w ' %{http_code}\n' -X POST http://127.0.0.1:8000/api/webhooks/scrape \
    -H "Content-Type: application/json" -H "X-Webhook-Timestamp: $ts" \
    -H "X-Webhook-Delivery: $delivery" -H "X-Webhook-Signature: $sig" --data-raw "$body"; }
send
send
```

```text
{"job_id":"5f381a403581","kind":"scrape","status":"queued","source":"snapshot","mode":"async","news_found":0,"news_saved":0,"news_analyzed":0,"news_failed":0,"error":null,"created_at":"2026-11-12T05:06:10+00:00","finished_at":null} 202
{"job_id":"5f381a403581","kind":"scrape","status":"running","source":"snapshot","mode":"async","news_found":0,"news_saved":0,"news_analyzed":0,"news_failed":0,"error":null,"created_at":"2026-11-12T05:06:10+00:00","finished_at":null} 200
```

On a real server the second response caught the job still in the `running` state: a repeat does not wait for the scrape, it just reports the status of the same job. `--data-raw "$body"` sends exactly the bytes that `printf` signed; `curl -d @file` would remove the line breaks from a file, and a signature computed over the file would not match.

## Telegram: a secret header { #telegram }

Telegram (step 9) does not sign like this: it sends only the header `X-Telegram-Bot-Api-Secret-Token`. For it `webhooks.py` has a separate function, also with `compare_digest` and also without a secret in the URL:

```python title="news_hub/webhooks.py"
def verify_secret_token(expected: bytes, received: str | None) -> bool:
    """For Telegram (step 9): the X-Telegram-Bot-Api-Secret-Token header, compared without a timing leak."""
    return received is not None and hmac.compare_digest(received.encode(), expected)
```

A signature of the body is better than a secret header, but the sender chooses: we accept what it can do, and we do it as well as possible.

## The rule { #rule }

!!! tip "Rule"
    An incoming webhook is checked **before** the body is parsed: an HMAC-SHA256 of the time, the delivery id and the raw bytes, a time window, `SET NX` on the delivery id. A repeat of the same delivery is `200` with the same job, not a second piece of work and not an error. Secrets are compared with `hmac.compare_digest`, not `==`. Do not put a secret into a URL and, where you can, do not send it at all, only a signature.

**Next:** [API Security Testing in Python: Attacks as pytest Tests](security_tests.md).

**Official documentation:** [Using the Request Directly](https://fastapi.tiangolo.com/advanced/using-request-directly/): the raw bytes of the body; [hmac](https://docs.python.org/3/library/hmac.html): the signature and `compare_digest`.
