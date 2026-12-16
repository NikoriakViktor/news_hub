"""Крок 9: налаштування бота зі змінних середовища, адміни бота, слова підписки.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/settings_demo.py
"""
import os
import sys

sys.path.insert(0, os.getcwd())

from news_hub.bot.formatting import matches, normalize_keyword  # noqa: E402
from news_hub.bot.settings import load_bot_settings  # noqa: E402
from news_hub.security import hash_password, load_admin_settings, telegram_admin_ids  # noqa: E402


def attempt(load, env):  # type: ignore[no-untyped-def]
    try:
        print("   ", load(env))
    except RuntimeError as error:
        print("    RuntimeError:", error)


print("--- load_bot_settings")
for env in ({},
            {"BOT_TOKEN": "1:x"},
            {"BOT_TOKEN": "1:x", "API_URL": "http://api:8000", "WEBAPP_URL": "https://news.example/app"},
            {"BOT_TOKEN": "1:x", "WEBAPP_URL": "http://news.example/app"},
            {"BOT_TOKEN": "1:x", "TELEGRAM_WEBHOOK_URL": "http://news.example/hook", "TELEGRAM_WEBHOOK_SECRET": "s" * 40},
            {"BOT_TOKEN": "1:x", "TELEGRAM_WEBHOOK_URL": "https://news.example/hook"},
            {"BOT_TOKEN": "1:x", "TELEGRAM_WEBHOOK_URL": "https://news.example/hook", "TELEGRAM_WEBHOOK_SECRET": "short"}):
    print(sorted(env))
    attempt(load_bot_settings, env)

print("--- хто адмін у боті: AdminSettings.telegram_ids")
ADMIN = {"JWT_SECRET": "j" * 64, "ADMIN_PASSWORD_HASH": hash_password("пароль", rounds=4)}
print(telegram_admin_ids(load_admin_settings({**ADMIN, "BOT_ADMIN_IDS": "1001, 2002"})))
print(telegram_admin_ids(load_admin_settings(ADMIN)))
print(telegram_admin_ids(load_admin_settings({})))
for env in ({"BOT_ADMIN_IDS": "1001"}, {**ADMIN, "BOT_ADMIN_IDS": "1001,@olena"},
            {**ADMIN, "BOT_ADMIN_IDS": "１００１"}):
    try:
        load_admin_settings(env)
    except RuntimeError as error:
        print("RuntimeError:", error)

print("--- normalize_keyword")
for raw in ["Бюджет", "  НБУ ", "кам'янське", "covid-19", "а", "два слова", "<b>", "я" * 41, ""]:
    print(f"{raw[:12]!r:15} → {normalize_keyword(raw)}")

print("--- matches: слово заголовка починається з ключового")
for keyword, title in [("бюджет", "Уряд ухвалив бюджет на рік"), ("бюджет", "Бюджету бракує 100 млрд"),
                       ("бюджет", "Наддбюджетні витрати"), ("рада", "Верховна Рада ухвалила закон"),
                       ("рада", "Це зрада, кажуть експерти"), ("газ", "Газета вийшла вранці")]:
    print(f"{keyword!r:9} {title!r:32} → {matches(keyword, title)}   (підрядок: {keyword in title.casefold()})")
