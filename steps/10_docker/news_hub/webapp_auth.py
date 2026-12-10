"""Перевірка `initData` Mini App (крок 9) — https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

Telegram відкриває сторінку Mini App і дає їй рядок `initData` (query string: `user=…&auth_date=…&hash=…`).
Сторінка надсилає його нам, а ми перевіряємо підпис — без цього будь-хто назвався б будь-ким:
1. `data_check_string` — усі пари, крім `hash`, відсортовані за ключем, через `\\n`: `auth_date=…\\nuser=…`;
2. `secret_key = HMAC_SHA256(key="WebAppData", msg=BOT_TOKEN)`;
3. `hash == hex(HMAC_SHA256(key=secret_key, msg=data_check_string))` — порівнюємо `compare_digest`;
4. `auth_date` не старший за `max_age` (за замовчуванням доба): старий рядок з журналу чи історії не спрацює.
"""
import hashlib
import hmac
import json
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode

MAX_AGE = 24 * 3600


class InitDataError(ValueError):
    """initData підроблений, неповний або застарілий."""


def _secret(bot_token: str) -> bytes:
    return hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()


def _check_string(pairs: dict[str, str]) -> str:
    return "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()) if key != "hash")


def verify_init_data(init_data: str, bot_token: str, max_age: int = MAX_AGE,
                     now: float | None = None) -> dict[str, Any]:
    """initData → дані користувача Telegram ({"id": …, "first_name": …}). Інакше — InitDataError."""
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.get("hash", "")
    expected = hmac.new(_secret(bot_token), _check_string(pairs).encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(received, expected):
        raise InitDataError("підпис initData не збігається")
    auth_date = pairs.get("auth_date", "")
    if not auth_date.isdecimal() or (now or time.time()) - int(auth_date) > max_age:
        raise InitDataError("initData застарів: відкрий застосунок ще раз")
    try:
        user: dict[str, Any] = json.loads(pairs.get("user", ""))
    except ValueError as error:
        raise InitDataError("в initData немає користувача") from error
    if not isinstance(user, dict) or not isinstance(user.get("id"), int):
        raise InitDataError("в initData немає користувача")
    return user


def sign_init_data(fields: dict[str, str], bot_token: str) -> str:
    """Те, що робить Telegram: підписати initData. Для тестів і двійника (у справжньому житті підписує Telegram)."""
    pairs = dict(fields)
    pairs["hash"] = hmac.new(_secret(bot_token), _check_string(pairs).encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)
