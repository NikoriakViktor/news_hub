"""Штовхнути розклад News Hub: підписаний `POST /api/webhooks/tick`. Крок 15. Лише стандартна бібліотека.

    NEWS_HUB_URL=https://… WEBHOOK_SECRET=… python scripts/tick.py

Код виходу 0 — усі задачі без помилок; 1 — помилка задачі, сервера чи мережі (cron і GitHub Actions це покажуть).
"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

# Типовий User-Agent urllib захист перед хмарою відкидає: 403, error 1010
USER_AGENT = "news-hub-tick/1.0"
TIMEOUT = 300           # перший запит ще й будить застосунок, а збір обходить десятки сайтів


def signed_request(base_url: str, secret: str) -> urllib.request.Request:
    timestamp, delivery, body = str(int(time.time())), uuid.uuid4().hex, b""
    signature = hmac.new(secret.encode(), f"{timestamp}.{delivery}.".encode() + body, hashlib.sha256).hexdigest()
    return urllib.request.Request(f"{base_url.rstrip('/')}/api/webhooks/tick", data=body, method="POST", headers={
        "User-Agent": USER_AGENT, "X-Webhook-Timestamp": timestamp, "X-Webhook-Delivery": delivery,
        "X-Webhook-Signature": f"sha256={signature}"})


def main() -> int:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(signed_request(os.environ["NEWS_HUB_URL"], os.environ["WEBHOOK_SECRET"]),
                                    timeout=TIMEOUT) as response:
            tasks: dict[str, bool] = json.load(response)["tasks"]
    except urllib.error.HTTPError as error:
        print(f"сервер відповів {error.code}: {error.read(300).decode(errors='replace')}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"не вдалося дістатися сервера: {error}", file=sys.stderr)
        return 1
    print(f"{time.monotonic() - started:.1f} с · " + (", ".join(f"{name}: {'гаразд' if fine else 'помилка'}"
                                                                for name, fine in tasks.items()) or "задач немає"))
    return 0 if all(tasks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
