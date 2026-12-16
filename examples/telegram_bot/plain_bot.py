"""Крок 9, «Спершу — простий Python»: бот без aiogram — лише urllib і цикл getUpdates.

Запускає двійник Telegram (`python -m tests.telegram_twin`) окремим процесом, «користувач» пише боту
через `/_twin/say`, а бот — три функції на стандартній бібліотеці. Без мережі й без справжнього токена.

    cd steps/09_telegram_bot
    python ../../examples/telegram_bot/plain_bot.py
"""
import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PORT = 18091
TOKEN = "123456:TEST-TOKEN"
API = f"http://127.0.0.1:{PORT}/bot{TOKEN}"


def call(method: str, **params: object) -> dict:
    """Один виклик Bot API: POST з параметрами форми → JSON {"ok": ..., "result" | "description": ...}."""
    data = urllib.parse.urlencode({key: str(value) for key, value in params.items()}).encode()
    request = urllib.request.Request(f"{API}/{method}", data=data)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:                 # 4xx: Telegram теж відповідає JSON
        return json.load(error)


def say(text: str, chat_id: int, first_name: str = "Олена") -> None:
    """Лише двійник: «користувач пише боту»."""
    body = json.dumps({"text": text, "chat_id": chat_id, "first_name": first_name}).encode()
    urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/_twin/say", data=body), timeout=5)


def handle(update: dict) -> None:
    """Уся «логіка» бота: if/elif на тексті."""
    message = update["message"]
    chat_id, text, name = message["chat"]["id"], message.get("text", ""), message["from"]["first_name"]
    if text == "/start":
        reply = f"Привіт, <b>{name}</b>!"
    elif text.startswith("/news"):
        reply = "Новин поки немає."                      # звідки брати новини? свій SQL? запит до API?
    else:
        reply = "Не знаю такої команди"
    result = call("sendMessage", chat_id=chat_id, text=reply, parse_mode="HTML")
    print(f"  {text!r:12} від {name!r:15} → ok={result['ok']}", result.get("description", ""))


twin = subprocess.Popen([sys.executable, "-m", "tests.telegram_twin", "--port", str(PORT), "--token", TOKEN],
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):                                     # чекаємо, поки двійник підніметься
        try:
            me = call("getMe")
            break
        except OSError:
            time.sleep(0.1)
    print("getMe →", me["result"]["username"])
    say("/start", 1001)
    say("/news 3", 1001)
    say("/start", 2002, first_name="Tom & Jerry")
    say("привіт", 2002, first_name="Tom & Jerry")

    offset = 0
    print("цикл polling:")
    for _ in range(2):                                      # справжній бот крутить цей цикл вічно
        updates = call("getUpdates", offset=offset, timeout=0)["result"]
        for update in updates:
            handle(update)
            offset = update["update_id"] + 1                # «ці я вже бачив»
    print("що отримала 2002:", json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/_twin/sent?chat_id=2002")))
finally:
    twin.terminate()
    twin.wait()
