"""Сховище новин у пам'яті процесу: словник url → словник новини.

Ендпоінти отримують його через `Depends`; крок 3 замінить клас на базу з тими самими методами.
Мови й джерела в HTML немає — їх доводиться вгадувати з рядка URL (крок 2 розбере URL як слід).
"""
from collections import Counter
from collections.abc import Iterable

LANG_IN_URL = {"uk": "/ukr/", "ru": "/rus/"}


def guess_lang(item: dict) -> str:
    """Мова — за шматком рядка в URL. Наївно: див. «Що болить» наприкінці кроку."""
    return next((lang for lang, part in LANG_IN_URL.items() if part in item["url"]), "")


def guess_source(item: dict) -> str:
    """Домен — третій шматок після split("/"): https: / '' / www.rbc.ua."""
    return item["url"].split("/")[2].removeprefix("www.")


class NewsStore:
    def __init__(self) -> None:
        self._items: dict[str, dict] = {}         # url → новина: той самий url двічі не збережеться

    def add_many(self, items: Iterable[dict]) -> int:
        """Додає лише нові; повертає, скільки додано."""
        saved = 0
        for item in items:
            if item["url"] not in self._items:
                self._items[item["url"]] = item
                saved += 1
        return saved

    def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
             lang: str = "") -> list[dict]:
        found = [item for item in self._items.values()
                 if (not category or item["category"] == category)
                 and (not source or guess_source(item) == source)
                 and (not lang or guess_lang(item) == lang)]
        return found[skip:skip + limit]

    def count(self) -> int:
        return len(self._items)

    def stats(self) -> dict[str, dict[str, int]]:
        """Скільки новин у кожній категорії, мові й джерелі."""
        items = list(self._items.values())
        return {"category": dict(Counter(item["category"] for item in items).most_common()),
                "lang": dict(Counter(guess_lang(item) for item in items).most_common()),
                "source": dict(Counter(guess_source(item) for item in items).most_common())}

    def clear(self) -> int:
        deleted = len(self._items)
        self._items.clear()
        return deleted
