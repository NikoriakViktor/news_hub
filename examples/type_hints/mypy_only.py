"""Помилки, які бачить лише mypy: python mypy_only.py пройде, mypy --strict mypy_only.py — ні.

    mypy --strict mypy_only.py
"""
from typing import Annotated, Literal, Protocol

from pydantic import Field
from typing_extensions import TypedDict

Priority = Literal["low", "normal", "high"]


class Point(TypedDict):
    x: int
    y: int


class Notifier(Protocol):
    def send(self, text: str) -> None: ...


class EmailNotifier:
    def send(self, text: str, to: str) -> None:      # зайвий обов'язковий параметр — уже не Notifier
        print(f"{to}: {text}")


def notify(notifier: Notifier) -> None:
    notifier.send("готово")


def set_priority(priority: Priority) -> None:
    print("priority:", priority)


def first_letter(name: str | None) -> str:
    return name[0]                                   # name може бути None


def label(priority: Priority) -> str:
    if priority == "low":
        return "колись"
    elif priority == "normal":
        return "звичайна"
    # "high" забули: функція поверне None


Title = Annotated[str, Field(min_length=1)]
bad_title: Title = 42                                # для mypy Annotated[str, ...] — просто str; Field тут нічого не перевіряє


def shout(title: Title) -> str:
    return title.upper()


point: Point = {"x": 1, "yy": 2}                     # одруківка в ключі
set_priority("urgent")                               # не з Literal
print("рантайм пройшов до кінця:", point, label("high"))
notify(EmailNotifier())                              # падає лише тут, у рантаймі: TypeError
