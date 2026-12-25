"""Крок 9: API для бота-фронтенду і людей — ролі токена, ліміт на людину, підписки, налаштування чату,
«простіше», питання, дайджест, Mini App (initData), збирач за розкладом."""
import asyncio
import json
import time
from pathlib import Path

import httpx
import pytest

from news_hub.api import NewsFanout, app, get_session_factory
from news_hub.collector import DEFAULT_RSS, Collector, run_schedule
from news_hub.llm import FakeLLM
from news_hub.middleware import LIMITS
from news_hub.models import NewsItem
from news_hub.notify import Notifier
from news_hub.repository import NewsRepository, SourceRepository, SubscriptionRepository
from news_hub.security import Role, create_access_token, decode_token, load_admin_settings
from news_hub.webapp_auth import sign_init_data

from tests.telegram_twin import TelegramTwin

from .conftest import fake_scraper

pytestmark = pytest.mark.asyncio
FEED = (Path(__file__).parent.parent / "fixtures" / "pravda_rss.xml").read_text(encoding="utf-8")


def token(role: Role = "bot", subject: str = "bot") -> str:
    settings = load_admin_settings()
    assert settings is not None
    return create_access_token(settings, subject, role=role)


def as_bot(user: int | None = None, role: Role = "bot") -> dict[str, str]:
    headers = {"Authorization": f"Bearer {token(role, 'bot' if role == 'bot' else 'admin')}"}
    if user is not None:
        headers["X-Bot-User"] = str(user)
    return headers


async def add_news(*titles: str) -> None:
    """Українські новини за адресами /rus/ — так на rbc.ua (models.LANGS)."""
    async with app.dependency_overrides[get_session_factory]()() as session:
        for number, title in enumerate(titles, 1):
            await NewsRepository(session).create(NewsItem.model_validate(
                {"title": title, "url": f"https://www.rbc.ua/rus/news/api-{number}.html"}))
        await session.commit()


def real_llm(*replies: str) -> FakeLLM:
    llm = FakeLLM(replies)
    llm.name = "scripted"
    app.state.llm = llm
    return llm


# --- ліміт на людину ------------------------------------------------------------------

async def test_bot_user_header_splits_the_limit_only_with_bot_token(aclient: httpx.AsyncClient,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    """Усі люди бота приходять з однієї адреси. З токеном ролі `bot` ліміт — на X-Bot-User; без нього заголовок
    ігнорується (інакше будь-хто обходив би ліміт, вигадуючи id)."""
    monkeypatch.setitem(LIMITS, "analyze", (1, 60))
    await add_news("НБУ знизив облікову ставку до 13%")
    url = "/api/news/1/explain"
    assert (await aclient.post(url, headers=as_bot(1))).status_code == 200
    assert (await aclient.post(url, headers=as_bot(1))).status_code == 429             # та сама людина
    assert (await aclient.post(url, headers=as_bot(2))).status_code == 200             # інша людина — свій ліміт
    admin = {"Authorization": f"Bearer {token('admin', 'admin')}"}
    first = await aclient.post(url, headers={**admin, "X-Bot-User": "3"})
    second = await aclient.post(url, headers={**admin, "X-Bot-User": "4"})
    assert first.status_code == 200 and second.status_code == 429                    # адмін: ключ — адреса
    forged = {"Authorization": "Bearer not-a-token", "X-Bot-User": "5"}         # вигаданий id без токена бота
    assert (await aclient.post(url, headers=forged)).status_code == 429        # заголовок проігноровано: ключ — адреса


async def test_roles(aclient: httpx.AsyncClient) -> None:
    """Підписки — лише бот: токен адміна → 403. Дії з LLM — адмін, бот чи людина з Mini App; анонім → 401."""
    assert (await aclient.get("/api/subscriptions/1001")).status_code == 403           # aclient — з токеном адміна
    assert (await aclient.get("/api/subscriptions/1001", headers=as_bot())).json() == []
    await add_news("НБУ знизив облікову ставку до 13%")
    for role in ("admin", "bot", "user"):
        response = await aclient.post("/api/news/1/explain", headers={"Authorization": f"Bearer {token(role)}"})
        assert response.status_code == 200, role
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.post("/api/ask", json={"question": "Що з бюджетом?"})).status_code == 401


# --- підписки й налаштування чату -------------------------------------------------------

async def test_subscription_endpoints(aclient: httpx.AsyncClient) -> None:
    bot = as_bot()
    created = await aclient.post("/api/subscriptions/1001", json={"keyword": "Бюджет"}, headers=bot)
    assert created.status_code == 201 and created.json() == {"id": 1, "keyword": "бюджет", "created": True}
    again = await aclient.post("/api/subscriptions/1001", json={"keyword": "бюджет"}, headers=bot)
    assert again.status_code == 200 and again.json()["created"] is False
    bad = await aclient.post("/api/subscriptions/1001", json={"keyword": "два слова"}, headers=bot)
    assert bad.status_code == 422 and bad.json() == {"detail": "одне слово, 2–40 літер"}
    for number in range(9):
        await aclient.post("/api/subscriptions/1001", json={"keyword": f"слово{number}"}, headers=bot)
    full = await aclient.post("/api/subscriptions/1001", json={"keyword": "зайве"}, headers=bot)
    assert full.status_code == 409 and full.json() == {"detail": "не більше 10 підписок"}
    # чужий чат не може видалити підписку за id
    assert (await aclient.delete("/api/subscriptions/2002/1", headers=bot)).status_code == 404
    assert (await aclient.delete("/api/subscriptions/1001/1", headers=bot)).status_code == 204
    keywords = [item["keyword"] for item in (await aclient.get("/api/subscriptions/1001", headers=bot)).json()]
    assert "бюджет" not in keywords and len(keywords) == 9


async def test_chat_settings(aclient: httpx.AsyncClient) -> None:
    url, bot = "/api/chats/-1001234567890/settings", as_bot()
    assert (await aclient.get(url, headers=bot)).json() == {"digest_enabled": False, "digest_hour": 9,
                                                            "chat_id": -1001234567890}
    saved = await aclient.put(url, json={"digest_enabled": True, "digest_hour": 7}, headers=bot)
    assert saved.json() == {"digest_enabled": True, "digest_hour": 7, "chat_id": -1001234567890}
    assert (await aclient.get(url, headers=bot)).json()["digest_hour"] == 7
    assert (await aclient.put(url, json={"digest_enabled": True, "digest_hour": 24}, headers=bot)).status_code == 422


# --- функції LLM для людей ----------------------------------------------------------------

async def test_features_and_honest_answers_without_model(aclient: httpx.AsyncClient) -> None:
    await add_news("Уряд затвердив бюджет на рік")
    for llm in (FakeLLM(), None):
        app.state.llm = llm
        features = (await aclient.get("/api/features")).json()
        assert features["analysis"] is False and features["provider"] is None
        assert "GEMINI_API_KEY" in features["note"]
        explained = (await aclient.post("/api/news/1/explain", headers=as_bot(1))).json()
        assert explained["analysis"] is False and explained["text"] is None
        asked = (await aclient.post("/api/ask", json={"question": "Що з бюджетом?"}, headers=as_bot(1))).json()
        assert asked["analysis"] is False and [n["title"] for n in asked["sources"]] == ["Уряд затвердив бюджет на рік"]
        digest = (await aclient.get("/api/digest")).json()
        assert digest["analysis"] is False and digest["groups"] == [] and digest["pending"] == []
        assert [item["title"] for item in digest["headlines"]] == ["Уряд затвердив бюджет на рік"]


async def test_explain_is_cached(aclient: httpx.AsyncClient) -> None:
    await add_news("НБУ знизив облікову ставку до 13%")
    llm = real_llm(json.dumps({"text": "Банк зробив кредити дешевшими для всіх."}, ensure_ascii=False))
    first = (await aclient.post("/api/news/1/explain", headers=as_bot(1))).json()
    second = (await aclient.post("/api/news/1/explain", headers=as_bot(1))).json()
    assert (first["source"], second["source"]) == ("llm", "cache") and first["text"] == second["text"]
    assert len(llm.calls) == 1 and "<news>" in llm.calls[0]                          # заголовок — як дані


async def test_ask_uses_only_found_news(aclient: httpx.AsyncClient) -> None:
    await add_news("Уряд затвердив бюджет на рік", "Погода на вихідні")
    llm = real_llm(json.dumps({"answer": "Бюджет затверджено.", "sources": [1, 2, 999]}))
    body = (await aclient.post("/api/ask", json={"question": "Що з бюджетом?"}, headers=as_bot(1))).json()
    assert body["answer"] == "Бюджет затверджено."
    assert [item["id"] for item in body["sources"]] == [1]                     # 2 не знайдено пошуком, 999 — вигадка
    assert "<question>" in llm.calls[0] and "Погода" not in llm.calls[0]
    nothing = (await aclient.post("/api/ask", json={"question": "Що з футболом?"}, headers=as_bot(1))).json()
    assert nothing["answer"] == "У зібраних новинах про це нічого немає." and len(llm.calls) == 1


async def test_digest_groups(aclient: httpx.AsyncClient) -> None:
    await add_news("НБУ знизив облікову ставку до 13%", "Синоптики прогнозують заморозки", "Ще одна новина")
    real_llm(json.dumps({"summary": "Ставку знижено", "category": "Економіка", "sentiment": "позитивна",
                         "keywords": []}, ensure_ascii=False),
             json.dumps({"summary": "Буде холодно", "category": "Інше", "sentiment": "негативна",
                         "keywords": []}, ensure_ascii=False))
    for news_id in (1, 2):
        await aclient.post(f"/api/news/{news_id}/analyze")
    digest = (await aclient.get("/api/digest")).json()
    assert [group["topic"] for group in digest["groups"]] == ["Економіка", "Інше"]      # «Інше» — останнє
    assert digest["pending"] == [3] and [h["id"] for h in digest["headlines"]] == [3]


# --- Mini App --------------------------------------------------------------------------

async def test_webapp_page_and_auth(aclient: httpx.AsyncClient) -> None:
    page = await aclient.get("/app")
    assert page.status_code == 200 and "<title>news_hub</title>" in page.text
    assert "frame-ancestors" in page.headers["Content-Security-Policy"] and "X-Frame-Options" not in page.headers
    body = {"init_data": "user=%7B%22id%22%3A1%7D&hash=x"}
    assert (await aclient.post("/api/webapp/auth", json=body)).status_code == 503       # бота немає
    from news_hub.bot.settings import BotSettings
    app.state.telegram = BotSettings(token="123:SECRET")
    try:
        await check_init_data(aclient)
    finally:
        app.state.telegram = None


async def check_init_data(aclient: httpx.AsyncClient) -> None:
    fields = {"auth_date": str(int(time.time())), "user": json.dumps({"id": 1001, "first_name": "Олена"})}
    good = await aclient.post("/api/webapp/auth", json={"init_data": sign_init_data(fields, "123:SECRET")})
    assert good.status_code == 200 and good.json()["user_id"] == 1001
    settings = load_admin_settings()
    assert settings is not None
    payload = decode_token(settings, good.json()["access_token"])
    assert (payload["role"], payload["sub"]) == ("user", "tg1001")
    forged = sign_init_data(fields, "999:OTHER")                                       # підписано не нашим ботом
    assert (await aclient.post("/api/webapp/auth", json={"init_data": forged})).status_code == 401
    old = sign_init_data({**fields, "auth_date": str(int(time.time()) - 2 * 86400)}, "123:SECRET")
    assert (await aclient.post("/api/webapp/auth", json={"init_data": old})).json() == {
        "detail": "initData застарів: відкрий застосунок ще раз"}


# --- збирач за розкладом ------------------------------------------------------------------

async def test_collector_runs_once_per_interval(aclient: httpx.AsyncClient, twin: TelegramTwin) -> None:
    factory = app.dependency_overrides[get_session_factory]()
    async with factory() as session:
        await SubscriptionRepository(session).subscribe(1001, "бюджет")
        await session.commit()
    fetched: list[str] = []

    async def fetch_text(url: str) -> str:
        fetched.append(url)
        return FEED

    from news_hub.bot.factory import create_bot
    bot = create_bot(twin.token, twin.url)
    try:
        collector = Collector(factory, app.state.redis, 15, scrape=fake_scraper, fetch_text=fetch_text,
                              notify=NewsFanout(app.state.redis, Notifier(bot, factory)))
        report = await collector()
        assert report is not None and fetched == list(DEFAULT_RSS)              # джерел немає — «Українська правда»
        assert report.saved >= 2 and report.notified == 1
        assert twin.sent(1001)[0].startswith("🔔 Нові новини за підписками (бюджет):")
        assert await collector() is None                                       # слот зайнятий до кінця інтервалу
        await app.state.redis.delete("collector:slot")
        async with factory() as session:
            await SourceRepository(session).create("https://example.org/rss", "Приклад")
            await session.commit()
        fetched.clear()
        again = await collector()
        assert again is not None and fetched == ["https://example.org/rss"] and again.saved == 0
    finally:
        await bot.session.close()


async def test_collector_respects_scrape_limit(aclient: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LIMITS, "scrape", (0, 60))
    factory = app.dependency_overrides[get_session_factory]()

    async def no_fetch(url: str) -> str:
        raise AssertionError("ліміт вичерпано — збирати не можна")

    assert await Collector(factory, app.state.redis, 15, scrape=fake_scraper, fetch_text=no_fetch)() is None


async def test_schedule_survives_a_failing_task() -> None:
    calls: list[str] = []

    async def good() -> None:
        calls.append("good")

    async def bad() -> None:
        calls.append("bad")
        raise RuntimeError("впала")

    task = asyncio.create_task(run_schedule([bad, good], tick=0.01))
    for _ in range(500):                                     # не фіксований sleep: під навантаженням CI повільніший
        if calls.count("good") >= 2:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert calls.count("good") >= 2 and calls.count("bad") >= 2
