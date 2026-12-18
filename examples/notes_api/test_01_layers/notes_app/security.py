"""Паролі: зберігаємо не пароль, а його хеш Argon2. Перевіряємо — хешуючи введений пароль тією самою сіллю.

    hash_password("Sup3r-secret!")  →  "$argon2id$v=19$m=65536,t=3,p=4$<сіль>$<хеш>"
    verify_password("Sup3r-secret!", той_рядок)  →  True
    verify_password("sup3r-secret!", той_рядок)  →  False

Рядок хешу містить усе для перевірки: алгоритм, налаштування, сіль. Сіль — випадкова для кожного пароля,
тому однаковий пароль у двох людей дає РІЗНІ хеші.

Django — те саме вбудованим: make_password / check_password, формат "pbkdf2_sha256$<ітерації>$<сіль>$<хеш>".
Офіційний туторіал FastAPI радить pwdlib з Argon2 (PasswordHash.recommended()).
"""
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()       # Argon2id з рекомендованими налаштуваннями


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


# ── Крок 2 auth: JWT ─────────────────────────────────────────────────────────
# Токен — три частини через крапку: header.payload.signature (кожна — base64url).
#   payload: {"sub": "olena", "exp": 1766070000}  — ХТО і ДО КОЛИ; читати його може будь-хто
#   signature: підпис payload ключем SECRET_KEY    — змінити payload без ключа не вийде
# Django + DRF: djangorestframework-simplejwt, POST /api/token/ → {"access", "refresh"}.

import os
from datetime import UTC, datetime, timedelta

import jwt

# Ключ підпису: у production — лише зі змінної середовища, ніколи в git.
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-not-for-production-change-me")   # ≥ 32 байти для HS256
ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.environ.get("ACCESS_TOKEN_MINUTES", "30"))

# Хеш, з яким порівнюємо, коли такого користувача НЕМАЄ: відповідь триває стільки ж,
# скільки для неправильного пароля, — за часом не вгадаєш, чи існує ім'я.
DUMMY_HASH = password_hash.hash("dummy-password-for-timing")


def create_access_token(username: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": username, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def read_token(token: str) -> str | None:
    """Ім'я з токена, якщо підпис правильний і час не вийшов; інакше None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])   # перевіряє і підпис, і exp
    except jwt.InvalidTokenError:
        return None
    return payload.get("sub")
