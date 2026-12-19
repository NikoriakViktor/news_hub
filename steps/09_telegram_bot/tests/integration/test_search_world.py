"""Крок 9: пошук, що знаходить («біткоїн» → «Біткоїну», bitcoin, мережа) і світові стрічки з перекладом.

Без мережі: стрічки — збережені відповіді живих сайтів (tests/fixtures/feeds, по 4 новини з кожної, знято
10.12.2026), пошук Google Новин — так само збережена відповідь; «сайт» для safe_fetch — локальний aiohttp-сервер.
Модель — FakeLLM зі сценарієм (name ≠ "fake" — API вважає її справжньою).
"""
import json
from collections.abc import AsyncIterator
from pathlib import Path

import fakeredis
import httpx
import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestServer

from news_hub import websearch
from news_hub.api import app, fanout_for, get_session_factory
from news_hub.collector import Collector
from news_hub.llm import FakeLLM, LLMUnavailable, TruncatedLLMOutput
from news_hub.middleware import LIMITS
from news_hub.models import NewsItem
from news_hub.repository import NewsRepository
from news_hub.safe_fetch import FetchError, FetchPolicy
from news_hub.search import llm_variants
from news_hub.sites import FOREIGN_FEEDS, SITES, site_of
from news_hub.describe import BATCH, BATCH_MAX_TOKENS, ToDescribe, describe_news
from news_hub.websearch import web_fetcher, web_search

from .conftest import BotHarness, fake_scraper

pytestmark = pytest.mark.asyncio

FEEDS = Path(__file__).parent.parent / "fixtures" / "feeds"
GOOGLE = (FEEDS / "google_news.xml").read_text(encoding="utf-8")
FIXTURE = {"bbc.co.uk": "bbc", "theguardian.com": "guardian", "dw.com": "dw", "euronews.com": "euronews",
           "aljazeera.com": "aljazeera", "npr.org": "npr", "coindesk.com": "coindesk",
           "cointelegraph.com": "cointelegraph"}


def bot_headers(user: int = 1) -> dict[str, str]:
    from news_hub.security import create_access_token, load_admin_settings
    settings = load_admin_settings()
    assert settings is not None
    return {"Authorization": f"Bearer {create_access_token(settings, 'bot', role='bot')}", "X-Bot-User": str(user)}


def real_llm(*replies: str | Exception) -> FakeLLM:
    llm = FakeLLM(replies)
    llm.name = "scripted"
    app.state.llm = llm
    return llm


async def add(*items: tuple[str, str], **extra: object) -> None:
    factory = app.dependency_overrides[get_session_factory]()
    async with factory() as session:
        await NewsRepository(session).insert_new(
            NewsItem.model_validate({"title": title, "url": url, **extra}) for title, url in items)
        await session.commit()


class FakeWeb:
    """Замість safe_fetch для пошуку в мережі: збережена відповідь Google Новин і лічильник запитів."""

    def __init__(self, body: str = GOOGLE, error: Exception | None = None) -> None:
        self.body, self.error, self.urls = body, error, list[str]()

    async def __call__(self, url: str) -> str:
        self.urls.append(url)
        if self.error is not None:
            raise self.error
        return self.body


@pytest.fixture
def fake_web(aclient: httpx.AsyncClient) -> FakeWeb:
    fake = FakeWeb()
    app.state.web_fetch = fake
    return fake


# --- 1a: регістр кирилиці (у SQLite lower() знижує лише латиницю; у PostgreSQL — усе) ---

async def test_cyrillic_case_insensitive(aclient: httpx.AsyncClient) -> None:
    """SQLite lower()/LIKE знижує лише латиницю — раніше «нбу» не знаходило «НБУ»."""
    await add(("НБУ знизив облікову ставку до 13%", "https://www.rbc.ua/rus/news/nbu-1.html"))
    for q in ("нбу", "НБУ", "Нбу", "облікову СТАВКУ"):
        found = (await aclient.get("/api/news/search", params={"q": q})).json()
        assert [item["title"] for item in found] == ["НБУ знизив облікову ставку до 13%"], q


# --- 1b, 1c: основи, словник, підсумок і ключові слова ---------------------------------------

async def test_search_by_stem_and_aliases(aclient: httpx.AsyncClient) -> None:
    await add(("Курс біткоїна впав нижче 90 тисяч доларів", "https://www.rbc.ua/rus/news/btc-1.html"),
              ("Біткоїну пророкують нові рекорди до кінця року", "https://www.rbc.ua/rus/news/btc-2.html"),
              ("Bitcoin slides as ETF outflows continue", "https://www.coindesk.com/markets/2026/12/10/btc"),
              ("Погода на вихідні: синоптики обіцяють сніг", "https://www.rbc.ua/rus/news/weather.html"))
    body = (await aclient.get("/api/search", params={"q": "біткоїн"}, headers=bot_headers())).json()
    assert {item["url"].rsplit("/", 1)[-1] for item in body["items"]} == {"btc-1.html", "btc-2.html", "btc"}
    assert "bitcoin" in body["variants"] and body["web_status"] == "skipped"          # знайшлося 3 — мережа не потрібна


async def test_search_finds_summary_keywords_and_original(aclient: httpx.AsyncClient) -> None:
    await add(("Курс гривні на завтра: що чекати", "https://www.rbc.ua/rus/news/uah-1.html"))
    await add(("Айзенкот розширив коаліцію перед голосуванням", "https://www.bbc.co.uk/news/articles/c1"),
              original_title="Eisenkot expands coalition ahead of vote", lang="uk")
    factory = app.dependency_overrides[get_session_factory]()
    async with factory() as session:
        repo = NewsRepository(session)
        [row] = await repo.search("гривні")
        from news_hub.analysis import NewsAnalysis
        await repo.save_analysis(row, NewsAnalysis(summary="Нацбанк прогнозує стабільний курс",
                                                   category="Економіка", sentiment="нейтральна",
                                                   keywords=["Долар", "Гривня"]))
        await session.commit()
    by_summary = (await aclient.get("/api/news/search", params={"q": "НАЦБАНК"})).json()
    by_keyword = (await aclient.get("/api/news/search", params={"q": "долар"})).json()
    by_original = (await aclient.get("/api/news/search", params={"q": "coalition"})).json()
    assert [n["id"] for n in by_summary] == [n["id"] for n in by_keyword] == [row.id]
    assert by_original[0]["original_title"] == "Eisenkot expands coalition ahead of vote"


async def test_llm_variants_used_and_cached(aclient: httpx.AsyncClient) -> None:
    await add(("Solana rallies after network upgrade", "https://www.coindesk.com/markets/2026/12/10/sol"))
    llm = real_llm(json.dumps({"variants": ["Solana", "SOL"]}))
    first = (await aclient.get("/api/search", params={"q": "солана", "web": "false"}, headers=bot_headers())).json()
    assert [n["url"][-3:] for n in first["items"]] == ["sol"] and "solana" in first["variants"]
    assert first["web_status"] == "off"
    again = (await aclient.get("/api/search", params={"q": "Солана", "web": "false"}, headers=bot_headers())).json()
    assert len(again["items"]) == 1 and len(llm.calls) == 1                      # варіанти — з кешу Redis
    assert "<query>солана</query>" in llm.calls[0]


async def test_llm_variants_failure_is_not_an_error(aclient: httpx.AsyncClient) -> None:
    assert await llm_variants("солана", FakeLLM([LLMUnavailable("x")]), app.state.redis) == []
    llm = FakeLLM([LLMUnavailable("моделі Gemini зараз недоступні")])
    llm.name = "scripted"
    assert await llm_variants("солана", llm, app.state.redis) == []


# --- 2: пошук у мережі ---------------------------------------------------------------------

async def test_web_fallback_when_local_is_thin(aclient: httpx.AsyncClient, fake_web: FakeWeb) -> None:
    body = (await aclient.get("/api/search", params={"q": "біткоїн"}, headers=bot_headers())).json()
    assert body["items"] == [] and body["web_status"] == "ok" and len(body["web"]) == 4     # у знімку — 4
    first = body["web"][0]
    assert first["source"] == "Мінфін" and not first["title"].endswith("- Мінфін")
    assert first["url"].startswith("https://news.google.com/")
    assert fake_web.urls == ["https://news.google.com/rss/search?q=%D0%B1%D1%96%D1%82%D0%BA%D0%BE%D1%97%D0%BD"
                             "&hl=uk&gl=UA&ceid=UA%3Auk"]
    await aclient.get("/api/search", params={"q": "Біткоїн"}, headers=bot_headers())
    assert len(fake_web.urls) == 1                                                 # кеш Redis: удруге — без мережі


async def test_web_failure_is_reported(aclient: httpx.AsyncClient) -> None:
    app.state.web_fetch = FakeWeb(error=FetchError("TimeoutError"))
    body = (await aclient.get("/api/search", params={"q": "біткоїн"}, headers=bot_headers())).json()
    assert (body["web_status"], body["web"]) == ("failed", [])


async def test_web_search_limit(aclient: httpx.AsyncClient, fake_web: FakeWeb,
                                monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(LIMITS, "web", (1, 60))
    statuses = [(await aclient.get("/api/search", params={"q": q}, headers=bot_headers())).json()["web_status"]
                for q in ("біткоїн", "ефіріум")]
    assert statuses == ["ok", "limited"]
    other = (await aclient.get("/api/search", params={"q": "ефіріум"}, headers=bot_headers(2))).json()
    assert other["web_status"] == "ok"                                             # ліміт — на людину


async def test_web_search_limit_fails_open_without_redis(aclient: httpx.AsyncClient, fake_web: FakeWeb) -> None:
    """Redis недоступний: ліміт пошуку не порахувати — пошук іде без нього (як rate_limit), а не 500."""
    server = fakeredis.FakeServer()
    server.connected = False
    working, app.state.redis = app.state.redis, fakeredis.FakeAsyncRedis(server=server, decode_responses=True)
    try:
        response = await aclient.get("/api/search", params={"q": "біткоїн"}, headers=bot_headers())
    finally:
        app.state.redis = working
    assert response.status_code == 200 and response.json()["web_status"] == "ok"


@pytest_asyncio.fixture
async def google() -> AsyncIterator[TestServer]:
    async def rss(request: web.Request) -> web.Response:
        assert request.query["hl"] == "uk"
        return web.Response(text=GOOGLE, content_type="application/xml")

    server_app = web.Application()
    server_app.router.add_get("/rss/search", rss)
    async with TestServer(server_app) as server:
        yield server


async def test_web_search_goes_through_safe_fetch(aclient: httpx.AsyncClient, google: TestServer,
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    """Справжній safe_fetch проти локального «Google»: дозволено лише явно; типова політика — відмова (SSRF)."""
    monkeypatch.setattr(websearch, "GOOGLE_NEWS", str(google.make_url("/rss/search")))
    local = FetchPolicy(allow_ip=lambda ip: ip.is_loopback, allowed_ports=frozenset({google.port}))
    result = await web_search("біткоїн", app.state.redis, web_fetcher(local))
    assert result.status == "ok" and len(result.items) == 4
    blocked = await web_search("ефіріум", app.state.redis, web_fetcher())                # 127.0.0.1 — заборонено
    assert blocked.status == "failed"


async def test_ask_answers_from_web(aclient: httpx.AsyncClient, fake_web: FakeWeb) -> None:
    llm = real_llm(json.dumps({"answer": "Біткоїн подешевшав через квантові ризики.", "sources": [-1, -99]}))
    body = (await aclient.post("/api/ask", json={"question": "Що з біткоїном?"}, headers=bot_headers())).json()
    assert body["answer"].startswith("Біткоїн подешевшав") and body["sources"] == []
    assert [item["source"] for item in body["web"]] == ["Мінфін"]                 # -99 — вигадка моделі
    assert '<news id="-1">' in llm.calls[0] and "(Мінфін)" in llm.calls[0]


async def test_ask_without_model_lists_web(aclient: httpx.AsyncClient, fake_web: FakeWeb) -> None:
    body = (await aclient.post("/api/ask", json={"question": "Що з біткоїном?"}, headers=bot_headers())).json()
    assert body["analysis"] is False and len(body["web"]) == 4 and body["web_status"] == "ok"


# --- 3: світові стрічки -----------------------------------------------------------------

def feed_for(url: str) -> str:
    """Адреса стрічки (feeds.bbci.co.uk — не домен статей bbc.co.uk) → збережена відповідь цього сайту."""
    [site] = [site for site in SITES if site.feed == url]
    return (FEEDS / f"{FIXTURE[site.domain]}.xml").read_text(encoding="utf-8")


async def fetch_fixture(url: str) -> str:
    if url.startswith("https://www.pravda.com.ua/"):
        return (FEEDS.parent / "pravda_rss.xml").read_text(encoding="utf-8")
    return feed_for(url)


async def collector(llm: FakeLLM | None = None) -> Collector:
    factory = app.dependency_overrides[get_session_factory]()
    return Collector(factory, app.state.redis, 15, scrape=fake_scraper, fetch_text=fetch_fixture,
                     notify=fanout_for(app, app.state.redis, factory), llm=llm, foreign=True)


async def test_foreign_feeds_without_model_stay_english(aclient: httpx.AsyncClient) -> None:
    report = await (await collector())()
    assert report is not None and report.errors == []
    world = (await aclient.get("/api/events", params={"group": "world", "limit": 50})).json()
    crypto = (await aclient.get("/api/events", params={"group": "crypto", "limit": 50})).json()
    ua = (await aclient.get("/api/events", params={"group": "ua", "limit": 50})).json()
    assert len(world) == 24 and len(crypto) == 8                                   # 6 і 2 стрічки по 4 новини
    assert {item["lang"] for item in world + crypto} == {"en"}
    assert {item["original_title"] for item in world} == {None}
    assert {site_of(item["source"]).group for item in ua} == {"ua"}               # type: ignore[union-attr]
    assert {item["category"] for item in crypto} == {"Крипто"}
    assert len(FOREIGN_FEEDS) == 8


def described(count: int, start: int = 0) -> str:
    """Відповідь моделі на пакет: переклади й описи, що різняться словами (однакові слова — одна подія)."""
    words = ["вибори", "посуха", "біржа", "космос", "футбол", "вакцина", "кордон", "нафта", "театр", "повінь",
             "банк", "уряд", "армія", "школа", "лікарня", "музей", "порт", "вулкан"]
    return json.dumps({"items": [{"n": n + 1,
                                  "title": f"Перекладений заголовок: {words[m % 18]} {words[(m * 7 + 3) % 18]}ові {m}",
                                  "brief": f"Опис новини одним реченням: {words[(m * 5 + 1) % 18]} {m}."}
                                 for n, m in enumerate(range(start, start + count))]}, ensure_ascii=False)


async def test_foreign_titles_translated_and_described_in_batches(aclient: httpx.AsyncClient) -> None:
    """Переклад і опис — тими самими викликами: 32 англійські + 3 «Правди» з лідом → 15 + 15 + 5, три виклики."""
    llm = real_llm(described(BATCH), described(BATCH, BATCH), described(BATCH, 2 * BATCH))
    report = await (await collector(llm))()
    assert report is not None
    describe_calls = [call for call in llm.calls if call.startswith('<item n="1"')]
    assert len(describe_calls) == 3 and report.described == 35
    world = (await aclient.get("/api/events", params={"group": "world", "limit": 50})).json()
    assert {item["lang"] for item in world} == {"uk"}
    assert all(item["title"].startswith("Перекладений") and item["original_title"] for item in world)
    assert all(item["brief"].startswith("Опис новини") and item["lead"] for item in world)    # лід — англійський
    feed = (await aclient.get("/api/events", params={"lang": "uk", "limit": 50})).json()
    assert {source for item in feed for source in item["sources"]} >= {"bbc.co.uk", "rbc.ua"}   # переклад — у стрічці
    pravda = [item for item in feed if item["source"] == "pravda.com.ua"]
    assert pravda and all(item["brief"] and item["lead"] for item in pravda)
    rbc = [item for item in feed if item["source"] == "rbc.ua"]
    assert rbc and {item["brief"] for item in rbc} == {None}       # ліду немає — моделі нема з чого писати опис


def english(n: int) -> ToDescribe:
    return ToDescribe(f"https://www.bbc.co.uk/news/{n}", f"English headline number {n} about the world",
                      "A longer lead that says what exactly happened and where.", "en")


async def test_describe_cache_cap_and_missing(aclient: httpx.AsyncClient) -> None:
    items = [english(n) for n in range(3)]
    llm = real_llm(json.dumps({"items": [{"n": 2, "title": "Переклад другого заголовка новини",
                                          "brief": "Опис другої новини одним реченням."}]}, ensure_ascii=False),
                   described(2))
    first = await describe_news(items[:2], llm, app.state.redis)
    assert list(first) == [items[1].key]                  # n=1 модель пропустила — без опису, n=2 не зсунувся
    assert first[items[1].key].title == "Переклад другого заголовка новини"
    capped = await describe_news(items, llm, app.state.redis, limit=1)   # 1 — з кешу, з двох інших — лише один
    assert set(capped) == {items[0].key, items[1].key} and len(llm.calls) == 2
    await describe_news(items[:2], llm, app.state.redis)
    assert len(llm.calls) == 2                                                     # удруге — з кешу
    assert await describe_news(items, FakeLLM(), app.state.redis) == {}           # FakeLLM — нічого не пишемо


async def test_truncated_batch_retried_in_halves(aclient: httpx.AsyncClient) -> None:
    """Живий випадок: Claude Haiku 5.5 обрізав відповідь на 15 новин на 2048 токенах — і пакет губився цілком.
    Тепер пакет просить власну стелю, а обрізана відповідь — повтор двома половинами (8 + 7)."""
    items = [english(n) for n in range(BATCH + 1)]
    llm = real_llm(TruncatedLLMOutput("обрізано"), described(8), described(7), described(1))
    done = await describe_news(items, llm, app.state.redis)
    assert len(done) == BATCH + 1 and all(value.brief for value in done.values())
    sizes = [call.count("<item ") for call in llm.calls]
    assert sizes == [15, 8, 7, 1] and set(llm.limits) == {BATCH_MAX_TOKENS}


async def test_truncated_halves_do_not_loop(aclient: httpx.AsyncClient) -> None:
    """Обрізано й після поділу — ці новини без опису (наступний збір спробує знову), наступний пакет іде далі."""
    items = [english(n) for n in range(BATCH + 1)]
    llm = real_llm(*[TruncatedLLMOutput("обрізано")] * 3, described(1))
    done = await describe_news(items, llm, app.state.redis)
    assert list(done) == [items[-1].key] and len(llm.calls) == 4


async def test_describe_rejects_bad_briefs(aclient: httpx.AsyncClient) -> None:
    title = "Уряд затвердив бюджет на наступний рік"
    items = [ToDescribe("https://www.rbc.ua/rus/news/a.html", title, "Лід про бюджет з подробицями.", "uk"),
             ToDescribe("https://www.rbc.ua/rus/news/b.html", "Інша новина про погоду на вихідні", None, "uk"),
             ToDescribe("https://www.rbc.ua/rus/news/c.html", "Третя новина про ціни на пальне", "Лід про пальне.",
                        "uk")]
    llm = real_llm(json.dumps({"items": [{"n": 1, "title": None, "brief": title + "."},
                                         {"n": 2, "title": None, "brief": "Вигаданий опис без ліду, якого не було."},
                                         {"n": 3, "title": None, "brief": "Слово " * 60}]}, ensure_ascii=False))
    done = await describe_news(items, llm, app.state.redis)
    assert done[items[0].key].brief is None                               # повтор заголовка — не опис
    assert done[items[1].key].brief is None                               # без ліду — не вигадуємо
    long = done[items[2].key].brief
    assert long is not None and len(long) <= 160 and long.endswith("…")   # задовге — обрізано по слову
    assert '<item n="2" lang="uk"><title>Інша новина про погоду на вихідні</title><lead></lead></item>' in llm.calls[0]


async def test_events_group_translated_with_ukrainian(aclient: httpx.AsyncClient) -> None:
    factory = app.dependency_overrides[get_session_factory]()
    items = [NewsItem.model_validate({"title": "Айзенкот розширив коаліцію перед голосуванням про довіру уряду",
                                      "url": "https://www.rbc.ua/rus/news/israel-1.html"}),
             NewsItem.model_validate({"title": "Айзенкот розширив коаліцію перед голосуванням про довіру",
                                      "url": "https://www.bbc.co.uk/news/articles/c54gn4yvp32jo",
                                      "original_title": "Eisenkot expands coalition ahead of vote", "lang": "uk"})]
    for item in items:                                                             # два збори, як у житті
        async with factory() as session:
            new = await NewsRepository(session).insert_new([item])
            await session.commit()
        await fanout_for(app, app.state.redis, factory)(new)
    events = (await aclient.get("/api/events", params={"lang": "uk"})).json()
    assert len(events) == 1 and events[0]["size"] == 2 and set(events[0]["sources"]) == {"rbc.ua", "bbc.co.uk"}


async def test_foreign_feeds_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    from news_hub.collector import load_foreign_feeds
    assert load_foreign_feeds({}) is True and load_foreign_feeds({"FOREIGN_FEEDS": "off"}) is False
    with pytest.raises(RuntimeError):
        load_foreign_feeds({"FOREIGN_FEEDS": "maybe"})


# --- бот ------------------------------------------------------------------------------

async def test_bot_search_shows_web_results(telegram: BotHarness) -> None:
    app.state.web_fetch = FakeWeb()
    [reply] = await telegram.say("/search біткоїн")
    assert reply.startswith("🔎 <b>Пошук:</b> «біткоїн»") and "<b>🌐 З мережі</b>" in reply
    assert "🌐 <a href=\"https://news.google.com/" in reply and "Мінфін · з мережі" in reply
    app.state.web_fetch = FakeWeb(error=FetchError("TimeoutError"))
    [failed] = await telegram.say("/search ефіріум")
    assert "Пошук у мережі зараз не відповідає" in failed and "Нічого не знайшов." not in failed


async def test_bot_world_button_and_filters(telegram: BotHarness) -> None:
    await add(("Israel's Eisenkot expands coalition ahead of vote", "https://www.bbc.co.uk/news/articles/c1"))
    await add(("Айзенкот розширив коаліцію перед голосуванням", "https://www.dw.com/en/eisenkot/a-1"),
              original_title="Eisenkot expands coalition ahead of vote", lang="uk")
    await add(("Уряд затвердив бюджет на рік", "https://www.rbc.ua/rus/news/budget.html"))
    [reply] = await telegram.say("🌍 Світ")
    assert reply.startswith("<b>🌍 Світ</b>") and "🇬🇧 <b><a href=\"https://www.bbc.co.uk/" in reply
    assert "бюджет" not in reply
    assert {"🇺🇦 Україна", "• 🌍 Світ", "₿ Крипто"} <= set(telegram.labels())
    card = await telegram.press("1")
    assert "<i>оригінал: Eisenkot expands coalition ahead of vote</i>" in card.text
    await telegram.press("⬅️ До списку")
    ua = await telegram.press("🇺🇦 Україна")
    assert "бюджет" in ua.text and "Айзенкот" not in ua.text
    stats = (await telegram.say("📊 Статистика"))[0]
    assert "Звідки: 🌍 Світ 2 · 🇺🇦 Україна 1" in stats and "англійською 1" in stats
