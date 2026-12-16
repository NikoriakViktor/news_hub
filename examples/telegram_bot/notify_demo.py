"""Крок 9, «Підписки і сповіщення»: підписки через бота, збір через API, розсилка після відповіді.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/notify_demo.py
"""
import asyncio
import logging

import httpx

from harness import bot_harness

from news_hub.api import app
from news_hub.security import TokenSigner, create_access_token, load_admin_settings


async def main() -> None:
    logging.getLogger("news_hub").setLevel(logging.WARNING)
    async with bot_harness() as telegram:
        twin = telegram.twin
        print("--- 1. підписки — повідомленнями боту")
        for chat_id, text in [(1001, "/subscribe Зеленськ"), (2002, "/subscribe погода"),
                              (3003, "/subscribe зеленськ"), (3003, "/subscribe україн"), (1001, "/subscribe зеленськ"),
                              (1001, "/subscribe два слова")]:
            print(f"{chat_id} {text!r:24} →", await telegram.say(text, chat_id=chat_id))

        print("--- 2. ті самі дані через API: хто має доступ")
        settings = load_admin_settings()
        assert settings is not None
        bot_token = TokenSigner(settings).token("bot", "bot")
        admin_token = create_access_token(settings, "admin")
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            for who, headers in (("анонім", {}), ("адмін", {"Authorization": f"Bearer {admin_token}"}),
                                 ("бот", {"Authorization": f"Bearer {bot_token}"})):
                response = await api.get("/api/subscriptions/3003", headers=headers)
                print(f"GET /api/subscriptions/3003 ({who:6}) → {response.status_code} {response.text}")

            print("--- 3. два збори знімка; 3003 заблокував бота")
            twin.blocked.add(3003)
            admin = {"Authorization": f"Bearer {admin_token}"}
            logging.getLogger("news_hub").setLevel(logging.INFO)
            for attempt in (1, 2):
                report = (await api.post("/api/scrape", json={"source": "snapshot"}, headers=admin)).json()
                print(f"збір {attempt}: news_saved={report['news_saved']}",
                      {chat: sum(t.startswith("🔔") for t in twin.sent(chat)) for chat in (1001, 2002, 3003)})
            logging.getLogger("news_hub").setLevel(logging.WARNING)
            print("помилки sendMessage:", [(p["chat_id"], p["error"]) for m, p in twin.calls
                                           if m == "sendMessage" and "error" in p])
            for chat_id in (1001, 3003):
                response = await api.get(f"/api/subscriptions/{chat_id}",
                                         headers={"Authorization": f"Bearer {bot_token}"})
                print(f"підписки {chat_id} після:", response.json())

        print("--- 4. що прийшло в чат 1001 (перші 4 рядки)")
        notice = twin.sent(1001)[-1]
        print("\n".join(notice.split("\n")[:4]))
        print("рядків з новинами:", notice.count("\n• "), "| символів:", len(notice))


async def many_and_429() -> None:
    """Слова з багатьма збігами (обрізка до MAX_NEWS_PER_CHAT) і 429 від Telegram."""
    from news_hub import notify
    logging.getLogger("news_hub").setLevel(logging.WARNING)
    async with bot_harness() as telegram:
        twin = telegram.twin
        for word in ("в", "у", "на", "і"):
            await telegram.say(f"/subscribe {word}", chat_id=4004)
        await telegram.say("/subscribe зеленськ", chat_id=5005)
        twin.retry_after = 1                                  # перший sendMessage → 429, retry_after=1
        settings = load_admin_settings()
        assert settings is not None
        admin = {"Authorization": f"Bearer {create_access_token(settings, 'admin')}"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            await api.post("/api/scrape", json={"source": "snapshot"}, headers=admin)
        print("--- 5. 429: виклики sendMessage по черзі")
        print([p.get("error", "ok") for m, p in twin.calls if m == "sendMessage"])
        print("--- 6. багато збігів (в, у, на, і), MAX_NEWS_PER_CHAT =", notify.MAX_NEWS_PER_CHAT)
        [notice] = [t for t in twin.sent(4004) if t.startswith("🔔")]
        print("повідомлень:", len([t for t in twin.sent(4004) if t.startswith("🔔")]),
              "| рядків з новинами:", notice.count("\n• "), "| останній рядок:", notice.split("\n")[-1])


asyncio.run(main())
asyncio.run(many_and_429())
