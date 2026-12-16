"""Старт News Hub, коли Telegram недоступний: крок 10 проти кроку 11.

    python examples/compose_deploy/telegram_lifespan.py steps/10_docker
    python examples/compose_deploy/telegram_lifespan.py steps/11_compose_deploy

Запускає справжній lifespan застосунку кроку з BOT_TOKEN і TELEGRAM_API_URL=http://127.0.0.1:59999
(там ніхто не слухає). Redis — fakeredis://, база — SQLite у пам'яті: потрібні залежності кроку (requirements-dev.txt).
"""
import asyncio
import os
import sys
from pathlib import Path

step = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(step))
os.environ.update({
    "BOT_TOKEN": "123456:TEST-TOKEN",
    "TELEGRAM_API_URL": "http://127.0.0.1:59999",
    "TELEGRAM_WEBHOOK_URL": "https://news.example/api/telegram/webhook",
    "TELEGRAM_WEBHOOK_SECRET": "x" * 48,
    "DATABASE_URL": "sqlite+aiosqlite:///:memory:",
    "REDIS_URL": "fakeredis://",
    "LLM_PROVIDER": "fake",
})

import news_hub.api as api  # noqa: E402


async def main() -> None:
    try:
        async with api.app.router.lifespan_context(api.app):
            await asyncio.sleep(3.5)                        # застосунок працює: кілька спроб реєстрації
            setup = getattr(api.app.state, "bot_setup", None)
            print(f"застосунок стартував; реєстрація завершилась: {setup.done() if setup else '—'}")
    except Exception as error:                              # noqa: BLE001 — показати, що побачив би uvicorn
        print(f"старт не вдався: {type(error).__name__}: {error}")


asyncio.run(main())
