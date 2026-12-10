"""Тестова база й Redis: окремі на кожен тест; клієнти `client` (TestClient) і `aclient` (httpx.AsyncClient).

Крок 8: запис — лише адміну. `client` і `aclient` надсилають токен адміна (так тести кроків 2–7 перевіряють
те саме, що й раніше); `anon` — клієнт без токена, як будь-хто в інтернеті.

База — SQLite у пам'яті, таблиці з Base.metadata (без Alembic); Redis — fakeredis у пам'яті процесу.
Ті самі тести на справжніх серверах:
    TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test \
    TEST_REDIS_URL=redis://localhost:6379/15 pytest
"""
import os

os.environ["REDIS_URL"] = os.getenv("TEST_REDIS_URL", "fakeredis://")      # до імпорту news_hub
from news_hub.security import hash_password

# Крок 8: налаштування адміна й webhook для тестів — явні тестові значення, не з .env
ADMIN_PASSWORD = "test-admin-password"
os.environ.update({
    "JWT_SECRET": "test-jwt-secret-" + "x" * 32,
    "ADMIN_USERNAME": "admin",
    "ADMIN_PASSWORD_HASH": hash_password(ADMIN_PASSWORD, rounds=4),    # 4 раунди — швидко; у проді 12
    "WEBHOOK_SECRET": "test-webhook-secret-" + "y" * 32,
})
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass

import httpx
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

from news_hub.api import app, get_llm_client, get_scrapers, get_session_factory
from news_hub.db import Base, get_db, make_engine
from news_hub.llm import FakeLLM
from news_hub.parser import RawNews
from news_hub.scraper import PageResult, ScrapeOutcome
from news_hub.security import create_access_token, load_admin_settings
from tests.telegram_twin import TelegramTwin


def admin_headers() -> dict[str, str]:
    settings = load_admin_settings()
    assert settings is not None
    return {"Authorization": f"Bearer {create_access_token(settings, 'admin')}"}

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite://")

FAKE_NEWS: list[RawNews] = [
    {"title": "Уряд затвердив новий бюджет на рік", "url": "https://www.rbc.ua/ukr/news/budget-1.html",
     "category": "", "description": "", "datetime": "10:30"},
    {"title": "Коротко", "url": "https://www.rbc.ua/ukr/news/short-2.html",
     "category": "", "description": "", "datetime": ""},
]


async def fake_scraper(pages: list[str] | None) -> ScrapeOutcome:
    page = PageResult(url=(pages or ["https://www.rbc.ua/ukr/news/"])[0], start=0.0, end=0.1, count=2)
    return ScrapeOutcome(pages=[page], news=FAKE_NEWS, total_time=0.1)


class TestDatabase:
    """Тестова база + підміна залежностей застосунку. Спільне для `client` (sync) і `aclient` (async)."""

    def __init__(self) -> None:
        # SQLite у пам'яті живе, поки відкрите з'єднання → StaticPool: одне з'єднання на весь тест
        extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
        self.engine = make_engine(TEST_DATABASE_URL, **extra)
        self.factory = async_sessionmaker(self.engine, expire_on_commit=False, autoflush=False)

    async def create_tables(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    async def get_db(self) -> AsyncIterator[AsyncSession]:       # той самий контракт, що news_hub.db.get_db
        async with self.factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    def install(self) -> None:
        app.dependency_overrides[get_db] = self.get_db
        app.dependency_overrides[get_session_factory] = lambda: self.factory   # фонові задачі — теж у тестову базу
        app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}


@pytest.fixture
def anon() -> Iterator[TestClient]:
    """Крок 8: клієнт без токена — як будь-хто в інтернеті."""
    db = TestDatabase()
    db.install()
    with TestClient(app) as c:
        app.state.llm = FakeLLM()               # крок 7: навіть з GEMINI_API_KEY у середовищі — без платних викликів
        app.state.web_fetch = None              # крок 9: тести не ходять у мережу; пошук у мережі — лише з фейком
        c.portal.call(db.create_tables)         # у циклі подій застосунку, де працюватиме engine
        c.portal.call(app.state.redis.flushdb)  # чистий Redis (для TEST_REDIS_URL — окрема база 15)
        yield c
        c.portal.call(db.engine.dispose)
    app.dependency_overrides.clear()


@pytest.fixture
def client(anon: TestClient) -> TestClient:
    """Синхронний клієнт адміна: застосунок крутиться у своєму потоці й циклі подій (portal)."""
    anon.headers.update(admin_headers())
    return anon


@pytest_asyncio.fixture
async def aclient() -> AsyncIterator[httpx.AsyncClient]:
    """Асинхронний клієнт (крок 5): тест і застосунок — в одному циклі подій, без portal.

    ASGITransport не запускає lifespan — запускаємо його самі, щоб з'явився app.state.redis.
    """
    db = TestDatabase()
    db.install()
    async with app.router.lifespan_context(app):
        app.state.llm = FakeLLM()
        app.state.web_fetch = None
        await db.create_tables()
        await app.state.redis.flushdb()
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test", headers=admin_headers()) as c:
            yield c
        await db.engine.dispose()
    app.dependency_overrides.clear()


@pytest.fixture
def fake_llm() -> Iterator[FakeLLM]:
    """Крок 7: клієнт LLM для API — FakeLLM зі сценарієм: fake_llm.replies.extend([...]); виклики — fake_llm.calls."""
    fake = FakeLLM()
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)


# ---------------------------------------------------------------------------
# Крок 9: Telegram — двійник Bot API і бот над тестовою базою
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def twin() -> AsyncIterator[TelegramTwin]:
    """Двійник Telegram Bot API на 127.0.0.1 — у тому самому циклі подій, що й тест."""
    telegram = TelegramTwin()
    await telegram.start()
    yield telegram
    await telegram.stop()


@dataclass
class Press:
    """Що сталося після натискання кнопки: відповідь на натискання, текст того повідомлення, нові повідомлення."""
    answer: str | None
    text: str
    sent: list[str]
    message_id: int


class BotHarness:
    """Бот-фронтенд над справжнім API (ASGITransport, тестова база); say(...) — повідомлення «від користувача»,
    press(...) — натискання inline-кнопки. Обидва — через feed_update, як webhook чи polling."""

    def __init__(self, twin: TelegramTwin, factory: async_sessionmaker[AsyncSession], redis: object,
                 admin_ids: frozenset[int], webapp_url: str | None = None) -> None:
        from news_hub.bot.client import NewsHubClient
        from news_hub.bot.factory import create_bot, create_dispatcher
        from news_hub.security import TokenSigner
        settings = load_admin_settings()
        assert settings is not None
        self.twin, self.factory, self.redis = twin, factory, redis
        self.bot = create_bot(twin.token, twin.url)
        self.client = NewsHubClient("http://news_hub", TokenSigner(settings), transport=httpx.ASGITransport(app=app))
        self.dp = create_dispatcher(self.client, redis, admin_ids, webapp_url)  # type: ignore[arg-type]

    async def feed(self, update: dict[str, object]) -> None:
        from aiogram.types import Update
        await self.dp.feed_update(self.bot, Update.model_validate(update, context={"bot": self.bot}))

    async def say(self, text: str, chat_id: int = 1001, **user: object) -> list[str]:
        """Надіслати текст боту; повертає, що бот відповів цьому чату (нові повідомлення)."""
        before = len(self.twin.sent(chat_id))
        await self.feed(self.twin.make_update(text, chat_id=chat_id, **user))
        return self.twin.sent(chat_id)[before:]

    def find(self, label: str, chat_id: int = 1001) -> tuple[int, str]:
        """Найновіше повідомлення бота з inline-кнопкою, текст якої починається з label → (id, callback_data)."""
        for message in reversed(self.twin.chat_messages(chat_id)):
            for button in self.twin.buttons(message):
                if button["text"].startswith(label) and "callback_data" in button:
                    return message["message_id"], button["callback_data"]
        raise AssertionError(f"кнопки «{label}» немає")

    def labels(self, chat_id: int = 1001) -> list[str]:
        """Підписи кнопок під останнім повідомленням бота."""
        return [button["text"] for button in self.twin.buttons(self.twin.chat_messages(chat_id)[-1])]

    async def press(self, label: str, chat_id: int = 1001) -> Press:
        message_id, data = self.find(label, chat_id)
        return await self.press_data(data, message_id, chat_id)

    async def press_data(self, data: str, message_id: int, chat_id: int = 1001) -> Press:
        sent, answers = len(self.twin.sent(chat_id)), len(self.twin.answers)
        await self.feed(self.twin.make_callback(data, chat_id, message_id))
        new_answers = self.twin.answers[answers:]
        assert len(new_answers) == 1, f"на натискання має бути рівно одна відповідь: {new_answers}"
        return Press(answer=new_answers[0].get("text"), text=self.twin.messages[(chat_id, message_id)]["text"],
                     sent=self.twin.sent(chat_id)[sent:], message_id=message_id)


@pytest_asyncio.fixture
async def telegram(aclient: httpx.AsyncClient, twin: TelegramTwin) -> AsyncIterator[BotHarness]:
    """Бот проти двійника Telegram; дані — з API в тому самому процесі (ASGITransport) над тестовою базою.

    app.state.bot — той самий бот: сповіщення після збору API надсилає в двійник.
    """
    factory = app.dependency_overrides[get_session_factory]()
    harness = BotHarness(twin, factory, app.state.redis, admin_ids=frozenset({1001}))
    app.state.bot = harness.bot
    yield harness
    app.state.bot = None
    await harness.client.aclose()
    await harness.bot.session.close()


WEBHOOK_SECRET = "telegram-webhook-secret-" + "z" * 32


@pytest_asyncio.fixture
async def bot_api(aclient: httpx.AsyncClient, twin: TelegramTwin) -> AsyncIterator[httpx.AsyncClient]:
    """API (aclient, адмін) з увімкненим ботом на двійнику — як після lifespan з BOT_TOKEN і webhook."""
    from news_hub.bot.client import NewsHubClient
    from news_hub.bot.factory import create_bot, create_dispatcher
    from news_hub.bot.settings import BotSettings
    from news_hub.security import TokenSigner
    settings = load_admin_settings()
    assert settings is not None
    client = NewsHubClient("http://news_hub", TokenSigner(settings), transport=httpx.ASGITransport(app=app))
    app.state.bot = create_bot(twin.token, twin.url)
    app.state.dispatcher = create_dispatcher(client, app.state.redis, frozenset({1001}))
    app.state.telegram = BotSettings(token=twin.token, api_url=twin.url, webhook_url="https://news.example/hook",
                                     webhook_secret=WEBHOOK_SECRET)
    yield aclient
    await client.aclose()
    await app.state.bot.session.close()
    app.state.bot = app.state.dispatcher = app.state.telegram = None
