"""Збирання бота: Bot, Dispatcher, middleware, роутер, профіль бота. Крок 9.

Основа — `app/bot.py` стартового шаблону бота (фабрики `create_bot` / `create_dispatcher`, `set_bot_commands`) і
`backend/app.py` стартового шаблону бекенду. Рефакторинг:
- `TelegramAPIServer.from_base(api_url)`: бот ходить на двійник Telegram або локальний Bot API server;
  без `api_url` — на api.telegram.org, як раніше;
- залежності — параметрами фабрики (клієнт API, Redis, адміни), а не глобальним `config`: ті самі фабрики
  збирають бота для webhook у FastAPI, для polling і для тестів;
- роутер — новий на кожен диспетчер (`handlers.build_router()`): aiogram не дає підключити один Router
  до двох Dispatcher, а в старому коді роутер був змінною модуля;
- стани FSM («➕ Додати» → наступне повідомлення) — у Redis (`RedisStorage`): переживають перезапуск і однакові
  для всіх процесів; у тестах — той самий fakeredis;
- профіль (`setup_bot_profile`): меню команд, опис і короткий опис — те, що людина бачить ще до /start.
"""
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import BotCommand, MenuButtonCommands, MenuButtonWebApp, WebAppInfo
from redis.asyncio import Redis

from . import handlers
from .client import NewsHubClient
from .middlewares import InjectMiddleware, RateLimitMiddleware

BOT_RATE_LIMIT, BOT_RATE_WINDOW = 20, 60           # повідомлень і натискань від одного користувача за хвилину
FSM_TTL = 3600                                     # недописана форма (чекаємо слово) живе годину

COMMANDS = [
    BotCommand(command="start", description="Головне меню"),
    BotCommand(command="news", description="Свіжі новини"),
    BotCommand(command="digest", description="Головне за темами"),
    BotCommand(command="search", description="Пошук у заголовках"),
    BotCommand(command="ask", description="Запитати про новини"),
    BotCommand(command="subscriptions", description="Мої підписки"),
    BotCommand(command="stats", description="Статистика"),
    BotCommand(command="help", description="Що вміє бот"),
]
DESCRIPTION = ("Свіжі новини з українських сайтів в одному чаті: картки з посиланнями, дайджест за темами, "
               "пояснення простими словами й відповіді на питання про новини. Підпишись на слово — і я напишу "
               "сам, щойно з'явиться новина з ним.")
SHORT_DESCRIPTION = "Свіжі українські новини, дайджест і підписки на слова"


def create_bot(token: str, api_url: str | None = None) -> Bot:
    session = AiohttpSession(api=TelegramAPIServer.from_base(api_url)) if api_url else None
    return Bot(token=token, session=session, default=DefaultBotProperties(parse_mode=ParseMode.HTML))


def create_dispatcher(client: NewsHubClient, redis: Redis, admin_ids: frozenset[int] = frozenset(),
                      webapp_url: str | None = None) -> Dispatcher:
    dp = Dispatcher(storage=RedisStorage(redis, state_ttl=FSM_TTL, data_ttl=FSM_TTL))
    limiter = RateLimitMiddleware(redis, BOT_RATE_LIMIT, BOT_RATE_WINDOW)
    inject = InjectMiddleware(client, admin_ids, webapp_url)
    for observer in (dp.message, dp.callback_query):
        observer.outer_middleware(limiter)
        observer.middleware(inject)
    dp.include_router(handlers.build_router())
    return dp


def allowed_updates(dp: Dispatcher) -> list[str]:
    """Які update просити в Telegram — ті, на які є handlers (message, callback_query).

    Telegram пам'ятає останній список з setWebhook/getUpdates. Без callback_query у ньому кнопки «мовчать»:
    натискання просто не доходять до бота.
    """
    return dp.resolve_used_update_types()


async def setup_bot_profile(bot: Bot, webapp_url: str | None = None) -> None:
    """Меню команд (☰), опис («Що вміє цей бот?» до /start), короткий опис (профіль) і кнопка Mini App."""
    await bot.set_my_commands(COMMANDS)
    await bot.set_my_description(DESCRIPTION)
    await bot.set_my_short_description(SHORT_DESCRIPTION)
    if webapp_url:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="📱 Застосунок",
                                                                    web_app=WebAppInfo(url=webapp_url)))
    else:
        await bot.set_chat_menu_button(menu_button=MenuButtonCommands())
