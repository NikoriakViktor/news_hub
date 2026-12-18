"""Паролі й токени — чисті функції: ні сервера, ні бази."""
from datetime import UTC, datetime, timedelta

import jwt

from notes_app.security import ALGORITHM, SECRET_KEY, create_access_token, hash_password, read_token, verify_password


def test_hash_is_not_password_and_salted() -> None:
    first, second = hash_password("Sup3r-secret!"), hash_password("Sup3r-secret!")
    assert first.startswith("$argon2id$")
    assert "Sup3r-secret!" not in first
    assert first != second                                     # сіль випадкова


def test_verify_password() -> None:
    hashed = hash_password("Sup3r-secret!")
    assert verify_password("Sup3r-secret!", hashed)
    assert not verify_password("sup3r-secret!", hashed)


def test_token_round_trip() -> None:
    assert read_token(create_access_token("olena")) == "olena"


def test_bad_tokens_give_none() -> None:
    past = datetime.now(UTC) - timedelta(seconds=1)
    expired = jwt.encode({"sub": "olena", "exp": past}, SECRET_KEY, algorithm=ALGORITHM)
    foreign = jwt.encode({"sub": "olena"}, "зовсім інший ключ підпису, теж довгий", algorithm=ALGORITHM)
    assert read_token(expired) is None
    assert read_token(foreign) is None
    assert read_token("not.a.token") is None
