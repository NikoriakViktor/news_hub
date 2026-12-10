"""Крок 9, опис у стрічці: лід зі стрічки сайту чи сторінки статті — чисті функції, без мережі."""
from pathlib import Path

import pytest

from news_hub.lead import LEAD_MAX, clean_text, fetch_leads, make_lead, meta_description, trim
from news_hub.models import validate_news
from news_hub.rss import parse_feed
from news_hub.safe_fetch import FetchError
from news_hub.websearch import parse_google_news

FIXTURES = Path(__file__).parent.parent / "fixtures"

# <head> сторінки статті rbc.ua (живий запит 10.12.2026): опис обрізаний сайтом посеред слова, og — загальна фраза
RBC_ARTICLE = """<html><head>
<meta name="description" content="Сенат США не зміг просунути масштабний законопроєкт, який мав запобігти зупинці
роботи уряду. Якщо до 11 грудня рішення не знайдуть, у США почнеться ш..." />
<meta property="og:description" content="Подробиці читайте на сайті" />
</head><body><h1>Сенат США провалив голосування</h1></body></html>"""


def test_clean_text_paragraphs_entities_spaces() -> None:
    assert clean_text("<p>Campaigners say</p><p>Seven retailers&nbsp;&amp; brands</p>") == \
        "Campaigners say Seven retailers & brands"
    assert clean_text("  без   тегів \n") == "без тегів"


def test_trim_cuts_at_word() -> None:
    text = "слово " * 60
    cut = trim(text, 50)
    assert len(cut) <= 50 and cut.endswith("…") and not cut.endswith(" …") and "слов…" not in cut
    assert trim("коротко", 50) == "коротко"


@pytest.mark.parametrize(("raw", "title", "lead"), [
    ("", "Заголовок новини", None),
    ("Заголовок новини", "Заголовок новини", None),                            # повтор заголовка
    ("Подробиці читайте на сайті", "Заголовок", None),                         # загальна фраза
    ("Коротко.", "Заголовок", None),                                           # уривок, не опис
    ("Заголовок новини. Уряд ухвалив рішення про нові ціни.", "Заголовок новини",
     "Уряд ухвалив рішення про нові ціни."),                                   # лід починався заголовком
])
def test_make_lead(raw: str, title: str, lead: str | None) -> None:
    assert make_lead(raw, title) == lead


def test_make_lead_long_is_trimmed() -> None:
    lead = make_lead("Довгий опис новини з подробицями. " * 20, "Заголовок")
    assert lead is not None and len(lead) <= LEAD_MAX and lead.endswith("…")


def test_meta_description_from_rbc_article() -> None:
    lead = meta_description(RBC_ARTICLE)
    assert lead == ("Сенат США не зміг просунути масштабний законопроєкт, який мав запобігти зупинці роботи уряду. "
                    "Якщо до 11 грудня рішення не знайдуть, у США почнеться…")       # «ш...» — уривок слова відкинуто
    assert meta_description("<html><head><title>x</title></head></html>") is None
    assert meta_description('<meta property="og:description" content="Опис лише в og: розмітці сторінки.">') == \
        "Опис лише в og: розмітці сторінки."


def test_feed_items_get_lead() -> None:
    """Опис RSS (Guardian — кілька <p>) → NewsItem.lead без тегів і без склеєних слів."""
    valid, _ = validate_news(parse_feed((FIXTURES / "feeds" / "guardian.xml").read_text(encoding="utf-8")))
    assert all(item.lead for item in valid)
    assert "saySeven" not in (valid[0].lead or "") and "say Seven" in (valid[0].lead or "")
    pravda, _ = validate_news(parse_feed((FIXTURES / "pravda_rss.xml").read_text(encoding="utf-8")))
    assert pravda[0].lead == "Кабінет міністрів затвердив зміни до порядку прийому."


def test_google_news_has_no_snippet() -> None:
    """Опис у Google Новин — список заголовків скупчення, а не лід: snippet лишається порожнім."""
    items = parse_google_news((FIXTURES / "feeds" / "google_news.xml").read_text(encoding="utf-8"))
    assert items and {item.snippet for item in items} == {None}
    plain = """<rss><channel><item><title>Заголовок статті з мережі - Видання</title>
    <link>https://example.com/a</link><source>Видання</source>
    <description>Звичайний опис статті без посилань і без повтору.</description></item></channel></rss>"""
    assert parse_google_news(plain)[0].snippet == "Звичайний опис статті без посилань і без повтору."


@pytest.mark.asyncio
async def test_fetch_leads_cap_and_failures() -> None:
    calls: list[str] = []

    async def fetch(url: str) -> str:
        calls.append(url)
        if url.endswith("broken"):
            raise FetchError("HTTP 404")
        return RBC_ARTICLE if url.endswith("good") else "<html></html>"
    urls = ["https://www.rbc.ua/good", "https://www.rbc.ua/broken", "https://www.rbc.ua/empty", "https://www.rbc.ua/x"]
    leads = await fetch_leads(urls, fetch, limit=3)
    assert len(calls) == 3 and set(leads) == set(urls[:3])                     # стеля — не більше 3 сторінок
    assert leads["https://www.rbc.ua/good"].startswith("Сенат США")
    assert leads["https://www.rbc.ua/broken"] == leads["https://www.rbc.ua/empty"] == ""   # більше не пробуємо
