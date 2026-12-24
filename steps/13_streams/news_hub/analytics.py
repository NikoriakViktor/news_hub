"""«📊 Аналітика»: стан інформаційного поля з того, що вже лежить у базі — без виклику моделі.

Чесно про те, що міряємо: це **порядок денний новин** (заголовки й аналіз новин зібраних джерел), а не думка людей.
Тому — «Стан інформаційного поля», «за заголовками N джерел, це не соцопитування».

Період: `today` — від опівночі за Києвом; `7d` — останні 7 днів (сьогодні + 6 попередніх). «База» для порівняння —
до 7 днів перед періодом, лише дні, коли новини взагалі були (сервіс міг ще не працювати).

- **пульс** — індекс настрою: (позитивні − негативні) / проаналізовані × 100, від −100 до +100; менше MIN_SAMPLE
  проаналізованих — «замало даних», а не число; зміна до попереднього періоду; Україна / Світ / Крипто; лінія 7 днів;
- **тренди** — теми й ключові слова, чия ЧАСТКА новин за період більша (менша) за середню денну частку в базі, у
  відсоткових пунктах. Частки, а не кількість: «сьогодні» ще не скінчилось. Поріг MIN_TREND новин — щоб шум не
  називати трендом; «нове в порядку денному» — ключові слова, яких у базі не було зовсім;
- **що турбує / що дає надію** — теми з найбільшою кількістю негативних (позитивних) новин, з прикладами;
- теми, тон за темою й групою сайтів, згадки (ключові слова аналізу), порядок денний «Україна vs світ», години.

Як рахуємо: один SELECT новин за період + базу, далі — по днях у Python (`DayStats`). Минулі дні беремо зі знімків
`analytics_days`, якщо вони є (їх пише збирач раз на день, `save_snapshots`): тож лінії трендів переживають чистку
старих новин.
"""
from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .sites import Group, site_name, site_of
from .tables import AnalyticsDayRow, NewsRow

KYIV = ZoneInfo("Europe/Kyiv")
Period = Literal["today", "7d"]
POSITIVE, NEUTRAL, NEGATIVE = "позитивна", "нейтральна", "негативна"
GROUP_NAMES: dict[Group, str] = {"ua": "Україна", "world": "Світ", "crypto": "Крипто"}
BASE_DAYS = 7
SERIES_DAYS = 7               # лінії (sparkline): останні 7 днів
MIN_SAMPLE = 10               # проаналізованих новин для індексу настрою
MIN_TREND = 3                 # новин теми / слова, щоб назвати це трендом
MIN_DAYS = 2                  # днів даних у базі, щоб порівнювати
KEYWORDS_PER_DAY = 200        # у знімок дня — лише найчастіші слова


# --- один день ------------------------------------------------------------------------------------------------

class DayStats(BaseModel):
    """Цифри одного дня (за Києвом) — і для підрахунку, і для знімка в analytics_days."""
    day: date
    total: int = 0
    tones: dict[str, int] = Field(default_factory=dict)                     # тон → новин
    topics: dict[str, int] = Field(default_factory=dict)                    # тема → новин (проаналізовані)
    topic_tones: dict[str, dict[str, int]] = Field(default_factory=dict)    # тема → тон → новин
    group_tones: dict[str, dict[str, int]] = Field(default_factory=dict)    # Україна / Світ / Крипто → тон → новин
    keywords: dict[str, int] = Field(default_factory=dict)                  # слово (як написано найчастіше) → новин
    hours: list[int] = Field(default_factory=lambda: [0] * 24)


def kyiv_day(moment: datetime) -> date:
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)   # SQLite: без поясу = UTC
    return aware.astimezone(KYIV).date()


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(0), KYIV).astimezone(timezone.utc)


def day_stats(day: date, rows: Iterable[NewsRow]) -> DayStats:
    stats = DayStats(day=day)
    words: Counter[str] = Counter()
    spelling: dict[str, Counter[str]] = {}
    for row in rows:
        stats.total += 1
        aware = row.scraped_at if row.scraped_at.tzinfo is not None else row.scraped_at.replace(tzinfo=timezone.utc)
        stats.hours[aware.astimezone(KYIV).hour] += 1
        if row.sentiment:
            stats.tones[row.sentiment] = stats.tones.get(row.sentiment, 0) + 1
            site = site_of(row.source)
            if site is not None:
                group = stats.group_tones.setdefault(GROUP_NAMES[site.group], {})
                group[row.sentiment] = group.get(row.sentiment, 0) + 1
        if row.ai_category:
            stats.topics[row.ai_category] = stats.topics.get(row.ai_category, 0) + 1
            if row.sentiment:
                tones = stats.topic_tones.setdefault(row.ai_category, {})
                tones[row.sentiment] = tones.get(row.sentiment, 0) + 1
        for word in dict.fromkeys(str(w).strip() for w in row.keywords or [] if str(w).strip()):
            words[word.casefold()] += 1
            spelling.setdefault(word.casefold(), Counter())[word] += 1
    stats.keywords = {spelling[key].most_common(1)[0][0]: count
                      for key, count in sorted(words.items(), key=lambda item: (-item[1], item[0]))[:KEYWORDS_PER_DAY]}
    return stats


def merge(days: Sequence[DayStats]) -> DayStats:
    """Кілька днів → одна сума (для періоду «7 днів» і для бази)."""
    total = DayStats(day=days[-1].day if days else date.today())
    for stats in days:
        total.total += stats.total
        total.hours = [a + b for a, b in zip(total.hours, stats.hours, strict=True)]
        for name, value in stats.tones.items():
            total.tones[name] = total.tones.get(name, 0) + value
        for name, value in stats.topics.items():
            total.topics[name] = total.topics.get(name, 0) + value
        for name, value in stats.keywords.items():
            total.keywords[name] = total.keywords.get(name, 0) + value
        for target, source in ((total.topic_tones, stats.topic_tones), (total.group_tones, stats.group_tones)):
            for name, tones in source.items():
                bucket = target.setdefault(name, {})
                for tone, value in tones.items():
                    bucket[tone] = bucket.get(tone, 0) + value
    return total


# --- відповідь ------------------------------------------------------------------------------------------------

class Count(BaseModel):
    name: str
    count: int
    share: float = Field(description="частка від 0 до 1")


class Tone(BaseModel):
    name: str = Field(description="тема або група сайтів")
    positive: int
    neutral: int
    negative: int
    total: int


class DayPoint(BaseModel):
    day: date
    index: int | None = Field(description="індекс настрою дня; null — замало даних")
    sample: int = Field(description="проаналізованих новин з тоном")


class GroupPulse(BaseModel):
    name: str
    index: int | None
    sample: int


class Pulse(BaseModel):
    index: int | None = Field(description="(позитивні − негативні) / проаналізовані × 100; null — замало даних")
    sample: int = Field(description="на скількох проаналізованих новинах")
    previous: int | None = Field(description="індекс попереднього періоду (вчора / попередні 7 днів)")
    change: int | None = Field(description="index − previous")
    groups: list[GroupPulse]
    series: list[DayPoint] = Field(description="останні 7 днів")


class Trend(BaseModel):
    name: str
    kind: Literal["topic", "keyword"]
    count: int = Field(description="новин за період")
    share: float = Field(description="частка новин періоду, 0–1")
    base_share: float = Field(description="середня денна частка в базі, 0–1")
    delta: float = Field(description="зміна частки, відсоткові пункти")
    series: list[int] = Field(description="новин за кожен з останніх 7 днів")


class Example(BaseModel):
    news_id: int
    event_id: int
    title: str
    url: str


class Mood(BaseModel):
    topic: str
    count: int = Field(description="новин цього тону в темі")
    share: float = Field(description="частка цього тону серед новин теми з тоном")
    examples: list[Example]


class Agenda(BaseModel):
    both: int = Field(description="подій, про які пишуть і українські, і світові медіа")
    ua_only: int = Field(description="лише українські")
    world_only: int = Field(description="лише світові")


class Analytics(BaseModel):
    period: Period
    start: datetime = Field(description="початок періоду (UTC)")
    end: datetime = Field(description="кінець періоду (UTC)")
    total: int = Field(description="новин за період")
    analyzed: int = Field(description="з них проаналізовано моделлю (є тема й тон)")
    sources: int = Field(description="різних джерел за період")
    base_days: int = Field(description="днів даних у базі для порівняння; менше 2 — трендів немає")
    pulse: Pulse
    rising: list[Trend]
    falling: list[Trend]
    new_terms: list[Trend] = Field(description="ключові слова, яких у базі не було")
    worries: list[Mood] = Field(description="що турбує: теми з найбільшою кількістю негативних новин")
    hopes: list[Mood] = Field(description="що дає надію: теми з найбільшою кількістю позитивних новин")
    topics: list[Count]
    tone_by_topic: list[Tone]
    tone_by_group: list[Tone]
    mentions: list[Count] = Field(description="найчастіші ключові слова аналізу")
    agenda: Agenda
    hours: list[int] = Field(description="24 числа: новин за кожну годину доби за Києвом")


# --- підрахунок -----------------------------------------------------------------------------------------------

def share(count: int, total: int) -> float:
    return round(count / total, 4) if total else 0.0


def mood_index(tones: dict[str, int], minimum: int = MIN_SAMPLE) -> int | None:
    """(позитивні − негативні) / усі з тоном × 100; менше minimum — None («замало даних»)."""
    sample = sum(tones.get(tone, 0) for tone in (POSITIVE, NEUTRAL, NEGATIVE))
    if sample < minimum:
        return None
    return round(100 * (tones.get(POSITIVE, 0) - tones.get(NEGATIVE, 0)) / sample)


def _sample(tones: dict[str, int]) -> int:
    return sum(tones.get(tone, 0) for tone in (POSITIVE, NEUTRAL, NEGATIVE))


def period_days(period: Period, now: datetime) -> list[date]:
    today = now.astimezone(KYIV).date()
    length = 1 if period == "today" else 7
    return [today - timedelta(days=n) for n in range(length - 1, -1, -1)]


def window(period: Period, now: datetime) -> tuple[datetime, datetime]:
    """(початок періоду, початок бази) в UTC."""
    first = period_days(period, now)[0]
    return day_start(first), day_start(first - timedelta(days=BASE_DAYS))


def trends(kind: Literal["topic", "keyword"], current: DayStats, base: Sequence[DayStats],
           series_days: Sequence[DayStats]) -> tuple[list[Trend], list[Trend], list[Trend]]:
    """(зростають, падають, нове). Частка — від усіх новин дня/періоду; база — середня денна частка."""
    def counts(stats: DayStats) -> dict[str, int]:
        return stats.topics if kind == "topic" else stats.keywords
    base_counts: Counter[str] = Counter()
    for stats in base:
        base_counts.update(counts(stats))
    items: list[Trend] = []
    for name in set(counts(current)) | set(base_counts):
        now_share = share(counts(current).get(name, 0), current.total)
        base_share = round(sum(share(counts(stats).get(name, 0), stats.total) for stats in base) / len(base), 4)
        items.append(Trend(name=name, kind=kind, count=counts(current).get(name, 0), share=now_share,
                           base_share=base_share, delta=round(100 * (now_share - base_share), 1),
                           series=[counts(stats).get(name, 0) for stats in series_days]))
    # нове ключове слово (у базі не було) — у «нове в порядку денному», а не в «зростає»; нова тема — зростає
    rising = sorted((t for t in items if t.delta > 0 and t.count >= MIN_TREND
                     and (kind == "topic" or base_counts[t.name] > 0)),
                    key=lambda t: (-t.delta, t.name))[:5]
    falling = sorted((t for t in items if t.delta < 0 and base_counts[t.name] >= MIN_TREND),
                     key=lambda t: (t.delta, t.name))[:5]
    new = sorted((t for t in items if t.count >= MIN_TREND and base_counts[t.name] == 0),
                 key=lambda t: (-t.count, t.name))[:5] if kind == "keyword" else []
    return rising, falling, new


def moods(tone: str, stats: DayStats, rows: Sequence[NewsRow]) -> list[Mood]:
    found = []
    for topic, tones in stats.topic_tones.items():
        count = tones.get(tone, 0)
        if count < 2:
            continue
        examples = [Example(news_id=row.id, event_id=row.event_id or row.id, title=row.title, url=row.url)
                    for row in sorted(rows, key=lambda row: -row.id)
                    if row.ai_category == topic and row.sentiment == tone][:2]
        found.append(Mood(topic=topic, count=count, share=share(count, _sample(tones)), examples=examples))
    return sorted(found, key=lambda mood: (-mood.count, -mood.share, mood.topic))[:3]


async def load_days(session: AsyncSession, first: date, last: date,
                    now: datetime) -> tuple[dict[date, DayStats], list[NewsRow]]:
    """Дні first…last: минулі — зі знімка, якщо він є; решта — з новин. Повертає й новини (для прикладів)."""
    snapshots = {row.day: DayStats.model_validate(row.stats) for row in (await session.scalars(
        select(AnalyticsDayRow).where(AnalyticsDayRow.day >= first, AnalyticsDayRow.day <= last))).all()}
    rows = list((await session.scalars(select(NewsRow).where(NewsRow.scraped_at >= day_start(first),
                                                             NewsRow.scraped_at <= now))).all())
    by_day: dict[date, list[NewsRow]] = {}
    for row in rows:
        by_day.setdefault(kyiv_day(row.scraped_at), []).append(row)
    today = now.astimezone(KYIV).date()
    days = {}
    for n in range((last - first).days + 1):
        day = first + timedelta(days=n)
        days[day] = snapshots[day] if day in snapshots and day < today else day_stats(day, by_day.get(day, []))
    return days, rows


async def build(session: AsyncSession, period: Period, now: datetime | None = None) -> Analytics:
    now = now or datetime.now(timezone.utc)
    in_period = period_days(period, now)
    first_base = in_period[0] - timedelta(days=BASE_DAYS)
    previous = [day - timedelta(days=len(in_period)) for day in in_period]      # вчора / попередні 7 днів
    days, rows = await load_days(session, min(first_base, previous[0]), in_period[-1], now)
    current = merge([days[day] for day in in_period])
    base = [days[first_base + timedelta(days=n)] for n in range(BASE_DAYS)]
    base = [stats for stats in base if stats.total]                                  # дні, коли новини були
    series_days = [days[in_period[-1] - timedelta(days=n)] for n in range(SERIES_DAYS - 1, -1, -1)
                   if in_period[-1] - timedelta(days=n) in days]
    start = day_start(in_period[0])
    period_rows = [row for row in rows if kyiv_day(row.scraped_at) in set(in_period)]

    index, before = mood_index(current.tones), mood_index(merge([days[day] for day in previous]).tones)
    pulse = Pulse(index=index, sample=_sample(current.tones), previous=before,
                  change=index - before if index is not None and before is not None else None,
                  groups=[GroupPulse(name=name, index=mood_index(current.group_tones.get(name, {})),
                                     sample=_sample(current.group_tones.get(name, {})))
                          for name in GROUP_NAMES.values() if name in current.group_tones],
                  series=[DayPoint(day=stats.day, index=mood_index(stats.tones), sample=_sample(stats.tones))
                          for stats in series_days])
    rising: list[Trend] = []
    falling: list[Trend] = []
    new_terms: list[Trend] = []
    if len(base) >= MIN_DAYS:
        for kind in ("topic", "keyword"):
            up, down, new = trends(kind, current, base, series_days)
            rising, falling, new_terms = rising + up, falling + down, new_terms + new
        rising = sorted(rising, key=lambda t: (-t.delta, t.name))[:6]
        falling = sorted(falling, key=lambda t: (t.delta, t.name))[:6]

    analyzed = sum(current.topics.values())
    ordered = sorted(current.topics, key=lambda name: (-current.topics[name], name))
    mention_total = sum(current.keywords.values())
    mentions = sorted(current.keywords.items(), key=lambda item: (-item[1], item[0]))[:10]

    sides: dict[int, set[Group]] = {}
    for row in period_rows:
        site = site_of(row.source)
        if site is not None:
            sides.setdefault(row.event_id or row.id, set()).add(site.group)

    def tones(name: str, values: dict[str, int]) -> Tone:
        return Tone(name=name, positive=values.get(POSITIVE, 0), neutral=values.get(NEUTRAL, 0),
                    negative=values.get(NEGATIVE, 0), total=_sample(values))

    return Analytics(
        period=period, start=start, end=now, total=current.total, analyzed=analyzed,
        sources=len({site_name(row.source) for row in period_rows}), base_days=len(base), pulse=pulse,
        rising=rising, falling=falling, new_terms=new_terms,
        worries=moods(NEGATIVE, current, period_rows), hopes=moods(POSITIVE, current, period_rows),
        topics=[Count(name=name, count=current.topics[name], share=share(current.topics[name], analyzed))
                for name in ordered],
        tone_by_topic=[tones(name, current.topic_tones[name]) for name in ordered if name in current.topic_tones],
        tone_by_group=[tones(name, current.group_tones[name]) for name in GROUP_NAMES.values()
                       if name in current.group_tones],
        mentions=[Count(name=name, count=count, share=share(count, mention_total)) for name, count in mentions],
        agenda=Agenda(both=sum(1 for g in sides.values() if {"ua", "world"} <= g),
                      ua_only=sum(1 for g in sides.values() if "ua" in g and "world" not in g),
                      world_only=sum(1 for g in sides.values() if "world" in g and "ua" not in g)),
        hours=current.hours)


async def save_snapshots(session: AsyncSession, now: datetime | None = None, days: int = BASE_DAYS) -> int:
    """Знімки минулих днів (до `days` назад), яких ще немає, а новини є. Повертає, скільки записано.

    Викликає збирач раз на день: сьогоднішній день не знімаємо — він ще не скінчився."""
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(KYIV).date()
    first = today - timedelta(days=days)
    have = set((await session.scalars(select(AnalyticsDayRow.day).where(AnalyticsDayRow.day >= first))).all())
    rows = (await session.scalars(select(NewsRow).where(NewsRow.scraped_at >= day_start(first),
                                                        NewsRow.scraped_at < day_start(today)))).all()
    by_day: dict[date, list[NewsRow]] = {}
    for row in rows:
        by_day.setdefault(kyiv_day(row.scraped_at), []).append(row)
    saved = 0
    for day, items in sorted(by_day.items()):
        if day not in have and day < today:
            session.add(AnalyticsDayRow(day=day, stats=day_stats(day, items).model_dump(mode="json")))
            saved += 1
    return saved


# --- дані для підсумку моделі -------------------------------------------------------------------------------

def summary_input(data: Analytics, events: list[tuple[str, int, str | None]]) -> str:
    """Дані для «🧭 Аналітичного підсумку»: головні події і цифри періоду. Числа моделі — лише звідси."""
    pulse = data.pulse
    lines = [f"Період: {'сьогодні' if data.period == 'today' else '7 днів'}; новин: {data.total}; "
             f"проаналізовано: {data.analyzed}; джерел: {data.sources}."]
    lines += ["Головні події (кількість джерел):"] + [f"- {title} ({count})" + (f" — {why}" if why else "")
                                                     for title, count, why in events]
    lines.append("Індекс настрою (−100…+100): " + (f"{pulse.index}" if pulse.index is not None else "замало даних")
                 + (f"; попередній період: {pulse.previous}; зміна: {pulse.change}" if pulse.change is not None else ""))
    if pulse.groups:
        lines.append("Настрій за групами: " + "; ".join(
            f"{g.name} {g.index if g.index is not None else 'замало даних'}" for g in pulse.groups))
    if data.topics:
        lines.append("Теми (частка): " + ", ".join(f"{t.name} {round(100 * t.share)}%" for t in data.topics[:6]))
    if data.rising:
        lines.append("Зростають (відсоткові пункти): " + ", ".join(f"{t.name} +{t.delta}" for t in data.rising[:4]))
    if data.falling:
        lines.append("Спадають (відсоткові пункти): " + ", ".join(f"{t.name} {t.delta}" for t in data.falling[:4]))
    if data.new_terms:
        lines.append("Нове: " + ", ".join(t.name for t in data.new_terms[:4]))
    if data.worries:
        lines.append("Що турбує (негативних новин): " + ", ".join(f"{m.topic} {m.count}" for m in data.worries))
    if data.hopes:
        lines.append("Що дає надію (позитивних новин): " + ", ".join(f"{m.topic} {m.count}" for m in data.hopes))
    lines.append(f"Порядок денний: і Україна, і світ — {data.agenda.both}; лише Україна — {data.agenda.ua_only}; "
                 f"лише світ — {data.agenda.world_only}.")
    return "\n".join(lines)
