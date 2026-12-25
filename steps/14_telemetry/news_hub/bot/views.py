"""Екрани бота (крок 9): дані з API → текст HTML + кнопки. Без мережі й без aiogram-подій — легко тестувати.

Кожен екран — `Screen(text, markup)`. Handler або надсилає його новим повідомленням, або (натиснута кнопка)
змінює те саме повідомлення (`editMessageText`). Правила тексту — з formatting.py: усе чуже — через `esc`/`link`.
Повідомлення, яке змінюють на місці, не можна розбити на кілька, тому стрічка новин сама влазить у 4096:
картка, що не влізла, переходить на наступну сторінку.

Під заголовком кожної картки — один рядок курсивом: опис від моделі (`brief`), а немає — лід зі стрічки сайту
(`lead`), до 200 символів. Так само в пошуку, «🌐 З мережі» (якщо джерело дає опис), дайджесті й сповіщеннях.
"""
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from ..digest import Digest, DigestItem
from ..sites import GROUPS, site_of
from .client import (AnalyticsOut, AskOut, ChatSettings, DaySummaryOut, EventAnalysisOut, Features, Job, NewsCard, SearchOut, Source, Stats, Subscription,
                     Topic, WebCard)
from .formatting import MAX_MESSAGE, about, esc, link, published_at, relative_time
from .keyboards import Card, Daily, NewsPage, Nav, Scrape, Src, TopicDel, Unsub, back_row, button, markup

MOOD = {"позитивна": "🟢", "нейтральна": "⚪", "негативна": "🔴"}
NEWS_DEFAULT, NEWS_MAX = 5, 10


@dataclass(frozen=True)
class Screen:
    text: str
    markup: InlineKeyboardMarkup | None = None


HELP = (
    "<b>Що я вмію</b>\n\n"
    "📰 <b>Новини</b> — свіжі заголовки українською; та сама подія з кількох сайтів — одна картка; "
    "«Старіші ➡️» гортає далі, цифра відкриває картку; кнопки 🇺🇦 Україна / 🌍 Світ / ₿ Крипто — звідки\n"
    "🌍 <b>Світ</b> — BBC, Guardian, DW, Euronews, Al Jazeera, NPR у перекладі (🇬🇧 — ще без перекладу)\n"
    "🤖 у картці — аналіз моделлю, 🧒 «Поясни простіше»\n"
    "🧭 <b>Дайджест</b> — головне за темами; можна щоранку о 9:00\n"
    "🔎 <b>Пошук</b> — новини з потрібним словом; немає в зібраних — пошукаю в мережі (🌐)\n"
    "💬 <b>Запитати</b> — питання про новини, наприклад «Що з курсом гривні?»\n"
    "🔔 <b>Підписки</b> — напишу сам, щойно з'явиться новина з твоїм словом; або 🎯 тема своїми словами — "
    "одне повідомлення, лише коли є щось саме про неї\n"
    "📊 <b>Статистика</b> — скільки новин, звідки, про що\n\n"
    "Можна й словами: «новини 3», /news 3, /search бюджет, /subscribe &lt;слово&gt;, "
    "/unsubscribe &lt;слово&gt;, /cancel — скасувати введення."
)


def greeting(name: str) -> str:
    return (f"Привіт, <b>{esc(name)}</b>! 👋\n"
            "Я — бот новинного агрегатора news_hub: збираю свіжі новини з українських сайтів, "
            "показую головне й пишу сам, коли з'являється те, що тобі цікаво.\n\n"
            "Кнопки меню — внизу екрана.\n\n" + HELP)


def hint(text: str) -> str:
    shown = text if len(text) <= 40 else text[:39] + "…"
    return (f"🤔 Не зрозумів «{esc(shown)}».\n"
            "Скористайся кнопками внизу або напиши, наприклад: «новини 5», «пошук бюджет» "
            "чи питання зі знаком «?» — «Що з курсом гривні?»")


def mood_line(counts: dict[str, int]) -> str:
    return " · ".join(f"{MOOD.get(mood, '•')} {count}" for mood, count in counts.items())


def when(card: NewsCard, now: datetime | None = None) -> str:
    return relative_time(published_at(card.published_time, card.scraped_at), now)


def more_sources(card: NewsCard) -> str:
    """« · ще 2 джерела» — та сама подія на інших сайтах (одна картка замість трьох)."""
    count = len({item.source for item in card.also} - {card.source}) or len(card.also)
    if not card.also:
        return ""
    return f" · ще {count} {'джерело' if count == 1 else 'джерела' if count < 5 else 'джерел'}"


def flag(card: NewsCard) -> str:
    """🇬🇧 — заголовок англійською: моделі немає, тож світову новину не переклали."""
    return "🇬🇧 " if card.lang == "en" else ""


def card_line(number: int, card: NewsCard, now: datetime | None = None) -> str:
    return (f"<b>{number}.</b> {flag(card)}<b>{link(card.url, card.title)}</b>{about(card.brief, card.lead)}\n"
            f"<i>{esc(card.source)} · {when(card, now)}{more_sources(card)}</i>")


def web_line(number: int, item: WebCard) -> str:
    return (f"<b>{number}.</b> 🌐 {link(item.url, item.title)}{about(None, item.snippet)}\n"
            f"<i>{esc(item.source)} · з мережі</i>")


def group_row(size: int, active: str) -> list[InlineKeyboardButton]:
    """Звідки новини: Україна / Світ / Крипто; натиснута ще раз — уся стрічка."""
    return [button(("• " if key == active else "") + label, NewsPage(offset=0, size=size,
                                                                       group="" if key == active else key))
            for key, label in GROUPS.items()]


def news_page(items: Sequence[NewsCard], offset: int, size: int, topic: str, topics: Sequence[str],
              now: datetime | None = None, group: str = "") -> Screen:
    """Сторінка стрічки. items — до size+1 новин: «зайва» каже, що далі ще є."""
    head = f"<b>{GROUPS[group]}</b>" if group in GROUPS else "📰 <b>Свіжі новини</b>"
    title = head + (f" · 🏷 {esc(topic)}" if topic else "")
    if not items:
        empty = "Новин на цю тему поки немає." if topic else "Новин поки немає — зазирни трохи згодом."
        rows = [[button("✖️ Усі теми", NewsPage(offset=0, size=size, group=group))]] if topic else []
        rows.append(group_row(size, group))
        return Screen(f"{title}\n\n{empty}", markup(rows + [back_row(button(
            "🔄 Оновити", NewsPage(offset=0, size=size, topic=topic, group=group)))]))
    lines: list[str] = []
    shown: list[NewsCard] = []
    for number, card in enumerate(items[:size], offset + 1):
        line = card_line(number, card, now)
        header = f"{title} · {offset + 1}–{offset + len(shown) + 1}"
        if len(header + "\n\n" + "\n\n".join([*lines, line])) > MAX_MESSAGE - 50:
            break
        lines.append(line)
        shown.append(card)
    more = len(items) > len(shown)
    text = f"{title} · {offset + 1}–{offset + len(shown)}\n\n" + "\n\n".join(lines)
    rows = [[button(str(offset + i), Card(act="show", id=card.id, offset=offset, size=size, topic=topic,
                                          group=group))
             for i, card in enumerate(shown, 1)]]
    nav = []
    if offset > 0:
        nav.append(button("⬅️ Новіші", NewsPage(offset=max(offset - size, 0), size=size, topic=topic, group=group)))
    if more:
        nav.append(button("Старіші ➡️", NewsPage(offset=offset + len(shown), size=size, topic=topic, group=group)))
    rows.append(nav)
    rows.append(group_row(size, group))
    if len(topics) >= 2:
        topic_buttons = [button(("• " if name == topic else "🏷 ") + name,
                                NewsPage(offset=0, size=size, topic=name, group=group)) for name in topics[:6]]
        rows += [topic_buttons[i:i + 3] for i in range(0, len(topic_buttons), 3)]
        if topic:
            rows.append([button("✖️ Усі теми", NewsPage(offset=0, size=size, group=group))])
    rows.append(back_row(button("🔄 Оновити", NewsPage(offset=0, size=size, topic=topic, group=group))))
    return Screen(text, markup(rows))


def card_view(card: NewsCard, offset: int, size: int, topic: str, extra: str = "",
              now: datetime | None = None, group: str = "", insight: EventAnalysisOut | None = None) -> Screen:
    """insight — готовий аналіз події (з кешу): одразу суть і «чому важливо», без натискань."""
    lines = [f"{flag(card)}<b>{link(card.url, card.title)}</b>{about(card.brief, card.lead)}",
             f"<i>{esc(card.source)} · {when(card, now)}</i>"]
    if insight is not None and insight.ready and not extra:
        lines += ["", f"🧠 {esc(insight.gist or '')}", f"❗ <b>Чому важливо:</b> {esc(insight.why or '')}"]
    if card.original_title:
        lines.append(f"<i>оригінал: {esc(card.original_title)}</i>")
    if card.summary and card.ai_category and card.sentiment:
        lines += ["", f"🤖 {esc(card.summary)}",
                  f"🏷 {esc(card.ai_category)} · {MOOD.get(card.sentiment, '')} {esc(card.sentiment)}"]
        if card.keywords:
            lines.append("🔑 " + ", ".join(esc(word) for word in card.keywords))
    if card.also:
        # де сайти пишуть по-різному: інший заголовок — показуємо; однаковий — лише назву сайту
        lines += ["", "📰 <b>Інші джерела:</b>"]
        lines += [f"• {esc(item.source)}: {link(item.url, item.title)}" if item.title != card.title
                  else f"• {link(item.url, item.source)}" for item in card.also[:5]]
    if extra:
        lines += ["", extra]
    back = (button("⬅️ До списку", NewsPage(offset=offset, size=size, topic=topic, group=group)) if offset >= 0
            else button("⬅️ Новини", NewsPage(offset=0, size=NEWS_DEFAULT)))

    def act(name: str) -> Card:
        return Card(act=name, id=card.id, offset=offset, size=size, topic=topic, group=group)
    rows = [[button("🤖 Аналіз", act("analyze")), button("🧒 Поясни простіше", act("explain"))],
            [button("🧠 Аналіз події" if len({card.source, *(i.source for i in card.also)}) < 2
                    else "🧠 Аналіз і що кажуть джерела", act("event"))],
            [InlineKeyboardButton(text="🔗 Відкрити", url=card.url)], back_row(back)]
    return Screen("\n".join(lines), markup(rows))


TONE_MARK = {"позитивна": "🟢", "нейтральна": "⚪", "негативна": "🔴"}


def event_text(result: EventAnalysisOut) -> str:
    """Повний аналіз події: суть, чому важливо, кого стосується, що далі (оцінка), тон, хто; і що кажуть джерела."""
    if not result.ready:
        return f"ℹ️ <i>{esc(result.note or '')}</i>"
    lines = ["🧠 <b>Аналіз</b>", f"• <b>Суть:</b> {esc(result.gist or '')}",
             f"• <b>Чому важливо:</b> {esc(result.why or '')}", f"• <b>Кого стосується:</b> {esc(result.who or '')}",
             f"• <b>Що може бути далі</b> <i>(оцінка, не факт)</i>: {esc(result.next or '')}",
             f"• <b>Тон:</b> {TONE_MARK.get(result.tone or '', '')} {esc(result.tone or '')}"]
    if result.actors:
        lines.append("• <b>Хто:</b> " + ", ".join(esc(name) for name in result.actors))
    lines += ["", compare_text(result)]
    return "\n".join(lines)


def compare_text(result: EventAnalysisOut) -> str:
    """«🔍 Що кажуть джерела»: збіг, розбіжності (з назвами джерел), чого ще не видно. Одне джерело — чому немає."""
    if result.compare_note:
        return f"🔍 <i>{esc(result.compare_note)}</i>"
    lines = ["🔍 <b>Що кажуть джерела</b>"]
    if result.agree:
        lines += ["✅ <b>Усі погоджуються:</b>", *(f"• {esc(text)}" for text in result.agree)]
    if result.differ:
        lines += ["↔️ <b>Різниться або лише в деяких:</b>",
                  *(f"• {esc(item.point)} <i>({esc(', '.join(item.sources))})</i>" for item in result.differ)]
    if result.unknown:
        lines += ["❓ <b>Ще невідомо:</b>", *(f"• {esc(text)}" for text in result.unknown)]
    if len(lines) == 1:
        lines.append("<i>Джерела пишуть те саме — розбіжностей не знайдено.</i>")
    return "\n".join(lines)


WEB_NOTE = {
    "failed": "🌐 Пошук у мережі зараз не відповідає — спробуй трохи пізніше.",
    "limited": "🌐 Пошук у мережі — трохи згодом: забагато пошуків за хвилину.",
    "empty": "🌐 У мережі теж нічого не знайшлося.",
}


def search_view(query: str, result: SearchOut, now: datetime | None = None) -> Screen:
    """Результати пошуку: спершу зібрані новини (цифри відкривають картку), далі — з мережі (🌐, посилання)."""
    lines = [f"🔎 <b>Пошук:</b> «{esc(query)}»"]
    lines += [card_line(number, card, now) for number, card in enumerate(result.items, 1)]
    if result.web:
        lines.append("<b>🌐 З мережі</b> — свіжі статті інших сайтів:")
        lines += [web_line(number, item) for number, item in enumerate(result.web, len(result.items) + 1)]
    note = WEB_NOTE.get(result.web_status, "")
    if not result.items and not result.web:
        lines.append("У зібраних новинах нічого не знайшов." + (f"\n{note}" if note else
                                                                  " Спробуй інше слово або коротшу основу: «гривн»."))
    elif note and not result.web:
        lines.append(f"<i>{esc(note)}</i>")
    rows = [[button(str(number), Card(act="show", id=card.id)) for number, card in enumerate(result.items, 1)],
            back_row(button("🔎 Ще пошук", Nav(to="search")))]
    return Screen("\n\n".join(lines), markup(rows))


def digest_item(item: DigestItem, with_summary: bool) -> str:
    if with_summary and item.summary:
        return f"{MOOD.get(item.sentiment or '', '•')} {link(item.url, item.summary)} · <i>{esc(item.source)}</i>"
    return f"• {link(item.url, item.title)} · <i>{esc(item.source)}</i>{about(item.brief, item.lead)}"


# Коли модель не відповіла: людям — коротко й без нутрощів провайдера; подробиці — у лозі API
LLM_DOWN = "🤖 Аналіз зараз недоступний — спробуй за хвилину."
RETRY = "🔄 Спробувати ще"


def retry_view(text: str, retry: CallbackData, back: InlineKeyboardButton | None = None) -> Screen:
    """Збій моделі: зрозуміла фраза й кнопка, що повторює ту саму дію."""
    extra = [back] if back is not None else []
    return Screen(text, markup([[button(RETRY, retry)], back_row(*extra)]))


def digest_view(digest: Digest, settings: ChatSettings | None, note: str = "") -> Screen:
    if not digest.total:
        lines = ["🧭 <b>Дайджест</b>", "", "Новин поки немає — зазирни трохи згодом."]
    elif not digest.analysis:
        lines = ["🧭 <b>Дайджест</b>", "", f"ℹ️ <i>{esc(digest.note or '')}</i>", "", "<b>Свіжі заголовки</b>"]
        lines += [digest_item(item, False) for item in digest.headlines]
    else:
        moods: dict[str, int] = {}
        for group in digest.groups:
            for item in group.items:
                moods[item.sentiment or "?"] = moods.get(item.sentiment or "?", 0) + 1
        lines = [f"🧭 <b>Головне зараз</b> · проаналізовано {digest.analyzed} з {digest.total}"]
        if moods:
            lines.append("Настрій: " + mood_line(dict(sorted(moods.items()))))
        for group in digest.groups:
            lines += ["", f"<b>{esc(group.topic)}</b>"] + [digest_item(item, True) for item in group.items]
        if digest.headlines:
            lines += ["", "<b>Ще без аналізу</b>"] + [digest_item(item, False) for item in digest.headlines]
    if note:
        lines += ["", f"<i>{esc(note)}</i>"]
    rows: list[list[InlineKeyboardButton]] = []
    if settings is not None:
        if settings.digest_enabled:
            rows.append([button(f"🔕 Не надсилати щоранку ({settings.digest_hour}:00)", Daily(on=False))])
        else:
            rows.append([button("⏰ Щодня о 9:00", Daily(on=True, hour=9))])
    rows.append([button("🧠 Аналіз дня", Nav(to="day"))])
    rows.append(back_row(button(RETRY if note else "🔄 Оновити", Nav(to="digest"))))
    return Screen("\n".join(lines), markup(rows))


def day_view(result: DaySummaryOut) -> Screen:
    """«🧠 Аналіз дня»: підсумок моделі (один на день, з кешу) — або чому його немає."""
    lines = ["🧭 <b>Аналітичний підсумок дня</b>", ""]
    if not result.analysis:
        lines.append(f"ℹ️ <i>{esc(result.note or '')}</i>")
    else:
        if result.text:
            lines.append(esc(result.text))
        if result.state:
            lines += ["", "📈 <b>Стан і тренди</b>", esc(result.state)]
        if result.watch:
            lines += ["", "👀 <b>За чим стежити</b> <i>(оцінка)</i>"] + [f"• {esc(item)}" for item in result.watch]
    return Screen("\n".join(lines), markup([back_row(button("⬅️ Дайджест", Nav(to="digest")))]))


def trends_view(data: AnalyticsOut) -> Screen:
    """«📈 Тренди»: індекс настрою інформаційного поля, 3 теми, що зростають, і 3, що спадають."""
    pulse = data.pulse
    lines = ["📈 <b>Тренди сьогодні</b>", f"<i>Стан інформаційного поля за заголовками {data.sources} джерел — "
             "це не соцопитування.</i>", ""]
    if pulse.index is None:
        lines.append(f"🌡 Індекс настрою: замало даних ({pulse.sample} проаналізованих новин)")
    else:
        change = f" ({pulse.change:+d} до вчора)" if pulse.change is not None else ""
        lines.append(f"🌡 Індекс настрою: <b>{pulse.index:+d}</b> з ±100{change} · {pulse.sample} новин")
    if data.base_days < 2:
        lines += ["", "Для трендів потрібно хоча б 2 дні даних — зазирни завтра."]
    else:
        lines += ["", "▲ <b>Зростають</b>"] + ([f"• {esc(t.name)} +{t.delta} п.п." for t in data.rising[:3]] or ["• —"])
        lines += ["", "▼ <b>Спадають</b>"] + ([f"• {esc(t.name)} {t.delta} п.п." for t in data.falling[:3]] or ["• —"])
    return Screen("\n".join(lines), markup([back_row(button("📊 Статистика", Nav(to="stats")))]))


def stats_view(stats: Stats) -> Screen:
    def top(values: dict[str, int], limit: int = 5) -> str:
        return " · ".join(f"{esc(name)} {count}" for name, count in list(values.items())[:limit]) or "—"
    lang_names = {"uk": "українською", "ru": "російською", "en": "англійською"}
    groups: dict[str, int] = {}
    for source, count in stats.source.items():                # звідки: групи реєстру sites.py
        site = site_of(source)
        label = GROUPS[site.group] if site is not None else "інші"
        groups[label] = groups.get(label, 0) + count
    lines = ["📊 <b>Статистика</b>", "", f"Усього новин: <b>{stats.total}</b>",
             "Мови: " + (" · ".join(f"{lang_names.get(k, esc(k))} {v}" for k, v in stats.lang.items()) or "—"),
             "Звідки: " + (" · ".join(f"{esc(k)} {v}" for k, v in groups.items()) or "—"),
             f"Джерела: {top(stats.source, 8)}",
             f"Теми: {top(stats.ai_category)}",
             "Настрій: " + (mood_line(stats.sentiment) or "—")]
    if not stats.ai_category:
        lines += ["", "<i>Теми й настрій з'являться, коли новини проаналізує модель.</i>"]
    return Screen("\n".join(lines), markup([[button("📈 Тренди", Nav(to="trends"))],
                                            back_row(button("🔄 Оновити", Nav(to="stats")))]))


def subscriptions_view(subs: Sequence[Subscription], header: str = "", topics: Sequence[Topic] = ()) -> Screen:
    lines = [header, ""] if header else []
    lines.append("🔔 <b>Підписки</b>")
    if subs:
        lines += ["Напишу сам, щойно з'явиться новина з цими словами:"] + [f"• {esc(s.keyword)}" for s in subs]
    else:
        lines.append("Поки жодної. Натисни «➕ Додати» і напиши слово — наприклад, «бюджет».")
    if topics:
        lines += ["", "🎯 <b>Теми своїми словами</b> — одне повідомлення на тему, лише те, що справді про неї:"]
        lines += [f"• {esc(t.text)}" for t in topics]
    buttons = [button(f"❌ {s.keyword}", Unsub(id=s.id)) for s in subs]
    buttons += [button(f"❌ 🎯 {short(t.text)}", TopicDel(id=t.id)) for t in topics]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows += [[button("➕ Додати", Nav(to="sub_add")), button("➕ Тема своїми словами", Nav(to="topic_add"))],
             back_row()]
    return Screen("\n".join(lines), markup(rows))


def short(text: str, limit: int = 24) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def ask_view(question: str, answer: AskOut, now: datetime | None = None) -> Screen:
    lines = [f"💬 <b>Питання:</b> <i>{esc(question)}</i>", ""]
    if answer.analysis and answer.answer:
        lines.append(esc(answer.answer))
        title = "<b>Джерела</b>"
    else:
        lines.append(f"ℹ️ <i>{esc(answer.note or '')}</i>")
        title = "<b>Ось що знайшов у новинах</b>"
    if answer.sources or answer.web:
        lines += ["", title] + [card_line(n, card, now) for n, card in enumerate(answer.sources, 1)]
        lines += [web_line(n, item) for n, item in enumerate(answer.web, len(answer.sources) + 1)]
        rows = [[button(str(n), Card(act="show", id=card.id)) for n, card in enumerate(answer.sources, 1)]]
    else:
        lines += ["", "У зібраних новинах про це нічого не знайшлося."]
        if note := WEB_NOTE.get(answer.web_status):
            lines.append(f"<i>{esc(note)}</i>")
        rows = []
    return Screen("\n".join(lines), markup(rows + [back_row(button("💬 Ще питання", Nav(to="ask")))]))


def admin_view(features: Features | None = None, status: str = "") -> Screen:
    lines = ["🛠 <b>Адмін</b>"]
    if status:
        lines += ["", status]
    if features is not None:
        lines += ["", "Модель: " + (f"<b>{esc(features.provider or '')}</b>" if features.analysis else "вимкнена")]
    rows = [[button("🔄 Зібрати зараз", Scrape(source="live")), button("📦 Зі знімка", Scrape(source="snapshot"))],
            [button("📡 RSS-джерела", Nav(to="sources"))], back_row()]
    return Screen("\n".join(lines), markup(rows))


def job_status(job: Job) -> str:
    if job.status == "done":
        return f"✅ Зібрано: {job.news_found}, нових: {job.news_saved}"
    if job.status == "failed":
        return f"❌ Збір не вдався: {esc(job.error or '')}"
    return f"⏳ Збираю новини… (задача {esc(job.job_id)})"


def sources_view(sources: Sequence[Source], status: str = "") -> Screen:
    lines = ["📡 <b>RSS-джерела</b>"]
    if status:
        lines += ["", status]
    lines.append("")
    if sources:
        lines += [f"{n}. {link(s.url, s.name)}" for n, s in enumerate(sources, 1)]
    else:
        lines.append("Джерел немає. Збирач за розкладом тоді бере стрічку «Української правди».")
    rows = [[button(f"📥 {n}. {s.name[:20]}", Src(act="fetch", id=s.id)), button("🗑", Src(act="delete", id=s.id))]
            for n, s in enumerate(sources, 1)]
    rows += [[button("➕ Додати джерело", Nav(to="source_add"))], back_row(button("⬅️ Адмін", Nav(to="admin")))]
    return Screen("\n".join(lines), markup(rows))
