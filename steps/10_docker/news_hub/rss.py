"""Парсер RSS-стрічки «Української правди» (rss.py). Крок 6.

Модуль написав Claude Code (`claude -p`) за специфікацією tests/unit/test_pravda.py і правилами CLAUDE.md;
виправлення після рецензії позначено «Рецензія» (тести — tests/unit/test_pravda_review.py).
Без feedparser: XML розбирає xml.etree зі стандартної бібліотеки, дату — email.utils.

RSS 2.0 (https://www.pravda.com.ua/rss/view_news/): <rss><channel><item> з title, link,
description (іноді в CDATA й з тегом <p>), category, pubDate (RFC 2822, +0300 або GMT).
Як і parser.py, повертає *сирі* рядки — RawNews; перевіряє їх NewsItem (models.py).

Крок 9: світові стрічки (sites.py) — той самий розбір, лише загальніший: `parse_feed` розуміє RSS 2.0,
RSS 1.0 (RDF) і Atom: елементи шукаємо за локальною назвою (без простору імен), посилання — з тексту <link>
чи з атрибута href (Atom), дату — RFC 2822 (pubDate) чи ISO 8601 (dc:date, Atom updated).
`parse_pravda_rss` лишився тим самим іменем — тепер це `parse_feed`.
"""
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from .parser import RawNews

# База часових поясів: у Linux і macOS — системна, у Windows — лише з пакета tzdata (requirements.txt)
KYIV = ZoneInfo("Europe/Kyiv")


def _text(item: ET.Element, tag: str) -> str:
    found = item.find(tag)
    return (found.text or "").strip() if found is not None else ""


def _clean_description(raw: str) -> str:
    """CDATA іноді містить <p>…</p> — лишаємо чистий текст, без тегів.

    Крок 9: абзаци — через пробіл (Guardian: «<p>…say</p><p>Seven…» склеювалось у «saySeven»), пробіли — один.
    """
    return " ".join(BeautifulSoup(raw, "html.parser").get_text(" ").split())


def _local(tag: str) -> str:
    """«{http://www.w3.org/2005/Atom}entry» → «entry»: простори імен різні в RSS 1.0, Atom і dc."""
    return tag.rsplit("}", 1)[-1]


def _child(item: ET.Element, *names: str) -> ET.Element | None:
    """Перший дочірній елемент з однією з назв; без простору імен — першим (у RSS 2.0 є ще atom:link)."""
    found = [child for child in item if _local(child.tag) in names]
    found.sort(key=lambda child: (names.index(_local(child.tag)), "}" in child.tag))
    return found[0] if found else None


def _child_text(item: ET.Element, *names: str) -> str:
    child = _child(item, *names)
    return (child.text or "").strip() if child is not None else ""


def _link(item: ET.Element) -> str:
    for child in item:
        if _local(child.tag) != "link":
            continue
        if (child.text or "").strip():
            return (child.text or "").strip()
        if child.get("href") and child.get("rel", "alternate") == "alternate":     # Atom
            return child.get("href", "")
    return ""


def _any_datetime(value: str) -> str:
    """pubDate (RFC 2822) або dc:date / Atom (ISO 8601) → київський час без поясу."""
    if not value[:4].isdigit():
        return _kyiv_datetime(value)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(KYIV).replace(tzinfo=None).isoformat()


def _kyiv_datetime(pub_date: str) -> str:
    """RFC 2822 (+0300 чи GMT) → місцевий київський час без поясу, як datetime у RawNews rbc.ua.

    Рецензія (крок 6): порожній чи битий pubDate кидав ValueError — і губилася вся стрічка;
    тепер у такої новини просто немає часу. «-0000» дає datetime без поясу — це UTC, а не час сервера.
    """
    try:
        parsed = parsedate_to_datetime(pub_date)
    except (TypeError, ValueError):
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(KYIV).replace(tzinfo=None).isoformat()


def parse_feed(feed: str) -> list[RawNews]:
    """RSS 2.0 / RSS 1.0 / Atom → список сирих новин без дублікатів за url (порядок стрічки)."""
    try:
        root = ET.fromstring(feed)
    except ET.ParseError as error:
        raise ValueError(f"пошкоджений RSS: {error}") from error

    news_list: list[RawNews] = []
    seen_urls: set[str] = set()
    for item in root.iter():
        if _local(item.tag) not in ("item", "entry"):
            continue
        url = _link(item)
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        category = _child(item, "category")
        news_list.append({
            "title": _clean_description(_child_text(item, "title")),        # у Atom заголовок буває з тегами
            "url": url,
            "category": ((category.text or category.get("term") or "").strip() if category is not None else ""),
            "description": _clean_description(_child_text(item, "description", "summary")),
            "datetime": _any_datetime(_child_text(item, "pubDate", "date", "published", "updated")),
        })
    return news_list


def parse_pravda_rss(feed: str) -> list[RawNews]:
    """RSS-стрічка «Української правди» — назва з кроку 6; розбирає `parse_feed`."""
    return parse_feed(feed)
