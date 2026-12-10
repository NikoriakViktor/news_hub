"""Локальний двійник Telegram Bot API — для тестів і запуску без мережі. Крок 9.

Справжній Telegram — https://api.telegram.org/bot<TOKEN>/<method>. aiogram уміє ходити на інший сервер
(`TelegramAPIServer.from_base(...)`) — так працює й офіційний локальний Bot API server. Двійник відповідає
в тому самому форматі (`{"ok": true, "result": ...}` або `{"ok": false, "error_code": ..., "description": ...}`)
і записує кожен виклик: тест бачить, що саме бот «надіслав у Telegram».

Це НЕ Telegram. Двійник відтворює лише задокументовані правила, які потрібні тестам:
- неправильний токен → 401 Unauthorized;
- чат, що заблокував бота → 403 «Forbidden: bot was blocked by the user»;
- забагато запитів → 429 з `parameters.retry_after`;
- parse_mode=HTML: дозволені лише теги з документації; «<», «>», «&» поза тегом — помилка 400
  «can't parse entities» (https://core.telegram.org/bots/api#html-style);
- текст довший за 4096 символів → 400 «message is too long»;
- webhook: setWebhook запам'ятовує url і secret_token; `deliver()` надсилає update туди з заголовком
  X-Telegram-Bot-Api-Secret-Token — як це робить Telegram.
Крок 9, кнопки:
- кожне надіслане повідомлення зберігається разом з клавіатурою (`messages`); `make_callback()` — натискання
  inline-кнопки (update `callback_query` з тим повідомленням, під яким кнопка);
- editMessageText — ті самі правила HTML і 4096; немає повідомлення → 400 «message to edit not found»; той самий
  текст і ті самі кнопки → 400 «message is not modified» (так відповідає Telegram);
- answerCallbackQuery записується (`answers`): тест бачить, що бот відповів на кожне натискання;
- setMyDescription, setMyShortDescription, setChatMenuButton запам'ятовуються; setWebhook — ще й allowed_updates.

Запуск окремо: python -m tests.telegram_twin --port 8081 --token 123:TEST
Для бота в контейнері (крок 10): --host 0.0.0.0 — на 127.0.0.1 двійника бачить лише сам комп'ютер
Керування ззовні (лише двійник, у Telegram такого немає):
    POST /_twin/say  {"text": "/news", "chat_id": 1001, "first_name": "Олена"}  → update боту
                     (webhook — одразу на його адресу; інакше — у чергу getUpdates)
    GET  /_twin/sent?chat_id=1001                                              → що бот надіслав
    GET  /_twin/messages?chat_id=1001        → повідомлення бота з кнопками (id, текст, кнопки)
    POST /_twin/press {"chat_id": 1001, "message_id": 7, "data": "pg:5:5:"}    → натиснути inline-кнопку
"""
import argparse
import asyncio
import itertools
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import aiohttp
from aiohttp import web

MAX_TEXT = 4096
ALLOWED_TAGS = {"b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "span", "tg-spoiler", "a",
                "tg-emoji", "code", "pre", "blockquote"}
TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)((?:\s+[^<>]*)?)>")
ENTITY = re.compile(r"&(lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);")


def html_error(text: str) -> str | None:
    """None — розмітка коректна; інакше — опис помилки, як у Telegram."""
    stack: list[str] = []
    position = 0
    while position < len(text):
        char = text[position]
        if char == "<":
            match = TAG.match(text, position)
            if match is None:
                return f"Bad Request: can't parse entities: unexpected character at byte offset {position}"
            closing, name = match.group(1), match.group(2).lower()
            if name not in ALLOWED_TAGS:
                return f'Bad Request: can\'t parse entities: unsupported start tag "{name}" at byte offset {position}'
            if closing:
                if not stack or stack.pop() != name:
                    return f'Bad Request: can\'t parse entities: can\'t find end tag corresponding to start tag "{name}"'
            else:
                stack.append(name)
            position = match.end()
        elif char == "&":
            match = ENTITY.match(text, position)
            if match is None:
                return f"Bad Request: can't parse entities: unsupported entity at byte offset {position}"
            position = match.end()
        elif char == ">":
            return f"Bad Request: can't parse entities: unexpected end tag at byte offset {position}"
        else:
            position += 1
    if stack:
        return f'Bad Request: can\'t parse entities: can\'t find end tag corresponding to start tag "{stack[-1]}"'
    return None


@dataclass
class TelegramTwin:
    token: str = "123456:TEST-TOKEN"
    bot_username: str = "news_hub_bot"
    blocked: set[int] = field(default_factory=set)        # чати, що заблокували бота
    retry_after: int = 0                                  # наступні N викликів sendMessage → 429
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    updates: list[dict[str, Any]] = field(default_factory=list)
    webhook_url: str = ""
    webhook_secret: str = ""
    allowed_updates: list[str] = field(default_factory=list)
    messages: dict[tuple[int, int], dict[str, Any]] = field(default_factory=dict)   # (чат, id) → повідомлення бота
    answers: list[dict[str, Any]] = field(default_factory=list)                     # answerCallbackQuery
    profile: dict[str, Any] = field(default_factory=dict)                           # опис, короткий опис, меню
    url: str = ""                                         # адреса двійника після start()
    server: Any = None
    _ids: Any = field(default_factory=lambda: itertools.count(1))

    # --- що бот надіслав ---------------------------------------------------
    def sent(self, chat_id: int | None = None) -> list[str]:
        """Тексти успішних sendMessage (для chat_id — лише цьому чату)."""
        return [params["text"] for method, params in self.calls
                if method == "sendMessage" and "error" not in params
                and (chat_id is None or int(params["chat_id"]) == chat_id)]

    def edits(self, chat_id: int | None = None) -> list[str]:
        """Тексти успішних editMessageText."""
        return [params["text"] for method, params in self.calls
                if method == "editMessageText" and "error" not in params
                and (chat_id is None or int(params["chat_id"]) == chat_id)]

    def chat_messages(self, chat_id: int) -> list[dict[str, Any]]:
        """Повідомлення бота в чаті (поточний стан після змін), за порядком."""
        return [message for (chat, _), message in sorted(self.messages.items()) if chat == chat_id]

    @staticmethod
    def buttons(message: dict[str, Any]) -> list[dict[str, Any]]:
        markup = message.get("reply_markup") or {}
        rows = markup.get("inline_keyboard") or markup.get("keyboard") or []
        return [button for row in rows for button in row]

    # --- update від «користувача» -------------------------------------------
    def make_update(self, text: str, chat_id: int = 1001, first_name: str = "Олена",
                    username: str | None = "olena") -> dict[str, Any]:
        update_id = next(self._ids)
        user = {"id": chat_id, "is_bot": False, "first_name": first_name}
        if username:
            user["username"] = username
        message: dict[str, Any] = {"message_id": update_id, "date": int(time.time()), "text": text,
                                   "chat": {"id": chat_id, "type": "private", "first_name": first_name},
                                   "from": user}
        if text.startswith("/"):
            command = text.split()[0]
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(command)}]
        return {"update_id": update_id, "message": message}

    def make_callback(self, data: str, chat_id: int, message_id: int, first_name: str = "Олена") -> dict[str, Any]:
        """Натискання inline-кнопки під повідомленням бота message_id — як його надсилає Telegram."""
        update_id = next(self._ids)
        stored = self.messages[(chat_id, message_id)]
        message = {"message_id": message_id, "date": int(time.time()), "text": stored["text"],
                   "chat": {"id": chat_id, "type": "private", "first_name": first_name},
                   "from": {"id": int(self.token.split(":")[0]), "is_bot": True, "first_name": "news_hub"}}
        if "inline_keyboard" in (stored.get("reply_markup") or {}):
            message["reply_markup"] = stored["reply_markup"]
        return {"update_id": update_id, "callback_query": {
            "id": str(update_id), "chat_instance": str(chat_id), "data": data, "message": message,
            "from": {"id": chat_id, "is_bot": False, "first_name": first_name}}}

    def push(self, text: str, **user: Any) -> dict[str, Any]:
        """Поставити update в чергу getUpdates (polling)."""
        update = self.make_update(text, **user)
        self.updates.append(update)
        return update

    async def deliver(self, text: str, **user: Any) -> int:
        """Як Telegram у режимі webhook: POST update на збережений url з секретним заголовком."""
        update = self.make_update(text, **user)
        headers = {"X-Telegram-Bot-Api-Secret-Token": self.webhook_secret} if self.webhook_secret else {}
        async with aiohttp.ClientSession() as session:
            async with session.post(self.webhook_url, json=update, headers=headers) as response:
                return response.status

    # --- сервер -------------------------------------------------------------
    def app(self) -> web.Application:
        application = web.Application()
        application.router.add_post("/bot{token}/{method}", self.handle)
        application.router.add_get("/bot{token}/{method}", self.handle)
        application.router.add_post("/_twin/say", self.control_say)
        application.router.add_get("/_twin/sent", self.control_sent)
        application.router.add_get("/_twin/messages", self.control_messages)
        application.router.add_post("/_twin/press", self.control_press)
        return application

    async def control_say(self, request: web.Request) -> web.Response:
        body = await request.json()
        user = {key: body[key] for key in ("chat_id", "first_name", "username") if key in body}
        if self.webhook_url:
            try:
                return web.json_response({"mode": "webhook", "status": await self.deliver(body["text"], **user)})
            except aiohttp.ClientError as error:           # як Telegram: webhook недоступний — update чекає
                return web.json_response({"mode": "webhook", "error": f"{type(error).__name__}: {error}"},
                                         status=502)
        self.push(body["text"], **user)
        return web.json_response({"mode": "polling", "queued": len(self.updates)})

    async def control_sent(self, request: web.Request) -> web.Response:
        chat_id = request.query.get("chat_id")
        return web.json_response(self.sent(int(chat_id) if chat_id else None))

    async def control_messages(self, request: web.Request) -> web.Response:
        chat_id = int(request.query.get("chat_id", "1001"))
        return web.json_response([{"message_id": m["message_id"], "text": m["text"],
                                   "buttons": [{k: v for k, v in b.items() if k in ("text", "callback_data", "url")}
                                               for b in self.buttons(m)]} for m in self.chat_messages(chat_id)])

    async def control_press(self, request: web.Request) -> web.Response:
        body = await request.json()
        update = self.make_callback(body["data"], int(body.get("chat_id", 1001)), int(body["message_id"]))
        if self.webhook_url:
            headers = {"X-Telegram-Bot-Api-Secret-Token": self.webhook_secret} if self.webhook_secret else {}
            async with aiohttp.ClientSession() as session:
                async with session.post(self.webhook_url, json=update, headers=headers) as response:
                    return web.json_response({"mode": "webhook", "status": response.status})
        self.updates.append(update)
        return web.json_response({"mode": "polling", "queued": len(self.updates)})

    async def start(self, host: str = "127.0.0.1", port: int = 0) -> str:
        runner = web.AppRunner(self.app())
        await runner.setup()
        site = web.TCPSite(runner, host, port)
        await site.start()
        self.server = runner
        self.url = f"http://{host}:{runner.addresses[0][1]}"
        return self.url

    async def stop(self) -> None:
        if self.server is not None:
            await self.server.cleanup()

    @staticmethod
    def ok(result: Any) -> web.Response:
        return web.json_response({"ok": True, "result": result})

    @staticmethod
    def fail(code: int, description: str, **parameters: Any) -> web.Response:
        body: dict[str, Any] = {"ok": False, "error_code": code, "description": description}
        if parameters:
            body["parameters"] = parameters
        return web.json_response(body, status=code)

    async def handle(self, request: web.Request) -> web.Response:
        if request.match_info["token"] != self.token:
            return self.fail(401, "Unauthorized")
        method = request.match_info["method"]
        params: dict[str, Any] = dict(await request.post()) if request.can_read_body else {}
        params = {key: value if isinstance(value, str) else str(value) for key, value in params.items()}
        self.calls.append((method, params))
        handler = getattr(self, f"m_{method}", None)
        if handler is None:
            return self.fail(404, "Not Found: method not found")
        response: web.Response = await handler(params)
        return response

    async def m_getMe(self, params: dict[str, Any]) -> web.Response:
        # як справжній Telegram: getMe віддає й прапорці бота; aiogram 3.34+ вимагає їх (BotFullInfo)
        return self.ok({"id": int(self.token.split(":")[0]), "is_bot": True, "first_name": "news_hub",
                        "username": self.bot_username, "can_join_groups": True,
                        "can_read_all_group_messages": False, "supports_guest_queries": False,
                        "supports_inline_queries": False, "needs_inline_query_location": False,
                        "can_connect_to_business": False, "has_main_web_app": False,
                        "has_topics_enabled": False, "allows_users_to_create_topics": False,
                        "has_topic_sidebar": False, "can_manage_bots": False,
                        "supports_join_request_queries": False})

    def _message(self, chat_id: int, message_id: int) -> dict[str, Any]:
        """Повідомлення бота у форматі Bot API; reply_markup у відповіді — лише inline (як у Telegram)."""
        stored = self.messages[(chat_id, message_id)]
        result = {"message_id": message_id, "date": int(time.time()), "text": stored["text"],
                  "chat": {"id": chat_id, "type": "private"},
                  "from": {"id": int(self.token.split(":")[0]), "is_bot": True, "first_name": "news_hub"}}
        if "inline_keyboard" in (stored.get("reply_markup") or {}):
            result["reply_markup"] = stored["reply_markup"]
        return result

    def _text_error(self, params: dict[str, Any]) -> web.Response | None:
        text = params.get("text", "")
        if len(text) > MAX_TEXT:
            return self.fail(400, "Bad Request: message is too long")
        if params.get("parse_mode") == "HTML" and (problem := html_error(text)):
            return self.fail(400, problem)
        return None

    def _failed(self, params: dict[str, Any], error: web.Response) -> web.Response:
        params["error"] = json.loads(error.text or "{}")["description"]
        return error

    async def m_sendMessage(self, params: dict[str, Any]) -> web.Response:
        chat_id, text = int(params["chat_id"]), params.get("text", "")
        error: web.Response | None = None
        if self.retry_after:
            self.retry_after -= 1
            error = self.fail(429, "Too Many Requests: retry after 1", retry_after=1)
        elif chat_id in self.blocked:
            error = self.fail(403, "Forbidden: bot was blocked by the user")
        else:
            error = self._text_error(params)
        if error is not None:
            return self._failed(params, error)
        message_id = next(self._ids)
        markup = json.loads(params["reply_markup"]) if params.get("reply_markup") else None
        self.messages[(chat_id, message_id)] = {"message_id": message_id, "text": text, "reply_markup": markup}
        return self.ok(self._message(chat_id, message_id))

    async def m_editMessageText(self, params: dict[str, Any]) -> web.Response:
        chat_id, message_id = int(params["chat_id"]), int(params["message_id"])
        stored = self.messages.get((chat_id, message_id))
        markup = json.loads(params["reply_markup"]) if params.get("reply_markup") else None
        if stored is None:
            return self._failed(params, self.fail(400, "Bad Request: message to edit not found"))
        if (error := self._text_error(params)) is not None:
            return self._failed(params, error)
        if stored["text"] == params.get("text", "") and stored.get("reply_markup") == markup:
            return self._failed(params, self.fail(
                400, "Bad Request: message is not modified: specified new message content and reply markup are "
                     "exactly the same as a current content and reply markup of the message"))
        stored.update(text=params.get("text", ""), reply_markup=markup)
        return self.ok(self._message(chat_id, message_id))

    async def m_answerCallbackQuery(self, params: dict[str, Any]) -> web.Response:
        self.answers.append(params)
        return self.ok(True)

    async def m_setMyDescription(self, params: dict[str, Any]) -> web.Response:
        self.profile["description"] = params.get("description", "")
        return self.ok(True)

    async def m_setMyShortDescription(self, params: dict[str, Any]) -> web.Response:
        self.profile["short_description"] = params.get("short_description", "")
        return self.ok(True)

    async def m_setChatMenuButton(self, params: dict[str, Any]) -> web.Response:
        self.profile["menu_button"] = json.loads(params.get("menu_button", "null"))
        return self.ok(True)

    async def m_setMyCommands(self, params: dict[str, Any]) -> web.Response:
        self.profile["commands"] = json.loads(params.get("commands", "[]"))
        return self.ok(True)

    async def m_setWebhook(self, params: dict[str, Any]) -> web.Response:
        self.webhook_url, self.webhook_secret = params.get("url", ""), params.get("secret_token", "")
        self.allowed_updates = json.loads(params.get("allowed_updates", "[]"))
        return self.ok(True)

    async def m_deleteWebhook(self, params: dict[str, Any]) -> web.Response:
        self.webhook_url = self.webhook_secret = ""
        return self.ok(True)

    async def m_getWebhookInfo(self, params: dict[str, Any]) -> web.Response:
        return self.ok({"url": self.webhook_url, "has_custom_certificate": False, "pending_update_count": 0})

    async def m_getUpdates(self, params: dict[str, Any]) -> web.Response:
        if self.webhook_url:
            return self.fail(409, "Conflict: can't use getUpdates method while webhook is active")
        if params.get("allowed_updates"):
            self.allowed_updates = json.loads(params["allowed_updates"])
        offset = int(params.get("offset", 0) or 0)
        self.updates = [update for update in self.updates if update["update_id"] >= offset]
        if not self.updates:
            await asyncio.sleep(min(float(params.get("timeout", 0) or 0), 0.5))
        return self.ok(self.updates[:100])


async def _serve(host: str, port: int, token: str) -> None:
    twin = TelegramTwin(token=token)
    url = await twin.start(host=host, port=port)
    print(f"Двійник Telegram Bot API: {url}  (TELEGRAM_API_URL={url}, BOT_TOKEN={token})", flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1", help="0.0.0.0 — щоб дістався бот у контейнері")
    parser.add_argument("--port", type=int, default=8081)
    parser.add_argument("--token", default="123456:TEST-TOKEN")
    args = parser.parse_args()
    asyncio.run(_serve(args.host, args.port, args.token))
