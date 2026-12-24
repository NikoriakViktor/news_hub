"""Крок 9, опис у стрічці: лід зі стрічки сайту, опис від моделі під час збору, дозаповнення старих новин, показ.

Живий відгук: «чому немає короткого опису від AI чи простого» — у стрічці лише заголовок, сайт і час.
Без мережі: RSS — збережені відповіді (tests/fixtures), сторінка статті rbc.ua — рядок HTML, модель — FakeLLM
зі сценарієм (name ≠ "fake" — API вважає її справжньою).
"""
import json

import httpx
import pytest

from news_hub.api import app, fanout_for, get_session_factory
from news_hub.bot.views import news_page, search_view
from news_hub.bot.client import NewsCard, SearchOut
from news_hub.collector import SLOT_KEY, Collector
from news_hub.lead import LEAD_FETCH
from news_hub.llm import FakeLLM, LLMUnavailable
from news_hub.models import NewsItem
from news_hub.notify import build_messages
from news_hub.repository import NewNews, NewsRepository

from .conftest import BotHarness, fake_scraper
from .test_search_world import fetch_fixture

pytestmark = pytest.mark.asyncio

ARTICLE = ('<html><head><meta name="description" content="Уряд погодив видатки на оборону, освіту й медицину; '
           'документ ще має схвалити парламент."></head></html>')


class FakeArticles:
    """Замість safe_fetch для сторінок статей: лічильник і однакова сторінка з <meta name="description">."""

    def __init__(self) -> None:
        self.urls: list[str] = []

    async def __call__(self, url: str) -> str:
        self.urls.append(url)
        return ARTICLE


def real_llm(*replies: str | Exception) -> FakeLLM:
    llm = FakeLLM(replies)
    llm.name = "scripted"
    app.state.llm = llm
    return llm


def collector(llm: FakeLLM | None = None, articles: FakeArticles | None = None) -> Collector:
    factory = app.dependency_overrides[get_session_factory]()
    return Collector(factory, app.state.redis, 15, scrape=fake_scraper, fetch_text=fetch_fixture,
                     notify=fanout_for(app, app.state.redis, factory), llm=llm, fetch_article=articles)


async def run(collect: Collector) -> None:
    await app.state.redis.delete(SLOT_KEY)                     # слот інтервалу — щоб зібрати ще раз у тому ж тесті
    assert await collect() is not None


async def add(*items: dict[str, object]) -> None:
    factory = app.dependency_overrides[get_session_factory]()
    async with factory() as session:
        repo = NewsRepository(session)
        for item in items:
            await repo.create(NewsItem.model_validate(item))
        await session.commit()


async def by_url(aclient: httpx.AsyncClient) -> dict[str, dict[str, object]]:
    return {item["url"]: item for item in (await aclient.get("/api/news", params={"limit": 100})).json()}


async def test_collector_keeps_feed_leads_and_fetches_rbc_article(aclient: httpx.AsyncClient) -> None:
    """Без моделі: лід — з опису RSS; новині rbc.ua (у стрічці сайту опису немає) — зі сторінки статті."""
    articles = FakeArticles()
    await run(collector(articles=articles))
    news = await by_url(aclient)
    pravda = [item for url, item in news.items() if "pravda.com.ua" in url]
    assert pravda and all(item["lead"] and item["brief"] is None for item in pravda)
    rbc = news["https://www.rbc.ua/ukr/news/budget-1.html"]
    assert rbc["lead"] == "Уряд погодив видатки на оборону, освіту й медицину; документ ще має схвалити парламент."
    assert articles.urls == ["https://www.rbc.ua/ukr/news/budget-1.html"]
    found = (await aclient.get("/api/news/search", params={"q": "медицину"})).json()       # лід — теж у пошуку
    assert [item["url"] for item in found] == ["https://www.rbc.ua/ukr/news/budget-1.html"]


async def test_collector_backfills_old_news(aclient: httpx.AsyncClient) -> None:
    """Збережені раніше: лід зі сторінки rbc.ua, а опис і переклад — у вільних місцях пакета, тим самим викликом."""
    await add({"title": "Old English headline about the economy", "url": "https://www.bbc.co.uk/news/articles/old1",
               "lead": "Inflation slowed for the third month in a row, the statistics office said."},
              {"title": "Стара новина про ціни на пальне", "url": "https://www.rbc.ua/rus/news/old-2.html"})
    articles = FakeArticles()
    reply = {"items": [{"n": n, "title": "Переклад старого заголовка про економіку" if n == 6 else None,
                        "brief": f"Опис новини номер {n} одним реченням."} for n in range(1, 7)]}
    llm = real_llm(json.dumps(reply, ensure_ascii=False))
    await run(collector(llm, articles))
    describe_calls = [call for call in llm.calls if call.startswith('<item n="1"')]
    assert len(describe_calls) == 1                                    # 4 нові + 2 старі — один виклик
    assert '<item n="6" lang="en"><title>Old English headline about the economy</title>' in describe_calls[0]
    news = await by_url(aclient)
    old_en = news["https://www.bbc.co.uk/news/articles/old1"]
    assert old_en["title"] == "Переклад старого заголовка про економіку" and old_en["lang"] == "uk"
    assert old_en["original_title"] == "Old English headline about the economy"
    assert old_en["brief"] == "Опис новини номер 6 одним реченням."
    old_rbc = news["https://www.rbc.ua/rus/news/old-2.html"]
    assert old_rbc["lead"] and old_rbc["brief"] == "Опис новини номер 5 одним реченням."
    assert set(articles.urls) == {"https://www.rbc.ua/ukr/news/budget-1.html", "https://www.rbc.ua/rus/news/old-2.html"}
    # наступний збір: усе вже описано — моделі нема що писати, сторінки статей не відкриваємо вдруге
    calls = len(llm.calls)
    await run(collector(llm, articles))
    assert [call for call in llm.calls[calls:] if call.startswith("<item")] == []
    assert len(articles.urls) == 2


async def test_backfill_is_capped(aclient: httpx.AsyncClient) -> None:
    await add(*({"title": f"Стара новина номер {n} без опису", "url": f"https://www.rbc.ua/rus/news/old-{n}.html"}
                for n in range(LEAD_FETCH + 5)))
    articles = FakeArticles()
    await run(collector(articles=articles))
    assert len(articles.urls) == LEAD_FETCH                           # нова + старі — не більше стелі за збір
    await run(collector(articles=articles))
    assert len(articles.urls) == LEAD_FETCH + 6                       # решта — наступним збором


async def test_model_down_falls_back_to_lead(aclient: httpx.AsyncClient, telegram: BotHarness) -> None:
    llm = real_llm(*[LLMUnavailable("503")] * 10)
    await run(collector(llm, FakeArticles()))
    news = await by_url(aclient)
    assert news and {item["brief"] for item in news.values()} == {None}            # опису немає — і нічого не впало
    [feed] = await telegram.say("📰 Новини")
    assert "<i>Уряд погодив видатки на оборону" in feed                            # стрічка показує лід


async def test_bot_shows_brief_else_lead(telegram: BotHarness) -> None:
    await add({"title": "Уряд затвердив бюджет на рік", "url": "https://www.rbc.ua/rus/news/a.html",
               "lead": "Лід зі стрічки сайту про бюджет.", "brief": "Опис від моделі про бюджет."},
              {"title": "Синоптики обіцяють сніг на вихідні", "url": "https://www.rbc.ua/rus/news/b.html",
               "lead": "Лід зі стрічки сайту про погоду."},
              {"title": "Новина без жодного опису в стрічці", "url": "https://www.rbc.ua/rus/news/c.html"})
    [feed] = await telegram.say("📰 Новини")
    assert "</a></b>\n<i>Опис від моделі про бюджет.</i>\n<i>rbc.ua · " in feed
    assert "Лід зі стрічки сайту про бюджет" not in feed                           # є опис моделі — лід не дублюємо
    assert "</a></b>\n<i>Лід зі стрічки сайту про погоду.</i>\n" in feed
    assert "Новина без жодного опису в стрічці</a></b>\n<i>rbc.ua · " in feed
    card = await telegram.press("3")                                             # спершу найновіші: 3 — бюджет
    assert card.text.startswith('<b><a href="https://www.rbc.ua/rus/news/a.html">Уряд затвердив бюджет на рік</a></b>'
                                "\n<i>Опис від моделі про бюджет.</i>\n")
    await telegram.press("⬅️ До списку")
    [found] = await telegram.say("/search бюджет")
    assert "<i>Опис від моделі про бюджет.</i>" in found
    [digest] = await telegram.say("🧭 Дайджест")
    assert "<i>Опис від моделі про бюджет.</i>" in digest


async def test_api_exposes_lead_and_brief(aclient: httpx.AsyncClient) -> None:
    await add({"title": "Уряд затвердив бюджет на рік", "url": "https://www.rbc.ua/rus/news/a.html",
               "lead": "", "brief": "Опис від моделі про бюджет."})
    [item] = (await aclient.get("/api/news")).json()
    assert item["lead"] is None and item["brief"] == "Опис від моделі про бюджет."    # "" у базі — null для клієнта
    schema = (await aclient.get("/openapi.json")).json()["components"]["schemas"]["NewsOut"]["properties"]
    assert "стрічки сайту" in schema["lead"]["description"] and "160" in schema["brief"]["description"]


def card(n: int) -> NewsCard:
    return NewsCard.model_validate({
        "id": n, "title": f"{n} " + "Дуже довгий заголовок новини & <теги> " * 8,
        "url": f"https://www.rbc.ua/rus/news/{'x' * 300}-{n}.html", "source": "rbc.ua", "lang": "uk",
        "scraped_at": "2026-12-10T10:00:00+00:00", "lead": "Лід & <лід> " * 30, "brief": "Опис & <опис> " * 14})


async def test_long_descriptions_fit_telegram() -> None:
    """Опис додає до картки до ~260 символів (після &amp;) — стрічка однаково влазить у 4096, решта — далі."""
    page = news_page([card(n) for n in range(1, 12)], 0, 10, "", [])
    assert len(page.text) <= 4096 and "Старіші ➡️" in str(page.markup)
    found = search_view("бюджет", SearchOut(items=[card(n) for n in range(1, 9)]))
    from news_hub.bot.formatting import split_message
    assert all(len(part) <= 4096 for part in split_message(found.text.split("\n")))
    assert "&lt;опис&gt;" in found.text and "<опис>" not in found.text                   # опис — через esc


async def test_notifications_carry_description() -> None:
    news = [NewNews(id=1, title="Уряд затвердив бюджет на рік", url="https://www.rbc.ua/rus/news/a.html",
                    lead="Лід про бюджет.", brief="Опис від моделі."),
            NewNews(id=2, title="Бюджет міста на рік ухвалено", url="https://www.rbc.ua/rus/news/b.html",
                    lead="Лід про міський бюджет.")]
    [text] = build_messages(["бюджет"], news)
    assert "\n<i>Опис від моделі.</i>" in text and "\n<i>Лід про міський бюджет.</i>" in text
    assert "Лід про бюджет." not in text
