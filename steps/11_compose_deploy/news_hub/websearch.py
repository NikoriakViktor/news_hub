"""Пошук у мережі, коли в зібраних новинах замало (крок 9).

Живий випадок: «біткоїн» — «Нічого не знайшов», бо в базі 215 заголовків двох українських сайтів, і жодного
про біткоїн. Тепер, коли локально менше `WEB_THRESHOLD` результатів, API питає безкоштовний пошук новин без
ключа й показує знайдене окремо, з позначкою «🌐 з мережі». У базу ці результати не пишемо: це посилання на
сотні сайтів поза реєстром (sites.py), і їхні заголовки ніхто не перевіряв.

Джерело — RSS пошуку Google Новин (`news.google.com/rss/search?q=…&hl=uk&gl=UA&ceid=UA:uk`): перевірено
живим запитом через `safe_fetch` 10.12.2026 — 99 результатів на «біткоїн», з назвою видання й датою.
GDELT DOC 2.0 перевіряли теж: перший же запит отримав 429 («не частіше одного запиту на 5 секунд»), а повтор
через `safe_fetch` — тайм-аут; для бота, що відповідає за секунди, це ненадійно, тож GDELT не підключено.

Правила ті самі, що для RSS адміна:
- лише через `safe_fetch` (SSRF: публічні IP, перевірка кожного перенаправлення, стеля розміру, тайм-аут);
- кеш у Redis (`WEB_CACHE_TTL`): той самий запит за 10 хвилин не йде в мережу вдруге;
- ліміт на людину — `LIMITS["web"]` (middleware.py), перевіряє ендпоінт перед запитом у мережу.
Збій мережі — не «нічого»: статус `failed`, і бот чесно каже, що мережевий пошук зараз не відповів.

Опис (`snippet`): у RSS пошуку Google Новин `<description>` — не текст статті, а список заголовків скупчення
(«<ol><li><a>заголовок</a> видання…»). Показувати його як опис — видавати чужий заголовок за лід. Тож `snippet` —
лише коли опис — звичайний текст без посилань; у Google Новин його немає, і бот показує лише видання.
"""
import hashlib
import logging
import xml.etree.ElementTree as ET
from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field, ValidationError
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .safe_fetch import DEFAULT_POLICY, FetchError, FetchPolicy, UnsafeURL, safe_fetch
from .lead import make_lead
from .search import fold

logger = logging.getLogger("news_hub")

GOOGLE_NEWS = "https://news.google.com/rss/search"
WEB_THRESHOLD = 3                  # локально менше — шукаємо ще й у мережі
WEB_LIMIT = 5                      # скільки результатів з мережі показувати
WEB_CACHE_TTL = 10 * 60
WEB_POLICY = replace(DEFAULT_POLICY, timeout=8.0, max_bytes=1_000_000)   # бот чекає відповідь — не 10 с

WebStatus = Literal["off", "skipped", "ok", "empty", "failed", "limited"]
FetchText = Callable[[str], Awaitable[str]]


class WebItem(BaseModel):
    """Результат пошуку в мережі: не наша новина — лише заголовок, посилання, видання й час."""
    title: str = Field(description="заголовок без назви видання в кінці")
    url: str = Field(description="посилання Google Новин (перенаправляє на статтю)")
    source: str = Field(description="видання: «Мінфін», «Reuters»")
    published: datetime | None = Field(default=None, description="час публікації (UTC), якщо є")
    snippet: str | None = Field(default=None, description="короткий опис статті, якщо джерело його дає; "
                                                         "у Google Новин — null (там лише список заголовків)")


class WebResult(BaseModel):
    status: WebStatus
    items: list[WebItem] = Field(default_factory=list)


def google_news_url(q: str) -> str:
    return f"{GOOGLE_NEWS}?{urlencode({'q': q, 'hl': 'uk', 'gl': 'UA', 'ceid': 'UA:uk'})}"


def parse_google_news(feed: str, limit: int = WEB_LIMIT) -> list[WebItem]:
    """RSS пошуку Google Новин → результати. «Заголовок - Видання» → заголовок і видання окремо."""
    try:
        root = ET.fromstring(feed)
    except ET.ParseError as error:
        raise ValueError(f"пошкоджений RSS: {error}") from error
    items: list[WebItem] = []
    for item in root.iter("item"):
        title, url = (item.findtext("title") or "").strip(), (item.findtext("link") or "").strip()
        source = (item.findtext("source") or "").strip()
        if not title or not url.startswith("https://"):
            continue
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3].strip()
        try:
            published: datetime | None = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            published = None
        description = item.findtext("description") or ""
        snippet = None if "<a" in description else make_lead(description, title)
        items.append(WebItem(title=title, url=url, source=source or "Google Новини", published=published,
                             snippet=snippet))
        if len(items) >= limit:
            break
    return items


def web_fetcher(policy: FetchPolicy = WEB_POLICY) -> FetchText:
    async def fetch(url: str) -> str:
        return (await safe_fetch(url, policy)).text()
    return fetch


def _key(q: str) -> str:
    return "web:gnews:" + hashlib.sha256(fold(q).strip().encode()).hexdigest()[:32]


async def web_search(q: str, redis: Redis, fetch_text: FetchText, limit: int = WEB_LIMIT) -> WebResult:
    """Пошук у Google Новинах з кешем. Ніколи не кидає виняток мережі — повертає статус."""
    key = _key(q)
    try:
        if (cached := await redis.get(key)) is not None:
            return WebResult.model_validate_json(cached)
    except (RedisError, ValidationError):
        pass
    try:
        items = parse_google_news(await fetch_text(google_news_url(q)), limit)
    except (FetchError, UnsafeURL, ValueError) as error:
        logger.warning("пошук у мережі не вдався: %s", error)
        return WebResult(status="failed")
    result = WebResult(status="ok" if items else "empty", items=items)
    try:
        await redis.set(key, result.model_dump_json(), ex=WEB_CACHE_TTL)
    except RedisError:
        pass
    return result
