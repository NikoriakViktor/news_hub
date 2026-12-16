"""Секрет підпису на простому Python: random проти secrets, підпис HMAC слабким ключем і перебір офлайн.

python headers_plain_demo.py — лише стандартна бібліотека, без мережі. Час залежить від машини.
"""
import base64
import hashlib
import hmac
import json
import random
import secrets
import time


def title(text: str) -> None:
    print(f"--- {text}")


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(payload: dict, key: str) -> str:
    """Токен «дані.підпис»: дані — base64 JSON, підпис — HMAC-SHA256 від даних."""
    body = b64(json.dumps(payload).encode())
    signature = b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def verify(token: str, key: str) -> bool:
    body, signature = token.split(".")
    expected = b64(hmac.new(key.encode(), body.encode(), hashlib.sha256).digest())
    return hmac.compare_digest(signature, expected)


# ---------------------------------------------------------------------------
title("1. random — не для секретів: зерно з часу вгадується")
started = int(time.time())
random.seed(started)                                          # «випадковий» ключ, зерно — час старту сервера
key_random = f"{random.getrandbits(128):032x}"
print("   ключ з random:", key_random[:12] + "…")
for guess_seed in range(started - 3600, started + 1):         # зловмисник перебирає останню годину
    random.seed(guess_seed)
    if f"{random.getrandbits(128):032x}" == key_random:
        print(f"   зловмисник відтворив ключ: перебрав {guess_seed - (started - 3600) + 1} зерен за останню годину")
        break

# ---------------------------------------------------------------------------
title("2. підпис слабким ключем і перебір офлайн")
weak = "change-me"
token = sign({"sub": "olena", "role": "user"}, weak)          # один токен, який побачив зловмисник
print("   токен:", token[:30] + "…")
print("   дані без ключа:", json.loads(base64.urlsafe_b64decode(token.split(".")[0] + "==")))
wordlist = ["secret", "password", "admin", "jwt-secret", "change-me", "changeme"] + [f"key{n}" for n in range(20_000)]
start = time.perf_counter()
for n, guess in enumerate(wordlist, 1):
    if verify(token, guess):
        forged = sign({"sub": "olena", "role": "admin"}, guess)
        print(f"   ключ знайдено за {n} спроб ({time.perf_counter() - start:.4f} с): {guess!r}")
        print("   підроблений токен з role=admin проходить перевірку сервера:", verify(forged, weak))
        break

# ---------------------------------------------------------------------------
title("3. скільки спроб на секунду і що дає secrets")
body = token.split(".")[0].encode()
n = 200_000
start = time.perf_counter()
for i in range(n):
    hmac.new(b"guess-%d" % i, body, hashlib.sha256).digest()
per_second = n / (time.perf_counter() - start)
print(f"   HMAC-SHA256 на одному ядрі Python: ≈ {per_second:,.0f} спроб/с")
strong = secrets.token_urlsafe(32)
print(f"   secrets.token_urlsafe(32): {len(strong)} символів, {32 * 8} біт")
years = 2 ** 256 / per_second / (3600 * 24 * 365)
print(f"   перебрати 2**256 ключів з цією швидкістю: ≈ {years:.1e} років")
