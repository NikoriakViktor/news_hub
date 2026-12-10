"""Фікстури: API нотаток у процесі (ASGITransport, SQLite у тимчасовій теці) і двійник Telegram на 127.0.0.1."""
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Update

import bot as notes_bot
from api import app
from telegram_twin import TelegramTwin

KEY = "test-key"


@pytest.fixture
async def api_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """Запускає lifespan (create_all, ключ) — ASGITransport сам lifespan не запускає."""
    monkeypatch.setenv("NOTES_DB", f"sqlite+aiosqlite:///{tmp_path / 'notes.db'}")
    monkeypatch.setenv("NOTES_API_KEY", KEY)
    async with app.router.lifespan_context(app):
        yield


@pytest.fixture
async def client(api_app: None) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://notes",
                                 headers={"X-API-Key": KEY}) as http:
        yield http


class Harness:
    """Бот + двійник Telegram + API. say() — написати боту, press() — натиснути inline-кнопку."""

    def __init__(self, twin: TelegramTwin, api: notes_bot.NotesApi) -> None:
        self.twin, self.bot = twin, notes_bot.create_bot(twin.token, twin.url)
        notes_bot.dp["api"] = api
        notes_bot.dp.fsm.storage = MemoryStorage()          # свіжий стан FSM на кожен тест

    async def feed(self, update: dict[str, Any]) -> None:
        await notes_bot.dp.feed_update(self.bot, Update.model_validate(update, context={"bot": self.bot}))

    async def say(self, text: str, chat_id: int = 1001) -> list[str]:
        before = len(self.twin.sent(chat_id))
        await self.feed(self.twin.make_update(text, chat_id=chat_id))
        return self.twin.sent(chat_id)[before:]

    def last(self, chat_id: int = 1001) -> dict[str, Any]:
        return self.twin.chat_messages(chat_id)[-1]

    def labels(self, chat_id: int = 1001) -> list[str]:
        return [button["text"] for button in self.twin.buttons(self.last(chat_id))]

    async def press(self, label: str, chat_id: int = 1001) -> dict[str, Any]:
        """Натиснути кнопку з написом label під останнім повідомленням; повертає answerCallbackQuery."""
        message = self.last(chat_id)
        data = next(b["callback_data"] for b in self.twin.buttons(message) if b["text"] == label)
        before = len(self.twin.answers)
        await self.feed(self.twin.make_callback(data, chat_id, message["message_id"]))
        assert len(self.twin.answers) == before + 1, "бот не відповів на натискання"
        return self.twin.answers[-1]


@pytest.fixture
async def twin() -> AsyncIterator[TelegramTwin]:
    telegram = TelegramTwin()
    await telegram.start()
    yield telegram
    await telegram.stop()


@pytest.fixture
async def harness(twin: TelegramTwin, api_app: None) -> AsyncIterator[Harness]:
    api = notes_bot.NotesApi("http://notes", KEY, transport=httpx.ASGITransport(app=app))
    bot = Harness(twin, api)
    yield bot
    await api.http.aclose()
    await bot.bot.session.close()
