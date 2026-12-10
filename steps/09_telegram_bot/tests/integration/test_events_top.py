"""Mini App: «Головне зараз» (події за вагою), хронологія події і «🔍 Що кажуть джерела».

Новини потрапляють у базу як після збору (`collect` з test_topics_events): insert_new → COMMIT → fanout_for —
події розбирає той самий EventGrouper. Час збору підправляємо в базі, щоб перевірити свіжість.
"""
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import update

from news_hub import analytics, events
from news_hub.api import NOT_READY, ONE_SOURCE, app
from news_hub.assist import EVENT_SYSTEM
from news_hub.llm import ANALYSIS_OFF
from news_hub.middleware import LIMITS
from news_hub.tables import NewsRow

from .conftest import BotHarness
from .test_topics_events import BUDGET_PRAVDA, BUDGET_RBC, FOOTBALL, FUEL, bot_headers, collect, real_llm

pytestmark = pytest.mark.asyncio

BUDGET_BBC = ("Уряд затвердив бюджет на 2027 рік: реакція", "https://www.bbc.co.uk/news/world-europe-1")
BUDGET_BBC_COM = ("Уряд затвердив бюджет на 2027 рік: деталі", "https://www.bbc.com/news/world-europe-2")
FUEL_PRAVDA = ("Ціни на бензин і дизель знову зросли — АЗС", "https://www.pravda.com.ua/news/2026/12/10/2/")


@pytest.fixture(autouse=True)
def expose_factory(aclient: httpx.AsyncClient) -> None:
    from news_hub.api import get_session_factory
    app.state.test_factory = app.dependency_overrides[get_session_factory]()


async def age(news_ids: list[int], hours: float) -> None:
    """Новини «зібрано» hours годин тому."""
    async with app.state.test_factory() as session:
        moment = datetime.now(timezone.utc) - timedelta(hours=hours)
        await session.execute(update(NewsRow).where(NewsRow.id.in_(news_ids)).values(scraped_at=moment))
        await session.commit()


def comparison(**fields: object) -> str:
    return json.dumps({"agree": [], "differ": [], "unknown": [], **fields}, ensure_ascii=False)


# --- вага події ---------------------------------------------------------------------------------------------

async def test_top_ranks_events_by_distinct_sources(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC, FUEL, FOOTBALL)
    await collect(BUDGET_PRAVDA, BUDGET_BBC, BUDGET_BBC_COM, FUEL_PRAVDA)
    top = (await aclient.get("/api/events/top")).json()
    assert top["hours"] == 24
    assert [event["event_id"] for event in top["events"]] == [1, 2]          # бюджет (3 сайти) вище за пальне (2)
    budget, fuel = top["events"]
    # bbc.co.uk і bbc.com — одне джерело; 4 повідомлення, 3 різні сайти
    assert budget["sources"] == ["РБК-Україна", "Українська правда", "BBC News"]
    assert (budget["source_count"], budget["size"]) == (3, 4)
    assert budget["regions"] == ["ua", "world"]                              # 🇺🇦/🌍: пишуть і наші, і світові
    assert budget["first_at"] <= budget["last_at"]
    assert (fuel["source_count"], fuel["regions"]) == (2, ["ua"])
    assert [event["title"] for event in top["more"]] == [FOOTBALL[0]]        # одне джерело — у «Ще новини»
    assert top["more"][0]["source_count"] == 1


async def test_top_freshness_and_window(aclient: httpx.AsyncClient) -> None:
    budget = await collect(BUDGET_RBC, BUDGET_PRAVDA, BUDGET_BBC)
    fuel = await collect(FUEL, FUEL_PRAVDA)
    await age([item.id for item in budget], 40)                              # 3 джерела, 40 год тому: 3·0.31 ≈ 0.95
    top = (await aclient.get("/api/events/top")).json()
    assert [event["source_count"] for event in top["events"]] == [2]         # старіше за 24 год — поза вікном
    top = (await aclient.get("/api/events/top", params={"hours": 48})).json()
    assert [event["source_count"] for event in top["events"]] == [2, 3]      # свіже з 2 джерел — вище
    assert top["events"][0]["score"] > top["events"][1]["score"]
    await age([fuel[0].id], 30)                                              # перше повідомлення давнє, друге свіже
    fresh = (await aclient.get("/api/events/top")).json()["events"][0]
    assert fresh["size"] == 2 and fresh["first_at"] < fresh["last_at"]       # учасники — і поза вікном
    assert (await aclient.get("/api/events/top", params={"hours": 49})).status_code == 422


async def test_top_one_liner_prefers_model_brief(aclient: httpx.AsyncClient) -> None:
    new = await collect(BUDGET_RBC, BUDGET_PRAVDA)
    async with app.state.test_factory() as session:
        await session.execute(update(NewsRow).where(NewsRow.id == new[0].id).values(brief="Бюджет-2027 ухвалено"))
        await session.execute(update(NewsRow).where(NewsRow.id == new[1].id).values(lead="Опис зі стрічки"))
        await session.commit()
    event = (await aclient.get("/api/events/top")).json()["events"][0]
    assert (event["title"], event["about"]) == (BUDGET_RBC[0], "Бюджет-2027 ухвалено")   # з описом моделі


async def test_empty_top(aclient: httpx.AsyncClient) -> None:
    assert (await aclient.get("/api/events/top")).json() == {"hours": 24, "events": [], "more": []}


# --- хронологія ---------------------------------------------------------------------------------------------

async def test_event_detail_timeline(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC)
    await collect(BUDGET_BBC)
    detail = (await aclient.get("/api/events/1")).json()
    assert [(r["source_name"], r["title"]) for r in detail["reports"]] == [("РБК-Україна", BUDGET_RBC[0]),
                                                                           ("BBC News", BUDGET_BBC[0])]
    assert detail["sources"] == ["РБК-Україна", "BBC News"] and detail["regions"] == ["ua", "world"]
    assert (await aclient.get("/api/events/2")).status_code == 404           # 2 — не перша новина події
    assert (await aclient.get("/api/events/999")).json() == {"detail": "події 999 немає"}


# --- «🧠 Аналіз події» + «Що кажуть джерела»: один виклик ------------------------------------------------------

def insight(**fields: object) -> str:
    base: dict[str, object] = {"gist": "Уряд затвердив бюджет на 2027 рік.", "why": "Від бюджету залежать видатки.",
                               "who": "Усі платники податків", "next": "Ймовірно, голосування в Раді.",
                               "tone": "нейтральна", "actors": ["Уряд"], "agree": [], "differ": [], "unknown": []}
    return json.dumps({**base, **fields}, ensure_ascii=False)


async def test_analysis_needs_reader_token_for_post(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC, BUDGET_PRAVDA)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.post("/api/events/1/analysis")).status_code == 401      # aclient — з токеном адміна
        ready = (await anon.get("/api/events/1/analysis")).json()                # готовий — без токена
        assert (ready["ready"], ready["note"]) == (False, NOT_READY)
    assert (await aclient.post("/api/events/999/analysis", headers=bot_headers())).status_code == 404


async def test_analysis_without_model_is_explained(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC, FOOTBALL)
    await collect(BUDGET_BBC)
    off = (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()
    assert (off["ready"], off["note"]) == (False, ANALYSIS_OFF)
    assert [source["name"] for source in off["sources"]] == ["РБК-Україна", "BBC News"]
    single = (await aclient.get("/api/events/2/analysis")).json()
    assert single["compare_note"] == ONE_SOURCE                              # одне джерело — порівнювати нема з чим


async def test_one_call_gives_analysis_and_comparison(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC)
    await collect(BUDGET_PRAVDA, BUDGET_BBC)
    llm = real_llm(insight(agree=["Уряд затвердив бюджет на 2027 рік"], actors=["Уряд", "Уряд", "ЄС"],
                           differ=[{"point": "Лише BBC пише про реакцію", "sources": [3, 9]},
                                   {"point": "Пункт з вигаданим джерелом", "sources": [7]}],
                           unknown=["Коли бюджет підпише президент"]))
    result = (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()
    assert result["ready"] is True and result["source"] == "llm"
    assert (result["gist"], result["why"], result["tone"]) == ("Уряд затвердив бюджет на 2027 рік.",
                                                               "Від бюджету залежать видатки.", "нейтральна")
    assert result["actors"] == ["Уряд", "ЄС"]                               # без повторів
    assert result["agree"] == ["Уряд затвердив бюджет на 2027 рік"]
    # номери 9 і 7 моделі не давали: відкинуто; пункт лише з вигаданим джерелом — прибрано
    assert result["differ"] == [{"point": "Лише BBC пише про реакцію", "sources": ["BBC News"]}]
    prompt, system = llm.calls[0], llm.systems[0]
    assert system == EVENT_SYSTEM and "Не додавай фактів" in system and "ОЦІНКА" in system
    assert '<source n="1">РБК-Україна: ' + BUDGET_RBC[0] in prompt and '<source n="3">BBC News' in prompt
    # той самий аналіз — без моделі: GET (публічно), POST, головний екран і хронологія
    assert (await aclient.get("/api/events/1/analysis")).json()["source"] == "cache"
    assert (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()["source"] == "cache"
    top = (await aclient.get("/api/events/top")).json()["events"][0]
    assert (top["why"], top["about"], top["tone"]) == ("Від бюджету залежать видатки.",
                                                       "Уряд затвердив бюджет на 2027 рік.", "нейтральна")
    assert (await aclient.get("/api/events/1")).json()["why"] == "Від бюджету залежать видатки."
    assert len(llm.calls) == 1
    await collect(BUDGET_BBC_COM)                                            # той самий сайт (BBC) — версія та сама
    assert (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()["source"] == "cache"
    await collect(("Уряд затвердив бюджет на 2027 рік: думка DW", "https://www.dw.com/uk/budget/a-2"))
    llm.replies.append(insight(gist="Бюджет затверджено, реагують і в ЄС."))
    newer = (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()
    assert newer["source"] == "llm" and len(llm.calls) == 2                 # новий сайт — нова версія
    assert BUDGET_BBC_COM[0] not in llm.calls[1] and BUDGET_BBC[0] in llm.calls[1]   # від сайту — перше


async def test_single_source_analysis_has_no_comparison(aclient: httpx.AsyncClient) -> None:
    await collect(FOOTBALL)
    real_llm(insight(agree=["вигадано"], differ=[{"point": "вигадано теж", "sources": [1]}]))
    result = (await aclient.post("/api/events/1/analysis", headers=bot_headers())).json()
    assert result["ready"] and result["compare_note"] == ONE_SOURCE
    assert (result["agree"], result["differ"]) == ([], [])


async def test_analysis_invalid_json_twice_is_502(aclient: httpx.AsyncClient) -> None:
    await collect(BUDGET_RBC, BUDGET_PRAVDA)
    real_llm('{"gist": 1}', "не JSON")
    response = await aclient.post("/api/events/1/analysis", headers=bot_headers())
    assert response.status_code == 502


async def test_analysis_shares_analyze_rate_limit(aclient: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LIMITS, "analyze", (1, 60))
    await collect(BUDGET_RBC, BUDGET_PRAVDA)
    assert (await aclient.post("/api/events/1/analysis", headers=bot_headers())).status_code == 200
    limited = await aclient.post("/api/events/1/analysis", headers=bot_headers())
    assert limited.status_code == 429 and limited.headers["Retry-After"]
    assert (await aclient.get("/api/events/1/analysis")).status_code == 200    # GET — без моделі, без ліміту


# --- бот: аналіз події на картці ---------------------------------------------------------------------------------

async def test_bot_card_shows_ready_analysis_and_full_on_button(telegram: BotHarness) -> None:
    await collect(BUDGET_RBC)
    await collect(BUDGET_BBC, FOOTBALL)
    llm = real_llm(insight(agree=["Бюджет на 2027 рік затверджено"],
                           differ=[{"point": "Лише BBC — про реакцію", "sources": [2]}]))
    await telegram.say("/news")                                              # 1 — футбол (новіша), 2 — бюджет
    football = await telegram.press("1")
    assert "Збірна" in football.text and "🧠" not in football.text          # аналізу ще немає — нічого не вигадуємо
    assert "🧠 Аналіз події" in telegram.labels()                           # одне джерело — без порівняння
    await telegram.press("⬅️ До списку")
    await telegram.press("2")
    full = await telegram.press("🧠 Аналіз і що кажуть джерела")
    assert "• <b>Суть:</b> Уряд затвердив бюджет на 2027 рік." in full.text
    assert "<b>Що може бути далі</b> <i>(оцінка, не факт)</i>" in full.text
    assert "• Лише BBC — про реакцію <i>(BBC News)</i>" in full.text
    await telegram.press("⬅️ До списку")
    card = await telegram.press("2")                                         # готовий аналіз — одразу на картці
    assert "🧠 Уряд затвердив бюджет на 2027 рік." in card.text
    assert "❗ <b>Чому важливо:</b> Від бюджету залежать видатки." in card.text
    assert len(llm.calls) == 1


# --- збирач: аналіз головних подій заздалегідь -------------------------------------------------------------------

async def test_collector_precomputes_top_events_capped(aclient: httpx.AsyncClient,
                                                       monkeypatch: pytest.MonkeyPatch) -> None:
    from news_hub import collector as collector_module
    from news_hub.collector import Collector
    await collect(BUDGET_RBC, FUEL, FOOTBALL)
    await collect(BUDGET_PRAVDA, FUEL_PRAVDA)                                # 2 події з 2 джерел + 1 з одного
    llm = real_llm(insight(), insight(gist="Пальне дорожчає на АЗС знову."))
    worker = Collector(app.state.test_factory, app.state.redis, 15, llm=llm)
    monkeypatch.setattr(collector_module, "INSIGHT_TOP", 1)
    assert await worker._insights() == 1                                     # стеля за збір
    monkeypatch.setattr(collector_module, "INSIGHT_TOP", 5)
    assert await worker._insights() == 1                                     # готовий не рахуємо вдруге
    assert await worker._insights() == 0 and len(llm.calls) == 2             # футбол (1 джерело) — не головна подія
    top = (await aclient.get("/api/events/top")).json()["events"]
    assert all(event["why"] for event in top)                                # головний екран — уже з аналізом
    assert await worker._snapshots() == 0                                    # минулих днів немає — знімати нічого
    day = datetime.now(timezone.utc).astimezone(analytics.KYIV).date().isoformat()
    assert await app.state.redis.exists(f"analytics:snapshot:{day}")         # слот дня зайнятий — раз на день
