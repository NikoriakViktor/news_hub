"""Перевірки без pytest: лише assert і print. Сторінка «Основи pytest», розділ «Спершу — простий Python».

python demos/plain_checks.py          # правильна функція
python demos/plain_checks.py broken   # «спрощена» функція: round замість math.ceil
"""
import math
import sys


def reading_time(text: str, wpm: int = 200) -> int:
    """Хвилини читання, округлені вгору."""
    if wpm <= 0:
        raise ValueError(f"wpm має бути додатним, а маємо {wpm}")
    return math.ceil(len(text.split()) / wpm)


def reading_time_round(text: str, wpm: int = 200) -> int:
    """«Спрощення»: round замість округлення вгору."""
    return round(len(text.split()) / wpm)


def words(n: int) -> str:
    return "слово " * n


def check(fn) -> None:  # type: ignore[no-untyped-def]
    assert fn(words(200)) == 1
    print("  200 слів  → 1 хв: ok")
    assert fn(words(400)) == 2
    print("  400 слів  → 2 хв: ok")
    assert fn(words(1)) == 1
    print("  1 слово   → 1 хв: ok")
    assert fn(words(201)) == 2
    print("  201 слово → 2 хв: ok")


fn = reading_time_round if "broken" in sys.argv else reading_time
print(f"перевіряю {fn.__name__}")
check(fn)
print("усі перевірки пройшли")
