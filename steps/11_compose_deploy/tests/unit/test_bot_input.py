"""Крок 9: чисті функції бота-фронтенду — розбір тексту, «15 хв тому» за Києвом, підпис initData Mini App,
Origin для WebSocket, змінні середовища нових можливостей."""
import json
from datetime import datetime, time, timezone

import pytest

from news_hub.bot.formatting import KYIV, published_at, relative_time
from news_hub.bot.parsing import is_menu_input, news_count, parse_input
from news_hub.bot.settings import load_webapp_url
from news_hub.collector import load_collect_interval
from news_hub.live import load_allowed_origins, origin_allowed
from news_hub.webapp_auth import InitDataError, sign_init_data, verify_init_data


@pytest.mark.parametrize(("text", "expected"), [
    ("/news", ("news", "")), ("/news 3", ("news", "3")), ("/news/3", ("news", "3")), ("/news3", ("news", "3")),
    ("/news@news_hub_bot 3", ("news", "3")), ("новини 5", ("news", "5")), ("News 5", ("news", "5")),
    ("📰 Новини", ("news", "")), ("/news багато", ("news", "багато")),
    ("новини про бюджет", ("unknown", "новини про бюджет")),          # це не команда, а речення
    ("newsletter", ("unknown", "newsletter")),
    ("/search бюджет", ("search", "бюджет")), ("пошук бюджет", ("search", "бюджет")), ("🔎 Пошук", ("search", "")),
    ("🔔 Підписки", ("subs", "")), ("/subscribe Бюджет", ("subscribe", "Бюджет")), ("/START", ("start", "")),
    ("Що з бюджетом?", ("ask", "Що з бюджетом?")), ("привіт", ("unknown", "привіт")), ("/foo", ("unknown", "/foo")),
])
def test_parse_input(text: str, expected: tuple[str, str]) -> None:
    assert parse_input(text) == expected


@pytest.mark.parametrize(("args", "count"), [("", 5), ("3", 3), ("0", 1), ("99", 10), ("²", None), ("три", None)])
def test_news_count(args: str, count: int | None) -> None:
    assert news_count(args) == count


def test_menu_input_leaves_form() -> None:
    assert is_menu_input("📰 Новини") and is_menu_input("/cancel") and is_menu_input("/whatever")
    assert not is_menu_input("бюджет")


NOW = datetime(2026, 12, 10, 12, 0, tzinfo=KYIV)


@pytest.mark.parametrize(("moment", "text"), [
    (NOW, "щойно"), (NOW.replace(hour=11, minute=45), "15 хв тому"), (NOW.replace(hour=9), "3 год тому"),
    (NOW.replace(day=9, hour=21, minute=40), "вчора, 21:40"), (NOW.replace(day=8, hour=9, minute=15), "08.12, 09:15"),
])
def test_relative_time_in_kyiv(moment: datetime, text: str) -> None:
    assert relative_time(moment, NOW.astimezone(timezone.utc)) == text


def test_published_at_uses_scrape_date_and_yesterday() -> None:
    scraped = datetime(2026, 12, 9, 22, 5, tzinfo=timezone.utc)                       # 00:05 10 грудня за Києвом
    assert published_at(time(23, 50), scraped) == datetime(2026, 12, 9, 23, 50, tzinfo=KYIV)   # вчорашня
    assert published_at(time(0, 1), scraped) == datetime(2026, 12, 10, 0, 1, tzinfo=KYIV)
    assert published_at(None, scraped) == scraped


def test_init_data_signature() -> None:
    fields = {"auth_date": "1000", "query_id": "AA", "user": json.dumps({"id": 7, "first_name": "Олена"})}
    signed = sign_init_data(fields, "1:TOKEN")
    assert verify_init_data(signed, "1:TOKEN", now=1500)["id"] == 7
    with pytest.raises(InitDataError, match="підпис"):
        verify_init_data(signed, "1:OTHER", now=1500)
    with pytest.raises(InitDataError, match="підпис"):
        verify_init_data(signed.replace("Olena", "x").replace("query_id=AA", "query_id=AB"), "1:TOKEN", now=1500)
    with pytest.raises(InitDataError, match="застарів"):
        verify_init_data(signed, "1:TOKEN", now=1000 + 86400 + 1)
    with pytest.raises(InitDataError, match="користувача"):
        verify_init_data(sign_init_data({"auth_date": "1000"}, "1:TOKEN"), "1:TOKEN", now=1500)


def test_origins() -> None:
    allowed = load_allowed_origins({"LIVE_ALLOWED_ORIGINS": "https://web.telegram.org/, https://news.example"})
    assert allowed == {"https://web.telegram.org", "https://news.example"}
    assert origin_allowed(None, "api:8000", frozenset())                                # не браузер
    assert origin_allowed("https://news.example", "news.example", frozenset())         # свій хост
    assert origin_allowed("https://web.telegram.org", "news.example", allowed)
    assert not origin_allowed("https://evil.example", "news.example", allowed)


def test_env_settings() -> None:
    assert load_collect_interval({}) is None and load_collect_interval({"SCRAPE_INTERVAL_MINUTES": "0"}) is None
    assert load_collect_interval({"SCRAPE_INTERVAL_MINUTES": "15"}) == 15
    for bad in ("3", "п'ять", "-5"):
        with pytest.raises(RuntimeError):
            load_collect_interval({"SCRAPE_INTERVAL_MINUTES": bad})
    assert load_webapp_url({}) is None
    assert load_webapp_url({"WEBAPP_URL": "https://news.example/app"}) == "https://news.example/app"
    with pytest.raises(RuntimeError, match="https"):
        load_webapp_url({"WEBAPP_URL": "http://news.example/app"})


# --- мова новини: текст певніший за адресу ---------------------------------

def test_lang_follows_title_not_url() -> None:
    from news_hub.models import NewsItem, lang_of_text

    assert lang_of_text("Ціни на АЗС: скільки коштує бензин") == "uk"
    assert lang_of_text("Цены на АЗС: сколько стоит бензин сегодня, это важно") == "ru"
    assert lang_of_text("НБУ: курс долара") is None                      # жодної «своєї» літери — вирішить адреса
    russian_at_ukr = NewsItem.model_validate({"title": "Цены на АЗС сегодня: бензин, дизель и газ, это важно",
                                              "url": "https://www.rbc.ua/ukr/news/tsini-azs-1.html"})
    assert russian_at_ukr.lang == "ru"
    neutral = NewsItem.model_validate({"title": "Реформа ЗСУ: план на 2027",          # без «своїх» літер
                                       "url": "https://www.rbc.ua/rus/news/reforma-1.html"})
    assert neutral.lang == "uk"                                           # на rbc.ua /rus/ — українські тексти


# --- події: схожість заголовків (events.py) ------------------------------------

def test_event_stems_and_similarity() -> None:
    from news_hub.events import one_per_event, similarity, stems
    from news_hub.repository import NewNews

    a = stems("Уряд затвердив бюджет на 2027 рік: головні цифри")
    b = stems("Уряд затвердив бюджет на 2027 рік — що відомо")
    assert a == {"уряд", "затве", "бюдже", "голов", "цифри"}                # без чисел і коротких слів
    assert similarity(a, b) == 0.5                                           # 3 спільні основи з 6
    assert similarity(a, stems("Збірна України виграла матч")) == 0.0
    assert similarity(frozenset(), a) == 0.0
    news = [NewNews(1, "a", "u1", event_id=1), NewNews(2, "b", "u2", event_id=1), NewNews(3, "c", "u3")]
    assert [(lead.id, [o.id for o in others]) for lead, others in one_per_event(news)] == [(1, [2]), (3, [])]
