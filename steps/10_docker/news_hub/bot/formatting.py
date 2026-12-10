"""Текст для Telegram у режимі parse_mode=HTML. Крок 9.

Основа — `app/utils/text.py` і `app/utils/formatter.py` стартового шаблону бота (`escape_html`,
`split_long_message`). Рефакторинг:
- **усе**, що прийшло ззовні (ім'я користувача, заголовок новини, ключове слово), екранується перед тим,
  як потрапити в HTML: Telegram відхиляє повідомлення з «<» чи «&» поза тегом — і бот мовчить;
- адреса в `<a href="…">` — з екрануванням лапок (`quote=True`);
- довге повідомлення ділиться по **рядках**, а не кожні N символів: розріз посеред `<b>…</b>` чи `&amp;`
  дав би дві невалідні частини. Кожен рядок ми складаємо самі — він завжди цілий HTML.
Крок 9, опис у стрічці: `about` — рядок опису під заголовком.
Крок 9, бот-фронтенд: час новини людською мовою («15 хв тому», за Києвом) — `published_at`, `relative_time`.
"""
import html
import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from ..lead import LEAD_MAX, trim

MAX_MESSAGE = 4096          # ліміт Telegram на текст одного повідомлення


def esc(text: str) -> str:
    """Текст → безпечний для HTML Telegram: & < > (лапки поза атрибутом не потрібні)."""
    return html.escape(text, quote=False)


def link(url: str, title: str) -> str:
    return f'<a href="{html.escape(url, quote=True)}">{esc(title)}</a>'


def split_message(lines: list[str], limit: int = MAX_MESSAGE) -> list[str]:
    """Рядки → частини ≤ limit, розріз лише між рядками. Рядок, довший за limit, обрізається як текст."""
    parts: list[str] = []
    current = ""
    for line in lines:
        if len(line) > limit:
            line = line[: limit - 1] + "…"          # лише для рядків без розмітки (ми їх такими не складаємо)
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current:
        parts.append(current)
    return parts


KEYWORD = re.compile(r"^[\w'’-]{2,40}$")
WORD = re.compile(r"[\w'’-]+")


def normalize_keyword(raw: str) -> str | None:
    """Одне слово 2–40 символів (літери, цифри, апостроф, дефіс), без регістру; інакше None."""
    word = raw.strip().casefold()
    return word if KEYWORD.fullmatch(word) else None


def matches(keyword: str, title: str) -> bool:
    """Слово заголовка ПОЧИНАЄТЬСЯ з ключового: «бюджет» знаходить «бюджету», але не «наддбюджет».

    Українська змінює закінчення, тож точний збіг слова пропускав би більшість новин, а пошук підрядка
    будь-де («рада» в «зрада») давав би хибні збіги.
    """
    return any(word.startswith(keyword) for word in WORD.findall(title.casefold()))


KYIV = ZoneInfo("Europe/Kyiv")


def published_at(published: time | None, scraped_at: datetime) -> datetime:
    """Коли вийшла новина (Київ). Стрічка дає лише «14:19» без дати — дату беремо з часу збору.

    14:19 пізніше за час збору (зібрали о 00:05, новина вчорашня, 23:50) → це вчора. Немає часу — час збору.
    """
    scraped = (scraped_at if scraped_at.tzinfo else scraped_at.replace(tzinfo=timezone.utc)).astimezone(KYIV)
    if published is None:
        return scraped
    moment = datetime.combine(scraped.date(), published, tzinfo=KYIV)
    return moment - timedelta(days=1) if moment > scraped + timedelta(minutes=5) else moment


def relative_time(moment: datetime, now: datetime | None = None) -> str:
    """«щойно», «15 хв тому», «3 год тому», «вчора, 21:40», «08.12, 09:15» — за Києвом."""
    now = (now or datetime.now(timezone.utc)).astimezone(KYIV)
    local = moment.astimezone(KYIV)
    minutes = int((now - local).total_seconds() // 60)
    if minutes < 1:
        return "щойно"
    if minutes < 60:
        return f"{minutes} хв тому"
    if minutes < 12 * 60 and local.date() == now.date():
        return f"{minutes // 60} год тому"
    if local.date() == now.date():
        return f"сьогодні, {local:%H:%M}"
    if local.date() == now.date() - timedelta(days=1):
        return f"вчора, {local:%H:%M}"
    return f"{local:%d.%m}, {local:%H:%M}"


def kyiv_today(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(KYIV).date()


def about(brief: str | None, lead: str | None) -> str:
    """Рядок опису під заголовком (курсивом): від моделі, інакше зі стрічки сайту; немає — порожньо."""
    text = brief or lead
    return f"\n<i>{esc(trim(text, LEAD_MAX))}</i>" if text else ""
