"""Middleware бота (крок 9) — з `app/middlewares/` стартового шаблону бота.

Update → [outer: RateLimitMiddleware] → роутери → [inner: InjectMiddleware] → handler.
Обидва — і для повідомлень (`dp.message`), і для натискань кнопок (`dp.callback_query`).

- `RateLimitMiddleware` — той самий `RateLimiter` (Redis INCR + EXPIRE NX), що й rate limit API в кроці 4,
  ключ `rate:bot:tg<user_id>`. Відповідь про ліміт — один раз за вікно, а не на кожне повідомлення; на натискання
  кнопки відповідаємо завжди (`answerCallbackQuery`), інакше в Telegram крутиться «годинник».
- `InjectMiddleware` — «Depends для бота»: на кожен update — `api` від імені цієї людини (`UserApi`: її id іде в
  `X-Bot-User`, і API рахує ліміти на людину), чи вона адмін, адреса Mini App. Бази в боті більше немає: дані —
  лише через HTTP API (client.py).
"""
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject
from redis.asyncio import Redis

from ..middleware import RateLimiter
from .client import NewsHubClient

Handler = Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]]


class RateLimitMiddleware(BaseMiddleware):
    def __init__(self, redis: Redis, limit: int, window: int) -> None:
        self._limiter = RateLimiter(redis, limit=limit, window=window)

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        if not isinstance(event, (Message, CallbackQuery)) or event.from_user is None:
            return await handler(event, data)
        allowed, count, ttl = await self._limiter.hit(f"tg{event.from_user.id}", "bot")
        if allowed:
            return await handler(event, data)
        text = f"⏳ Забагато запитів: {self._limiter.limit} за {self._limiter.window} с. Спробуй через {ttl} с."
        if isinstance(event, CallbackQuery):
            await event.answer(text if count == self._limiter.limit + 1 else None)
        elif count == self._limiter.limit + 1:             # лише перше перевищення — далі мовчимо
            await event.answer(text)
        return None


class InjectMiddleware(BaseMiddleware):
    def __init__(self, client: NewsHubClient, admin_ids: frozenset[int], webapp_url: str | None) -> None:
        self._client, self._admin_ids, self._webapp_url = client, admin_ids, webapp_url

    async def __call__(self, handler: Handler, event: TelegramObject, data: dict[str, Any]) -> Any:
        user = event.from_user if isinstance(event, (Message, CallbackQuery)) else None
        user_id = user.id if user is not None else 0
        is_admin = user_id in self._admin_ids
        data["api"] = self._client.for_user(user_id, admin=is_admin)
        data["is_admin"] = is_admin
        data["admin_ids"] = self._admin_ids
        data["webapp_url"] = self._webapp_url
        return await handler(event, data)
