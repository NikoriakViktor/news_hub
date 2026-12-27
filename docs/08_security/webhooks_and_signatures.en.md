---
title: "Webhook Signature Verification in Python with HMAC"
description: "What a webhook is and how to verify its HMAC signature in Python and FastAPI: raw bytes, timestamps against replay, secret rotation and fast answers."
---

# Webhook Signature Verification in Python with HMAC

**In short.** A webhook is a request that another system sends to your address by itself when something happens. To tell a real one from a fake, compute an HMAC of the raw body bytes and compare it with the signature in the header using `hmac.compare_digest`. Answer at once and do long processing in the background.

> **What you will take away from this chapter.** You will see how another system "calls" your API without a password or a token, and how the server tells a real call from a forged one. First, in pure Python (`hmac`, `hashlib`), you will sign a request body with a secret and see that the signature breaks when a single byte changes, but does **not** save you from a replay. Then, step by step: a GitHub-style signature, why the raw bytes are signed, time in the signature in the Stripe style, changing the secret without downtime, Telegram's secret header, a fast answer and processing in the background. At the end, how this is done in News Hub and which mistake was fixed there. Code: [`examples/security/webhooks_plain.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/webhooks_plain.py) and [`examples/security/webhooks_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/webhooks_demo.py), versions: Python 3.12, FastAPI 0.168.1.

## Story: Who Knocked on the Door { #story }

Dmytro is writing the News Hub backend. News has to be collected every hour, and an **external scheduler** does this, a separate server that sends News Hub a request on a schedule:

```text
POST /api/webhooks/scrape HTTP/1.1
Content-Type: application/json

{"event":"scrape","pages":3}
```

Such a request is called a **webhook** (a "callback over HTTP"): it is not the client asking the server, but another system telling us about an event by itself. A payment service ("the invoice is paid"), GitHub ("a new pull request"), Telegram ("a new message to the bot") work the same way.

The address `/api/webhooks/scrape` is public. It is visible in the scheduler's settings, it may get into a log, it can be guessed. And one day an **attacker** sends the same JSON to it, only with `"pages":999`, so that the server goes for pages a thousand times and spends money on analysis.

??? question "Think: how will the server tell the scheduler's request from the attacker's? There is no user with a password here, and you will not issue the scheduler a JWT for years."
    By the JSON itself, not at all: the bytes can be identical. They can be told apart only by something **the attacker does not know**. The scheduler and News Hub agree in advance on a shared **secret**, a long random string that only the two of them know. But sending the secret itself with every request is risky: intercept it once, and it is in someone else's hands forever.

    So the sender sends not the secret but a **proof** that they know it: a signature computed from the secret and the request body. How exactly, further on.

## The Idea in Simple Words { #idea }

Imagine a wax seal on a letter. Whoever has the seal presses it; whoever receives the letter sees that the seal is whole and is the right one. You cannot forge the imprint without the seal, and broken wax is visible at once.

In a webhook the role of the seal is played by **HMAC** (Hash-based Message Authentication Code). Let us take the name apart:

- A **hash**, or **digest**, is a short "fingerprint" of data of fixed length. `SHA-256` makes 32 bytes (64 hex characters) out of any body. One byte of the body changes, and the fingerprint is completely different. But **anyone** can compute a hash: there is no secret in it.
- **HMAC** is a hash with a **secret** mixed in: `HMAC-SHA256(secret, body)`. Only someone who knows the secret can compute it.
- A **signature** is what the result of HMAC, sent in a request header, is called for short.

The receiver does the same computation with their own copy of the secret and compares. A match means the request is from someone who knows the secret, and the body was not changed.

## First, Plain Python { #plain-python }

No FastAPI, only the standard library: `hashlib`, `hmac`, `json`. The key in the example is a learning one and fixed, so that the output can be repeated:

```python title="webhooks_plain.py (fragment)"
SECRET = b"demo-key-not-for-production"          # known only to the sender and us


def sign(secret: bytes, body: bytes) -> str:
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify(secret: bytes, body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(secret, body), signature)
```

First, why an ordinary hash is not enough:

```text
--- 1. звичайний хеш — не підпис: його рахує будь-хто
   sha256(body)       : eaa34a8eaf0311355e42401bac7d9ca6…
   зловмисник змінив тіло і сам порахував sha256: 1d3f95ad61ebbaf2fa13b08c78a9ef43…
   перевірка «хеш збігається з тілом» для підробки: True
```

The attacker changed `pages` to `999`, computed the `sha256` of the new body themselves and sent both. The check "the hash matches the body" passed: a hash proves only that the body was not damaged on the way, not **who** sent it.

(In the output, `звичайний хеш — не підпис: його рахує будь-хто` means "an ordinary hash is not a signature: anyone can compute it", and the last line "the check 'hash matches body' for the forgery".)

Now HMAC:

```text
--- 2. HMAC: хеш, змішаний із секретом
   HMAC-SHA256(secret, body): 40bc497d8bb0f24d050f956dc59f9696… | довжина hex: 64
   отримувач перевіряє той самий body : True
--- 3. зміна одного байта і чужий ключ
   тіло: {"event":"scrape","pages":4} → False
   зловмисник підписав своїм ключем   → False
```

One changed byte, and the signature does not match. A foreign key does not work either. The problem seems to be solved. But there are three more lines of output:

```text
--- 4. ті самі дані — інші байти
   надіслано : {"event":"scrape","pages":3}
   перезібрано: {"event": "scrape", "pages": 3}
   байти однакові: False | підпис сходиться: False
--- 5. повтор: перехоплений запит через добу
   той самий body і той самий підпис  → True (підпис не знає, КОЛИ його зроблено)
--- 6. == і compare_digest дають однакову відповідь
   ==             : True | compare_digest: True
```

(`ті самі дані — інші байти` means "the same data, other bytes", `повтор` "replay", `однакову відповідь` "the same answer".)

??? question "Think: which of these three lines hurts the most if you move such code into a server?"
    All three, each in its own way.

    - **Line 4.** If the server first parses the JSON and then signs `json.dumps(...)` of "the same data", you get other bytes (spaces after `:` and `,`). The signature of a real request will not match. You sign the **raw bytes** that arrived.
    - **Line 5.** An attacker who intercepted a real request once can send it again and again: the signature is always correct. This is a **replay attack**. You need time in the signature and a memory of requests already processed.
    - **Line 6.** `==` and `compare_digest` give **the same** result, so a test will not see a difference. But `==` stops at the first differing character, and by the response time the signature can be guessed character by character ([Constant-time comparison](passwords.md#constant-time)). For secrets use only `hmac.compare_digest`.

## The Problem { #problem }

A webhook is a request **to us** from another system: a payment service reports "the invoice is paid", GitHub "a new pull request", Telegram "a new message to the bot", cron on another server "time to collect news". The endpoint address is public, and anyone can send the same JSON to it. There is no user with a password here, and you will not issue a JWT for years. You have to tell a real request from a forged one, one changed on the way and one repeated, and not break when the provider itself repeats a delivery because it did not get an answer in time.

The plain Python above showed what this task is made of:

1. **Who sent it**: an ordinary hash does not say, HMAC with a secret does.
2. **Which bytes are signed**: only the raw ones, before any parsing.
3. **When it was sent**: a signature by itself is eternal; a replay gets through.
4. **Whether it already happened**: a real provider repeats deliveries too, and an event must not be processed twice.

## Mental Model { #mental-model }

Both sides know a **shared secret**. The sender does not send the secret, it sends a **signature**: the HMAC of what it sends. The receiver computes the HMAC of what it received with the same secret and compares.

Two more terms for the diagram. The **provider** is the system that sends the webhook. The **event id** (or delivery id) is a unique number the provider gives each event; by it the receiver recognizes a repeat. The property "processing the same event again changes nothing" is called **idempotency**.

```mermaid
sequenceDiagram
    participant P as Provider
    participant A as Our endpoint
    participant S as id storage

    P->>P: sig = HMAC-SHA256(secret, t + "." + body)
    P->>A: POST body<br>Signature: t=…, v1=sig
    A->>A: raw body bytes, |now − t| ≤ 300 s?
    A->>A: compare_digest(sig, HMAC(secret, t.body))?
    A->>S: has the event id been seen?
    S-->>A: no: remember it
    A-->>P: 2xx at once
    A->>A: processing in the background
    Note over P,A: no 2xx: the provider will repeat<br>with the same event id
```

| What it guarantees | By what |
|---|---|
| **authenticity**: it is from someone who knows the secret | HMAC with a secret |
| **integrity**: the body is not changed | HMAC of the **raw bytes** of the body |
| **freshness**: not intercepted yesterday | time in the signed data + a window |
| **uniqueness**: processed once | delivery or event id + storage |

??? question "Think: why does the receiver need both the time and a storage of ids? Is one not enough?"
    Time without storage: within the window (say, 5 minutes) an intercepted request can be repeated as many times as you like. Storage without time: the ids have to be remembered **forever**, because an old request can be repeated a year later. Together they complement each other: time throws away everything old, and the storage remembers ids only for the length of the window.

## Ways to Authenticate a Webhook { #methods }

From the simplest to the most reliable. The main question for each row: what does an attacker get by intercepting **one** request?

| Way | Example | One request intercepted, then what |
|---|---|---|
| a secret in the path `/webhook/<secret>` | old integrations | the secret forever; and it is in proxy and server logs too |
| a secret header | Telegram `X-Telegram-Bot-Api-Secret-Token` | the secret forever: you can send anything |
| HMAC of the body | GitHub `X-Hub-Signature-256` | **the same** request can be repeated; it cannot be changed |
| HMAC of time and body | Stripe `Stripe-Signature: t=…,v1=…`; News Hub | can be repeated only within the time window; with an id storage, not at all |
| an asymmetric signature | Ed25519 / RSA in some providers | the same, but the receiver holds only the public key |
| mTLS, IP allowlist | corporate integrations | an addition, not a replacement for a signature |

The sender chooses: we accept what it can do, and do it as well as possible.

??? question "Think: how do "a secret in the path" and "a secret header" differ from HMAC, if all three are "something the attacker does not know"?"
    In the first two the secret **travels in every request**. Intercept one request and you have the secret and can send any body. With HMAC the request carries only the signature of **this** body: an intercepted request does not let you sign another one. And a secret in the path also settles in the nginx and uvicorn access logs, because they write the whole path.

## Step 1. HMAC of the Body: GitHub Style { #github-style }

Now the same as in plain Python, but inside FastAPI. [`examples/security/webhooks_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/webhooks_demo.py) accepts a webhook in the GitHub format: `X-Hub-Signature-256: sha256=<hex>` and the delivery id `X-GitHub-Delivery`. The script itself imitates the sender through `TestClient`, the secrets are generated at startup.

```python title="webhooks_demo.py (fragment)"
@app.post("/github")
async def github(request: Request) -> dict[str, str]:
    body = await request.body()                                         # RAW bytes, before json
    expected = "sha256=" + hmac_hex(GITHUB_SECRET, body)
    received = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(received.encode(), expected.encode()):
        raise HTTPException(401, detail="підпис не збігається")
    delivery = request.headers.get("X-GitHub-Delivery", "")
    if delivery in seen_deliveries:
        return {"status": "уже оброблено"}                              # 2xx: otherwise the sender will keep repeating
    seen_deliveries.add(delivery)
    processed["github"].append(json.loads(body)["action"])
    return {"status": "ok"}
```

Note: the parameter of the endpoint is `request: Request`, not a Pydantic model. `await request.body()` returns the body as `bytes`, exactly the bytes that came over the network. Why this matters is in [step 2](#raw-body).

```text
--- 1. GitHub-стиль: підпис сирого тіла
   X-Hub-Signature-256: sha256=cc56ad84c514… | довжина 71
   справжній                                  → 200 {'status': 'ok'}
   та сама доставка ще раз (повтор провайдера) → 200 {'status': 'уже оброблено'}
   перехоплений, тіло змінено                 → 401 {'detail': 'підпис не збігається'}
   чужий секрет                               → 401 {'detail': 'підпис не збігається'}
   той самий hex ВЕЛИКИМИ літерами            → 401 {'detail': 'підпис не збігається'}
   перехоплений, новий X-GitHub-Delivery      → 200 {'status': 'ok'}
   оброблено подій: ['opened', 'opened']
```

(In the output, `справжній` is "genuine", `та сама доставка ще раз` "the same delivery once more", `перехоплений` "intercepted", `тіло змінено` "body changed", `чужий секрет` "foreign secret", `ВЕЛИКИМИ літерами` "in UPPERCASE", `оброблено подій` "events processed".)

- **The body cannot be changed without the secret**: the signature will not match.
- **A repeat by the provider** (the same `X-GitHub-Delivery`) gets `200 уже оброблено` ("already processed"). Exactly `2xx`: on `4xx`/`5xx` the provider will keep repeating.
- **The last line is the limit of this format.** The delivery id is not part of the signature, there is no time in the signature. Whoever intercepted a request can repeat it with a new id at any time, and the event will be processed a second time. So the handler of such a webhook must be idempotent by **content** (PR number, payment id in the body), not only by the delivery id.
- **Hex in uppercase** is a different string. Providers send lowercase; if the documentation does not promise the case, compare after `.lower()`.

??? question "Think: the output says `оброблено подій: ['opened', 'opened']`, two entries. Where does the second come from if the provider's repeat was rejected?"
    From the last request, "intercepted, a new `X-GitHub-Delivery`". The attacker took the real body and the real signature and replaced the `X-GitHub-Delivery` header with `delivery-999`. The signature matches, because the delivery id is **not part** of the signed data, and the server has not seen the new id yet. It is the same replay as in line 5 of the plain Python, only slightly disguised.

!!! info "Why HMAC and not sha256(secret + body)"
    SHA-256 is built so that from the value of `sha256(secret + body)` and the length of the secret you can compute `sha256(secret + body + padding + your own)` without the secret (length extension). HMAC, `H(k₁ + H(k₂ + body))`, is protected against this. For signatures use only `hmac.new(secret, data, hashlib.sha256)`.

## Step 2. The Signature Is over the Raw Bytes { #raw-body }

In plain Python we saw that `json.dumps(json.loads(body))` gives other bytes. Here is what this mistake looks like in an endpoint:

```python title="webhooks_demo.py (fragment)"
@app.post("/naive")
async def naive(request: Request) -> dict[str, str]:
    data = await request.json()
    body = json.dumps(data).encode()                                   # "the same data", other bytes
    ...
```

??? question "Think: the sender sent compact JSON without spaces and signed it. What will `/naive` answer?"
    `401`, although the request is genuine:

    ```text
    --- 2. підпис від перезібраного JSON
       підписано компактний JSON                  → 401 {'detail': 'підпис не збігається'}
       підписано json.dumps(...) з пробілами      → 200 {'status': 'ok'}
       json.dumps(json.loads(compact)) == compact: False
    ```

    (`підпис від перезібраного JSON` means "a signature over re-assembled JSON", `з пробілами` "with spaces".)

The sender signs **the bytes it sent**. `json.loads` + `json.dumps` gives the same data but other bytes: spaces, key order, escaping of Cyrillic (`ensure_ascii`). A genuine request got `401`, and it "works" only when the sender happens to format JSON the same way Python does. In FastAPI this means: do **not** declare the body as a Pydantic model in the parameters of a webhook endpoint. Take `await request.body()`, check the signature, and only then `Model.model_validate_json(body)`. As a bonus, a stranger's request does not even reach JSON parsing.

The order, in short: **bytes → signature → parsing**. The Pydantic model does not disappear here, it only moves from the function parameters to the inside, after the check.

## Step 3. Time in the Signature: Stripe Style { #timestamp }

The hole from line 5 remains: an intercepted request can be repeated. So that it cannot be repeated a week later, the time is part of the **signed** data: `HMAC(secret, "<t>." + body)`. Here `t` is a **timestamp**: the number of seconds since 1970-01-01 UTC, as `time.time()` returns. Time in a separate header without a signature gives nothing: it will be swapped.

```python title="webhooks_demo.py (fragment)"
@app.post("/stripe")
async def stripe(request: Request) -> dict[str, str]:
    body = await request.body()
    timestamp, signatures = parse_stripe_header(request.headers.get("Stripe-Signature", ""))
    if abs(time.time() - timestamp) > TOLERANCE:
        raise HTTPException(401, detail=f"підпис старший за {TOLERANCE} с")
    if not stripe_valid(STRIPE_SECRETS, timestamp, signatures, body):
        raise HTTPException(401, detail="підпис не збігається")
    event = json.loads(body)
    if event["id"] in seen_events:
        return {"status": "уже оброблено"}
    seen_events.add(event["id"])
    ...
```

??? question "Think: the attacker has an hour-old request. They see that the server rejects an old `t` and simply put a fresh one into the header. Will it pass?"
    No. `t` is part of the signed data: a new `t` requires a new `v1`, and it is impossible to compute without the secret. See the line "old v1, a fresh t substituted" below:

    ```text
    --- 3. Stripe-стиль: час у підписі, id події
       Stripe-Signature: t=1794455957,v1=66c830ad84…
       справжній                                  → 200 {'status': 'ok'}
       повтор провайдера: новий t, новий підпис   → 200 {'status': 'уже оброблено'}
       перехоплений годину тому                   → 401 {'detail': 'підпис старший за 300 с'}
       старий v1, підставлено свіжий t            → 401 {'detail': 'підпис не збігається'}
       без t                                      → 401 {'detail': 'немає часу в підписі'}
       оброблено подій: ['invoice.paid']
    ```

    (In the output, `повтор провайдера: новий t, новий підпис` is "the provider's repeat: new t, new signature", `перехоплений годину тому` "intercepted an hour ago", `старший за 300 с` "older than 300 s", `старий v1, підставлено свіжий t` "old v1, a fresh t substituted", `без t` "without t", `немає часу в підписі` "no time in the signature".)

- **The time window** (300 s here, like the default of the Stripe library) goes both into the past and into the future: `abs(...)`. Keep the clocks of both sides in sync through NTP.
- **You cannot put a fresh `t` next to an old `v1`**: `t` is signed.
- **A provider's repeat has a new `t` and a new signature** but the same event `id`. So idempotency is by the **event** id, not by the signature: otherwise every repeated delivery would pass as new.
- **The id storage is needed only for the time window** (with a margin): older requests are rejected by the time check. In Redis, `SET key 1 NX EX <2 × window>`; `NX` makes "check and remember" one atomic command.
- **The time is digits only.** `"²".isdigit()` is `True`, but `int("²")` is a `ValueError`; hence `isascii() and isdigit()` (News Hub does it this way too).

??? question "Think: why not simply deduplicate by the signature, since it is unique for every request?"
    Precisely because it is unique. A provider that did not get an answer in time repeats the same event **with a new time**, and therefore with a new signature. By signature the repeat looks like a new event and is processed a second time. The line "the provider's repeat: new t, new signature → already processed" came out right only because the key is `event["id"]`. News Hub once had exactly this mistake ([before → after](#news-hub-replay)).

### Step by Step: Checking a Webhook { #trace }

The requests "intercepted an hour ago" and "genuine" from the output above:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. header and time"]
        direction LR
        a1["await request.body()<br>raw bytes"] --> a2{"t is digits,<br>at least one v1?"}
        a2 -- "yes" --> a3{"|now − t| ≤ 300?"}
        a3 -- "no, 3600 s" --> a4["401 older<br>than 300 s"]
    end
    subgraph S2 ["2. signature"]
        direction LR
        b1["HMAC(secret, t.body)<br>for each key"] --> b2{"compare_digest<br>with any v1?"}
        b2 -- "no" --> b3["401 signature<br>does not match"]
    end
    subgraph S3 ["3. replay and processing"]
        direction LR
        c1["json.loads(body)<br>only now"] --> c2{"event id<br>seen before?"}
        c2 -- "yes" --> c3["200 already processed"]
        c2 -- "no" --> c4["remember the id<br>200 ok, work in the background"]
    end
    S1 -- "yes" --> S2
    S2 -- "yes" --> S3

    class a1,b1,c1 step
    class a2,a3,b2,c2 decision
    class a4,b3 error
    class c3 warning
    class c4 success
```

The order of the steps goes from cheap to expensive: first the check of the format and time (no cryptography), then HMAC, and only after it JSON parsing and a call to the storage.

## Step 4. Secret Rotation { #rotation }

**Rotation** is a planned replacement of a secret with a new one. The secret has to be changed (a leak, a yearly schedule) without downtime. During the transition the receiver accepts **both** keys; Stripe-like providers also send several `v1`, signatures with each active key.

??? question "Think: what happens if Dmytro replaces the secret on the News Hub server, and on the scheduler an hour later?"
    For an hour all genuine requests will get `401`: the server knows only the new key, and the scheduler signs with the old one. Hence the rule: on the receiving side there is a **list** of keys, and the new one is added before the sender switches to it.

```text
--- 4. ротація секрету: два v1 і два ключі на прийомі
   підписано старим (відправник ще не перейшов) → 200 {'status': 'ok'}
   підписано обома                            → 200 {'status': 'ok'}
   старим після завершення ротації            → 401 {'detail': 'підпис не збігається'}
```

(`ротація секрету: два v1 і два ключі на прийомі` means "secret rotation: two v1 and two keys on the receiving side".)

The order: (1) the receiver adds the new key to the list; (2) the sender switches to the new one; (3) after the time window the receiver removes the old one. Any order where one side knows only a key the other does not know is downtime.

## Step 5. A Secret Header: Telegram { #telegram }

Not every provider can sign. Telegram does not sign bodies. `setWebhook(secret_token=...)`, and every update carries the header `X-Telegram-Bot-Api-Secret-Token` with this value (1–256 characters `A-Z a-z 0-9 _ -`).

```python title="webhooks_demo.py (fragment)"
received = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
if received is None or not hmac.compare_digest(received.encode(), TELEGRAM_SECRET.encode()):
    raise HTTPException(401, detail="неправильний секрет")
```

```text
--- 5. Telegram: секретний заголовок
   правильний секрет                          → 200 {'ok': True}
   без заголовка                              → 401 {'detail': 'неправильний секрет'}
   неправильний                               → 401 {'detail': 'неправильний секрет'}
```

(`секретний заголовок` means "secret header", `правильний секрет` "correct secret", `без заголовка` "without the header", `неправильний` "wrong".)

The secret travels with every request, so HTTPS, `compare_digest` and the absence of the secret from URLs and logs are especially important here. Telegram repeats an update for which it did not get a `2xx`; for idempotency there is `update_id`.

??? question "Think: why `received is None or …` and not `compare_digest` straight away?"
    The header may be absent: then `headers.get(...)` returns `None`, and `None.encode()` fails with `AttributeError`, so the client gets `500` instead of `401`. The line "without the header → 401" checks exactly this case.

## Step 6. Answer Fast, Process in the Background { #fast-ack }

The provider waits for an answer for seconds (GitHub, 10 s) and on a timeout repeats the delivery. Heavy processing inside the request means duplicates and extra load. The rule: check, remember the id, answer `2xx`, and put the work into a background task or a queue (`BackgroundTasks`, Celery, Redis). The background task handler is idempotent itself: the same event twice does not create two payments.

| Response | What the provider will do |
|---|---|
| `2xx` | delivered, no repeats |
| `2xx` to a duplicate | that is right: otherwise the repeats will not stop |
| `4xx` to a forgery | for a real provider a `401` is a signal that the keys have drifted apart |
| `5xx`, timeout | repeats later, usually with a growing pause |

??? question "Think: you are tempted to answer a duplicate with `409 Conflict`, that would be "honest". Why is `2xx` better?"
    For the provider any non-`2xx` answer means "delivery failed". It will repeat it, get `409` again, and so on until the attempts run out, and in the provider's log the webhook will be marked as broken. A `2xx` with "already processed" tells the truth in a language the provider understands: the event was received.

## Step 7. If We Send the Webhook { #outgoing }

When our service sends webhooks to clients itself, the roles swap:

- **sign** with HMAC over the time and the raw bytes, a separate secret for each receiver, the event id in the body;
- **retry** with a growing pause and the same id;
- **the receiver's address is a URL from a user**: SSRF in its pure form. The same checks of the connection address, redirects and timeouts ([SSRF Attack Explained: How to Prevent It in Python](ssrf_and_outbound.md)).

!!! tip "Interactive diagram"
    [SSRF and signed webhooks: an allowed and a private address, a correct and a foreign signature](../interactive/ssrf_and_webhook_flow.html){ target=_blank }

## In News Hub { #news-hub }

`POST /api/webhooks/scrape`: an external scheduler starts a collection run. The scheme is like Stripe's, with its own headers and a delivery id like `X-GitHub-Delivery`. The code walkthrough and the results are in [Step 8. Webhook with HMAC Signature](../tutorials/08_security/webhooks.md).

| Idea from this page | `news_hub/webhooks.py`, `api.py` |
|---|---|
| HMAC of time, id and body | `sign`: `HMAC-SHA256(WEBHOOK_SECRET, "<t>.<delivery>." + body)`, headers `X-Webhook-Signature: sha256=…`, `X-Webhook-Timestamp`, `X-Webhook-Delivery` |
| delivery id | `X-Webhook-Delivery` is required: 8–64 characters `[A-Za-z0-9_-]` (`uuid4().hex`); otherwise `401` |
| raw bytes, signature before JSON | `scrape_webhook`: `await request.body()` → `verify_signature` → only then `ScrapeRequest.model_validate_json` |
| time window | `TOLERANCE_SECONDS = 300`, `abs(now - int(timestamp))`, `isascii() and isdigit()` |
| replay | `claim_delivery`: `SET webhook:delivery:<id> <job_id> NX EX 600`; a repeat → `200` with the same job |
| `compare_digest` | in `verify_signature` and `verify_secret_token` |
| fast answer | `202` with a `job_id`, collection in `BackgroundTasks` |
| secret not in the URL, length | `load_webhook_secret`: at least 32 characters, otherwise the application does not start |
| Telegram (step 9) | `POST /api/telegram/webhook` → `verify_secret_token` before parsing the update |

Note the first row: News Hub also signs the delivery id (`"<t>.<delivery>." + body`). This closes the hole of the GitHub format from [step 1](#github-style): you cannot replace `X-Webhook-Delivery` with a new one without the secret.

### Before → After: a Repeat with a New Signature { #news-hub-replay }

**Before.** The replay key was the signature itself: `remember_delivery` did `SET webhook:seen:<signature> NX EX 600` and answered a repeat with `409`. A sender that did not get an answer in time and sent the same event again **with a new time** computed a new signature, and `SET NX` did not recognize it. A check on the old code (fakeredis, three requests with the same body: time `t`, then `t+1` twice):

```text
1794455968 accepted
1794455969 accepted
1794455969 409 цей запит уже отримано (повтор)
```

(`цей запит уже отримано (повтор)` means "this request has already been received (replay)".)

The second line is the same event repeated with a new time: the collection started a second time. Only a byte-for-byte copy was rejected. For news collection this did no harm (`insert_new` skips news already saved), but for an action with consequences (a payment, an email) it would mean a duplicate. And `409` for the copy is a `4xx`, so a third-party provider would keep repeating it.

**After.** The event is identified by the delivery id, and it is signed itself: it cannot be forged or changed without the secret. `claim_delivery` atomically binds the id to the `job_id` of the first delivery; a repeat gets `200` and **the same** job, without a second collection. `409` remains for a rare race: "this delivery is still being processed" (the id is already taken but the job is not created yet). The same check on the new code (one id, time `t−30`, then `t` twice):

```text
1794459632 нове завдання job-1
1794459662 повтор → те саме завдання job-1
1794459662 повтор → те саме завдання job-1
```

(`нове завдання` means "new job", `повтор → те саме завдання` "repeat → the same job".)

This is proved by the tests `test_same_delivery_is_claimed_once` and `test_resent_with_new_timestamp_keeps_delivery_id` (`tests/unit/test_webhooks.py`), `test_exact_replay_returns_same_job` and `test_resent_delivery_with_new_signature_does_not_scrape_twice` (`tests/integration/test_webhooks_api.py`: the first delivery `202`, a repeat `200` with the same `job_id`, a new delivery a new job).

What stayed as it was: **one key.** Rotation is replacing `WEBHOOK_SECRET` on the sender and the receiver at the same time; there is no list of keys.

## Common Mistakes { #mistakes }

| Mistake | Consequence | The right way |
|---|---|---|
| secret in the URL path | the secret is in the nginx, uvicorn, load balancer logs | a signature in a header |
| `received == expected` | guessing the signature character by character through time | `hmac.compare_digest` |
| `sha256(secret + body)` | length extension | `hmac.new(secret, body, sha256)` |
| signature over `json.dumps(json.loads(body))` | genuine requests → `401` | the raw bytes `await request.body()` |
| a Pydantic model in the parameters of a webhook endpoint | the body is parsed before the signature check: a stranger's request gets `422` with a description of the fields, and rubbish is processed before it is known who sent it | `request.body()` → check → `model_validate_json` |
| time in a separate header, not in the signature | replay with a fresh time | time in the signed data |
| no time window | an intercepted request is repeated forever | `abs(now − t) ≤ 300` |
| deduplication by signature when the provider repeats with a new `t` | the event is processed twice | by the event id |
| `4xx`/`5xx` to a duplicate | the provider repeats endlessly | `2xx` "already processed" |
| heavy processing inside the request | timeout → repeat → duplicates | `2xx` at once, the work in the background |
| one key without rotation | changing the secret = downtime | a list of keys on the receiving side |
| `int(timestamp)` without a check | `"²"` → `ValueError` → `500` | `isascii() and isdigit()` |

## Debugging { #debugging }

- **`401 підпис не збігається` ("the signature does not match") on a genuine request.** Compare the bytes: `len(body)` and `hashlib.sha256(body).hexdigest()` at the sender and the receiver. Most often: the body was re-assembled (middleware, a proxy that changes the encoding), the secret has a space or a newline at the end (`.strip()` when loading), a different format of the string to sign (`t.body` versus `t + body`).
- **`401 старший за 300 с` ("older than 300 s") on fresh requests.** The clock: `date -u` on both machines, NTP.
- **Reproduce a request by hand:** compute the signature with the same `sign` function as the sender and send `curl --data-binary @body.json`; it must be `--data-binary`, because `-d` removes newlines.
- **What did the provider send?** The delivery log in the provider's webhook settings (GitHub and Stripe show the body, the headers and our answer) and the "Redeliver" button.

## Security and Limits { #security }

- **A signature proves who sent it, not that the data is true.** The body is untrusted input, like any request: validation with a model, size limits, and for important events a check through the provider's API ("is the invoice really paid?").
- **The webhook secret is a separate one**, apart from the JWT secret and the provider's API key; at least 32 random bytes; only in the environment ([Secrets and Headers](secrets_and_headers.md#weak-secret)).
- **HTTPS is mandatory** even with a signature: the body may contain personal data, and the Telegram secret header can be read on the network without TLS.
- **An allowlist of the provider's IPs** is an extra layer, not a replacement: addresses change, and behind a shared cloud IP anybody can stand.

## Check Yourself { #questions }

1. Why is an HMAC signature better than a secret header?
2. Why is the signature computed over the raw bytes and not over the parsed JSON?
3. Why put the time into the signed data if there is an id storage?
4. Why deduplicate by the event id and not by the signature?
5. What should you return to a repeated delivery of the same webhook, and why?
6. How do you change a webhook secret without downtime?
7. Why in FastAPI is the webhook body not declared as a Pydantic model in the endpoint parameters?
8. What does a signature not protect?
9. Why does an ordinary `sha256(body)` in a header not prove who sent the request?

??? success "Answers"

    1. The secret is not transmitted: an intercepted request does not let you send arbitrary requests, and a changed body will not pass the check.
    2. The sender signed the bytes it sent; re-assembled JSON has other bytes (spaces, key order, escaping), and the signature will not match even for a genuine request.
    3. Without time the storage would have to remember ids forever, and an intercepted request could be repeated with a new delivery id (as in the GitHub format). Time limits the window, the storage repeats inside it.
    4. The provider repeats a delivery with a new time and a new signature but the same event id; by signature the repeat would look like a new event.
    5. `2xx` ("already processed"): on `4xx`/`5xx` the provider will consider the delivery failed and keep repeating.
    6. The receiver accepts both keys, the sender moves to the new one (or signs with both), after the window the old one is removed.
    7. FastAPI parses and validates the body before the endpoint runs, that is, before the signature check: an unsigned request gets `422` with a description of the fields instead of `401`. The right order is raw bytes, signature, then parsing.
    8. The truth of the data (check the data as untrusted input) and confidentiality (you need HTTPS).
    9. There is no secret in a hash: the attacker changes the body and computes a new `sha256` themselves, and the check "the hash matches the body" passes (`webhooks_plain.py`, section 1).

## What's Next { #next }

[Security Headers, Secrets and HTTPS Setup for FastAPI](secrets_and_headers.md): all of this rests on secrets; now, how to generate, store and change them, and what else to set up around the API.

**Sources:** [GitHub — Validating webhook deliveries](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries), [Best practices for using webhooks](https://docs.github.com/en/webhooks/using-webhooks/best-practices-for-using-webhooks); [Stripe — Check the webhook signatures](https://docs.stripe.com/webhooks#verify-events); [Telegram Bot API — setWebhook](https://core.telegram.org/bots/api#setwebhook); [Standard Webhooks](https://www.standardwebhooks.com/); [RFC 2104 — HMAC](https://datatracker.ietf.org/doc/html/rfc2104); Python — [`hmac`](https://docs.python.org/3/library/hmac.html), [`hashlib`](https://docs.python.org/3/library/hashlib.html); [OWASP — REST Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).
