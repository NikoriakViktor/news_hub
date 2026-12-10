"""Крок 9: «Тиша замість потоку» (теми своїми словами) і «Одна подія — одна картка» (події з кількох сайтів).

Новини потрапляють у базу так само, як після збору: `insert_new` → COMMIT → `fanout_for(...)` — той самий
шлях, що в POST /api/scrape, фоновому зборі й збирачі за розкладом.
"""
import json
from datetime import datetime, timezone

import httpx
import pytest

from news_hub import events, topics
from news_hub.api import app, fanout_for
from news_hub.llm import FakeLLM
from news_hub.models import NewsItem
from news_hub.repository import NewNews, NewsRepository, SubscriptionRepository, TopicRepository
from news_hub.security import create_access_token, load_admin_settings

from .conftest import BotHarness

pytestmark = pytest.mark.asyncio

BUDGET_RBC = ("Уряд затвердив бюджет на 2027 рік: головні цифри", "https://www.rbc.ua/rus/news/budget-a.html")
BUDGET_PRAVDA = ("Уряд затвердив бюджет на 2027 рік — що відомо", "https://www.pravda.com.ua/news/2026/12/10/1/")
FUEL = ("Ціни на бензин і дизель знову зросли на АЗС", "https://www.rbc.ua/rus/news/fuel-1.html")
FOOTBALL = ("Збірна України виграла матч відбору", "https://www.rbc.ua/rus/news/football-1.html")


def bot_headers() -> dict[str, str]:
    settings = load_admin_settings()
    assert settings is not None
    return {"Authorization": f"Bearer {create_access_token(settings, 'bot', role='bot')}"}


def real_llm(*replies: str) -> FakeLLM:
    llm = FakeLLM(replies)
    llm.name = "scripted"
    app.state.llm = llm
    return llm


async def collect(*items: tuple[str, str]) -> list[NewNews]:
    """Як після збору: нові новини в базу, COMMIT, потім усе, що робить API з новими новинами."""
    factory = app.state.test_factory
    async with factory() as session:
        new = await NewsRepository(session).insert_new(
            NewsItem.model_validate({"title": title, "url": url}) for title, url in items)
        await session.commit()
    await fanout_for(app, app.state.redis, factory)(new)
    return new


@pytest.fixture(autouse=True)
def expose_factory(aclient: httpx.AsyncClient) -> None:
    from news_hub.api import get_session_factory
    app.state.test_factory = app.dependency_overrides[get_session_factory]()


# --- події: детерміновано ---------------------------------------------------------------

async def test_same_event_from_two_sites_is_one_card(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC, FOOTBALL)
    await collect(BUDGET_PRAVDA)                                  # наступний збір, інший сайт
    feed = (await aclient.get("/api/events", params={"lang": "uk"})).json()
    assert [item["title"] for item in feed] == [BUDGET_PRAVDA[0], FOOTBALL[0]]   # 3 новини → 2 картки
    budget = feed[0]
    assert (budget["size"], budget["sources"], budget["event_id"]) == (2, ["pravda.com.ua", "rbc.ua"], 1)
    assert [other["title"] for other in budget["also"]] == [BUDGET_RBC[0]]        # де сайти пишуть інакше
    event = (await aclient.get("/api/news/1/event")).json()
    assert event["also"][0]["source"] == "pravda.com.ua"
    assert (await aclient.get("/api/news/999/event")).status_code == 404
    assert len((await aclient.get("/api/news", params={"limit": 10})).json()) == 3   # /api/news — як і було


async def test_other_language_or_old_news_are_other_events(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC)
    await collect(("Правительство утвердило бюджет на 2027 год", "https://www.rbc.ua/ukr/news/budget-ru.html"))
    async with app.state.test_factory() as session:
        await NewsRepository(session).set_event(1, 1)
        from sqlalchemy import update

        from news_hub.tables import NewsRow
        old = datetime.now(timezone.utc) - events.EVENT_WINDOW * 2
        await session.execute(update(NewsRow).where(NewsRow.id == 1).values(scraped_at=old))
        await session.commit()
    await collect(BUDGET_PRAVDA)                                  # схожа, але перша — старша за 48 год
    assert len((await aclient.get("/api/events")).json()) == 3


@pytest.mark.parametrize(("reply", "cards"), [(json.dumps({"same": True}), 1), (json.dumps({"same": False}), 2),
                                              ("не JSON", 2)])
async def test_grey_pair_asks_the_model(aclient: httpx.AsyncClient, reply: str, cards: int) -> None:
    grey = ("Уряд затвердив бюджетний план оборони", "https://www.pravda.com.ua/news/2026/12/10/2/")
    assert events.GREY <= events.similarity(events.stems(grey[0]), events.stems(BUDGET_RBC[0])) < events.SAME
    llm = real_llm(reply)
    await collect(BUDGET_RBC)
    await collect(grey)
    assert len(llm.calls) == 1 and "<a>" in llm.calls[0]
    assert len((await aclient.get("/api/events")).json()) == cards


async def test_grey_pair_without_model_stays_apart(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC)
    await collect(("Уряд затвердив бюджетний план оборони", "https://www.pravda.com.ua/news/2026/12/10/2/"))
    assert len((await aclient.get("/api/events")).json()) == 2   # FakeLLM — не питаємо: краще дві картки


async def test_digest_and_bot_feed_show_one_card(telegram: BotHarness) -> None:
    await collect(BUDGET_RBC, BUDGET_PRAVDA, FOOTBALL)
    [digest] = await telegram.say("/digest")
    assert digest.count("Уряд затвердив бюджет") == 1
    [feed] = await telegram.say("📰 Новини")
    assert feed.count("Уряд затвердив бюджет") == 1 and "· ще 1 джерело</i>" in feed
    card = await telegram.press("2")                              # бюджет — друга картка (футбол найновіший)
    assert "📰 <b>Інші джерела:</b>" in card.text and "• rbc.ua: <a href=" in card.text


async def test_keyword_notification_one_line_per_event(telegram: BotHarness) -> None:
    async with app.state.test_factory() as session:
        await SubscriptionRepository(session).subscribe(2002, "бюджет")
        await session.commit()
    await collect(BUDGET_RBC, BUDGET_PRAVDA)
    [notice] = telegram.twin.sent(2002)
    assert notice.count("<a href=") == 1 and "<i>(ще 1 джерело)</i>" in notice


# --- теми своїми словами -----------------------------------------------------------------

async def test_topic_endpoints_without_model(aclient: httpx.AsyncClient) -> None:
    bot = bot_headers()
    url = "/api/subscriptions/1001/topics"
    created = await aclient.post(url, json={"text": "  Ціни на   пальне "}, headers=bot)
    assert created.status_code == 201
    assert created.json() == {"id": 1, "text": "Ціни на пальне", "keywords": ["ціни", "паль"],
                              "created": True, "smart": False}
    again = await aclient.post(url, json={"text": "Ціни на пальне"}, headers=bot)
    assert again.status_code == 200 and again.json()["created"] is False
    empty = await aclient.post(url, json={"text": "що як де"}, headers=bot)
    assert empty.status_code == 422 and empty.json() == {"detail": "напиши тему словами"}
    for number in range(4):
        await aclient.post(url, json={"text": f"тема номер {number} про бюджет"}, headers=bot)
    full = await aclient.post(url, json={"text": "шоста тема про погоду"}, headers=bot)
    assert full.status_code == 409 and full.json() == {"detail": "не більше 5 тем"}
    assert (await aclient.delete("/api/subscriptions/2002/topics/1", headers=bot)).status_code == 404   # чужа
    assert (await aclient.delete(f"{url}/1", headers=bot)).status_code == 204
    assert len((await aclient.get(url, headers=bot)).json()) == 4
    assert (await aclient.get(url)).status_code == 403            # aclient — токен адміна, не бота


async def test_topic_keywords_from_model_once(aclient: httpx.AsyncClient) -> None:
    llm = real_llm(json.dumps({"keywords": ["бензин", "дизель", "пальне", "АЗС"]}, ensure_ascii=False))
    body = (await aclient.post("/api/subscriptions/1001/topics", json={"text": "ціни на пальне"},
                               headers=bot_headers())).json()
    assert body["smart"] is True and body["keywords"] == ["ціни", "паль", "бенз", "дизе", "азс"]
    assert len(llm.calls) == 1 and "<topic>ціни на пальне</topic>" in llm.calls[0]


async def test_topic_via_bot_without_model_sends_filter_matches(telegram: BotHarness) -> None:
    await telegram.say("🔔 Підписки")
    prompt = await telegram.press("➕ Тема своїми словами")
    assert prompt.text.startswith("🎯 Опиши тему своїми словами")
    [saved] = await telegram.say("ціни на бензин")
    assert saved.startswith("✅ Тема «ціни на бензин»: шукатиму за словами теми (модель вимкнена) — ціни, бенз.")
    assert "❌ 🎯 ціни на бензин" in telegram.labels()
    before = len(telegram.twin.sent(1001))
    await collect(FUEL, FOOTBALL)
    [message] = telegram.twin.sent(1001)[before:]                 # одне повідомлення на тему
    assert message.startswith("🎯 <b>ціни на бензин</b> — нове за темою:") and "Збірна" not in message
    removed = await telegram.press("❌ 🎯")
    assert removed.answer == "Тему скасовано" and "Теми своїми словами" not in removed.text


async def test_topic_model_filters_candidates(telegram: BotHarness, monkeypatch: pytest.MonkeyPatch) -> None:
    async with app.state.test_factory() as session:
        await TopicRepository(session).create(1001, "ціни на пальне", ["ціни", "бенз", "дизе"])
        await TopicRepository(session).create(2002, "ціни на пальне", ["ціни", "бенз"])
        await session.commit()
    price_of_bread = ("Ціни на хліб зросли в усіх регіонах", "https://www.rbc.ua/rus/news/bread-1.html")
    llm = real_llm(json.dumps({"ids": [1, 999]}))                 # 999 — вигадка моделі, її не беремо
    monkeypatch.setattr(topics, "MATCH_LIMIT", 1)                # другу тему — без моделі (ліміт викликів)
    await collect(FUEL, price_of_bread, FOOTBALL)
    [smart] = telegram.twin.sent(1001)
    assert "бензин" in smart and "хліб" not in smart            # модель відкинула «ціни на хліб»
    [plain] = telegram.twin.sent(2002)
    assert "бензин" in plain and "хліб" in plain                 # ліміт: збіги фільтра як є
    assert len(llm.calls) == 1 and "<topic>ціни на пальне</topic>" in llm.calls[0]
    assert "Збірна" not in llm.calls[0]                         # без збігу фільтра модель новину не бачить


async def test_blocked_chat_loses_topics(telegram: BotHarness) -> None:
    async with app.state.test_factory() as session:
        await TopicRepository(session).create(3003, "ціни на пальне", ["ціни", "бенз"])
        await session.commit()
    telegram.twin.blocked.add(3003)
    await collect(FUEL)
    async with app.state.test_factory() as session:
        assert await TopicRepository(session).list_for_chat(3003) == []
