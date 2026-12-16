"""Підписаний webhook кроку 8: секрет у URL (простий Python) → HMAC від часу, id доставки й тіла → API.

python webhook_step_demo.py — WEBHOOK_SECRET генерується тут; застосунок — TestClient, база в пам'яті.
"""
import hashlib
import hmac
import json
import secrets
import time
import uuid

from _step import open_api, title

title("1. Простий Python: секрет у заголовку, порівняння через ==")
SECRET_PLAIN = "s3cr3t-from-env"


def check_v1(headers: dict[str, str]) -> bool:
    return headers.get("X-Secret") == SECRET_PLAIN


captured = {"X-Secret": SECRET_PLAIN}                       # один перехоплений запит
print("перехоплений запит з іншим тілом:", check_v1(captured), "— секрет той самий, тіло будь-яке")

title("2. Простий Python: HMAC від тіла — секрет не передається")
KEY = secrets.token_bytes(32)
body = b'{"source": "snapshot"}'
sig = hmac.new(KEY, body, hashlib.sha256).hexdigest()
print("підпис:", sig[:16] + "…")
for label, data in [("те саме тіло", body), ("змінене тіло", b'{"source": "live"}'),
                    ("інші пробіли", b'{"source":"snapshot"}')]:
    ok = hmac.compare_digest(sig, hmac.new(KEY, data, hashlib.sha256).hexdigest())
    print(f"{label:14} → {ok}")
print("а повтор того самого запиту через добу:", hmac.compare_digest(sig, hmac.new(KEY, body, hashlib.sha256).hexdigest()))

title("3. Крок 8: POST /api/webhooks/scrape")
SECRET = secrets.token_urlsafe(48).encode()
BODY = json.dumps({"source": "snapshot"}).encode()


def signed(body: bytes = BODY, secret: bytes = SECRET, ts: int | None = None,
           delivery: str | None = None) -> dict[str, str]:
    """Відправник: один id на подію; підпис — від часу, id і сирих байтів тіла."""
    ts = int(time.time()) if ts is None else ts
    delivery = delivery or uuid.uuid4().hex
    message = f"{ts}.{delivery}.".encode() + body
    signature = "sha256=" + hmac.new(secret, message, hashlib.sha256).hexdigest()
    return {"X-Webhook-Signature": signature, "X-Webhook-Timestamp": str(ts),
            "X-Webhook-Delivery": delivery, "Content-Type": "application/json"}


def show(label: str, r) -> None:  # type: ignore[no-untyped-def]
    data = r.json()
    if r.status_code in (200, 202):
        print(f"{label:28} → {r.status_code} {data['status']} job_id={data['job_id']}")
    else:
        print(f"{label:28} → {r.status_code} {data['detail']}")


with open_api({"WEBHOOK_SECRET": SECRET.decode()}) as api:
    from news_hub.api import app

    h = signed()
    print("заголовки:", " | ".join(f"{k} = {v[:16] + '…' if k.endswith('Signature') else v}"
                                   for k, v in h.items() if k.startswith("X-")))
    show("підписаний", api.post("/api/webhooks/scrape", content=BODY, headers=h))
    print("   news count:", api.get("/api/news/count").json())
    show("той самий ще раз", api.post("/api/webhooks/scrape", content=BODY, headers=h))
    show("повтор: новий час і підпис", api.post("/api/webhooks/scrape", content=BODY,
                                                 headers=signed(ts=int(time.time()) + 5, delivery=h["X-Webhook-Delivery"])))
    show("нова доставка", api.post("/api/webhooks/scrape", content=BODY, headers=signed()))
    show("змінене тіло", api.post("/api/webhooks/scrape", content=b'{"source": "live"}', headers=signed()))
    forged = {**signed(), "X-Webhook-Delivery": uuid.uuid4().hex}
    show("змінений id доставки", api.post("/api/webhooks/scrape", content=BODY, headers=forged))
    no_id = {k: v for k, v in signed().items() if k != "X-Webhook-Delivery"}
    show("без id доставки", api.post("/api/webhooks/scrape", content=BODY, headers=no_id))
    show("id ../../etc/passwd", api.post("/api/webhooks/scrape", content=BODY, headers=signed(delivery="../../etc/passwd")))
    show("інший порядок пробілів", api.post("/api/webhooks/scrape", content=b'{"source":"snapshot"}', headers=signed()))
    show("без підпису", api.post("/api/webhooks/scrape", content=BODY))
    show("чужий секрет", api.post("/api/webhooks/scrape", content=BODY, headers=signed(secret=b"x" * 48)))
    show("годину тому", api.post("/api/webhooks/scrape", content=BODY, headers=signed(ts=int(time.time()) - 3600)))
    show("через 10 хв", api.post("/api/webhooks/scrape", content=BODY, headers=signed(ts=int(time.time()) + 600)))
    junk = b"{not json"
    r = api.post("/api/webhooks/scrape", content=junk, headers=signed(body=junk))
    print(f"{'підписане сміття':28} → {r.status_code} {r.json()['detail']}")
    unsigned = api.post("/api/webhooks/scrape", content=junk)
    print(f"{'непідписане сміття':28} → {unsigned.status_code} {unsigned.json()['detail']}")
    redis = app.state.redis
    key = f"webhook:delivery:{h['X-Webhook-Delivery']}"
    print(f"ключ доставки: webhook:delivery:{h['X-Webhook-Delivery'][:8]}… =",
          api.portal.call(redis.get, key), "ttl", api.portal.call(redis.ttl, key))

with open_api(clear=("WEBHOOK_SECRET",)) as api:
    show("секрет не задано", api.post("/api/webhooks/scrape", content=BODY, headers=signed()))
