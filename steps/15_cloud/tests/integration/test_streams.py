"""Крок 13: експорт (JSON Lines), перебіг задачі й підсумок дня (Server-Sent Events).

ASGITransport віддає відповідь тесту, коли вона закінчилась: тут перевіряємо зміст і порядок подій,
а не час. Коли що приходить насправді — examples/streams_client.py проти живого сервера.
"""
import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from news_hub import api
from news_hub.api import NO_NEWS_YET, app, get_session_factory
from news_hub.jobs import JobStore
from news_hub.llm import ANALYSIS_OFF, CircuitBreaker, FakeLLM, LLMUnavailable
from news_hub.streams import job_events, summary_events
from news_hub.tables import NewsRow

from .test_topics_events import bot_headers

pytestmark = pytest.mark.asyncio
SUMMARY = "/api/analytics/summary/stream"


@pytest.fixture
def factory(aclient: httpx.AsyncClient) -> async_sessionmaker[AsyncSession]:
    made: async_sessionmaker[AsyncSession] = app.dependency_overrides[get_session_factory]()
    return made


def row(n: int, **overrides: Any) -> NewsRow:
    fields = {"id": n, "url": f"https://www.rbc.ua/ukr/news/n-{n}.html", "title": f"Новина номер {n} про бюджет",
              "source": "rbc.ua", "lang": "uk", "category": "Новини", "search_text": "",
              "scraped_at": datetime.now(timezone.utc) - timedelta(seconds=1)}
    return NewsRow(**fields | overrides)


async def seed(factory: async_sessionmaker[AsyncSession], *rows: NewsRow) -> None:
    async with factory() as session:
        session.add_all(rows)
        await session.commit()


def events(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Тіло SSE → [(event, data)]."""
    result = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.split("\n") if not line.startswith(":"))
        result.append((fields["event"], json.loads(fields["data"])))
    return result


def scripted(*replies: str | Exception) -> FakeLLM:
    llm = FakeLLM(replies)
    llm.name = "scripted"                                      # не «fake»: API вважає модель справжньою
    app.state.llm = llm
    return llm


# --- експорт ----------------------------------------------------------------------------------------------------

async def test_export_all_pages_and_end(aclient: httpx.AsyncClient, factory: Any,
                                        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api, "EXPORT_PAGE", 2)                 # 5 новин — три сторінки
    await seed(factory, *(row(n) for n in range(1, 6)))
    answer = await aclient.get("/api/news/export", headers=bot_headers())
    lines = [json.loads(line) for line in answer.text.splitlines()]
    assert answer.headers["content-type"] == "application/jsonl"
    assert [line["id"] for line in lines[:-1]] == [1, 2, 3, 4, 5]
    assert lines[-1] == {"end": True, "count": 5, "skipped": 0, "last_id": 5}
    assert "search_text" not in lines[0]                       # лише поля NewsOut


async def test_export_continues_after_id(aclient: httpx.AsyncClient, factory: Any) -> None:
    await seed(factory, *(row(n) for n in range(1, 6)))
    lines = (await aclient.get("/api/news/export", params={"after_id": 3})).text.splitlines()
    assert [json.loads(line)["id"] for line in lines[:-1]] == [4, 5]


async def test_export_of_empty_feed(aclient: httpx.AsyncClient) -> None:
    answer = await aclient.get("/api/news/export", params={"after_id": 7})
    assert json.loads(answer.text) == {"end": True, "count": 0, "skipped": 0, "last_id": 7}


async def test_export_skips_broken_row(aclient: httpx.AsyncClient, factory: Any) -> None:
    """Один зіпсований рядок бази не обриває решту: інакше Тарас отримував би стрічку лише до нього."""
    await seed(factory, row(1), row(2, title="Коротко"), row(3))
    lines = [json.loads(line) for line in (await aclient.get("/api/news/export")).text.splitlines()]
    assert [line.get("id") for line in lines[:-1]] == [1, 3]
    assert (lines[-1]["count"], lines[-1]["skipped"]) == (2, 1)


# --- перебіг задачі ---------------------------------------------------------------------------------------------

async def test_unknown_job_is_404_before_stream(aclient: httpx.AsyncClient) -> None:
    answer = await aclient.get("/api/jobs/nope/events")
    assert (answer.status_code, answer.json()["detail"]) == (404, "задачі nope немає")


async def test_finished_job_sends_done(aclient: httpx.AsyncClient) -> None:
    jobs = JobStore(app.state.redis)
    job = await jobs.create("db", "fake", "analyze")
    await jobs.update(job.job_id, status="done", news_found=5, news_analyzed=4, news_failed=1)
    answer = await aclient.get(f"/api/jobs/{job.job_id}/events")
    assert answer.headers["content-type"].startswith("text/event-stream")
    assert "id: done:5" in answer.text
    [(event, data)] = events(answer.text)
    assert (event, data["news_analyzed"], data["news_failed"]) == ("done", 4, 1)


async def test_job_progress_only_when_changed(aclient: httpx.AsyncClient) -> None:
    jobs = JobStore(app.state.redis)
    job = await jobs.create("db", "fake", "analyze")
    seen = []
    async for event in job_events(job.job_id, app.state.redis, poll=0.01):
        seen.append(event.id)
        if event.id == "queued:0":
            await jobs.update(job.job_id, status="running", news_analyzed=1)
        elif event.id == "running:1":
            asyncio.get_running_loop().call_later(
                0.05, lambda: asyncio.ensure_future(jobs.update(job.job_id, status="done", news_analyzed=2)))
    assert seen == ["queued:0", "running:1", "done:2"]         # кілька читань без змін — жодної зайвої події


async def test_job_resume_skips_seen_state(aclient: httpx.AsyncClient) -> None:
    jobs = JobStore(app.state.redis)
    job = await jobs.create("db", "fake", "analyze")
    await jobs.update(job.job_id, status="running", news_analyzed=3)
    assert [e.id async for e in job_events(job.job_id, app.state.redis, "running:3", poll=0.01, limit=0.05)] == []
    assert [e.id async for e in job_events(job.job_id, app.state.redis, "running:2", poll=0.01, limit=0.05)
            ] == ["running:3"]


async def test_job_disappeared_is_error_event(aclient: httpx.AsyncClient) -> None:
    [event] = [e async for e in job_events("gone", app.state.redis)]
    assert event.event == "error"


# --- підсумок дня -----------------------------------------------------------------------------------------------

async def test_summary_errors_before_stream(aclient: httpx.AsyncClient, factory: Any) -> None:
    """Усе, що відомо заздалегідь, — справжній код відповіді, а не 200 з подією error."""
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as anon:
        assert (await anon.post(SUMMARY)).status_code == 401
    off = await aclient.post(SUMMARY)                          # FakeLLM — не справжня модель
    assert (off.status_code, off.json()["detail"]) == (503, ANALYSIS_OFF)
    llm = scripted("ніколи")
    empty = await aclient.post(SUMMARY)
    assert (empty.status_code, empty.json()["detail"]) == (404, NO_NEWS_YET)
    await seed(factory, row(1))
    await app.state.redis.set(CircuitBreaker(app.state.redis).open_key, 1, ex=60)
    blocked = await aclient.post(SUMMARY)
    assert blocked.status_code == 503 and int(blocked.headers["retry-after"]) > 0
    assert llm.calls == []


async def test_summary_draft_then_checked_text_then_cache(aclient: httpx.AsyncClient, factory: Any) -> None:
    await seed(factory, row(1))
    text = "За сьогодні пишуть про бюджет. Тривожних заголовків стало на 47 відсотків більше."
    llm = scripted(text)
    got = events((await aclient.post(SUMMARY, headers=bot_headers())).text)
    assert [name for name, _ in got] == ["start"] + ["delta"] * 12 + ["done"]
    assert "".join(data["text"] for name, data in got if name == "delta") == text       # чернетка — як є
    assert got[-1][1] == {"text": "За сьогодні пишуть про бюджет.", "dropped": 1}       # 47 у даних немає
    again = events((await aclient.post(SUMMARY)).text)
    assert again == [got[-1]] and len(llm.calls) == 1          # готове — одразу, без моделі


async def test_summary_breaks_in_the_middle(aclient: httpx.AsyncClient, factory: Any) -> None:
    await seed(factory, row(1))
    llm = scripted("Два слова", LLMUnavailable("модель зараз недоступна"), "Уже краще.")
    broken = await aclient.post(SUMMARY)
    assert broken.status_code == 200                           # статус пішов ще до першого слова
    assert events(broken.text)[-1] == ("error", {"detail": "модель зараз недоступна"})
    again = events((await aclient.post(SUMMARY)).text)         # обірване в кеш не потрапило
    assert again[-1][0] == "done" and len(llm.calls) == 2


async def test_summary_with_only_invented_numbers(aclient: httpx.AsyncClient, factory: Any) -> None:
    await seed(factory, row(1))
    scripted("Усе змінилось на 77 відсотків.")
    assert events((await aclient.post(SUMMARY)).text)[-1][0] == "error"


async def test_client_left_stops_the_model(aclient: httpx.AsyncClient, caplog: pytest.LogCaptureFixture) -> None:
    """Клієнт закрив з'єднання → генератор закривають → модель більше не пише, у кеші порожньо, у журналі слід."""
    closed = []

    class Watched(FakeLLM):
        async def stream(self, prompt: str, *, system: str) -> Any:
            try:
                async for word in super().stream(prompt, system=system):
                    yield word
            finally:
                closed.append(True)

    stream = summary_events("дані", "key", Watched(["Одне два три чотири"]), app.state.redis)
    with caplog.at_level(logging.INFO, logger="news_hub"):
        assert [(await anext(stream)).event for _ in range(3)] == ["start", "delta", "delta"]
        await stream.aclose()
    assert closed == [True] and await app.state.redis.get("key") is None
    assert "обірвано, шматків 2" in caplog.text
