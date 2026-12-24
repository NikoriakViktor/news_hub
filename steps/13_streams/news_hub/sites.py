"""Реєстр сайтів-джерел (крок 9): звідки новина може прийти — в одному місці.

Раніше дозволені домени були кортежем у models.py: rbc.ua, pravda.com.ua, epravda.com.ua. Тепер додаються
світові й крипто-стрічки, і кожен новий сайт — це не «ще один виняток» у перевірці URL, а запис тут:
домен, назва, мова оригіналу, група (Україна / Світ / Крипто), RSS-стрічка і категорія.
З реєстру беруть: `NewsItem` (чи дозволено домен, мова й категорія за замовчуванням), збирач (які стрічки
читати), API (фільтр `group`) і бот (кнопки «🇺🇦 Україна / 🌍 Світ / ₿ Крипто»).

Стрічки перевірено живим запитом через `safe_fetch` 10.12.2026 (скільки <item> у відповіді): BBC World 39,
The Guardian World 45, DW 13, Euronews 50, Al Jazeera 25, NPR World 10, CoinDesk 25, Cointelegraph 30.
"""
from dataclasses import dataclass
from typing import Literal

Lang = Literal["uk", "ru", "en"]
Group = Literal["ua", "world", "crypto"]
GROUPS: dict[Group, str] = {"ua": "🇺🇦 Україна", "world": "🌍 Світ", "crypto": "₿ Крипто"}


@dataclass(frozen=True)
class Site:
    domain: str                      # без www; піддомени теж належать сайту (auto.rbc.ua)
    name: str                        # як показувати людям
    lang: Lang                       # мова оригіналу — якщо заголовок сам не каже
    group: Group
    feed: str | None = None          # RSS/Atom-стрічка, яку читає збирач (None — збирає парсер сторінок)
    category: str | None = None      # одна категорія на весь сайт; None — з розділу в адресі


SITES: tuple[Site, ...] = (
    Site("rbc.ua", "РБК-Україна", "uk", "ua"),
    Site("pravda.com.ua", "Українська правда", "uk", "ua", "https://www.pravda.com.ua/rss/view_news/"),
    Site("epravda.com.ua", "Економічна правда", "uk", "ua"),
    Site("bbc.co.uk", "BBC News", "en", "world", "https://feeds.bbci.co.uk/news/world/rss.xml", "Світ"),
    Site("bbc.com", "BBC News", "en", "world", None, "Світ"),           # посилання BBC бувають і на .com
    Site("theguardian.com", "The Guardian", "en", "world", "https://www.theguardian.com/world/rss", "Світ"),
    Site("dw.com", "DW", "en", "world", "https://rss.dw.com/xml/rss-en-world", "Світ"),
    Site("euronews.com", "Euronews", "en", "world", "https://www.euronews.com/rss?level=theme&name=news", "Світ"),
    Site("aljazeera.com", "Al Jazeera", "en", "world", "https://www.aljazeera.com/xml/rss/all.xml", "Світ"),
    Site("npr.org", "NPR", "en", "world", "https://feeds.npr.org/1004/rss.xml", "Світ"),
    Site("coindesk.com", "CoinDesk", "en", "crypto", "https://www.coindesk.com/arc/outboundfeeds/rss/", "Крипто"),
    Site("cointelegraph.com", "Cointelegraph", "en", "crypto", "https://cointelegraph.com/rss", "Крипто"),
)

ALLOWED_DOMAINS: tuple[str, ...] = tuple(site.domain for site in SITES)
FOREIGN_FEEDS: tuple[str, ...] = tuple(site.feed for site in SITES if site.group != "ua" and site.feed)


def matches_domain(host: str, domain: str) -> bool:
    # Точний збіг або піддомен — ніколи host.endswith(domain), інакше пройшов би і fakerbc.ua
    return host == domain or host.endswith("." + domain)


def site_of(host: str | None) -> Site | None:
    """Сайт за хостом адреси (www. і піддомени — того самого сайту); None — не з реєстру."""
    if not host:
        return None
    host = host.lower().removeprefix("www.")
    return next((site for site in SITES if matches_domain(host, site.domain)), None)


def domains_of(group: Group) -> list[str]:
    return [site.domain for site in SITES if site.group == group]


def site_name(source: str) -> str:
    """«bbc.co.uk» → «BBC News»; невідоме джерело — як є."""
    site = site_of(source)
    return site.name if site is not None else source
