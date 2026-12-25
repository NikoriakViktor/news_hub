"""Короткий опис новини без моделі — «лід» (крок 9).

Живий відгук: у стрічці бота лише заголовок, сайт і час — «чому немає короткого опису?». Опис уже є там,
звідки новини приходять, його лише треба не загубити:
- RSS і Atom (pravda.com.ua, BBC, DW, …) — `<description>` / `<summary>`: rss.py читав його і раніше, але в базу
  він не потрапляв. Тепер це `NewsItem.lead` → стовпець `news.lead`;
- сторінки стрічки rbc.ua — лише заголовок і дата (перевірено живою сторінкою 10.12.2026: 144 новини, жодного
  тексту під заголовком). Лід є на сторінці самої статті — `<meta name="description">`; збирач завантажує його
  для нових новин rbc.ua (`fetch_leads`, через `safe_fetch`, зі стелею на збір).

Лід — чужий текст: чистимо від HTML і сутностей, стискаємо пробіли й обрізаємо до `LEAD_MAX` символів по межі
слова. Лід, що лише повторює заголовок, або загальна фраза («Подробиці читайте на сайті») — не лід.
"""
import asyncio
import html
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import replace

from bs4 import BeautifulSoup, Tag

from .safe_fetch import DEFAULT_POLICY, FetchError, FetchPolicy, UnsafeURL, safe_fetch
from .search import fold

logger = logging.getLogger("news_hub")

LEAD_MAX = 200                     # символів ліду в базі й у картці
BRIEF_MAX = 160                    # символів однорядкового опису від моделі (describe.py)
MIN_LEAD = 20                      # коротше — не опис, а уривок
LEAD_FETCH = 10                    # сторінок статей rbc.ua за один збір — не більше
FETCH_CONCURRENCY = 4              # одночасних запитів до сайту — не більше
# Сторінка статті — HTML, а не RSS: інший тип вмісту; решта правил safe_fetch ті самі (публічні IP, стеля, тайм-аут)
ARTICLE_POLICY = replace(DEFAULT_POLICY, content_types=("text/html",), max_bytes=1_000_000, timeout=8.0)
NOT_A_LEAD = ("подробиці читайте", "подробнее читайте", "читайте на сайті", "read more", "continue reading")
SPACES = re.compile(r"\s+")

FetchText = Callable[[str], Awaitable[str]]


def clean_text(raw: str) -> str:
    """HTML → текст: без тегів (абзаци через пробіл, а не «sayThe»), без сутностей, один пробіл між словами."""
    if "<" in raw:
        raw = BeautifulSoup(raw, "html.parser").get_text(" ")
    return SPACES.sub(" ", html.unescape(raw)).strip()


def trim(text: str, limit: int) -> str:
    """Обрізати по межі слова і поставити «…»; коротший текст — як є."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    if " " in cut[limit // 2:]:
        cut = cut[: cut.rfind(" ")]
    return cut.rstrip(" ,;:—-–.") + "…"


def make_lead(raw: str | None, title: str = "") -> str | None:
    """Опис зі стрічки чи сторінки → лід або None (порожньо, повтор заголовка, загальна фраза)."""
    text = clean_text(raw or "")
    if text.endswith(("...", "…")):            # сайт сам обрізав посеред слова («ш...») — відкидаємо уривок
        text = text.rstrip(".…").rsplit(" ", 1)[0].rstrip(" ,;:—-–") + "…"
    if title and fold(text).startswith(fold(title.strip())):
        text = text[len(title.strip()):].lstrip(" .:—-–")
    folded = fold(text)
    if len(text) < MIN_LEAD or folded.rstrip(".…") == fold(title).rstrip(".…") or any(
            phrase in folded for phrase in NOT_A_LEAD):
        return None
    return trim(text, LEAD_MAX)


def meta_description(page: str) -> str | None:
    """Лід зі сторінки статті: <meta name="description">, інакше og:description."""
    soup = BeautifulSoup(page, "html.parser")
    for attr, value in (("name", "description"), ("property", "og:description")):
        tag = soup.find("meta", attrs={attr: value})
        if isinstance(tag, Tag) and (lead := make_lead(str(tag.get("content") or ""))):
            return lead
    return None


def article_fetcher(policy: FetchPolicy = ARTICLE_POLICY) -> FetchText:
    async def fetch(url: str) -> str:
        return (await safe_fetch(url, policy)).text()
    return fetch


async def fetch_leads(urls: Iterable[str], fetch_text: FetchText, limit: int = LEAD_FETCH) -> dict[str, str]:
    """Сторінки статей → {url: лід}. "" — сторінка без опису або не завантажилась: більше не пробуємо.

    Не більше `limit` сторінок і `FETCH_CONCURRENCY` одночасно: чужий сайт — не наш сервер навантаження.
    """
    chosen = list(dict.fromkeys(urls))[:limit]
    gate = asyncio.Semaphore(FETCH_CONCURRENCY)

    async def one(url: str) -> tuple[str, str]:
        async with gate:
            try:
                return url, meta_description(await fetch_text(url)) or ""
            except (FetchError, UnsafeURL, ValueError) as error:
                logger.info("лід %s не завантажено: %s", url, error)
                return url, ""
    return dict(await asyncio.gather(*(one(url) for url in chosen)))
