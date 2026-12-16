"""Хто може стерти новини? Три спроби на простому Python — до FastAPI, JWT і bcrypt.

python plain_auth_demo.py — лише стандартна бібліотека + bcrypt; секрет генерується тут.
"""
import base64
import hashlib
import hmac
import json
import secrets
import time

import bcrypt

from _step import title

NEWS = ["Гривня зміцнилась", "Уряд затвердив бюджет", "Дощі на заході"]

title("1. Без перевірки: будь-хто стирає все")


def delete_all_v1(news: list[str]) -> int:
    deleted = len(news)
    news.clear()
    return deleted


print("видалено:", delete_all_v1(NEWS.copy()))

title("2. Пароль у коді, а «токен» — просто ім'я")
PASSWORD = "change-me"


def login_v2(username: str, password: str) -> str | None:
    return username if password == PASSWORD else None       # токен = ім'я


def delete_all_v2(news: list[str], token: str | None) -> int:
    if token != "admin":
        raise PermissionError("потрібен вхід")
    return delete_all_v1(news)


print("вхід з неправильним паролем:", login_v2("admin", "guess"))
print("а «токен» можна написати самому:", delete_all_v2(NEWS.copy(), "admin"))

title("3. Токен з підписом: дані + HMAC секретом сервера")
SECRET = secrets.token_bytes(32)


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(payload: dict[str, str]) -> str:
    body = b64(json.dumps(payload).encode())
    return body + "." + b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())


def check_token(token: str) -> dict[str, str] | None:
    body, _, signature = token.partition(".")
    expected = b64(hmac.new(SECRET, body.encode(), hashlib.sha256).digest())
    if not hmac.compare_digest(signature, expected):
        return None
    payload: dict[str, str] = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    return payload


good = make_token({"sub": "admin", "role": "admin"})
print("справжній токен:", good[:24] + "…", "→", check_token(good))
body, _, signature = good.partition(".")
forged_body = b64(json.dumps({"sub": "hacker", "role": "admin"}).encode())
print("змінене тіло, старий підпис →", check_token(forged_body + "." + signature))
print("payload читає будь-хто:", base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode())

title("4. Як зберігати пароль: sha256 проти bcrypt")
t = time.perf_counter()
for _ in range(100_000):
    hashlib.sha256(b"guess").hexdigest()
print(f"sha256: 100 000 спроб за {time.perf_counter() - t:.2f} с")
h = bcrypt.hashpw(b"secret-password", bcrypt.gensalt(12))
t = time.perf_counter()
bcrypt.checkpw(b"guess", h)
print(f"bcrypt (12 раундів): 1 спроба за {time.perf_counter() - t:.2f} с")
