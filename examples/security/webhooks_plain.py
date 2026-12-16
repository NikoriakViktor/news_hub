"""Підпис webhook на чистому Python: hashlib, hmac, json, time — без FastAPI.

python webhooks_plain.py

Ключ тут навчальний і сталий, щоб вивід можна було повторити. Справжній секрет — лише з `secrets`.
"""
import hashlib
import hmac
import json

SECRET = b"demo-key-not-for-production"          # знають лише відправник і ми


def sign(secret: bytes, body: bytes) -> str:
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def verify(secret: bytes, body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(secret, body), signature)


def title(text: str) -> None:
    print(f"--- {text}")


title("1. звичайний хеш — не підпис: його рахує будь-хто")
body = b'{"event":"scrape","pages":3}'
print("   sha256(body)       :", hashlib.sha256(body).hexdigest()[:32] + "…")
forged = b'{"event":"scrape","pages":999}'
print("   зловмисник змінив тіло і сам порахував sha256:", hashlib.sha256(forged).hexdigest()[:32] + "…")
forged_hash = hashlib.sha256(forged).hexdigest()                       # надіслано разом з підробленим тілом
print("   перевірка «хеш збігається з тілом» для підробки:", hashlib.sha256(forged).hexdigest() == forged_hash)

title("2. HMAC: хеш, змішаний із секретом")
signature = sign(SECRET, body)
print("   HMAC-SHA256(secret, body):", signature[:32] + "…", "| довжина hex:", len(signature))
print("   отримувач перевіряє той самий body :", verify(SECRET, body, signature))

title("3. зміна одного байта і чужий ключ")
tampered = body.replace(b"3", b"4")
print("   тіло:", tampered.decode(), "→", verify(SECRET, tampered, signature))
print("   зловмисник підписав своїм ключем   →", verify(SECRET, forged, sign(b"attacker-guess", forged)))

title("4. ті самі дані — інші байти")
rebuilt = json.dumps(json.loads(body)).encode()
print("   надіслано :", body.decode())
print("   перезібрано:", rebuilt.decode())
print("   байти однакові:", body == rebuilt, "| підпис сходиться:", verify(SECRET, rebuilt, signature))

title("5. повтор: перехоплений запит через добу")
print("   той самий body і той самий підпис  →", verify(SECRET, body, signature), "(підпис не знає, КОЛИ його зроблено)")

title("6. == і compare_digest дають однакову відповідь")
print("   ==             :", sign(SECRET, body) == signature, "| compare_digest:", hmac.compare_digest(sign(SECRET, body), signature))
