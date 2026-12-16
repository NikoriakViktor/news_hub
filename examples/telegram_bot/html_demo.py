"""Крок 9, «Відповідь у HTML»: чому чуже ім'я робить бота німим і як розрізати довгий текст.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/html_demo.py
"""
import asyncio
import os
import sys

sys.path.insert(0, os.getcwd())

from aiogram.exceptions import TelegramBadRequest  # noqa: E402

from news_hub.bot.factory import create_bot  # noqa: E402
from news_hub.bot.formatting import esc, link, split_message  # noqa: E402
from tests.telegram_twin import TelegramTwin, html_error  # noqa: E402


async def greet_naive_and_safe() -> None:
    twin = TelegramTwin()
    await twin.start()
    bot = create_bot(twin.token, twin.url)                 # parse_mode=HTML для всіх повідомлень
    try:
        for title, make in (("f-рядок", lambda name: f"Привіт, <b>{name}</b>!"),
                            ("esc", lambda name: f"Привіт, <b>{esc(name)}</b>!")):
            print(f"--- {title}")
            for name in ("Олена", "<Олена>", "Tom & Jerry"):
                try:
                    await bot.send_message(1001, make(name))
                    print(f"{name!r:14}: надіслано")
                except TelegramBadRequest as error:
                    print(f"{name!r:14}: TelegramBadRequest: {error.message}")
    finally:
        await bot.session.close()
        await twin.stop()


print("--- правила HTML Telegram (як їх перевіряє двійник; None — розмітка правильна)")
for text in ("5 < 7", "Олена & Ко", "<script>x</script>", "<b>без кінця", "<b><i>навхрест</b></i>",
             "<b>жирний</b> і <i>курсив</i>", "5 &lt; 7 &amp;&amp; 7 &gt; 5"):
    print(f"{text!r:32} → {html_error(text)}")

asyncio.run(greet_naive_and_safe())

print("--- esc і link")
print(repr(esc("<Олена & Ко>")))
print(repr(link('https://example.com/?q="x"&a=1', "<Заголовок>")))

print("--- старий розріз кожні 4000 символів")
text = "\n".join(f"<b>{number:03}</b> Олена &amp; Ко" for number in range(400))
chunks = [text[i: i + 4000] for i in range(0, len(text), 4000)]
print("частин:", len(chunks), [len(chunk) for chunk in chunks])
print("помилки:", [html_error(chunk) for chunk in chunks])
print("кінець частини 2:", repr(chunks[1][-12:]))

print("--- split_message: розріз лише між рядками")
lines = [f"<b>{number:03}</b> " + "я" * 90 for number in range(200)]
parts = split_message(lines)
print("частин:", len(parts), [len(part) for part in parts])
print("усі валідні:", all(html_error(part) is None for part in parts))
print("нічого не загубилось:", "\n".join(parts).split("\n") == lines)
