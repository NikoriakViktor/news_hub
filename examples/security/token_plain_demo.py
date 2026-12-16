"""Токен входу на простому Python: base64 + json + hmac — і що з цього робить JWT.

python token_plain_demo.py

Лише стандартна бібліотека (крім останнього розділу, де PyJWT читає наш саморобний токен).
Ключ нижче — демонстраційний, лише для цього прикладу.
"""
import base64
import hashlib
import hmac
import json
import time

DEMO_KEY = b"demo-key-for-this-example-only-32+bytes"


def title(text: str) -> None:
    print(f"--- {text}")


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def to_json(data: dict) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


# ---------------------------------------------------------------------------
title("1. «токен» = ім'я користувача")
sessions = {"olena": "olena"}                     # сервер видав Олені токен "olena"


def who_naive(token: str) -> str | None:
    return sessions.get(token)


print("   токен Олени 'olena'  →", who_naive("olena"))
print("   зловмисник пише 'olena' сам →", who_naive("olena"))


# ---------------------------------------------------------------------------
title("2. підписаний токен: header.payload.signature")


def sign(payload: dict) -> str:
    header = b64(to_json({"alg": "HS256", "typ": "JWT"}))
    body = b64(to_json(payload))
    signature = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{b64(signature)}"


def verify(token: str) -> dict | None:
    header, body, signature = token.split(".")
    expected = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(unb64(signature), expected):
        return None                                # підпис не збігся — токен підроблено
    return json.loads(unb64(body))


token = sign({"sub": "olena", "role": "user"})
print("   токен:", token[:40] + "…", "| частин:", len(token.split(".")))
print("   verify(токен) →", verify(token))

# ---------------------------------------------------------------------------
title("3. payload читає будь-хто, а змінити не може")
header, body, signature = token.split(".")
print("   base64 без ключа →", json.loads(unb64(body)))
forged_body = b64(to_json({"sub": "olena", "role": "admin"}))
print("   role=admin, старий підпис →", verify(f"{header}.{forged_body}.{signature}"))

# ---------------------------------------------------------------------------
title("4. без строку дії токен живе вічно")
old = sign({"sub": "olena", "iat": int(time.time()) - 365 * 24 * 3600})
print("   токен річної давнини →", verify(old) is not None)

# ---------------------------------------------------------------------------
title("5. це і є JWT: PyJWT читає наш саморобний токен")
import jwt  # noqa: E402  — єдиний не-stdlib імпорт, щоб порівняти

print("   jwt.decode(наш токен) →", jwt.decode(token, DEMO_KEY, algorithms=["HS256"]))
print("   jwt.encode(той самий payload) == наш:", jwt.encode({"sub": "olena", "role": "user"}, DEMO_KEY,
                                                            algorithm="HS256") == token)
