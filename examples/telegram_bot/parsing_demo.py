"""Крок 9: чистий Python без бота — як текст людини стає дією (parse_input) і чому роутер будує функція.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/parsing_demo.py
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from aiogram import Dispatcher, Router  # noqa: E402

from news_hub.bot.handlers import build_router  # noqa: E402
from news_hub.bot.parsing import news_count, parse_input  # noqa: E402

print("--- parse_input: текст → (дія, аргумент)")
for text in ["/news 3", "/news/3", "/news3", "/news@news_hub_bot 3", "новини 5", "📰 Новини", "newsletter",
             "пошук бюджет", "🔔 Підписки", "/subscribe Бюджет", "/START", "Що з бюджетом?", "привіт", "/foo"]:
    print(f"{text!r:24} → {parse_input(text)}")

print("--- news_count: аргумент /news → скільки новин")
for args in ["", "3", "0", "99", "²", "три"]:
    print(f"{args!r:6} → {news_count(args)}")

print("--- той самий Router у двох диспетчерах")
router = Router(name="news_hub")
Dispatcher().include_router(router)
try:
    Dispatcher().include_router(router)
except RuntimeError as error:
    print("RuntimeError:", str(error).split(" <")[0], "<Dispatcher …>")

print("--- build_router(): новий роутер на кожен диспетчер")
Dispatcher().include_router(build_router())
Dispatcher().include_router(build_router())
print("два диспетчери — без помилки")
