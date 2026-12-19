"""«📊 Аналітика»: фіксовані дані → точні числа (індекс настрою, тренди, пороги), ендпоінт, кеш, знімки днів,
і «🧭 Аналітичний підсумок» з перевіркою чисел у тексті моделі."""
import json
from datetime import date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import select

from news_hub import analytics, assist
from news_hub.api import NUMBERS_FAILED, app
from news_hub.llm import ANALYSIS_OFF, FakeLLM
from news_hub.tables import AnalyticsDayRow, NewsRow

from .conftest import BotHarness
from .test_topics_events import bot_headers

NOW = datetime(2026, 12, 10, 10, tzinfo=timezone.utc)                     # 12:00 за Києвом
NINE = timedelta(hours=7)                                                 # 09:00 за Києвом = 07:00 UTC


@pytest.fixture
def factory(aclient: httpx.AsyncClient) -> object:
    from news_hub.api import get_session_factory
    return app.dependency_overrides[get_session_factory]()


def news(n: int, day: date, topic: str, tone: str, source: str = "rbc.ua", keywords: list[str] | None = None,
         event_id: int | None = None) -> NewsRow:
    moment = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + NINE
    return NewsRow(id=n, url=f"https://www.{source}/news/{n}", title=f"Новина номер {n} про {topic}", source=source,
                   lang="uk", category="Новини", scraped_at=moment, ai_category=topic, sentiment=tone,
                   keywords=keywords, event_id=event_id, search_text="")


def scenario() -> list[NewsRow]:
    """3 дні бази (7–9 грудня) по 10 новин і сьогодні (10 грудня) — 10 новин."""
    rows, n = [], 0
    for day in (date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9)):
        tones = ["позитивна"] * 3 + ["нейтральна"] * 4 + ["негативна"] * 3
        for i, tone in enumerate(tones):
            n += 1
            rows.append(news(n, day, "Економіка" if i % 2 == 0 else "Політика", tone,
                             keywords=["бюджет"] if i < 4 else ["Рада"]))
    today = date(2026, 12, 10)
    first_rbc = n + 1
    plan = [("Економіка", "позитивна"), ("Економіка", "нейтральна"), ("Політика", "негативна"),
            ("Політика", "нейтральна"), ("Політика", "нейтральна")]
    for i, (topic, tone) in enumerate(plan):
        n += 1
        rows.append(news(n, today, topic, tone, keywords=["бюджет"] if i == 0 else ["Рада"]))
    for i in range(5):                                                    # Війна — BBC, одна з подією rbc
        n += 1
        rows.append(news(n, today, "Війна", "негативна", source="bbc.co.uk", keywords=["дрон"] if i < 4 else None,
                         event_id=first_rbc if i == 0 else None))
    return rows


async def seed(factory: object, rows: list[NewsRow]) -> None:
    async with factory() as session:                                     # type: ignore[operator]
        session.add_all(rows)
        await session.commit()


@pytest.mark.asyncio
async def test_today_exact_numbers(factory: object) -> None:
    await seed(factory, scenario())
    async with factory() as session:                                     # type: ignore[operator]
        data = await analytics.build(session, "today", NOW)
    assert (data.total, data.analyzed, data.sources, data.base_days) == (10, 10, 2, 3)
    pulse = data.pulse
    assert (pulse.index, pulse.sample, pulse.previous, pulse.change) == (-50, 10, 0, -50)   # (1−6)/10; вчора (3−3)/10
    assert [(g.name, g.index, g.sample) for g in pulse.groups] == [("Україна", None, 5), ("Світ", None, 5)]  # < 10
    assert [(p.day.day, p.index) for p in pulse.series] == [(4, None), (5, None), (6, None), (7, 0), (8, 0), (9, 0),
                                                           (10, -50)]
    assert [(t.name, t.kind, t.delta, t.series) for t in data.rising] == [("Війна", "topic", 50.0, [0] * 6 + [5])]
    assert [(t.name, t.delta) for t in data.falling] == [("Економіка", -30.0), ("бюджет", -30.0), ("Політика", -20.0),
                                                         ("Рада", -20.0)]                # 4/10 проти 6/10
    assert [(t.name, t.count) for t in data.new_terms] == [("дрон", 4)]                      # у базі не було
    assert [(m.topic, m.count, m.share) for m in data.worries] == [("Війна", 5, 1.0)]
    assert len(data.worries[0].examples) == 2 and data.hopes == []                         # 1 позитивна — не тема
    assert [(c.name, c.count, c.share) for c in data.topics] == [("Війна", 5, 0.5), ("Політика", 3, 0.3),
                                                                 ("Економіка", 2, 0.2)]
    assert [(t.name, t.positive, t.neutral, t.negative) for t in data.tone_by_group] == [("Україна", 1, 3, 1),
                                                                                         ("Світ", 0, 0, 5)]
    assert [(m.name, m.count, m.share) for m in data.mentions] == [("Рада", 4, 0.4444), ("дрон", 4, 0.4444),
                                                                   ("бюджет", 1, 0.1111)]
    assert (data.agenda.both, data.agenda.ua_only, data.agenda.world_only) == (1, 4, 4)
    assert data.hours[9] == 10 and sum(data.hours) == 10


@pytest.mark.asyncio
async def test_week_and_thin_data(factory: object) -> None:
    await seed(factory, scenario())
    async with factory() as session:                                     # type: ignore[operator]
        week = await analytics.build(session, "7d", NOW)
        early = await analytics.build(session, "today", datetime(2026, 12, 8, 10, tzinfo=timezone.utc))
    assert (week.total, week.pulse.index, week.pulse.previous) == (40, -12, None)   # (10−15)/40 = −12.5 → −12
    assert (week.base_days, week.rising, week.falling) == (0, [], [])               # бази немає — трендів немає
    assert early.base_days == 1 and early.rising == [] and early.new_terms == []    # 1 день < MIN_DAYS


def test_mood_index_threshold() -> None:
    assert analytics.mood_index({"позитивна": 5, "негативна": 4}) is None           # 9 < MIN_SAMPLE
    assert analytics.mood_index({"позитивна": 7, "нейтральна": 1, "негативна": 2}) == 50
    assert analytics.mood_index({"негативна": 10}) == -100


@pytest.mark.asyncio
async def test_snapshots_survive_pruning(factory: object) -> None:
    await seed(factory, scenario())
    async with factory() as session:                                     # type: ignore[operator]
        assert await analytics.save_snapshots(session, NOW) == 3                    # 7, 8, 9 грудня; сьогодні — ні
        await session.commit()
        assert await analytics.save_snapshots(session, NOW) == 0                    # уже є
        for row in (await session.scalars(select(NewsRow).where(NewsRow.id <= 30))).all():
            await session.delete(row)                                               # старі новини почистили
        await session.commit()
        data = await analytics.build(session, "today", NOW)
        days = (await session.scalars(select(AnalyticsDayRow.day))).all()
    assert sorted(day.day for day in days) == [7, 8, 9]
    assert (data.base_days, data.pulse.previous) == (3, 0)                         # з знімків
    assert [(t.name, t.delta) for t in data.falling][:1] == [("Економіка", -30.0)]


@pytest.mark.asyncio
async def test_endpoint_is_public_cached_and_invalidated(aclient: httpx.AsyncClient, factory: object) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:
        first = await anon.get("/api/analytics")
        assert first.status_code == 200 and first.headers["X-Cache"] == "MISS" and first.json()["total"] == 0
        assert (await anon.get("/api/analytics")).headers["X-Cache"] == "HIT"
        assert (await anon.get("/api/analytics", params={"period": "month"})).status_code == 422
    created = await aclient.post("/api/news", json={"title": "Уряд затвердив бюджет на 2027 рік",
                                                    "url": "https://www.rbc.ua/rus/news/budget-x.html"})
    assert created.status_code == 201
    fresh = await aclient.get("/api/analytics")                                    # запис у новини — нова версія
    assert fresh.headers["X-Cache"] == "MISS" and fresh.json()["total"] == 1


# --- «🧭 Аналітичний підсумок»: перевірка чисел ----------------------------------------------------------------

def test_numbers_must_come_from_input() -> None:
    data = "Індекс настрою: -50; зміна: -50. Теми: Війна 50%, Політика 30%."
    answer = assist.DayAnswer(text="Настрій поля впав до -50. Війна займає 50% новин. Це 73% усіх згадок. "
                                   "Політика — третина порядку денного.",
                              state="Індекс −50 проти 0 учора. Зростає тема війни на 12,5 п.п.",
                              watch=["Чи триватиме спад", "Що буде з 30% політики", "Чи буде 7 нових ударів"])
    checked = assist.checked_summary(answer, data + " попередній: 0")
    assert checked.text == "Настрій поля впав до -50. Війна займає 50% новин. Політика — третина порядку денного."
    assert checked.state == "Індекс −50 проти 0 учора."                             # 12,5 у даних немає
    assert checked.watch == ["Чи триватиме спад", "Що буде з 30% політики"]
    assert checked.dropped == 3


@pytest.mark.asyncio
async def test_summary_without_model_and_with_model(aclient: httpx.AsyncClient, factory: object) -> None:
    rows = scenario()
    today = datetime.now(timezone.utc)
    for row in rows:                                                     # сценарій «сьогодні» — на справжню дату
        row.scraped_at = today - timedelta(days=(date(2026, 12, 10) - row.scraped_at.date()).days, minutes=1)
    await seed(factory, rows)
    off = (await aclient.post("/api/analytics/summary", headers=bot_headers())).json()
    assert (off["analysis"], off["note"]) == (False, ANALYSIS_OFF)
    data = (await aclient.get("/api/analytics")).json()
    index = data["pulse"]["index"]
    llm = FakeLLM([json.dumps({"text": f"Інформаційне поле напружене: індекс {index}. Найбільше пишуть про війну. "
                                       "Це 99% усіх новин.",
                               "state": f"Тема «Війна» зростає. Індекс {index}.",
                               "watch": ["Чи спаде напруга", "Що з бюджетом", "Нові удари"]}, ensure_ascii=False)])
    llm.name = "scripted"
    app.state.llm = llm
    result = (await aclient.post("/api/analytics/summary", headers=bot_headers())).json()
    assert result["analysis"] is True and result["source"] == "llm" and result["dropped"] == 1
    assert "99%" not in result["text"] and f"індекс {index}" in result["text"]
    assert "Індекс настрою" in llm.calls[0] and "Головні події" in llm.calls[0]
    again = (await aclient.post("/api/analytics/summary", headers=bot_headers())).json()
    assert again["source"] == "cache" and len(llm.calls) == 1                       # один виклик на день і період
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.post("/api/analytics/summary")).status_code == 401


@pytest.mark.asyncio
async def test_summary_with_only_invented_numbers_falls_back(aclient: httpx.AsyncClient, factory: object) -> None:
    row = news(1, datetime.now(timezone.utc).date(), "Війна", "негативна")
    row.scraped_at = datetime.now(timezone.utc) - timedelta(seconds=1)   # не «09:00 сьогодні»: до 07:00 UTC це майбутнє
    await seed(factory, [row])
    llm = FakeLLM([json.dumps({"text": "Усе змінилось на 77% за 3 дні.", "state": "Індекс виріс на 40 пунктів.",
                               "watch": ["Ще 5 подій"]}, ensure_ascii=False)])
    llm.name = "scripted"
    app.state.llm = llm
    result = (await aclient.post("/api/analytics/summary", headers=bot_headers())).json()
    assert (result["analysis"], result["note"], result["dropped"]) == (False, NUMBERS_FAILED, 3)


# --- бот: «📈 Тренди» під статистикою і «🧠 Аналіз дня» в дайджесті ---------------------------------------------

@pytest.mark.asyncio
async def test_bot_trends_and_day_summary(telegram: BotHarness, factory: object) -> None:
    rows = scenario()
    today = datetime.now(timezone.utc)
    for row in rows:
        row.scraped_at = today - timedelta(days=(date(2026, 12, 10) - row.scraped_at.date()).days, minutes=1)
    await seed(factory, rows)
    await telegram.say("📊 Статистика")
    trends = await telegram.press("📈 Тренди")
    assert "це не соцопитування" in trends.text and "🌡 Індекс настрою: <b>-50</b> з ±100 (-50 до вчора)" in trends.text
    assert "• Війна +50.0 п.п." in trends.text and "• Економіка -30.0 п.п." in trends.text
    await telegram.say("/digest")
    day = await telegram.press("🧠 Аналіз дня")
    assert "🧭 <b>Аналітичний підсумок дня</b>" in day.text and "Аналіз моделлю вимкнено" in day.text
