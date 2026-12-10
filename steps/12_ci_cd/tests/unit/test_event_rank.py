"""«Головне зараз»: вага події (events.score, events.rank) — без бази: рядки NewsRow у пам'яті."""
from datetime import datetime, timedelta, timezone

import pytest

from news_hub import events
from news_hub.tables import NewsRow

pytestmark = pytest.mark.unit

NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def row(news_id: int, source: str, hours_ago: float, event_id: int | None = None, lang: str = "uk",
        brief: str | None = None) -> NewsRow:
    return NewsRow(id=news_id, title=f"Новина {news_id} про подію", url=f"https://{source}/{news_id}", source=source,
                   lang=lang, category="Новини", event_id=event_id, brief=brief,
                   scraped_at=(NOW - timedelta(hours=hours_ago)).replace(tzinfo=None))   # як віддає SQLite


def test_score_is_sources_times_freshness() -> None:
    assert events.score(2, NOW, NOW) == 2.0
    assert events.score(5, NOW - timedelta(hours=24), NOW) == 2.5          # 5 джерел добу тому > 2 щойно
    assert events.score(3, NOW - timedelta(hours=48), NOW) == 0.75
    assert events.score(3, (NOW - timedelta(hours=24)).replace(tzinfo=None), NOW) == 1.5   # SQLite: без поясу
    assert events.score(1, NOW + timedelta(minutes=5), NOW) == 1.0          # годинники розійшлися — не більше 1


def test_rank_counts_sites_not_domains_and_orders_by_weight() -> None:
    members = {
        1: [row(1, "rbc.ua", 30), row(4, "bbc.co.uk", 2, 1), row(5, "bbc.com", 1, 1), row(6, "auto.rbc.ua", 1, 1)],
        2: [row(2, "rbc.ua", 0.5), row(3, "pravda.com.ua", 0.5, 2)],
        7: [row(7, "dw.com", 0.1, lang="en")],
        8: [],
    }
    ranked = events.rank(members, NOW)
    assert [event.key for event in ranked] == [2, 1, 7]
    budget = ranked[1]
    assert budget.sources == ["РБК-Україна", "BBC News"]                  # bbc.com = bbc.co.uk, auto.rbc.ua = rbc.ua
    assert budget.first == NOW - timedelta(hours=30) and budget.last == NOW - timedelta(hours=1)
    assert events.regions(budget.rows) == ["ua", "world"]


def test_headline_and_one_liner() -> None:
    rows = [row(1, "bbc.co.uk", 3, lang="en"), row(2, "rbc.ua", 2, 1), row(3, "pravda.com.ua", 1, 1, brief="Коротко")]
    main = events.headline(rows)
    assert main.id == 3                                                     # українською, з описом моделі
    assert events.one_liner(rows, main) == "Коротко"
    plain = [row(1, "rbc.ua", 1)]
    assert events.one_liner(plain, plain[0]) is None
