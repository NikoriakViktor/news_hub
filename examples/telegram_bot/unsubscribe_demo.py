"""Крок 9, «Контрольна точка», розібраний приклад: кнопка «❌ слово» на екрані підписок.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/unsubscribe_demo.py
"""
import asyncio
from harness import bot_harness
async def main():
    async with bot_harness() as t:
        print(await t.say("/subscribe Бюджет"))
        [listing] = await t.say("🔔 Підписки")
        print(repr(listing))
        print([(b["text"], b["callback_data"]) for b in t.twin.buttons(t.twin.chat_messages(1001)[-1])])
        pressed = await t.press("❌ бюджет")
        print("answer:", pressed.answer); print(repr(pressed.text))
asyncio.run(main())
