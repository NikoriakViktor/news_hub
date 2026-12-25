"""Бот у режимі polling — для розробки й окремого контейнера: python -m news_hub.bot

Бот сам питає Telegram «є нові повідомлення?» (getUpdates) і по дані ходить у наш API за адресою `API_URL`
(за замовчуванням http://127.0.0.1:8000) — як будь-який інший клієнт. Бази бот не відкриває.
Webhook на цей час вимикається: Telegram не віддає оновлення обома способами одночасно. На сервері — webhook
у FastAPI (TELEGRAM_WEBHOOK_URL), і тоді бот живе в процесі API.

Сповіщення підписникам, збір за розкладом і ранковий дайджест робить API (lifespan) — їм теж потрібен
BOT_TOKEN у середовищі API.
"""
import asyncio
import logging

from ..cache import make_redis
from ..security import TokenSigner, load_admin_settings, telegram_admin_ids
from .client import NewsHubClient
from .factory import allowed_updates, create_bot, create_dispatcher, setup_bot_profile
from .settings import load_bot_settings


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_bot_settings()
    if settings is None:
        raise SystemExit("Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL")
    admin = load_admin_settings()
    if admin is None:
        raise SystemExit("Бот підписує запити до API ключем JWT_SECRET: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                         "(ті самі, що й для API)")
    redis = make_redis()
    client = NewsHubClient(settings.news_api_url, TokenSigner(admin))
    bot = create_bot(settings.token, settings.api_url)
    dp = create_dispatcher(client, redis, telegram_admin_ids(admin), settings.webapp_url)
    try:
        await bot.delete_webhook()
        await setup_bot_profile(bot, settings.webapp_url)
        await dp.start_polling(bot, allowed_updates=allowed_updates(dp))
    finally:
        await bot.session.close()
        await client.aclose()
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(main())
