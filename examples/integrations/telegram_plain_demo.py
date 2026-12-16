"""Бот без бібліотек: Update — словник, відповідь — словник «виклику Bot API». Лише стандартна бібліотека.

    python telegram_plain_demo.py

Telegram не викликається: `send_message` лише записує, що бот надіслав би в sendMessage.
Розбір — сторінка книги «Telegram-бот» (Частина IX), розділ «Спершу — простий Python».
"""
import html

SENT: list[dict[str, object]] = []          # що бот «надіслав» у Telegram
SEEN: set[int] = set()                      # update_id, які вже обробили
SUBSCRIPTIONS: dict[int, set[str]] = {}


def send_message(chat_id: int, text: str) -> None:
    """Справжній бот зробив би POST https://api.telegram.org/bot<TOKEN>/sendMessage."""
    SENT.append({"method": "sendMessage", "chat_id": chat_id, "text": text, "parse_mode": "HTML"})


def handle(update: dict) -> str:
    """Один update → одна дія. Усе вручну: повтори, розбір команди, екранування."""
    update_id = update["update_id"]
    if update_id in SEEN:                                   # Telegram міг доставити той самий update двічі
        return "повтор — пропущено"
    SEEN.add(update_id)
    message = update.get("message")
    if message is None:                                     # натискання кнопки, редагування… — не вміємо
        return "не message — пропущено"
    chat_id, text = message["chat"]["id"], message.get("text", "")
    name = html.escape(message["from"]["first_name"], quote=False)
    if text == "/start":
        send_message(chat_id, f"Привіт, <b>{name}</b>!")
        return "start"
    if text.startswith("/subscribe"):
        word = text.removeprefix("/subscribe").strip()
        if not word:
            send_message(chat_id, "Яке слово? Напиши /subscribe бюджет")   # наступне повідомлення ми вже не пов'яжемо
            return "subscribe без слова"
        SUBSCRIPTIONS.setdefault(chat_id, set()).add(word.casefold())
        send_message(chat_id, f"Стежу за «{html.escape(word, quote=False)}»")
        return "subscribe"
    if text.startswith("/"):
        send_message(chat_id, "Невідома команда")
        return "невідома команда"
    return "текст — ніхто не обробив"


def message_update(update_id: int, text: str, chat_id: int = 1001, first_name: str = "Олена") -> dict:
    return {"update_id": update_id, "message": {
        "message_id": update_id, "date": 0, "text": text,
        "chat": {"id": chat_id, "type": "private"},
        "from": {"id": chat_id, "is_bot": False, "first_name": first_name}}}


updates = [
    message_update(41, "/start", first_name="<Олена & Co>"),
    message_update(42, "/subscribe бюджет"),
    message_update(42, "/subscribe бюджет"),                # Telegram повторив доставку
    message_update(43, "/subscribe"),
    message_update(44, "ціни"),                             # відповідь на «Яке слово?»
    message_update(45, "/subscribe@NewsHubBot ціни"),       # команда з іменем бота — так пишуть у групах
    {"update_id": 46, "callback_query": {"id": "cb46", "data": "unsub:бюджет"}},
]
for update in updates:
    text = update.get("message", {}).get("text", "callback_query")
    print(f"   {update['update_id']} {text!r:<32} → {handle(update)}")
print("   надіслано:")
for call in SENT:
    print(f"     {call['chat_id']} {call['text']!r}")
print("   підписки:", SUBSCRIPTIONS)
