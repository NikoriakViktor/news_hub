"""Крок 9: реєстр сайтів, мова en, загальний розбір RSS/Atom і розгортання пошукового запиту — чисті функції."""
from pathlib import Path

import pytest
from pydantic import ValidationError

from news_hub.models import NewsItem, lang_of_text, validate_news
from news_hub.rss import parse_feed
from news_hub.search import expand, fold, search_text_of, stem
from news_hub.sites import ALLOWED_DOMAINS, FOREIGN_FEEDS, site_of
from news_hub.websearch import parse_google_news

FEEDS = Path(__file__).parent.parent / "fixtures" / "feeds"


@pytest.mark.parametrize(("text", "lang"), [
    ("Bitcoin slides as ETF outflows continue", "en"),
    ("Біткоїн знову дорожчає", "uk"),
    ("Курс доллара вырос", "ru"),
    ("NATO", "en"),
    ("Курс долара", None),                          # кирилиця без «своїх» літер — вирішить адреса
    ("2026", None),
])
def test_lang_of_text_latin(text: str, lang: str | None) -> None:
    assert lang_of_text(text) == lang


def test_world_site_item() -> None:
    item = NewsItem.model_validate({"title": "Napoleon's sword could fetch millions",
                                    "url": "https://www.npr.org/2026/12/10/nx-s1-6071489/napoleon"})
    assert (item.source, item.lang, item.category, item.original_title) == ("npr.org", "en", "Світ", None)
    translated = NewsItem.model_validate({"title": "Шабля Наполеона може піти за мільйони",
                                          "url": "https://www.npr.org/2026/12/10/x", "lang": "uk",
                                          "original_title": "Napoleon's sword could fetch millions"})
    assert translated.lang == "uk" and translated.original_title == "Napoleon's sword could fetch millions"


@pytest.mark.parametrize("url", ["https://fakebbc.co.uk/news/1", "https://news.google.com/rss/articles/x",
                                 "https://bbc.co.uk.evil.example/news/1"])
def test_unknown_sites_rejected(url: str) -> None:
    with pytest.raises(ValidationError, match="реєстру"):
        NewsItem.model_validate({"title": "Some headline about the world", "url": url})


def test_registry() -> None:
    assert ALLOWED_DOMAINS[:3] == ("rbc.ua", "pravda.com.ua", "epravda.com.ua")
    assert len(FOREIGN_FEEDS) == 8 and all(feed.startswith("https://") for feed in FOREIGN_FEEDS)
    site = site_of("WWW.CoinDesk.com")
    assert site is not None and (site.group, site.category) == ("crypto", "Крипто")
    assert site_of("auto.rbc.ua") is not None and site_of("rbc.ua.example") is None


@pytest.mark.parametrize("name", ["bbc", "guardian", "dw", "euronews", "aljazeera", "npr", "coindesk",
                                  "cointelegraph"])
def test_saved_live_feeds_parse_and_validate(name: str) -> None:
    raw = parse_feed((FEEDS / f"{name}.xml").read_text(encoding="utf-8"))
    valid, rejected = validate_news(raw)
    assert len(raw) == 4 and len(valid) == 4 and rejected == []
    assert all(item.lang == "en" and item.category in ("Світ", "Крипто") for item in valid)
    assert all(news["datetime"] for news in raw)                                  # pubDate → київський час


def test_atom_and_rdf() -> None:
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title type="html">Storm &lt;b&gt;hits&lt;/b&gt; coast</title>
      <link rel="alternate" href="https://www.dw.com/en/storm/a-1"/><updated>2026-12-10T06:00:00Z</updated>
      <category term="World"/><summary>Text</summary></entry></feed>"""
    rdf = """<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/"
      xmlns:dc="http://purl.org/dc/elements/1.1/"><item rdf:about="x"><title>Vote today</title>
      <link>https://www.dw.com/en/vote/a-2</link><dc:date>2026-12-10T07:00:00+01:00</dc:date></item></rdf:RDF>"""
    [entry] = parse_feed(atom)
    assert (entry["title"], entry["url"], entry["category"], entry["datetime"]) == (
        "Storm hits coast", "https://www.dw.com/en/storm/a-1", "World", "2026-12-10T08:00:00")
    [item] = parse_feed(rdf)
    assert (item["url"], item["datetime"]) == ("https://www.dw.com/en/vote/a-2", "2026-12-10T08:00:00")


def test_google_news_results() -> None:
    items = parse_google_news((FEEDS / "google_news.xml").read_text(encoding="utf-8"))
    assert [item.source for item in items] == ["Мінфін", "Delo.ua", "CoinDesk", "CoinDesk"]
    assert items[0].title.startswith("Квантові ризики") and not items[0].title.endswith("Мінфін")
    assert items[0].published is not None


def test_fold_and_search_text() -> None:
    assert fold("НБУ’s БІТКОЇН") == "нбу's біткоїн"
    assert search_text_of("НБУ", "NBU", "Підсумок", ["Ставка"]) == "нбу\nnbu\nпідсумок\nставка"


@pytest.mark.parametrize(("word", "base"), [("біткоїн", "бітко"), ("бюджетом", "бюджет"), ("трамп", "трамп"),
                                            ("гривні", "гривн"), ("нбу", "нбу")])
def test_stem(word: str, base: str) -> None:
    assert stem(word) == base


def test_expand_aliases_and_llm_phrases() -> None:
    query = expand("Біткоїн")
    assert query.groups[0][0] == "бітко" and {"bitcoin", "btc", "биткоин"} <= set(query.groups[0])
    two = expand("курс гривні", ["Hryvnia rate"])
    assert two.groups == [["курс"], ["гривн"]] and two.phrases == ["hryvnia rate"]
    assert expand("?!").empty
