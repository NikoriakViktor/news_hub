"""Крок 9, «Збирач за розкладом»: один збір на інтервал, скільки б процесів API не було.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/collector_demo.py

Сторінки rbc.ua — `fake_scraper` з тестів (дві новини), RSS — збережений файл tests/fixtures/pravda_rss.xml.
Мережі немає, Redis — fakeredis, база — SQLite у пам'яті.
"""
import asyncio
import logging
from pathlib import Path

from harness import bot_harness

from news_hub.api import Notifier, NewsFanout, app
from news_hub.collector import SLOT_KEY, Collector, load_collect_interval, run_schedule
from news_hub.repository import SubscriptionRepository
from tests.integration.conftest import fake_scraper

FEED = Path("tests/fixtures/pravda_rss.xml").read_text(encoding="utf-8")


async def fetch_text(url: str) -> str:
    print("    RSS:", url)
    return FEED


async def main() -> None:
    print("--- SCRAPE_INTERVAL_MINUTES")
    for raw in ("", "0", "15", "2", "п'ять"):
        try:
            print(f"{raw!r:9} → {load_collect_interval({'SCRAPE_INTERVAL_MINUTES': raw})}")
        except RuntimeError as error:
            print(f"{raw!r:9} → RuntimeError: {error}")

    logging.getLogger("news_hub").setLevel(logging.WARNING)
    async with bot_harness() as telegram:
        factory, redis = telegram.factory, app.state.redis
        async with factory() as session:
            await SubscriptionRepository(session).subscribe(1001, "бюджет")
            await session.commit()
        notify = NewsFanout(redis, Notifier(telegram.bot, factory))
        # два «процеси API» — два збирачі над тим самим Redis
        first = Collector(factory, redis, 15, scrape=fake_scraper, fetch_text=fetch_text, notify=notify)
        second = Collector(factory, redis, 15, scrape=fake_scraper, fetch_text=fetch_text, notify=notify)

        print("--- процес 1, перший тік")
        report = await first()
        print("   ", report)
        print("--- процес 2, той самий інтервал")
        print("   ", await second())
        print("--- слот у Redis:", await redis.get(SLOT_KEY), "| живе ще", await redis.ttl(SLOT_KEY), "с")
        print("--- інтервал минув (ключ згорів) → процес 2")
        await redis.delete(SLOT_KEY)
        again = await second()
        print("    знайдено", again.found if again else None, "| нових", again.saved if again else None)
        print("--- що отримав підписник 1001:")
        print("   ", telegram.twin.sent(1001)[0].split("\n")[0], f"(повідомлень: {len(telegram.twin.sent(1001))})")

    print("--- run_schedule: одна задача падає, цикл живе")
    calls: list[str] = []

    async def good() -> None:
        calls.append("good")

    async def bad() -> None:
        calls.append("bad")
        raise RuntimeError("впала")

    logging.getLogger("news_hub").setLevel(logging.CRITICAL)        # traceback задачі bad — лише в журнал
    task = asyncio.create_task(run_schedule([bad, good], tick=0.01))
    await asyncio.sleep(0.1)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    print("    перші 6 викликів:", calls[:6])


asyncio.run(main())
