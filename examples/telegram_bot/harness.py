"""Спільна підготовка для прикладів кроку 9: бот проти двійника Telegram, дані — з API над тестовою базою.

Запуск прикладів — з папки кроку, щоб імпортувались `news_hub` і `tests`:

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/bot_demo.py

Нічого не ходить у мережу і не потребує справжнього токена: «Telegram» — `tests/telegram_twin.py`,
база — SQLite у пам'яті, Redis — fakeredis, модель — FakeLLM. Так само збирає бота фікстура `telegram`
у `tests/integration/conftest.py`.
"""
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

sys.path.insert(0, os.getcwd())                       # папка кроку: news_hub і tests

from tests.integration.conftest import BotHarness, TestDatabase   # noqa: E402  (ставить тестові JWT_SECRET тощо)
from news_hub.api import app                                       # noqa: E402
from news_hub.llm import FakeLLM                                   # noqa: E402
from tests.telegram_twin import TelegramTwin                       # noqa: E402


@asynccontextmanager
async def bot_harness(admin_ids: frozenset[int] = frozenset({1001})) -> AsyncIterator[BotHarness]:
    """Двійник + застосунок (lifespan) + бот; app.state.bot — той самий бот, тож API шле сповіщення в двійник."""
    twin = TelegramTwin()
    await twin.start()
    db = TestDatabase()
    db.install()
    async with app.router.lifespan_context(app):
        app.state.llm = FakeLLM()
        app.state.web_fetch = None
        await db.create_tables()
        await app.state.redis.flushdb()
        harness = BotHarness(twin, db.factory, app.state.redis, admin_ids=admin_ids)
        app.state.bot = harness.bot
        try:
            yield harness
        finally:
            app.state.bot = None
            await harness.client.aclose()
            await harness.bot.session.close()
            await db.engine.dispose()
    app.dependency_overrides.clear()
    await twin.stop()
