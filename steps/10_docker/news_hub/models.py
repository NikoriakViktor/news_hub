"""Pydantic-модель новини — межа між «сирим» HTML і рештою застосунку.

Рефакторинг кроку 1: замість словника `{"title": ..., "url": ...}` без жодних гарантій —
`NewsItem`, який або перевірений, або не створений (`ValidationError`).
Далі цю модель використовують FastAPI (крок 2), база (крок 3) і LLM (крок 7).

Крок 5: тест конвеєра «парсер → модель» на збереженій розмітці знайшов, що новини з контейнерів
(`<time datetime="2024-05-08T10:30:00">`) модель відхиляла: `published_time` приймав лише «HH:MM».
Покриття гілок знайшло й друге: перевірка `host.endswith("rbc.ua")` пропускала `fakerbc.ua` → `is_rbc_host`.
Крок 6: друге джерело — «Українська правда» (RSS): `is_allowed_host` (rbc.ua, pravda.com.ua, epravda.com.ua),
мова й категорія для URL без /ukr/ — зміни внесено Claude Code за специфікацією, категорію виправлено на рецензії.
Крок 9: дозволені домени — з реєстру sites.py (світові й крипто-стрічки англійською): мова `en`,
`original_title` — оригінальний заголовок, коли `title` — переклад українською.
Крок 9, опис у стрічці: `lead` — опис зі стрічки чи сторінки статті без моделі (lead.py), `brief` — одне речення
від моделі під час збору (describe.py). Обидва необов'язкові: новина без опису — теж новина.
"""
from datetime import datetime, time
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator, model_validator

from .lead import BRIEF_MAX, LEAD_MAX, make_lead
from .parser import RawNews
from .sites import ALLOWED_DOMAINS, Lang, matches_domain, site_of

# Розділ сайту в URL → назва категорії
CATEGORIES: dict[str, str] = {
    "news": "Новини", "economic": "Економіка", "economics": "Економіка",
    "politics": "Політика", "society": "Суспільство", "sport": "Спорт",
    "world": "Світ", "technology": "Технології",
}
# На rbc.ua розділ в адресі — не мова тексту, а навпаки: за /rus/ лежать українські тексти, за /ukr/ —
# російські (знімок стрічки: 162 заголовки зі 162, де мову видно з літер; живий сайт — так само). До кроку 9
# тут було {"ukr": "uk", …}. Лише для rbc.ua: на pravda.com.ua /rus/news/… — справді російська версія.
LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "ru", "rus": "uk"}
SITE_LANGS: dict[str, Literal["uk", "ru"]] = {"ukr": "uk", "rus": "ru"}      # pravda / epravda: як написано
# Літери, які є лише в одній з двох мов: заголовок каже про мову певніше, ніж адреса (крок 9: rbc.ua
# віддав російські заголовки за адресою /ukr/ — і бот показав їх як українські)
UK_ONLY, RU_ONLY = frozenset("іїєґІЇЄҐ"), frozenset("ыэъёЫЭЪЁ")


def lang_of_text(text: str) -> Lang | None:
    """Мова за літерами тексту: яких «своїх» літер більше. None — жодної або порівну (вирішить адреса).

    Більшість, а не «є хоч одна»: українська новина може цитувати російське слово («Лёша»), і навпаки.
    Латиниця без жодної кириличної літери — англійська (світові стрічки); «Bitcoin знову росте» — ні:
    кирилиця є, тож мову вирішують «свої» літери чи адреса.
    """
    uk = sum(ch in UK_ONLY for ch in text)
    ru = sum(ch in RU_ONLY for ch in text)
    if uk == ru:
        cyrillic = any("а" <= ch.lower() <= "я" or ch in UK_ONLY or ch in RU_ONLY for ch in text)
        latin = sum(ch.isascii() and ch.isalpha() for ch in text)
        return "en" if not cyrillic and latin >= 3 else None
    return "uk" if uk > ru else "ru"


def lang_of_url(host: str | None, path: list[str]) -> Lang | None:
    """Мова за адресою — запасний варіант, коли заголовок не каже. None — rbc.ua без розділу мови."""
    rbc = is_rbc_host(host)
    site = site_of(host)
    if site is not None and site.lang == "en":
        return "en"                       # світові стрічки (sites.py): розділ /en/ чи /news/ — не мова
    if path and path[0] in LANGS:
        return (LANGS if rbc else SITE_LANGS)[path[0]]
    return None if rbc else "uk"          # pravda.com.ua / epravda.com.ua без розділу — українською


_matches_domain = matches_domain          # колишня назва (крок 5)


def is_rbc_host(host: str | None) -> bool:
    """rbc.ua або його піддомен (www., auto.) — для POST /api/scrape: лише сторінки rbc.ua, не RSS-джерела."""
    return _matches_domain(host, "rbc.ua") if host else False


def is_allowed_host(host: str | None) -> bool:
    """Джерела, з яких новина може прийти в NewsItem: домени реєстру sites.py (і піддомени)."""
    return any(_matches_domain(host, domain) for domain in ALLOWED_DOMAINS) if host else False


class NewsItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, frozen=True)

    title: str = Field(min_length=10, max_length=300)
    url: HttpUrl
    source: str                      # домен без www: rbc.ua, auto.rbc.ua
    lang: Lang                       # мова title: з літер заголовка; якщо вони не кажуть — з адреси (LANGS, sites)
    category: str                    # з розділу в шляху: /ukr/news/ → «Новини»; світові сайти — з реєстру
    published_time: time | None = None
    original_title: str | None = Field(default=None, max_length=300)   # оригінал, якщо title — переклад
    lead: str | None = Field(default=None, max_length=LEAD_MAX)         # опис зі стрічки, без HTML (lead.py)
    brief: str | None = Field(default=None, max_length=BRIEF_MAX)       # одне речення від моделі (describe.py)

    @model_validator(mode="before")
    @classmethod
    def derive_from_url(cls, data: Any) -> Any:
        """source, lang і category, яких немає в HTML, беремо з URL — розбираючи його, а не рядком."""
        if not isinstance(data, dict) or not isinstance(data.get("url"), str):
            return data
        parts = urlsplit(data["url"])
        path = [segment for segment in parts.path.split("/") if segment]
        derived: dict[str, Any] = {"source": (parts.hostname or "").removeprefix("www.")}
        title = data.get("title")
        lang = (lang_of_text(title) if isinstance(title, str) else None) or lang_of_url(parts.hostname, path)
        if lang is not None:
            derived["lang"] = lang          # текст певніший за адресу; адреса — коли літери не кажуть
        # rbc.ua: /ukr/news/… — розділ другий; pravda.com.ua: /news/2026/09/26/… — перший (рецензія, крок 6:
        # код асистента брав другий сегмент і для правди → категорія «2026», якщо в RSS немає <category>);
        # pravda.com.ua/rus/news/… — розділ мови пропускаємо, інакше категорія «Rus»
        if not is_rbc_host(parts.hostname) and path and path[0] in SITE_LANGS:
            path = path[1:]
        section = path[1] if is_rbc_host(parts.hostname) and len(path) > 1 else (path[0] if path else "")
        if section:
            derived["category"] = CATEGORIES.get(section, section.capitalize())
        merged = derived | {key: value for key, value in data.items() if value not in (None, "")}
        site = site_of(parts.hostname)
        if site is not None and site.category:
            merged["category"] = site.category     # <category> світових стрічок («Show Types», «News») — не тема
        return merged

    @field_validator("published_time", mode="before")
    @classmethod
    def time_from_iso_datetime(cls, value: Any) -> Any:
        """Стрічка дає «14:19», а атрибут <time datetime> — «2024-05-08T10:30:00»: беремо час."""
        if isinstance(value, str) and "T" in value:
            try:
                return datetime.fromisoformat(value).time()
            except ValueError:
                return value                    # хай помилку сформулює сама перевірка поля
        return value

    @field_validator("url")
    @classmethod
    def only_allowed(cls, url: HttpUrl) -> HttpUrl:
        if not is_allowed_host(url.host):
            raise ValueError("очікуємо новину з rbc.ua, pravda.com.ua, epravda.com.ua "
                             "або світового сайту з реєстру (sites.py)")
        return url

    @classmethod
    def from_raw(cls, raw: RawNews) -> "NewsItem":
        """Сирий рядок парсера → модель. Поле datetime — «HH:MM» зі стрічки або ISO з атрибута <time>."""
        data: dict[str, Any] = {"title": raw["title"], "url": raw["url"],
                                "category": raw["category"], "published_time": raw["datetime"]}
        # крок 9: перекладений заголовок світової стрічки — мова й оригінал від збирача (collector.py)
        if lead := make_lead(raw.get("description"), raw["title"]):
            data["lead"] = lead
        if raw.get("original_title"):
            data["original_title"] = raw.get("original_title")
        if raw.get("lang"):
            data["lang"] = raw.get("lang")
        return cls.model_validate(data)


class Rejected(BaseModel):
    """Новина, яку не пропустила перевірка, і чому."""
    raw: RawNews
    errors: list[str]


def validate_news(raw_items: list[RawNews]) -> tuple[list[NewsItem], list[Rejected]]:
    """Розділяє сирі новини на перевірені й відхилені — нічого не губиться мовчки."""
    valid: list[NewsItem] = []
    rejected: list[Rejected] = []
    for raw in raw_items:
        try:
            valid.append(NewsItem.from_raw(raw))
        except ValidationError as error:
            messages = [f"{'.'.join(map(str, e['loc'])) or 'item'}: {e['msg']}" for e in error.errors()]
            rejected.append(Rejected(raw=raw, errors=messages))
    return valid, rejected
