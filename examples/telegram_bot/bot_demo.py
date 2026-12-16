"""Крок 9, «Бот над news_hub»: що відповідає бот на команди, кнопки й просто слова.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/bot_demo.py
"""
import asyncio
import logging

from harness import bot_harness


def short(replies: list[str], width: int = 70) -> list[str]:
    return [reply.split("\n")[0][:width] for reply in replies]


async def main() -> None:
    logging.getLogger("news_hub").setLevel(logging.WARNING)
    async with bot_harness() as telegram:
        print("--- 1. стрічка порожня, збір — лише адміну")
        print("/news (1001)            →", await telegram.say("/news"))
        print("/scrape snapshot (2002) →", await telegram.say("/scrape snapshot", chat_id=2002))
        print("/scrape snapshot (1001) →", await telegram.say("/scrape snapshot"))

        print("--- 2. той самий екран — командою, словом, кнопкою")
        for text in ("/news 2", "/news/2", "новини 2", "📰 Новини"):
            print(f"{text!r:12} →", short(await telegram.say(text)))
        print("--- 3. кнопки під стрічкою «📰 Новини»")
        print(telegram.labels())
        older = await telegram.press("Старіші ➡️")
        print("Старіші ➡️ → нових повідомлень:", len(older.sent), "| те саме повідомлення:", older.text.split("\n")[0])

        print("'/news багато' →", await telegram.say("/news багато"))
        print("--- 4. незнайомий текст")
        print("'привіт' →", short(await telegram.say("привіт"), 90))

        print("--- 4а. перша картка стрічки повністю")
        print((await telegram.say("/news 1"))[0])
        print("--- 5. виклики, які бот зробив у «Telegram»")
        methods: dict[str, int] = {}
        for method, _ in telegram.twin.calls:
            methods[method] = methods.get(method, 0) + 1
        print(methods)

        print("--- 6. ліміт: 22 повідомлення поспіль від 4004")
        for number in range(1, 23):
            replies = await telegram.say("/help", chat_id=4004)
            if number in (1, 20, 21, 22):
                print(number, short(replies, 60))
        print("інший користувач (3003) у той самий час →", short(await telegram.say("/help", chat_id=3003), 40))


asyncio.run(main())
